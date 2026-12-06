"""Quiz progress behind one interface (AD-10.6, AD-11.2).

Views and services read and write progress only through a `ProgressStore`. This file has the database
version. The session version for the Example Lecture is added in epic-demo-readme; it must return the
same two shapes, so the views keep one code path.

A store holds no right-or-wrong rule. `is_correct` is a flag the caller computed with `core.scoring`.
"""

from dataclasses import dataclass, field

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


class ProgressStore:
    """What a progress store must do. Every method works on the quiz or attempt of the store's own user."""

    def peek(self, quiz_id):
        """Like `current`, but writes nothing: with no attempt it returns an empty open one with id 0.
        Used by GET, which must be safe and repeatable (AD-19.2)."""
        raise NotImplementedError

    def current(self, quiz_id):
        """The open attempt of this quiz, or the latest finished one, or a new open one."""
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
        return AttemptState(attempt.id, attempt.current_index, attempt.status == Attempt.FINISHED, answers)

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
