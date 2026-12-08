"""Quiz progress behind one interface (AD-10.6, AD-11.2).

Views and services read and write progress only through a `ProgressStore`. There are two: the database
(own lectures) and the browser session (the Example Lecture, so no Attempt or Answer row is written).
Both return the same two shapes, so the views have one code path.

A store holds no right-or-wrong rule. `is_correct` is a flag the caller computed with `core.scoring`.
"""

from dataclasses import dataclass, field
from datetime import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import Answer, Attempt


@dataclass(frozen=True)
class AnswerState:
    question_id: int
    value: str
    is_skipped: bool
    is_correct: bool


@dataclass(frozen=True)
class AttemptState:
    id: int
    current_index: int
    finished: bool
    answers: dict = field(default_factory=dict)  # question id -> AnswerState
    finished_at: datetime | None = None


class ProgressStore:
    """What a progress store must do. Every method works on the quiz or attempt of the store's own user."""

    def peek(self, quiz_id):
        """Like `current`, but writes nothing: with no attempt it returns an empty open one with id 0.
        Used by GET, which must be safe and repeatable (AD-19.2)."""
        raise NotImplementedError

    def current(self, quiz_id):
        """The open attempt of this quiz, or the latest finished one, or a new open one."""
        raise NotImplementedError

    def finished(self, quiz_id):
        """The finished attempts of this quiz, newest first. Writes nothing."""
        raise NotImplementedError

    def save_answer(self, attempt_id, question_id, value, is_skipped, is_correct):
        """Write one answer. Return False, changing nothing, when this question already has one
        or the attempt is not open (an answer is written once, AD-18.3)."""
        raise NotImplementedError

    def set_index(self, attempt_id, index):
        raise NotImplementedError

    def finish(self, attempt_id):
        raise NotImplementedError

    def start_again(self, quiz_id):
        """Finish the open attempt, if any, and open a new one (AD-18.5). An open attempt with no answer yet is
        kept as it is, so a double click never leaves an empty finished attempt behind."""
        raise NotImplementedError


class DatabaseProgressStore(ProgressStore):
    def __init__(self, user):
        self.user = user

    def _state(self, attempt):
        answers = {
            a.question_id: AnswerState(a.question_id, a.value, a.is_skipped, a.is_correct)
            for a in Answer.objects.for_user(self.user).filter(attempt=attempt)
        }
        return AttemptState(
            attempt.id, attempt.current_index, attempt.status == Attempt.FINISHED, answers,
            attempt.finished_at or (attempt.started_at if attempt.status == Attempt.FINISHED else None),
        )

    def _mine(self):
        return Attempt.objects.for_user(self.user)

    def _open(self, quiz_id):
        attempt = self._mine().filter(quiz_id=quiz_id, status=Attempt.IN_PROGRESS).first()
        if attempt is not None:
            return attempt
        try:
            with transaction.atomic():
                return Attempt.objects.create(user=self.user, quiz_id=quiz_id)
        except IntegrityError:  # another request opened one first: the partial unique index allows only one
            return self._mine().get(quiz_id=quiz_id, status=Attempt.IN_PROGRESS)

    def peek(self, quiz_id):
        attempt = self._mine().filter(quiz_id=quiz_id, status=Attempt.IN_PROGRESS).first()
        if attempt is None:
            attempt = self._mine().filter(quiz_id=quiz_id, status=Attempt.FINISHED).order_by("-id").first()
        return self._state(attempt) if attempt else AttemptState(0, 0, False, {})

    def current(self, quiz_id):
        attempt = self._mine().filter(quiz_id=quiz_id, status=Attempt.IN_PROGRESS).first()
        if attempt is None:
            attempt = self._mine().filter(quiz_id=quiz_id, status=Attempt.FINISHED).order_by("-id").first()
        if attempt is None:
            attempt = self._open(quiz_id)
        return self._state(attempt)

    def finished(self, quiz_id):
        attempts = self._mine().filter(quiz_id=quiz_id, status=Attempt.FINISHED).order_by("-id")
        return [self._state(attempt) for attempt in attempts]

    def save_answer(self, attempt_id, question_id, value, is_skipped, is_correct):
        attempt = self._mine().filter(pk=attempt_id, status=Attempt.IN_PROGRESS).first()
        if attempt is None:
            return False
        try:
            with transaction.atomic():
                Answer.objects.create(
                    attempt=attempt, question_id=question_id, value=value,
                    is_skipped=is_skipped, is_correct=is_correct,
                )
        except IntegrityError:
            return False
        return True

    def set_index(self, attempt_id, index):
        self._mine().filter(pk=attempt_id, status=Attempt.IN_PROGRESS).update(current_index=index)

    def finish(self, attempt_id):
        self._mine().filter(pk=attempt_id, status=Attempt.IN_PROGRESS).update(
            status=Attempt.FINISHED, finished_at=timezone.now()
        )

    def start_again(self, quiz_id):
        try:
            with transaction.atomic():
                open_attempt = self._mine().filter(quiz_id=quiz_id, status=Attempt.IN_PROGRESS).first()
                if open_attempt is not None and not Answer.objects.filter(attempt=open_attempt).exists():
                    return self._state(open_attempt)  # a second click: that attempt is still empty, keep it
                self._mine().filter(quiz_id=quiz_id, status=Attempt.IN_PROGRESS).update(
                    status=Attempt.FINISHED, finished_at=timezone.now()
                )
                attempt = Attempt.objects.create(user=self.user, quiz_id=quiz_id)
        except IntegrityError:  # a double click: the other request opened the new attempt first
            attempt = self._mine().get(quiz_id=quiz_id, status=Attempt.IN_PROGRESS)
        return self._state(attempt)


SESSION_KEY = "demo_progress"
SESSION_MAX_ATTEMPTS = 10  # older demo attempts are dropped, so a session cannot grow without limit


class SessionProgressStore(ProgressStore):
    """Progress on the Example Lecture, kept in the visitor's server-side session (AD-10.6).

    Shape (plain JSON): {quiz id: [attempt, ...]}, oldest first, where an attempt is
    {"id", "index", "finished_at": text or None, "answers": {question id: [value, skipped, correct]}}.
    """

    def __init__(self, session):
        self.session = session

    def _attempts(self, quiz_id):
        return self.session.get(SESSION_KEY, {}).get(str(quiz_id), [])

    def _save(self, quiz_id, attempts):
        data = dict(self.session.get(SESSION_KEY, {}))
        data[str(quiz_id)] = attempts[-SESSION_MAX_ATTEMPTS:]
        self.session[SESSION_KEY] = data  # assigning marks the session as changed

    def _find(self, attempt_id):
        """(quiz id, attempts, the open attempt with this id) or (None, None, None)."""
        for quiz_id, attempts in self.session.get(SESSION_KEY, {}).items():
            for attempt in attempts:
                if attempt["id"] == attempt_id and attempt["finished_at"] is None:
                    return quiz_id, attempts, attempt
        return None, None, None

    @staticmethod
    def _state(attempt):
        answers = {int(q): AnswerState(int(q), *values) for q, values in attempt["answers"].items()}
        done = attempt["finished_at"]
        return AttemptState(
            attempt["id"], attempt["index"], done is not None, answers,
            datetime.fromisoformat(done) if done else None,
        )

    def _new(self):
        """A new open attempt. Its id is unique in the whole session, not only in its quiz: a reloaded
        example gets a new quiz id, and `_find` must never pick the old quiz's open attempt instead."""
        quizzes = self.session.get(SESSION_KEY, {}).values()
        highest = max((attempt["id"] for attempts in quizzes for attempt in attempts), default=0)
        return {"id": highest + 1, "index": 0, "finished_at": None, "answers": {}}

    def peek(self, quiz_id):
        attempts = self._attempts(quiz_id)
        return self._state(attempts[-1]) if attempts else AttemptState(0, 0, False, {})

    def current(self, quiz_id):
        attempts = self._attempts(quiz_id)
        if not attempts:
            attempts = [self._new()]
            self._save(quiz_id, attempts)
        return self._state(attempts[-1])  # only the newest attempt can be open

    def finished(self, quiz_id):
        return [self._state(a) for a in reversed(self._attempts(quiz_id)) if a["finished_at"]]

    def save_answer(self, attempt_id, question_id, value, is_skipped, is_correct):
        quiz_id, attempts, attempt = self._find(attempt_id)
        if attempt is None or str(question_id) in attempt["answers"]:
            return False
        attempt["answers"][str(question_id)] = [value, is_skipped, is_correct]
        self._save(quiz_id, attempts)
        return True

    def set_index(self, attempt_id, index):
        quiz_id, attempts, attempt = self._find(attempt_id)
        if attempt is not None:
            attempt["index"] = index
            self._save(quiz_id, attempts)

    def finish(self, attempt_id):
        quiz_id, attempts, attempt = self._find(attempt_id)
        if attempt is not None:
            attempt["finished_at"] = timezone.now().isoformat()
            self._save(quiz_id, attempts)

    def start_again(self, quiz_id):
        attempts = list(self._attempts(quiz_id))
        if attempts and attempts[-1]["finished_at"] is None:
            if not attempts[-1]["answers"]:
                return self._state(attempts[-1])
            attempts[-1]["finished_at"] = timezone.now().isoformat()
        attempts.append(self._new())
        self._save(quiz_id, attempts)
        return self._state(attempts[-1])
