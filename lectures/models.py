from django.conf import settings
from django.db import models
from django.utils import timezone


class LectureQuerySet(models.QuerySet):
    def for_user(self, user):
        """The one door to lectures (AD-8.1): only rows owned by this user.

        A logged-out visitor owns nothing. Example lectures have no owner, so they
        never show up here; reading them goes through `readable_by`.
        """
        if user is None or not getattr(user, "is_authenticated", False):
            return self.none()
        return self.filter(user=user)

    def examples(self):
        """The Example Lecture of Demo Mode: marked as an example and owned by nobody (AD-10.5)."""
        return self.filter(is_example=True, user__isnull=True)

    def readable_by(self, user):
        """What this visitor may read: their own lectures, and the Example Lecture (the one exception
        to the privacy rule, AD-8.5). Reading only: writes go through `get_lecture_for_write`."""
        return self.for_user(user) | self.examples()


class Lecture(models.Model):
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"
    LANGUAGES = [("en", "English"), ("nb", "Norwegian")]

    # Empty only for example lectures (AD-10.5, AD-17).
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="lectures",
    )
    is_example = models.BooleanField(default=False)
    example_key = models.CharField(max_length=100, null=True, blank=True, unique=True)
    title = models.CharField(max_length=200)
    language = models.CharField(max_length=2, choices=LANGUAGES, default="en")
    # Changed only through services.set_status() (AD-3.5).
    status = models.CharField(max_length=20, default=PROCESSING)
    status_changed_at = models.DateTimeField(default=timezone.now)
    retry_count = models.PositiveSmallIntegerField(default=0)
    generated_with = models.CharField(max_length=100, blank=True, default="")
    # The token of the one job that owns this run (story 3.3). Empty when no job holds it. Cleared by
    # every status change, so an old or redelivered job can never write to a retried lecture.
    claimed_by = models.CharField(max_length=32, blank=True, default="")

    objects = LectureQuerySet.as_manager()

    def __str__(self):
        return self.title


class PageTextQuerySet(models.QuerySet):
    def for_user(self, user):
        """The one door to page text (AD-8.1): only pages of lectures this user owns."""
        if user is None or not getattr(user, "is_authenticated", False):
            return self.none()
        return self.filter(lecture__user=user)


class PageText(models.Model):
    """Text of one PDF page. The PDF itself is never stored (AD-20)."""

    lecture = models.ForeignKey(Lecture, on_delete=models.CASCADE, related_name="pages")
    number = models.PositiveSmallIntegerField()  # 1-based slide number
    text = models.TextField(blank=True, default="")

    objects = PageTextQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["lecture", "number"], name="unique_page_per_lecture")
        ]
        ordering = ["number"]


class UploadLogQuerySet(models.QuerySet):
    def for_user(self, user):
        """The one door to the upload count (AD-8.1): only this user's rows."""
        if user is None or not getattr(user, "is_authenticated", False):
            return self.none()
        return self.filter(user=user)


class UploadLog(models.Model):
    """One row per accepted upload (FR-7). No link to Lecture: deleting a lecture keeps the count."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="upload_logs")
    created_at = models.DateTimeField(default=timezone.now)  # UTC
    local_day = models.DateField()  # the date in LIMIT_TIME_ZONE when the upload was accepted

    objects = UploadLogQuerySet.as_manager()

    class Meta:
        indexes = [models.Index(fields=["user", "local_day"], name="uploadlog_user_day")]


class AiCallLogQuerySet(models.QuerySet):
    def for_user(self, user):
        """The one door to the AI call log (AD-8.1): only this user's rows."""
        if user is None or not getattr(user, "is_authenticated", False):
            return self.none()
        return self.filter(user=user)


class AiCallLog(models.Model):
    """One row per AI call, never content (AD-4.11). Story 3.1 writes the rows; the budget check
    in services reads them (AD-23). No link to Lecture: deleting a lecture keeps the count."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_call_logs")
    task = models.CharField(max_length=50)
    model = models.CharField(max_length=100, blank=True, default="")
    prompt_version = models.CharField(max_length=50, blank=True, default="")
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    wait_seconds = models.FloatField(default=0)
    created_at = models.DateTimeField(default=timezone.now)  # UTC
    local_day = models.DateField()  # the date in LIMIT_TIME_ZONE, like UploadLog

    objects = AiCallLogQuerySet.as_manager()

    class Meta:
        indexes = [models.Index(fields=["local_day"], name="aicalllog_day")]


class RateLimitState(models.Model):
    """The one shared rate row (AD-4.6, AD-17): requests used this minute and this day.
    Web app and worker read and update it in a short transaction (pk is always 1)."""

    minute_start = models.DateTimeField(default=timezone.now)  # UTC start of the current minute window
    minute_count = models.PositiveIntegerField(default=0)
    local_day = models.DateField(null=True, blank=True)
    day_count = models.PositiveIntegerField(default=0)



class SummaryPartQuerySet(models.QuerySet):
    def for_user(self, user):
        """The one door to Summary Parts (AD-8.1): only parts of lectures this user owns."""
        if user is None or not getattr(user, "is_authenticated", False):
            return self.none()
        return self.filter(lecture__user=user)


class SummaryPart(models.Model):
    """One part of a Summary. Plain text only (AD-5.4). Written once, with its lecture's `ready` status."""

    lecture = models.ForeignKey(Lecture, on_delete=models.CASCADE, related_name="summary_parts")
    order = models.PositiveSmallIntegerField()
    heading = models.CharField(max_length=300)
    text = models.TextField()
    source_refs = models.JSONField(default=list)  # sorted slide numbers (SourceRef, AD-21)

    objects = SummaryPartQuerySet.as_manager()

    class Meta:
        ordering = ["order"]
        constraints = [
            models.UniqueConstraint(fields=["lecture", "order"], name="unique_part_order_per_lecture")
        ]


class KeyTermQuerySet(models.QuerySet):
    def for_user(self, user):
        """The one door to Key Terms (AD-8.1): only terms of lectures this user owns."""
        if user is None or not getattr(user, "is_authenticated", False):
            return self.none()
        return self.filter(summary_part__lecture__user=user)


class KeyTerm(models.Model):
    summary_part = models.ForeignKey(SummaryPart, on_delete=models.CASCADE, related_name="key_terms")
    term = models.CharField(max_length=200)
    explanation = models.TextField()

    objects = KeyTermQuerySet.as_manager()

    class Meta:
        ordering = ["id"]


# --- Quizzes (story 4.2, AD-17, AD-18) ------------------------------------------------------
# In code, "attempt" always means Attempt (one go at a quiz). Essay questions were cut (2026-11-25),
# so there is no essay "Attempt 2 of 3"; it would have been EssaySubmission.seq, not this model (AD-18.6).


class QuizQuerySet(models.QuerySet):
    def for_user(self, user):
        """The one door to quizzes (AD-8.1): only quizzes of lectures this user owns."""
        if user is None or not getattr(user, "is_authenticated", False):
            return self.none()
        return self.filter(lecture__user=user)


class Quiz(models.Model):
    """The questions of one lecture, made once. Written once, with its `ready` status (AD-18.1)."""

    NOT_MADE = "not_made"
    MAKING = "making"
    READY = "ready"
    FAILED = "failed"
    MC = "mc"

    lecture = models.ForeignKey(Lecture, on_delete=models.CASCADE, related_name="quizzes")
    type = models.CharField(max_length=10, default=MC)
    # Changed only through services.set_quiz_status() and the claim functions (AD-3.5).
    status = models.CharField(max_length=20, default=NOT_MADE)
    status_changed_at = models.DateTimeField(default=timezone.now)
    retry_count = models.PositiveSmallIntegerField(default=0)
    generated_with = models.CharField(max_length=100, blank=True, default="")
    # The token of the one job that owns this run, like Lecture.claimed_by. Cleared by every status change.
    claimed_by = models.CharField(max_length=32, blank=True, default="")

    objects = QuizQuerySet.as_manager()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["lecture", "type"], name="unique_quiz_type_per_lecture")]


class QuestionQuerySet(models.QuerySet):
    def for_user(self, user):
        """The one door to questions (AD-8.1): only questions of lectures this user owns."""
        if user is None or not getattr(user, "is_authenticated", False):
            return self.none()
        return self.filter(quiz__lecture__user=user)


class Question(models.Model):
    """One multiple choice question. Options and key are stored already shuffled and never change."""

    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name="questions")
    summary_part = models.ForeignKey(SummaryPart, on_delete=models.CASCADE, related_name="questions")
    order = models.PositiveSmallIntegerField()
    text = models.TextField()
    options = models.JSONField(default=list)  # [{"key": "A", "text": "..."}, ...] in the saved order
    correct = models.CharField(max_length=1)  # the key of the right option (the answer key)
    source_refs = models.JSONField(default=list)  # copied from the part (SourceRef, AD-21)

    objects = QuestionQuerySet.as_manager()

    class Meta:
        ordering = ["order"]
        constraints = [models.UniqueConstraint(fields=["quiz", "order"], name="unique_question_order_per_quiz")]


class AttemptQuerySet(models.QuerySet):
    def for_user(self, user):
        """The one door to attempts (AD-8.1): only this user's rows."""
        if user is None or not getattr(user, "is_authenticated", False):
            return self.none()
        return self.filter(user=user)


class Attempt(models.Model):
    IN_PROGRESS = "in_progress"
    FINISHED = "finished"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="attempts")  # NOT NULL
    quiz = models.ForeignKey(Quiz, on_delete=models.PROTECT, related_name="attempts")
    status = models.CharField(max_length=20, default=IN_PROGRESS)
    current_index = models.PositiveSmallIntegerField(default=0)  # 0-based place of the question shown now
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)

    objects = AttemptQuerySet.as_manager()

    class Meta:
        constraints = [
            # At most one open attempt per user and quiz (AD-17).
            models.UniqueConstraint(
                fields=["user", "quiz"], condition=models.Q(status="in_progress"), name="one_open_attempt_per_user_quiz"
            )
        ]


class AnswerQuerySet(models.QuerySet):
    def for_user(self, user):
        """The one door to answers (AD-8.1): only answers of this user's attempts."""
        if user is None or not getattr(user, "is_authenticated", False):
            return self.none()
        return self.filter(attempt__user=user)


class Answer(models.Model):
    """Written once (AD-18.3). A skip has `is_skipped` and an empty value."""

    attempt = models.ForeignKey(Attempt, on_delete=models.CASCADE, related_name="answers")
    question = models.ForeignKey(Question, on_delete=models.PROTECT, related_name="answers")
    value = models.CharField(max_length=1, blank=True, default="")
    is_correct = models.BooleanField(default=False)  # decided by core.scoring.score for this one question
    is_skipped = models.BooleanField(default=False)

    objects = AnswerQuerySet.as_manager()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["attempt", "question"], name="one_answer_per_question_and_attempt")]
