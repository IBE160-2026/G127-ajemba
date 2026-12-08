"""Story 4.2: making the questions (FR-12, FR-27, AD-3, AD-4, AD-5.9, AD-17, AD-18.1).

No key, no network: a fake transport stands in for the provider; every class blocks the real one.
"""

import logging
import random
import shutil
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import override_settings
from django.utils import timezone

from accounts.tests import make_user
from core import ai_client, jobs
from core.test_ai_client import FakeError

from . import services
from .models import AiCallLog, Lecture, Question, Quiz
from .quiz_testing import (
    KEY, SECRET, FakeProvider, QuizTestCase, good_output, make_ready_lecture, make_ready_quiz, raw, run_quiz_job,
)


def broken(lecture, change):
    data = good_output(lecture)
    change(data["questions"])
    return data


@override_settings(GEMINI_API_KEY=KEY, GEMINI_KEY_PRESENT=True)
class MakingTests(QuizTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user("a@example.com")
        self.lecture = make_ready_lecture(self.user)

    def start(self):
        quiz, started = services.start_quiz(self.user, self.lecture.id)
        return quiz, started

    def test_fr12_questions_are_stored_once_and_the_quiz_goes_not_made_making_ready(self):
        quiz, started = self.start()
        self.assertEqual((quiz.status, started), (Quiz.MAKING, True))
        provider = FakeProvider(raw(good_output(self.lecture)))
        quiz = run_quiz_job(quiz, provider)
        self.assertEqual((quiz.status, quiz.claimed_by), (Quiz.READY, ""))
        self.assertIn("questions prompt v", quiz.generated_with)
        questions = list(Question.objects.filter(quiz=quiz).order_by("order"))
        self.assertEqual([q.order for q in questions], list(range(1, 11)))
        for q in questions:
            self.assertEqual(len(q.options), 4)
            self.assertEqual([o["key"] for o in q.options], ["A", "B", "C", "D"])
            self.assertIn(q.correct, "ABCD")
            self.assertEqual(q.source_refs, q.summary_part.source_refs)  # copied from the part
            self.assertEqual(q.summary_part.lecture_id, self.lecture.id)
        self.assertEqual(len(provider.prompts), 1)

    def test_fr12_questions_generated_once_and_reused(self):
        quiz, _ = self.start()
        run_quiz_job(quiz, FakeProvider(raw(good_output(self.lecture))))
        before = [(q.id, q.options, q.correct) for q in Question.objects.filter(quiz=quiz).order_by("order")]
        calls = AiCallLog.objects.count()
        again = FakeProvider(raw(good_output(self.lecture)))
        run_quiz_job(quiz, again)  # a redelivered job
        self.assertEqual(self.start()[1], False)  # opening it again starts nothing
        services.start_again(self.user, self.lecture.id)  # a retake
        self.assertEqual(again.prompts, [])
        self.assertEqual(AiCallLog.objects.count(), calls)
        self.assertEqual(before, [(q.id, q.options, q.correct) for q in Question.objects.filter(quiz=quiz).order_by("order")])

    def test_one_quiz_row_per_lecture_even_when_started_twice(self):
        self.start()
        self.start()
        self.assertEqual(Quiz.objects.filter(lecture=self.lecture).count(), 1)

    def test_fr27_broken_question_response_rejected_and_retried(self):
        quiz, _ = self.start()
        first = broken(self.lecture, lambda q: q.pop())
        second = broken(self.lecture, lambda q: q[0].update(correct="Z"))
        provider = FakeProvider(raw(first), raw(second), raw(good_output(self.lecture)))
        quiz = run_quiz_job(quiz, provider)
        self.assertEqual(quiz.status, Quiz.READY)
        self.assertEqual(len(provider.prompts), 3)  # at most two retries
        self.assertEqual(AiCallLog.objects.filter(task="questions").count(), 3)  # one row per real request

    def test_fr27_three_broken_answers_fail_the_quiz_and_store_nothing(self):
        quiz, _ = self.start()
        bad_cases = [
            broken(self.lecture, lambda q: q[0].update(part_id=9999)),
            broken(self.lecture, lambda q: q[1]["options"].pop()),
            broken(self.lecture, lambda q: q[2].update(question="See https://example.org")),
            broken(self.lecture, lambda q: q[3].update(question="<b>bold</b>")),
        ]
        provider = FakeProvider(*[raw(c) for c in bad_cases])
        quiz = run_quiz_job(quiz, provider)
        self.assertEqual((quiz.status, quiz.claimed_by), (Quiz.FAILED, ""))
        self.assertEqual(len(provider.prompts), 3)  # first try plus two retries, never a fourth
        self.assertEqual(Question.objects.count(), 0)

    def test_the_answer_must_be_json(self):
        quiz, _ = self.start()
        quiz = run_quiz_job(quiz, FakeProvider(raw("not json"), raw("{"), raw("[]")))
        self.assertEqual((quiz.status, Question.objects.count()), (Quiz.FAILED, 0))

    def test_sm2_question_links_to_existing_summary_part(self):
        other = make_ready_lecture(make_user("b@example.com"), title="Other")
        foreign = good_output(other)["questions"][0]["part_id"]  # a real part, but of another lecture
        quiz, _ = self.start()
        data = broken(self.lecture, lambda q: q[0].update(part_id=foreign))
        quiz = run_quiz_job(quiz, FakeProvider(raw(data), raw(data), raw(data)))
        self.assertEqual(quiz.status, Quiz.FAILED)

    def test_the_prompt_carries_the_parts_with_their_ids_and_no_other_lecture(self):
        quiz, _ = self.start()
        provider = FakeProvider(raw(good_output(self.lecture)))
        run_quiz_job(quiz, provider)
        prompt = provider.prompts[0]
        for part in self.lecture.summary_parts.all():
            self.assertRegex(prompt, rf"<<P[0-9a-f]+:{part.pk}>>")
        self.assertIn("exactly 10 questions", prompt)

    def test_the_busy_retries_of_the_provider_still_apply(self):
        quiz, _ = self.start()
        provider = FakeProvider(FakeError(503, "busy"), raw(good_output(self.lecture)))
        with mock.patch.object(ai_client, "_sleep") as slept:
            quiz = run_quiz_job(quiz, provider)
        self.assertEqual(quiz.status, Quiz.READY)
        slept.assert_called_once_with(2)
        self.assertEqual(AiCallLog.objects.filter(task="questions").count(), 2)

    @override_settings(AI_JOB_BUDGET_S=0)
    def test_one_shared_job_budget_stops_the_job_before_any_request(self):
        quiz, _ = self.start()
        provider = FakeProvider(raw(good_output(self.lecture)))
        quiz = run_quiz_job(quiz, provider)
        self.assertEqual((quiz.status, provider.prompts), (Quiz.FAILED, []))

    def test_the_budget_is_shared_by_the_retries(self):
        quiz, _ = self.start()
        budget = ai_client.JobBudget(seconds=1000)
        provider = FakeProvider(raw(broken(self.lecture, lambda q: q.pop())), raw(good_output(self.lecture)))
        with mock.patch.object(ai_client, "_genai_transport", provider):
            ai_client.generate_questions(
                self.user, quiz.id, [(p.pk, p.heading, p.text, [], p.source_refs) for p in self.lecture.summary_parts.all()],
                "en", 10, budget=budget,
            )
        self.assertLess(budget.remaining(), 1000)
        self.assertEqual(len(provider.prompts), 2)


@override_settings(GEMINI_API_KEY=KEY, GEMINI_KEY_PRESENT=True)
class ClaimTests(QuizTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user("a@example.com")
        self.lecture = make_ready_lecture(self.user)
        self.quiz, _ = services.start_quiz(self.user, self.lecture.id)

    def checked(self):
        from core.validation import validate_questions

        parts = {p.pk: p.source_refs for p in self.lecture.summary_parts.all()}
        return validate_questions(good_output(self.lecture), parts, 10)

    def test_a_second_job_cannot_claim_the_same_run(self):
        token = services.claim_quiz(self.quiz.id)
        self.assertTrue(token)
        self.assertIsNone(services.claim_quiz(self.quiz.id))

    def test_a_job_that_never_claimed_cannot_store_or_fail_the_quiz(self):
        self.assertFalse(services.store_questions(self.quiz.id, "nobody", self.checked(), "x"))
        self.assertFalse(services.fail_claimed_quiz(self.quiz.id, "nobody"))
        self.assertEqual(Question.objects.count(), 0)

    def test_an_old_job_can_never_overwrite_a_retried_quiz(self):
        old_token = services.claim_quiz(self.quiz.id)
        Quiz.objects.filter(pk=self.quiz.pk).update(status=Quiz.FAILED, claimed_by="")  # the old run ended
        services.retry_quiz(self.user, self.lecture.id)  # the student retried: a new run, no claim yet
        self.assertFalse(services.store_questions(self.quiz.id, old_token, self.checked(), "old"))
        self.assertFalse(services.fail_claimed_quiz(self.quiz.id, old_token))
        quiz = Quiz.objects.get(pk=self.quiz.pk)
        self.assertEqual((quiz.status, quiz.claimed_by, Question.objects.count()), (Quiz.MAKING, "", 0))
        new_token = services.claim_quiz(self.quiz.id)
        self.assertNotEqual(new_token, old_token)
        self.assertTrue(services.store_questions(self.quiz.id, new_token, self.checked(), "new"))

    def test_a_job_whose_quiz_changed_during_the_call_drops_its_output(self):
        def retry_meanwhile(request_number):
            Quiz.objects.filter(pk=self.quiz.pk).update(status=Quiz.FAILED, claimed_by="")
            Quiz.objects.filter(pk=self.quiz.pk).update(status=Quiz.MAKING, claimed_by="")

        quiz = run_quiz_job(self.quiz, FakeProvider(raw(good_output(self.lecture)), before=retry_meanwhile))
        self.assertEqual((quiz.status, Question.objects.count()), (Quiz.MAKING, 0))

    def test_a_deleted_quiz_is_not_an_error(self):
        Quiz.objects.filter(pk=self.quiz.pk).delete()
        jobs.run_job(jobs.QUIZ, self.quiz.id)  # claim finds nothing and stops

    def test_ready_quiz_is_never_given_a_second_set(self):
        _, quiz = make_ready_quiz(make_user("c@example.com"))
        self.assertIsNone(services.claim_quiz(quiz.id))


class RetryAndStaleTests(QuizTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user("a@example.com")
        self.lecture = make_ready_lecture(self.user)
        self.quiz, _ = services.start_quiz(self.user, self.lecture.id)

    def fail(self, retries=0):
        Quiz.objects.filter(pk=self.quiz.pk).update(status=Quiz.FAILED, claimed_by="", retry_count=retries)

    def test_failed_goes_to_making_and_counts_the_retry(self):
        self.fail()
        quiz = services.retry_quiz(self.user, self.lecture.id)
        self.assertEqual((quiz.status, quiz.retry_count), (Quiz.MAKING, 1))

    def test_at_most_three_retries(self):
        self.fail(retries=3)
        with self.assertRaises(services.QuizRefused):
            services.retry_quiz(self.user, self.lecture.id)
        self.assertEqual(Quiz.objects.get(pk=self.quiz.pk).status, Quiz.FAILED)

    def test_only_a_failed_quiz_can_be_retried(self):
        with self.assertRaises(services.QuizRefused):  # still making
            services.retry_quiz(self.user, self.lecture.id)

    @override_settings(AI_CALLS_PER_USER_PER_DAY=1)
    def test_retry_needs_ai_budget(self):
        self.fail()
        AiCallLog.objects.create(user=self.user, task="questions", local_day=services.local_today())
        with self.assertRaises(services.QuizRefused):
            services.retry_quiz(self.user, self.lecture.id)

    def test_another_user_cannot_retry(self):
        from django.http import Http404

        self.fail()
        with self.assertRaises(Http404):
            services.retry_quiz(make_user("b@example.com"), self.lecture.id)

    def test_a_quiz_stuck_in_making_becomes_failed(self):
        Quiz.objects.filter(pk=self.quiz.pk).update(
            status_changed_at=timezone.now() - timedelta(minutes=settings.STALE_MINUTES + 1)
        )
        services.reap_stale()
        self.assertEqual(Quiz.objects.get(pk=self.quiz.pk).status, Quiz.FAILED)

    def test_a_fresh_making_quiz_is_left_alone(self):
        services.reap_stale()
        self.assertEqual(Quiz.objects.get(pk=self.quiz.pk).status, Quiz.MAKING)

    @override_settings(AI_CALLS_PER_USER_PER_DAY=1)
    def test_no_budget_means_no_quiz_is_started(self):
        other = make_user("c@example.com")
        lecture = make_ready_lecture(other, title="Budget")
        AiCallLog.objects.create(user=other, task="summary", local_day=services.local_today())
        with self.assertRaises(services.QuizRefused):
            services.start_quiz(other, lecture.id)
        self.assertFalse(Quiz.objects.filter(lecture=lecture).exists())

    def test_a_lecture_that_is_not_ready_has_no_quiz(self):
        lecture = Lecture.objects.create(user=self.user, title="Wait", status=Lecture.PROCESSING)
        with self.assertRaises(services.QuizRefused):
            services.start_quiz(self.user, lecture.id)


@override_settings(GEMINI_API_KEY=KEY, GEMINI_KEY_PRESENT=True)
class NoTextLeaksTests(QuizTestCase):
    """Rule 5: no slide or question text in the queue tables, the logs or the error messages."""

    def setUp(self):
        super().setUp()
        self.user = make_user("a@example.com")
        self.lecture = make_ready_lecture(self.user)

    def test_only_an_integer_id_goes_in_the_queue(self):
        with self.captureOnCommitCallbacks(execute=True):
            quiz, started = services.start_quiz(self.user, self.lecture.id)
            jobs.enqueue(jobs.QUIZ, quiz.id)
        queued = jobs.queued_arguments()
        self.assertEqual(queued, [("core.jobs.run_job", ("quiz", quiz.id))])
        with self.assertRaises(TypeError):
            jobs.enqueue(jobs.QUIZ, "a lecture text")

    def test_logs_and_call_rows_hold_no_lecture_or_question_text(self):
        quiz, _ = services.start_quiz(self.user, self.lecture.id)
        data = good_output(self.lecture)
        data["questions"][0]["question"] = f"Leaky {SECRET} <b>"  # rejected, and its text must not be logged
        with self.assertLogs("recall", level=logging.DEBUG) as logs:
            run_quiz_job(quiz, FakeProvider(raw(data), raw(good_output(self.lecture))))
        text = "\n".join(logs.output)
        self.assertNotIn(SECRET, text)
        self.assertNotIn("Leaky", text)
        self.assertNotIn("Question number", text)
        for row in AiCallLog.objects.values():
            self.assertNotIn(SECRET, str(row))
            self.assertNotIn("Question number", str(row))

    def test_a_crash_leaves_only_the_class_name(self):
        quiz, _ = services.start_quiz(self.user, self.lecture.id)
        with mock.patch.object(ai_client, "generate_questions", side_effect=ValueError(f"secret {SECRET}")):
            with self.assertRaises(jobs.JobFailed) as caught:
                jobs.run_job(jobs.QUIZ, quiz.id)
        self.assertEqual(str(caught.exception), "ValueError")
        self.assertEqual(Quiz.objects.get(pk=quiz.pk).status, Quiz.FAILED)  # not left stuck in making

    def test_a_failure_message_is_safe_to_show(self):
        quiz, _ = services.start_quiz(self.user, self.lecture.id)
        provider = FakeProvider(*[raw(broken(self.lecture, lambda q: q.pop())) for _ in range(3)])
        with mock.patch.object(ai_client, "_genai_transport", provider):
            with self.assertRaises(ai_client.AiCallFailed) as caught:
                ai_client.generate_questions(self.user, quiz.id, [(p.pk, "h", f"{SECRET}", [], p.source_refs)
                                                                  for p in self.lecture.summary_parts.all()], "en", 10)
        self.assertNotIn(SECRET, str(caught.exception))
        self.assertNotIn(KEY, str(caught.exception))


class ReplayTests(QuizTestCase):
    """No key: the job replays a stored sample answer, or fails calmly."""

    def setUp(self):
        super().setUp()
        self.user = make_user("a@example.com")
        self.lecture = make_ready_lecture(self.user)
        self.samples = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.samples, True)
        patcher = mock.patch.object(ai_client, "SAMPLE_DIR", self.samples)
        patcher.start()
        self.addCleanup(patcher.stop)

    @override_settings(GEMINI_API_KEY="", GEMINI_KEY_PRESENT=False)
    def test_a_stored_sample_makes_a_ready_quiz_with_no_request(self):
        import json

        quiz, _ = services.start_quiz(self.user, self.lecture.id)
        (self.samples / f"questions__{quiz.id}.json").write_text(json.dumps(good_output(self.lecture)), encoding="utf-8")
        with mock.patch.object(ai_client, "_genai_transport", side_effect=AssertionError("network")):
            jobs.run_job(jobs.QUIZ, quiz.id)
        quiz.refresh_from_db()
        self.assertEqual(quiz.status, Quiz.READY)
        self.assertTrue(quiz.generated_with.startswith("replay"))
        self.assertEqual(AiCallLog.objects.count(), 0)

    @override_settings(GEMINI_API_KEY="", GEMINI_KEY_PRESENT=False)
    def test_a_missing_or_broken_sample_fails_the_quiz_calmly(self):
        import json

        quiz, _ = services.start_quiz(self.user, self.lecture.id)
        jobs.run_job(jobs.QUIZ, quiz.id)
        self.assertEqual(Quiz.objects.get(pk=quiz.pk).status, Quiz.FAILED)
        Quiz.objects.filter(pk=quiz.pk).update(status=Quiz.MAKING, claimed_by="")
        data = good_output(self.lecture)
        data["questions"].pop()
        (self.samples / f"questions__{quiz.id}.json").write_text(json.dumps(data), encoding="utf-8")
        jobs.run_job(jobs.QUIZ, quiz.id)
        self.assertEqual((Quiz.objects.get(pk=quiz.pk).status, Question.objects.count()), (Quiz.FAILED, 0))


class OptionOrderTests(QuizTestCase):
    """The user's rule: shuffled once when stored, saved, and never changed again."""

    def setUp(self):
        super().setUp()
        self.user = make_user("a@example.com")
        self.lecture = make_ready_lecture(self.user)

    def stored(self, seed):
        from core.validation import validate_questions

        lecture = make_ready_lecture(make_user(f"s{seed}@example.com"), title=f"S{seed}")
        quiz, _ = services.start_quiz(lecture.user, lecture.id)
        token = services.claim_quiz(quiz.id)
        parts = {p.pk: p.source_refs for p in lecture.summary_parts.all()}
        checked = validate_questions(good_output(lecture), parts, 10)
        services.store_questions(quiz.id, token, checked, "t", rng=random.Random(seed))
        return [(q.options, q.correct) for q in Question.objects.filter(quiz=quiz).order_by("order")]

    def test_option_order_saved_once_and_stable(self):
        _, quiz = make_ready_quiz(self.user, self.lecture)
        saved = [(q.id, q.options, q.correct) for q in Question.objects.filter(quiz=quiz).order_by("order")]
        from django.test import Client

        from accounts.tests import STRONG_PASSWORD

        client = Client()
        client.login(email="a@example.com", password=STRONG_PASSWORD)
        url = f"/lectures/{self.lecture.id}/quiz/choice/"

        def order_on_page():
            html = client.get(url).content.decode()
            first = Question.objects.filter(quiz=quiz).order_by("order").first()
            return [html.index(o["text"]) for o in first.options], html

        positions_one, _ = order_on_page()
        positions_two, _ = order_on_page()
        self.assertEqual(positions_one, positions_two)
        self.assertEqual(positions_one, sorted(positions_one))  # the page shows the saved order A, B, C, D
        services.start_again(self.user, self.lecture.id)  # a retake
        positions_three, _ = order_on_page()
        self.assertEqual(positions_one, positions_three)
        self.assertEqual(saved, [(q.id, q.options, q.correct) for q in Question.objects.filter(quiz=quiz).order_by("order")])
        for _, options, correct in saved:  # the key still names the option that was right when it was made
            text = next(o["text"] for o in options if o["key"] == correct)
            self.assertTrue(text.startswith("Right "))

    def test_the_order_is_shuffled_when_stored_and_differs_between_runs(self):
        one, two = self.stored(1), self.stored(2)
        self.assertNotEqual(one, two)
        self.assertGreater(len({correct for _, correct in one}), 1)  # the key is not one letter for every question
        for options, correct in one + two:
            self.assertEqual([o["key"] for o in options], ["A", "B", "C", "D"])
            self.assertTrue(next(o["text"] for o in options if o["key"] == correct).startswith("Right "))

    def test_nothing_but_store_questions_shuffles(self):
        import re

        calls = []
        for path in sorted((Path(settings.BASE_DIR) / "lectures").glob("*.py")) + sorted((Path(settings.BASE_DIR) / "config").glob("*.py")):
            if path.name.startswith("test_") or path.name == "quiz_testing.py":
                continue
            text = path.read_text(encoding="utf-8")
            calls += [path.name for _ in re.finditer(r"shuffle_options\(|random\.shuffle|\.shuffle\(", text)]
        # Only where questions are stored: store_questions, and the Example Lecture loader (story 5.1, with a
        # fixed seed so the saved order is the same on every load). Never when a page is shown.
        self.assertEqual(calls, ["example.py", "services.py"])


class ShowQuizTests(QuizTestCase):
    def test_show_quiz_prints_all_ten_with_options_and_the_correct_one_and_calls_no_ai(self):
        from io import StringIO

        from django.core.management import call_command
        from django.core.management.base import CommandError

        user = make_user("a@example.com")
        lecture, quiz = make_ready_quiz(user)
        out = StringIO()
        with mock.patch.object(ai_client, "call", side_effect=AssertionError("an AI call")):
            call_command("show_quiz", lecture.id, stdout=out)
        text = out.getvalue()
        self.assertEqual(text.count("<== correct"), 10)
        for number in range(1, 11):
            self.assertIn(f"Question {number} (part", text)
        for question in Question.objects.filter(quiz=quiz):
            right = next(o for o in question.options if o["key"] == question.correct)
            self.assertIn(f"  {right['key']}. {right['text']}  <== correct", text)
        with self.assertRaises(CommandError):
            call_command("show_quiz", 999999, stdout=out)


@override_settings(GEMINI_API_KEY=KEY, GEMINI_KEY_PRESENT=True, N_MC=5)
class QuestionCountSettingTests(QuizTestCase):
    def test_the_number_of_questions_comes_from_n_mc(self):
        user = make_user("a@example.com")
        lecture = make_ready_lecture(user)
        quiz, _ = services.start_quiz(user, lecture.id)
        provider = FakeProvider(raw(good_output(lecture, n=10)), raw(good_output(lecture, n=5)))
        quiz = run_quiz_job(quiz, provider)
        self.assertIn("exactly 5 questions", provider.prompts[0])
        self.assertEqual((quiz.status, Question.objects.count()), (Quiz.READY, 5))
        self.assertEqual(len(provider.prompts), 2)  # the 10-question answer was refused and asked again
