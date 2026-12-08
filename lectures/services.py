"""The only way for views to get a lecture (AD-8)."""

import json
import logging
import os
import random
import secrets
import subprocess
import sys
import tempfile
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.http import Http404
from django.utils import timezone

from core.pdf_text import average_chars_per_page
from core.review_list import build_review_list
from core.scoring import score
from core.text_utils import format_slides
from core.types import KIND_MC, AnswerRecord, QuestionRecord, SourceRef
from core.validation import shuffle_options

from .models import AiCallLog, Answer, Attempt, KeyTerm, Lecture, PageText, Question, Quiz, SummaryPart, UploadLog
from .notice import NOTICE_VERSION
from .progress import DatabaseProgressStore, SessionProgressStore


logger = logging.getLogger("recall.jobs")


def get_lecture(user, lecture_id):
    """A lecture the visitor may read: their own, or the Example Lecture. Wrong owner and missing id give
    the same bare 404 (AD-8.2). Its parts and quiz are reached through the returned object only (AD-8.1)."""
    try:
        return Lecture.objects.readable_by(user).get(pk=lecture_id)
    except Lecture.DoesNotExist:
        raise Http404() from None


def get_lecture_for_write(user, lecture_id):
    """Door for every mutating endpoint (AD-8.3). Example rows are refused with the same 404."""
    lecture = get_lecture(user, lecture_id)
    if lecture.is_example:
        raise Http404()
    return lecture


_MAX_ID = 2**63 - 1  # a larger number cannot be asked of SQLite


def is_example_lecture(lecture_id):
    """True only for the Example Lecture, found by its `is_example` mark, never by a known id."""
    return lecture_id <= _MAX_ID and Lecture.objects.examples().filter(pk=lecture_id).exists()


def get_example_lecture():
    """The loaded Example Lecture, or None when `load_example` has not run."""
    return Lecture.objects.examples().filter(status=Lecture.READY).first()


def _progress_store(user, lecture, session):
    """Where this visitor's quiz progress lives: the session for the Example Lecture (no database rows,
    AD-10.6), the database for an own lecture."""
    if lecture.is_example:
        return SessionProgressStore(session)
    return DatabaseProgressStore(user)


# --- Upload (AD-20) -------------------------------------------------------------------------

MSG_NEEDS_KEY = "Processing needs an API key. See the README."
MSG_NO_FILE = "Choose a PDF file."
MSG_TOO_BIG = "This file is larger than 10 MB. Choose a smaller file."
MSG_NOT_PDF = "This file is not a PDF. Choose a PDF file."
MSG_TOO_LONG = "This PDF has more than 50 pages. Choose a shorter file."
MSG_NO_TEXT = "This file has no text we can read. Choose a PDF with text, not a scan."
MSG_NOTICE = "Tick the box to confirm you have read the notice."
MSG_AI_BUDGET = "Recall has used up its AI budget for today. Please try again tomorrow."
MSG_RETRY_LIMIT = "This lecture has already been tried again 3 times. Please upload the file again."
MSG_RETRY_NOT_FAILED = "Only a lecture that failed can be tried again."

_CHUNK = 64 * 1024
_EXTRACT_CLI = Path(__file__).resolve().parent.parent / "core" / "extract_cli.py"


class UploadRejected(Exception):
    """A check failed. The message is the plain text shown to the student."""


def limit_message():
    return f"You have used your {settings.UPLOADS_PER_DAY} uploads for today. You can upload again tomorrow."


# --- Notice (FR-6, AD-16) and daily limit (FR-7) -----------------------------------------------

def notice_is_current(user):
    """True when the user acknowledged the current notice version."""
    return user.notice_ack_at is not None and user.notice_version == str(NOTICE_VERSION)


def acknowledge_notice(user):
    """Store the acknowledgement of the current notice. Only ever called with request.user."""
    user.notice_ack_at = timezone.now()
    user.notice_version = str(NOTICE_VERSION)
    user.save(update_fields=["notice_ack_at", "notice_version"])


def _now():
    """The one clock for the daily limit; tests replace it with a fixed time."""
    return timezone.now()


def local_today():
    """Today's date in LIMIT_TIME_ZONE. A new day starts at local midnight."""
    return _now().astimezone(ZoneInfo(settings.LIMIT_TIME_ZONE)).date()


def uploads_left_today(user):
    used = UploadLog.objects.for_user(user).filter(local_day=local_today()).count()
    return max(settings.UPLOADS_PER_DAY - used, 0)


# --- Status changes (AD-3.5 to AD-3.7) -------------------------------------------------------

ALLOWED_CHANGES = {
    (Lecture.PROCESSING, Lecture.READY),
    (Lecture.PROCESSING, Lecture.FAILED),
    (Lecture.FAILED, Lecture.PROCESSING),  # retry
}


def set_status(lecture, from_states, to_state):
    """Change the status only if it is still one of `from_states`; return whether it changed.

    One conditional UPDATE, so of two callers only one gets True. A caller that gets False stops.
    """
    from_states = list(from_states)
    for state in from_states:
        if (state, to_state) not in ALLOWED_CHANGES:
            raise ValueError(f"The change {state} -> {to_state} is not allowed.")
    changed = Lecture.objects.filter(pk=lecture.pk, status__in=from_states).update(
        status=to_state, status_changed_at=timezone.now(), claimed_by=""
    )
    if changed:
        lecture.status = to_state
    return bool(changed)


def reap_stale():
    """A lecture in `processing` longer than STALE_MINUTES becomes `failed`. Returns how many."""
    cutoff = timezone.now() - timedelta(minutes=settings.STALE_MINUTES)
    # A quiz stuck in `making` fails the same way (AD-3.7). Only the lecture count is returned.
    Quiz.objects.filter(status=Quiz.MAKING, status_changed_at__lt=cutoff).update(
        status=Quiz.FAILED, status_changed_at=timezone.now(), claimed_by=""
    )
    return Lecture.objects.filter(status=Lecture.PROCESSING, status_changed_at__lt=cutoff).update(
        status=Lecture.FAILED, status_changed_at=timezone.now(), claimed_by=""
    )


class RetryRefused(Exception):
    """The retry was not allowed. The message is the plain text shown to the student."""


def retry_lecture(user, lecture_id):
    """failed -> processing, at most RETRY_LIMIT times per lecture; adds no upload row (AD-15.5).

    Owner check first (same bare 404), then the AI budget, then one conditional UPDATE.
    """
    lecture = get_lecture_for_write(user, lecture_id)
    reap_stale()
    lecture.refresh_from_db()
    if lecture.status != Lecture.FAILED:
        raise RetryRefused(MSG_RETRY_NOT_FAILED)
    if lecture.retry_count >= settings.RETRY_LIMIT:
        raise RetryRefused(MSG_RETRY_LIMIT)
    if not ai_budget_left(user):
        raise RetryRefused(MSG_AI_BUDGET)
    changed = Lecture.objects.filter(
        pk=lecture.pk, status=Lecture.FAILED, retry_count__lt=settings.RETRY_LIMIT
    ).update(
        status=Lecture.PROCESSING, status_changed_at=timezone.now(), retry_count=F("retry_count") + 1, claimed_by=""
    )
    if not changed:
        raise RetryRefused(MSG_RETRY_LIMIT)
    lecture.refresh_from_db()
    return lecture


def ai_budget_left(user):
    """False when this user's or everybody's AI calls for today are used up (AD-23)."""
    today = local_today()
    todays = AiCallLog.objects.filter(local_day=today)
    if todays.count() >= settings.AI_CALLS_GLOBAL_PER_DAY:
        return False
    return AiCallLog.objects.for_user(user).filter(local_day=today).count() < settings.AI_CALLS_PER_USER_PER_DAY


def _copy_with_limit(uploaded, target):
    """Copy the upload into `target`, reading at most UPLOAD_MAX_BYTES + 1 bytes (step 1)."""
    limit = settings.UPLOAD_MAX_BYTES
    total = 0
    while total <= limit:
        chunk = uploaded.read(min(_CHUNK, limit + 1 - total))
        if not chunk:
            break
        target.write(chunk)
        total += len(chunk)
    if total > limit:
        raise UploadRejected(MSG_TOO_BIG)


def _extract_in_subprocess(path):
    """Step 3: extract in a separate process with a time limit. Any failure means no text."""
    try:
        result = subprocess.run(
            [sys.executable, "-I", str(_EXTRACT_CLI), str(path)],
            capture_output=True,
            timeout=settings.PDF_EXTRACT_TIMEOUT_SECONDS,
        )
        # On timeout, subprocess.run kills the child before raising.
        if result.returncode != 0:
            raise UploadRejected(MSG_NO_TEXT)
        pages = json.loads(result.stdout.decode("utf-8"))
    except (subprocess.TimeoutExpired, ValueError, OSError):
        raise UploadRejected(MSG_NO_TEXT) from None
    if not isinstance(pages, list) or not all(isinstance(p, str) for p in pages):
        raise UploadRejected(MSG_NO_TEXT)
    return pages


def create_lecture_from_upload(user, uploaded):
    """Run the checks in order, then create the Lecture and its PageText rows.

    Raises UploadRejected with the student-facing message; a rejection creates nothing
    and is not counted toward the daily limit.
    The PDF is only ever a temporary file, deleted in `finally` (data minimisation).
    No PDF read happens inside atomic() (AD-24).
    """
    from core import ai_client

    if not ai_client.key_present():  # Demo Mode: nothing is read, created or counted (AD-10.3)
        raise UploadRejected(MSG_NEEDS_KEY)
    if not notice_is_current(user):  # FR-6: refused by the server before anything is read
        raise UploadRejected(MSG_NOTICE)
    if uploaded is None:
        raise UploadRejected(MSG_NO_FILE)
    fd, temp_path = tempfile.mkstemp(suffix=".pdf", dir=settings.FILE_UPLOAD_TEMP_DIR)
    try:
        with os.fdopen(fd, "wb") as target:
            _copy_with_limit(uploaded, target)
        with open(temp_path, "rb") as check:
            if check.read(5) != b"%PDF-":
                raise UploadRejected(MSG_NOT_PDF)
        pages = _extract_in_subprocess(temp_path)
    finally:
        try:
            os.remove(temp_path)
        except FileNotFoundError:
            pass

    if len(pages) > settings.UPLOAD_MAX_PAGES:
        raise UploadRejected(MSG_TOO_LONG)
    if not pages or average_chars_per_page(pages) < settings.UPLOAD_MIN_CHARS_PER_PAGE:
        raise UploadRejected(MSG_NO_TEXT)

    title = Path(getattr(uploaded, "name", "") or "").stem.strip()[:200] or "Untitled lecture"
    with transaction.atomic():
        # FR-7: count and insert in one transaction (the database starts it IMMEDIATE, AD-24).
        today = local_today()
        if UploadLog.objects.for_user(user).filter(local_day=today).count() >= settings.UPLOADS_PER_DAY:
            raise UploadRejected(limit_message())
        if not ai_budget_left(user):  # AD-20 step 5: nothing is created and no job is queued
            raise UploadRejected(MSG_AI_BUDGET)
        lecture = Lecture.objects.create(user=user, title=title, status=Lecture.PROCESSING)
        UploadLog.objects.create(user=user, local_day=today)
        PageText.objects.bulk_create(
            [PageText(lecture=lecture, number=i, text=t) for i, t in enumerate(pages, start=1)]
        )
    return lecture


def get_page_texts(user, lecture_id):
    """Page text of a lecture the user owns, through the owner-scoped door (AD-8)."""
    lecture = get_lecture(user, lecture_id)
    return PageText.objects.for_user(user).filter(lecture=lecture)


def get_summary(user, lecture_id):
    """The Summary page data for a lecture the visitor may read: (lecture, list of part dicts).

    Access check first (same bare 404). Parts and terms are reached through that lecture.
    Everything is plain text; the template escapes it (AD-5.4).
    """
    lecture = get_lecture(user, lecture_id)
    parts = lecture.summary_parts.prefetch_related("key_terms")
    shown = []
    for part in parts:
        shown.append({
            "number": part.order,
            "heading": part.heading,
            "paragraphs": [line.strip() for line in part.text.splitlines() if line.strip()],
            "slides": format_slides(part.source_refs),
            "terms": list(part.key_terms.all()),
        })
    return lecture, shown


def check_source_refs(lecture_id):
    """SM-2 check: return the problems found (empty list = every Source Reference slide exists)."""
    page_count = PageText.objects.filter(lecture_id=lecture_id).count()
    problems = []
    lecture = Lecture.objects.filter(pk=lecture_id).first()
    if lecture is None or lecture.status != Lecture.READY:
        problems.append("the lecture is not ready")
    if not SummaryPart.objects.filter(lecture_id=lecture_id).exists():
        problems.append("the lecture has no summary parts")
    for part in SummaryPart.objects.filter(lecture_id=lecture_id):
        refs = part.source_refs
        if not refs:
            problems.append(f"part {part.order} has no slides")
        for number in refs:
            if isinstance(number, bool) or not isinstance(number, int) or not 1 <= number <= page_count:
                problems.append(f"part {part.order} cites slide {number}, but the PDF has {page_count} pages")
    return problems


# --- The Summary job (AD-3, AD-4, AD-18.1) -----------------------------------------------------

def claim_lecture(lecture_id):
    """Take the one run of this lecture: one conditional UPDATE, `processing` and not yet claimed.

    Returns the job's own token, or None when the row is gone, not `processing` or already claimed
    (a second, old or redelivered job). Every status change clears the token, so a token from before
    a retry never matches again.
    """
    token = secrets.token_hex(8)
    taken = Lecture.objects.filter(
        pk=lecture_id, status=Lecture.PROCESSING, claimed_by="", is_example=False  # never an AI job on the example
    ).update(claimed_by=token)
    return token if taken else None


def fail_claimed(lecture_id, token):
    """processing -> failed, but only for the job that still holds the claim. Returns whether it changed."""
    return bool(
        Lecture.objects.filter(pk=lecture_id, status=Lecture.PROCESSING, claimed_by=token).update(
            status=Lecture.FAILED, status_changed_at=timezone.now(), claimed_by=""
        )
    )


def store_summary(lecture_id, token, summary, generated_with):
    """Write a checked Summary once, in one short transaction, and make the lecture `ready`.

    The row and the claim are checked first (AD-3.8). Returns False, writing nothing, when the lecture
    is gone, changed status or is held by another job. A ready lecture is never given a second Summary.
    """
    with transaction.atomic():
        done = Lecture.objects.filter(pk=lecture_id, status=Lecture.PROCESSING, claimed_by=token).update(
            status=Lecture.READY, status_changed_at=timezone.now(), claimed_by="",
            language=summary["language"], generated_with=generated_with[:100],
        )
        if not done:
            return False
        for part in summary["parts"]:
            row = SummaryPart.objects.create(
                lecture_id=lecture_id, order=part["order"], heading=part["heading"],
                text=part["text"], source_refs=part["source_refs"],
            )
            KeyTerm.objects.bulk_create(
                [KeyTerm(summary_part=row, term=t["term"], explanation=t["explanation"]) for t in part["key_terms"]]
            )
    return True


def run_summary(lecture_id):
    """The body of the Summary job. Returns nothing; logs carry ids and reason codes only.

    Claim first (the real lock), then one AI task with one shared time budget, then one final write.
    Any failure after the claim ends the lecture as `failed` with nothing stored.
    """
    from core import ai_client  # function-level, like ai_client's own imports of this package

    token = claim_lecture(lecture_id)
    if token is None:
        return  # deleted, second run, redelivered or already finished: stop without work
    try:
        lecture = Lecture.objects.filter(pk=lecture_id).first()
        if lecture is None:
            return  # deleted between the claim and now: nothing to fail, nothing to store (AD-3.8)
        pages = list(PageText.objects.filter(lecture_id=lecture_id).order_by("number").values_list("text", flat=True))
        if not pages:
            raise ai_client.AiCallFailed(reason="no_pages")
        summary, generated_with = ai_client.generate_summary(
            lecture.user, lecture_id, pages, budget=ai_client.JobBudget()
        )
        stored = store_summary(lecture_id, token, summary, generated_with)
    except ai_client.AiError as error:
        fail_claimed(lecture_id, token)
        logger.info("job=summary lecture=%s result=failed reason=%s", lecture_id, getattr(error, "reason", "replay_missing"))
        return
    except Exception:
        fail_claimed(lecture_id, token)
        raise
    logger.info("job=summary lecture=%s result=%s", lecture_id, "ready" if stored else "dropped")


# --- Multiple choice quiz (story 4.2: AD-3, AD-4, AD-5.9, AD-11, AD-17, AD-18) --------------------

MSG_QUIZ_LECTURE_NOT_READY = "This lecture is not ready yet. Open the quiz when the summary is ready."
MSG_QUIZ_RETRY_NOT_FAILED = "Only a quiz that failed can be tried again."
MSG_QUIZ_RETRY_LIMIT = "The questions were tried again 3 times. Please try again later."
MSG_QUIZ_NOT_READY = "The questions are not ready yet."
MSG_CHOOSE_FIRST = "Choose one answer first."
MSG_ALREADY_ANSWERED = "This question already has an answer. An answer cannot be changed."
MSG_NOT_THIS_QUESTION = "This is not the question you are on. Reload the page."
MSG_NEXT_FIRST = "Check or skip this question first."

QUIZ_ALLOWED_CHANGES = {
    (Quiz.NOT_MADE, Quiz.MAKING),
    (Quiz.MAKING, Quiz.READY),
    (Quiz.MAKING, Quiz.FAILED),
    (Quiz.FAILED, Quiz.MAKING),  # retry
}


class QuizRefused(Exception):
    """A quiz action was not allowed. The message is the plain text shown to the student."""


def get_quiz(user, lecture_id):
    """(lecture, multiple choice quiz or None) for a lecture the visitor may read. Same bare 404 as every door."""
    lecture = get_lecture(user, lecture_id)
    return lecture, lecture.quizzes.filter(type=Quiz.MC).first()


def set_quiz_status(quiz, from_states, to_state):
    """Like set_status, for a quiz: one conditional UPDATE; the claim is cleared. Returns whether it changed."""
    from_states = list(from_states)
    for state in from_states:
        if (state, to_state) not in QUIZ_ALLOWED_CHANGES:
            raise ValueError(f"The change {state} -> {to_state} is not allowed.")
    changed = Quiz.objects.filter(pk=quiz.pk, status__in=from_states).update(
        status=to_state, status_changed_at=timezone.now(), claimed_by=""
    )
    if changed:
        quiz.status = to_state
    return bool(changed)


def start_quiz(user, lecture_id):
    """First open of the quiz: `not_made -> making`. Returns (quiz, started).

    `started` is True only for the one caller that changed the status; that caller queues the job. A quiz
    that is already making, ready or failed is returned as it is: no second job and no AI call (AD-18.1).
    """
    lecture = get_lecture_for_write(user, lecture_id)
    if lecture.status != Lecture.READY:
        raise QuizRefused(MSG_QUIZ_LECTURE_NOT_READY)
    reap_stale()
    quiz = Quiz.objects.for_user(user).filter(lecture=lecture, type=Quiz.MC).first()
    if quiz is not None and quiz.status != Quiz.NOT_MADE:
        return quiz, False
    if not ai_budget_left(user):
        raise QuizRefused(MSG_AI_BUDGET)
    if quiz is None:
        quiz, _ = Quiz.objects.get_or_create(lecture=lecture, type=Quiz.MC)
    return quiz, set_quiz_status(quiz, [Quiz.NOT_MADE], Quiz.MAKING)


def retry_quiz(user, lecture_id):
    """`failed -> making`, at most RETRY_LIMIT times per quiz. Owner check first, then the AI budget."""
    lecture = get_lecture_for_write(user, lecture_id)
    reap_stale()
    quiz = Quiz.objects.for_user(user).filter(lecture=lecture, type=Quiz.MC).first()
    if quiz is None or quiz.status != Quiz.FAILED:
        raise QuizRefused(MSG_QUIZ_RETRY_NOT_FAILED)
    if quiz.retry_count >= settings.RETRY_LIMIT:
        raise QuizRefused(MSG_QUIZ_RETRY_LIMIT)
    if not ai_budget_left(user):
        raise QuizRefused(MSG_AI_BUDGET)
    changed = Quiz.objects.filter(pk=quiz.pk, status=Quiz.FAILED, retry_count__lt=settings.RETRY_LIMIT).update(
        status=Quiz.MAKING, status_changed_at=timezone.now(), retry_count=F("retry_count") + 1, claimed_by=""
    )
    if not changed:
        raise QuizRefused(MSG_QUIZ_RETRY_LIMIT)
    quiz.refresh_from_db()
    return quiz


# The quiz job, like the Summary job: claim first, one AI task, one final write.

def claim_quiz(quiz_id):
    """Take the one run of this quiz: `making` and not yet claimed. Returns the job's token, or None."""
    token = secrets.token_hex(8)
    taken = Quiz.objects.filter(
        pk=quiz_id, status=Quiz.MAKING, claimed_by="", lecture__is_example=False
    ).update(claimed_by=token)
    return token if taken else None


def fail_claimed_quiz(quiz_id, token):
    """making -> failed, only for the job that still holds the claim. Returns whether it changed."""
    return bool(
        Quiz.objects.filter(pk=quiz_id, status=Quiz.MAKING, claimed_by=token).update(
            status=Quiz.FAILED, status_changed_at=timezone.now(), claimed_by=""
        )
    )


def store_questions(quiz_id, token, checked, generated_with, rng=None):
    """Write checked questions once, in one short transaction, and make the quiz `ready`.

    The options are shuffled here, once, and saved in that order together with the key, so the order never
    changes again (user rule). Returns False, writing nothing, when the quiz is gone, changed status or is
    held by another job.
    """
    questions = shuffle_options(checked["questions"], rng or random.Random())
    with transaction.atomic():
        done = Quiz.objects.filter(pk=quiz_id, status=Quiz.MAKING, claimed_by=token).update(
            status=Quiz.READY, status_changed_at=timezone.now(), claimed_by="", generated_with=generated_with[:100]
        )
        if not done:
            return False
        Question.objects.bulk_create([
            Question(
                quiz_id=quiz_id, summary_part_id=q["part_id"], order=number, text=q["text"],
                options=q["options"], correct=q["correct"], source_refs=q["source_refs"],
            )
            for number, q in enumerate(questions, start=1)
        ])
    return True


def run_quiz(quiz_id):
    """The body of the quiz job. Returns nothing; logs carry ids and reason codes only (AD-3, AD-15.2).

    Claim first, then one AI task with one shared time budget, then one final write. Any failure after
    the claim ends the quiz as `failed` with nothing stored.
    """
    from core import ai_client

    token = claim_quiz(quiz_id)
    if token is None:
        return  # gone, second run, redelivered or already finished: stop without work
    try:
        quiz = Quiz.objects.select_related("lecture__user").filter(pk=quiz_id).first()
        if quiz is None:
            return
        lecture = quiz.lecture
        parts = [
            (part.pk, part.heading, part.text, [t.term for t in part.key_terms.all()], part.source_refs)
            for part in SummaryPart.objects.filter(lecture=lecture).prefetch_related("key_terms")
        ]
        if not parts:
            raise ai_client.AiCallFailed(reason="no_parts")
        checked, generated_with = ai_client.generate_questions(
            lecture.user, quiz_id, parts, lecture.language, settings.N_MC, budget=ai_client.JobBudget()
        )
        stored = store_questions(quiz_id, token, checked, generated_with)
    except ai_client.AiError as error:
        fail_claimed_quiz(quiz_id, token)
        logger.info("job=quiz quiz=%s result=failed reason=%s", quiz_id, getattr(error, "reason", "replay_missing"))
        return
    except Exception:
        fail_claimed_quiz(quiz_id, token)
        raise
    logger.info("job=quiz quiz=%s result=%s", quiz_id, "ready" if stored else "dropped")


# The quiz screen and its answers. Right or wrong comes only from core.scoring (AD-2.3).

def _record(question):
    return QuestionRecord(
        question.id, question.summary_part_id, SourceRef(tuple(sorted(set(question.source_refs)))), KIND_MC, question.correct
    )


def is_right_option(question, key):
    """Whether `key` is the right option of `question`. The one decision comes from core.scoring (AD-2.3);
    nothing in this file compares an answer with the key."""
    return not score([_record(question)], [AnswerRecord(question.id, key)]).wrong_ids


def _ready_quiz(user, lecture_id):
    lecture, quiz = get_quiz(user, lecture_id)
    if quiz is None or quiz.status != Quiz.READY:
        raise QuizRefused(MSG_QUIZ_NOT_READY)
    questions = list(quiz.questions.all())
    return lecture, quiz, questions


def _advance(store, attempt, questions):
    """Move to the next question, or finish the attempt after the last one."""
    index = attempt.current_index + 1
    if index >= len(questions):
        store.finish(attempt.id)
    else:
        store.set_index(attempt.id, index)


def _current_question(user, lecture_id, question_id, session):
    """The checks every answer, skip and next share: the quiz is ready, the attempt is open and this is the
    question the student is on. Returns (store, questions, attempt, question)."""
    lecture, quiz, questions = _ready_quiz(user, lecture_id)
    question = next((q for q in questions if q.id == question_id), None)
    if question is None:
        raise Http404()  # not a question of this quiz: the same bare 404
    store = _progress_store(user, lecture, session)
    attempt = store.current(quiz.id)
    if attempt.finished or attempt.current_index >= len(questions) or questions[attempt.current_index].id != question.id:
        raise QuizRefused(MSG_NOT_THIS_QUESTION)
    return store, questions, attempt, question


def answer_question(user, lecture_id, question_id, value, session=None):
    """Check one answer. It is written once; a second answer is refused and the stored one stays."""
    store, _, attempt, question = _current_question(user, lecture_id, question_id, session)
    keys = {option["key"] for option in question.options}
    if not isinstance(value, str) or value not in keys:
        raise QuizRefused(MSG_CHOOSE_FIRST)
    if question.id in attempt.answers:
        raise QuizRefused(MSG_ALREADY_ANSWERED)
    right = is_right_option(question, value)
    if not store.save_answer(attempt.id, question.id, value, False, right):
        raise QuizRefused(MSG_ALREADY_ANSWERED)


def skip_question(user, lecture_id, question_id, session=None):
    """Save the question as skipped (it counts as wrong) and show the next one."""
    store, questions, attempt, question = _current_question(user, lecture_id, question_id, session)
    right = not score([_record(question)], [AnswerRecord(question.id, None)]).wrong_ids  # a skip is wrong, by score()
    if question.id in attempt.answers or not store.save_answer(attempt.id, question.id, "", True, right):
        raise QuizRefused(MSG_ALREADY_ANSWERED)
    _advance(store, attempt, questions)


def next_question(user, lecture_id, question_id, session=None):
    """Move on after an answer. After the last question the attempt is finished."""
    store, questions, attempt, question = _current_question(user, lecture_id, question_id, session)
    if question.id not in attempt.answers:
        raise QuizRefused(MSG_NEXT_FIRST)
    _advance(store, attempt, questions)


def start_again(user, lecture_id, session=None):
    """A new attempt on the same stored questions. No AI call (FR-12)."""
    lecture, quiz, _ = _ready_quiz(user, lecture_id)
    _progress_store(user, lecture, session).start_again(quiz.id)


def _slides_for(question, parts):
    part = parts.get(question.summary_part_id)
    return {
        "slides": format_slides(question.source_refs),
        "part_number": part.order if part else 0,
        "heading": part.heading if part else "",
    }


def _finished_scores(user, quiz_ids):
    """quiz id -> [(attempt, AttemptResult, records)], newest finished attempt first. Every score comes from
    core.scoring.score; the rows are read through the owner-scoped managers (AD-8.1). Reads only."""
    questions = {}
    for question in Question.objects.for_user(user).filter(quiz_id__in=quiz_ids):
        questions.setdefault(question.quiz_id, []).append(question)
    attempts = list(Attempt.objects.for_user(user).filter(quiz_id__in=quiz_ids, status=Attempt.FINISHED).order_by("-id"))
    answers = {}
    for answer in Answer.objects.for_user(user).filter(attempt__in=attempts):
        answers.setdefault(answer.attempt_id, []).append(AnswerRecord(answer.question_id, None if answer.is_skipped else answer.value))
    scored = {}
    for attempt in attempts:
        records = [_record(q) for q in questions.get(attempt.quiz_id, [])]
        if records:
            scored.setdefault(attempt.quiz_id, []).append((attempt, score(records, answers.get(attempt.id, [])), records))
    return scored


def attach_latest_results(user, lectures):
    """Set `lecture.latest_result` on each lecture: the newest finished quiz result as (correct, total), or None.
    One pass for the whole list (My lectures). No AI call."""
    lectures = list(lectures)
    quizzes = Quiz.objects.for_user(user).filter(lecture__in=lectures, type=Quiz.MC, status=Quiz.READY)
    by_lecture = {quiz.lecture_id: quiz.id for quiz in quizzes}
    scored = _finished_scores(user, list(by_lecture.values()))
    for lecture in lectures:
        newest = scored.get(by_lecture.get(lecture.id), [])
        lecture.latest_result = (newest[0][1].correct, newest[0][1].total) if newest else None
    return lectures


def _option_text(question, key):
    return {option["key"]: option["text"] for option in question.options}.get(key, "")


def attempt_results(user, lecture_id, session=None):
    """The Results page data: the latest finished attempt of this lecture's quiz, or `state="none"`.

    Score and Review List come only from core.scoring and core.review_list. Past attempts are the finished
    ones, newest first. Reads only: a GET never writes.
    """
    lecture, quiz = get_quiz(user, lecture_id)
    page = {"lecture": lecture, "quiz": quiz, "state": "none", "in_progress": False}
    if quiz is None or quiz.status != Quiz.READY:
        return page
    store = _progress_store(user, lecture, session)
    progress = store.peek(quiz.id)
    page["in_progress"] = progress.id != 0 and not progress.finished
    finished = store.finished(quiz.id)
    questions = list(quiz.questions.all())
    if not finished or not questions:
        return page
    records = [_record(q) for q in questions]
    scored = [
        (attempt, score(records, [
            AnswerRecord(a.question_id, None if a.is_skipped else a.value) for a in attempt.answers.values()
        ]))
        for attempt in finished
    ]
    latest, result = scored[0]
    parts = {p.pk: p for p in lecture.summary_parts.all()}
    given = latest.answers
    wrong = set(result.wrong_ids)
    rows = []
    for number, question in enumerate(questions, 1):
        answer = given.get(question.id)
        if question.id not in wrong:
            status = "right"
        elif answer is None:
            status = "unanswered"
        elif answer.is_skipped:
            status = "skipped"
        else:
            status = "wrong"
        part = parts.get(question.summary_part_id)
        rows.append({
            "number": number, "text": question.text, "status": status,
            "your_key": answer.value if status in ("right", "wrong") else "",
            "your_text": _option_text(question, answer.value) if status in ("right", "wrong") else "",
            "right_key": question.correct, "right_text": _option_text(question, question.correct),
            "slides": format_slides(question.source_refs), "part_number": part.order if part else 0,
            "heading": part.heading if part else "",
        })
    numbers = {question.id: number for number, question in enumerate(questions, 1)}
    review = [
        {"part_number": parts[e.part_id].order, "heading": parts[e.part_id].heading,
         "slides": format_slides(e.source.slides), "questions": [numbers[i] for i in e.question_ids]}
        for e in build_review_list(records, result)
    ]
    past = [{"date": a.finished_at, "correct": r.correct, "total": r.total} for a, r in scored]
    page.update(state="results", correct=result.correct, total=result.total, rows=rows, review=review, past=past)
    return page


def get_quiz_page(user, lecture_id, show=None, session=None):
    """What the quiz page needs. Never includes the answer key of a question without an answer.

    `show` is an earlier question number (1-based) for the read-only Back view. Returns a dict with `state`:
    `not_made`, `making`, `failed`, `question` or `finished`.
    """
    lecture, quiz = get_quiz(user, lecture_id)
    page = {"lecture": lecture, "quiz": quiz, "state": quiz.status if quiz else Quiz.NOT_MADE}
    if quiz is None or quiz.status != Quiz.READY:
        return page
    questions = list(quiz.questions.all())
    attempt = _progress_store(user, lecture, session).peek(quiz.id)  # GET writes nothing
    if attempt.finished:
        page["state"] = "finished"  # the view sends the student to the Results page
        return page
    parts = {p.pk: p for p in lecture.summary_parts.all()}
    index = min(attempt.current_index, len(questions) - 1)
    read_only = False
    if show is not None and 1 <= show <= index:  # Back: earlier questions only, read-only
        index, read_only = show - 1, True
    question = questions[index]
    answer = attempt.answers.get(question.id)
    options = []
    for option in question.options:
        entry = {"key": option["key"], "text": option["text"], "yours": False, "right": False}
        if answer is not None:  # the key leaves the server only now (AD-18.3)
            entry["yours"] = (not answer.is_skipped) and answer.value == option["key"]
            entry["right"] = (not answer.is_skipped) and is_right_option(question, option["key"])
        options.append(entry)
    shown = {
        "id": question.id, "number": index + 1, "total": len(questions), "text": question.text, "options": options,
        "answered": answer is not None, "skipped": bool(answer and answer.is_skipped),
        "is_correct": bool(answer and answer.is_correct), "read_only": read_only,
        "is_last": index + 1 == len(questions), "can_go_back": index > 0,
        "back_number": index if index > 0 else None,
    }
    if answer is not None and not answer.is_skipped:
        shown["correct_key"] = question.correct
        shown.update(_slides_for(question, parts))
    page.update(state="question", question=shown)
    return page
