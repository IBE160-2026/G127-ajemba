"""Story 4.2: the quiz screen (FR-12, FR-13, FR-11, AD-8, AD-11, AD-18.3, AD-19, AD-22). No network."""

import re
from unittest import mock

from django.db import IntegrityError, transaction
from django.test import Client, override_settings

from accounts.tests import STRONG_PASSWORD, make_user
from core import ai_client, jobs

from . import services
from .models import Answer, Attempt, Lecture, Question, Quiz
from .quiz_testing import (
    KEY, FakeProvider, QuizTestCase, good_output, make_ready_lecture, make_ready_quiz, ordered_questions, raw,
    right_key, run_quiz_job, wrong_key,
)


def strip_token(content):
    """The page holds a fresh CSRF token each time; everything else of a 404 must be the same."""
    content = re.sub(rb"X-CSRFToken[^}]*", b"", content)
    return re.sub(rb'name="csrfmiddlewaretoken" value="[^"]*"', b"", content)


class ScreenBase(QuizTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user("a@example.com")
        self.client.login(email="a@example.com", password=STRONG_PASSWORD)
        self.lecture, self.quiz = make_ready_quiz(self.user)
        self.questions = ordered_questions(self.quiz)
        self.url = f"/lectures/{self.lecture.id}/quiz/choice/"

    def post(self, name, question=None, **data):
        if question is not None:
            data["question"] = question.id
        return self.client.post(f"{self.url}{name}/", data)

    def answer(self, question, correct=True):
        return self.post("answer", question, choice=right_key(question) if correct else wrong_key(question))

    def current(self):
        return Attempt.objects.get(user=self.user, quiz=self.quiz, status=Attempt.IN_PROGRESS)


class QuestionPageTests(ScreenBase):
    def test_first_question_page_follows_the_wireframe(self):
        response = self.client.get(self.url)
        html = response.content.decode()
        self.assertEqual(response.status_code, 200)
        self.assertIn("<title>Multiple choice – Hands – Recall</title>", html)
        self.assertIn("Question 1 of 10", html)
        self.assertIn("<fieldset", html)
        self.assertIn("<legend", html)
        self.assertEqual(html.count('type="radio"'), 4)
        self.assertIn("Check answer", html)
        self.assertIn("Skip question", html)
        self.assertIn("Choose one answer first.", html)
        self.assertIn("This text was made by AI. It can contain mistakes.", html)  # FR-11
        self.assertIn('aria-current="page"', html)
        self.assertIn(self.questions[0].text, html)

    def test_get_is_safe_it_writes_nothing_and_queues_nothing(self):
        Attempt.objects.all().delete()
        before = (Quiz.objects.count(), Answer.objects.count(), Attempt.objects.count(), len(jobs.queued_arguments()))
        self.client.get(self.url)
        self.client.get(self.url)
        self.assertEqual(before, (Quiz.objects.count(), Answer.objects.count(), Attempt.objects.count(), len(jobs.queued_arguments())))

    def test_answer_key_not_in_page_before_answer(self):
        response = self.client.get(self.url)
        html = response.content.decode()
        shown = response.context["question"]
        self.assertNotIn("correct_key", shown)
        self.assertFalse(any(o["right"] or o["yours"] for o in shown["options"]))
        for word in ("Correct answer", "Your answer", "Not correct yet", 'class="option right', "Read why"):
            self.assertNotIn(word, html)
        self.assertNotIn(f"The correct answer is {right_key(self.questions[0])}", html)

    def test_the_key_appears_only_after_the_answer_exists(self):
        self.answer(self.questions[0], correct=False)
        html = self.client.get(self.url).content.decode()
        self.assertIn("Not correct yet. The correct answer is " + right_key(self.questions[0]) + ".", html)
        self.assertIn("Correct answer", html)
        self.assertIn("Your answer", html)

    def test_ai_text_is_escaped(self):
        Question.objects.filter(pk=self.questions[0].pk).update(
            text='<script>alert("x")</script>',
            options=[{"key": k, "text": f'<img src=x onerror=alert({k})>'} for k in "ABCD"],
        )
        html = self.client.get(self.url).content.decode()
        self.assertNotIn("<script>alert", html)
        self.assertNotIn("<img src=x", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("&lt;img src=x", html)

    def test_the_summary_page_links_to_the_quiz_tab(self):
        html = self.client.get(f"/lectures/{self.lecture.id}/summary/").content.decode()
        self.assertIn(self.url, html)
        self.assertIn("Lecture sections", html)

    def test_a_lecture_that_is_not_ready_goes_to_its_processing_page(self):
        lecture = Lecture.objects.create(user=self.user, title="Wait", status=Lecture.PROCESSING)
        response = self.client.get(f"/lectures/{lecture.id}/quiz/choice/")
        self.assertRedirects(response, f"/lectures/{lecture.id}/", fetch_redirect_response=False)


class AnswerTests(ScreenBase):
    def test_fr13_a_right_answer_is_saved_and_shown_as_correct_with_its_source(self):
        response = self.answer(self.questions[0])
        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        saved = Answer.objects.get()
        self.assertEqual((saved.value, saved.is_correct, saved.is_skipped), (right_key(self.questions[0]), True, False))
        html = self.client.get(self.url).content.decode()
        self.assertIn("Correct.", html)
        self.assertIn("Slides 1 and 2", html)
        self.assertIn(f"{self.lecture.id}/summary/#part-1", html)
        self.assertIn("Next question", html)

    def test_a_wrong_answer_is_shown_calmly_with_the_right_one(self):
        self.answer(self.questions[0], correct=False)
        self.assertFalse(Answer.objects.get().is_correct)
        html = self.client.get(self.url).content.decode()
        self.assertIn("Not correct yet.", html)
        result_line = re.search(r'id="quiz-result"[^>]*>(.*?)</h2>', html, re.S).group(1)
        for word in ("Wrong", "Incorrect", "Failed", "wrong"):
            self.assertNotIn(word, result_line)

    def test_fr13_answer_written_once(self):
        question = self.questions[0]
        self.answer(question)
        response = self.post("answer", question, choice=wrong_key(question))
        self.assertEqual(response.status_code, 400)
        self.assertIn("cannot be changed", response.content.decode())
        saved = Answer.objects.get()
        self.assertEqual((saved.value, saved.is_correct), (right_key(question), True))

    def test_no_choice_is_refused_with_the_plain_message(self):
        response = self.post("answer", self.questions[0])
        self.assertEqual(response.status_code, 400)
        self.assertIn("Choose one answer first.", response.content.decode())
        self.assertEqual(Answer.objects.count(), 0)

    def test_a_key_that_is_not_an_option_is_refused(self):
        for bad in ("E", "a", "", "AB", "%00"):
            response = self.post("answer", self.questions[0], choice=bad)
            self.assertEqual(response.status_code, 400, bad)
        self.assertEqual(Answer.objects.count(), 0)

    def test_only_the_question_the_student_is_on_can_be_answered(self):
        response = self.answer(self.questions[2])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Answer.objects.count(), 0)

    def test_a_question_of_another_quiz_is_the_same_404(self):
        other = make_user("b@example.com")
        _, other_quiz = make_ready_quiz(other, make_ready_lecture(other, title="Other"))
        foreign = ordered_questions(other_quiz)[0]
        response = self.post("answer", foreign, choice="A")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(Answer.objects.count(), 0)

    def test_htmx_gets_the_panel_only_and_a_refusal_is_swappable(self):
        question = self.questions[0]
        response = self.client.post(f"{self.url}answer/", {"question": question.id, "choice": right_key(question)},
                                    HTTP_HX_REQUEST="true")
        html = response.content.decode()
        self.assertNotIn("<html", html)
        self.assertIn('id="quiz-panel"', html)
        self.assertIn('id="quiz-result"', html)  # focus goes here (EXPERIENCE)
        self.assertNotIn("aria-live", html)  # and no live region for the result
        again = self.client.post(f"{self.url}answer/", {"question": question.id, "choice": "A"}, HTTP_HX_REQUEST="true")
        self.assertEqual(again.status_code, 200)
        self.assertIn("cannot be changed", again.content.decode())

    def test_numbers_that_int_cannot_read_never_give_a_500(self):
        for bad in ("²", "①", "9" * 5000, "-1", "1.5", " 1"):
            self.assertEqual(self.client.get(self.url, {"q": bad}).status_code, 200, repr(bad[:5]))
            self.assertEqual(self.client.post(self.url + "answer/", {"question": bad, "choice": "A"}).status_code, 404)
            self.assertEqual(self.client.post(self.url + "skip/", {"question": bad}).status_code, 404)
        self.assertEqual(Answer.objects.count(), 0)

    def test_every_action_is_post_only(self):
        for name in ("start", "retry", "answer", "skip", "next", "again"):
            self.assertEqual(self.client.get(f"{self.url}{name}/").status_code, 405, name)


class SkipNextTests(ScreenBase):
    def test_skip_is_saved_as_skipped_and_the_next_question_appears(self):
        self.post("skip", self.questions[0])
        saved = Answer.objects.get()
        self.assertEqual((saved.is_skipped, saved.is_correct, saved.value), (True, False, ""))
        self.assertEqual(self.current().current_index, 1)
        html = self.client.get(self.url).content.decode()
        self.assertIn("Question 2 of 10", html)
        self.assertIn(self.questions[1].text, html)

    def test_a_skipped_question_cannot_then_be_answered(self):
        self.post("skip", self.questions[0])
        self.assertEqual(self.answer(self.questions[0]).status_code, 400)
        self.assertEqual(Answer.objects.count(), 1)

    def test_next_needs_an_answer_first(self):
        response = self.post("next", self.questions[0])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.current().current_index, 0)

    def test_next_moves_on_once_per_press(self):
        self.answer(self.questions[0])
        self.post("next", self.questions[0])
        self.post("next", self.questions[0])  # a double press must not skip a question
        self.assertEqual(self.current().current_index, 1)

    def test_progress_resumes_after_reload(self):
        for question in self.questions[:3]:
            self.answer(question)
            self.post("next", question)
        self.assertIn("Question 4 of 10", self.client.get(self.url).content.decode())
        other_browser = Client()
        other_browser.login(email="a@example.com", password=STRONG_PASSWORD)
        self.assertIn("Question 4 of 10", other_browser.get(self.url).content.decode())
        self.assertEqual(Attempt.objects.filter(user=self.user, quiz=self.quiz, status=Attempt.IN_PROGRESS).count(), 1)

    def test_only_one_open_attempt_per_user_and_quiz(self):
        self.client.get(self.url)
        self.answer(self.questions[0])
        with self.assertRaises(IntegrityError), transaction.atomic():
            Attempt.objects.create(user=self.user, quiz=self.quiz)
        other = make_user("b@example.com")
        Attempt.objects.create(user=other, quiz=self.quiz)  # another user may have their own

    def test_back_shows_an_earlier_question_read_only(self):
        for question in self.questions[:2]:
            self.answer(question, correct=False)
            self.post("next", question)
        html = self.client.get(self.url + "?q=1").content.decode()
        self.assertIn("Question 1 of 10", html)
        self.assertIn("Not correct yet.", html)
        self.assertNotIn("Check answer", html)
        self.assertNotIn('action="' + self.url + 'next/"', html)
        self.assertIn("Back to the question you are on", html)
        for bad in ("?q=3", "?q=0", "?q=x", "?q=99"):
            self.assertIn("Question 3 of 10", self.client.get(self.url + bad).content.decode(), bad)

    def test_a_skipped_question_in_back_view_does_not_show_the_key(self):
        self.post("skip", self.questions[0])
        self.answer(self.questions[1])
        self.post("next", self.questions[1])
        html = self.client.get(self.url + "?q=1").content.decode()
        self.assertIn("You skipped this question.", html)
        self.assertNotIn("Correct answer", html)


class FinishAndRetakeTests(ScreenBase):
    def finish(self, right_count):
        for number, question in enumerate(self.questions):
            self.answer(question, correct=number < right_count)
            self.post("next", question)

    def test_the_last_button_reads_see_your_results(self):
        for question in self.questions[:-1]:
            self.answer(question)
            self.post("next", question)
        self.answer(self.questions[-1])
        self.assertIn("See your results", self.client.get(self.url).content.decode())

    def test_fr13_score_comes_from_score_over_the_number_of_questions(self):
        self.finish(7)
        response = self.client.get(self.url)
        html = response.content.decode()
        self.assertIn("You finished this quiz.", html)
        self.assertIn("You answered 7 of 10 questions correctly.", html)
        self.assertEqual(Attempt.objects.get(user=self.user).status, Attempt.FINISHED)

    def test_skipped_and_unvisited_questions_count_as_wrong_in_the_review_list(self):
        self.answer(self.questions[0])
        self.post("next", self.questions[0])
        for question in self.questions[1:]:
            self.post("skip", question)
        html = self.client.get(self.url).content.decode()
        self.assertIn("You answered 1 of 10 questions correctly.", html)
        self.assertIn("Read this part again: Clean hands", html)
        self.assertIn("Read this part again: Dirty hands", html)
        self.assertLess(html.index("Clean hands"), html.index("Dirty hands"))

    def test_nothing_wrong_gives_the_calm_message(self):
        self.finish(10)
        html = self.client.get(self.url).content.decode()
        self.assertIn("You answered 10 of 10 questions correctly.", html)
        self.assertIn("You answered everything correctly. There is nothing to review.", html)

    def test_review_list_has_one_entry_per_part(self):
        self.finish(0)
        html = self.client.get(self.url).content.decode()
        self.assertEqual(html.count("Read this part again: Clean hands"), 1 + 1)  # visible text and accessible name
        self.assertEqual(html.count("Read this part again: Dirty hands"), 1 + 1)

    def test_start_again_uses_the_same_questions_and_makes_no_ai_call(self):
        self.finish(7)
        ids = [q.id for q in ordered_questions(self.quiz)]
        calls = mock.Mock(side_effect=AssertionError("an AI call on a retake"))
        with mock.patch.object(ai_client, "_genai_transport", calls), mock.patch.object(ai_client, "call", calls):
            response = self.post("again")
            html = self.client.get(self.url).content.decode()
        self.assertEqual(response.status_code, 302)
        self.assertIn("Question 1 of 10", html)
        self.assertEqual(ids, [q.id for q in ordered_questions(self.quiz)])
        self.assertEqual(Attempt.objects.filter(user=self.user, status=Attempt.IN_PROGRESS).count(), 1)
        self.assertEqual(Attempt.objects.filter(user=self.user, status=Attempt.FINISHED).count(), 1)
        self.assertEqual(Answer.objects.count(), 10)  # the old attempt keeps its answers


@override_settings(GEMINI_API_KEY=KEY, GEMINI_KEY_PRESENT=True)
class StartAndStatusTests(QuizTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user("a@example.com")
        self.client.login(email="a@example.com", password=STRONG_PASSWORD)
        self.lecture = make_ready_lecture(self.user)
        self.url = f"/lectures/{self.lecture.id}/quiz/choice/"

    def test_first_open_shows_a_start_form_that_posts_itself_and_writes_nothing(self):
        html = self.client.get(self.url).content.decode()
        self.assertIn('hx-trigger="load"', html)
        self.assertIn("Make my questions", html)  # the button is also there without scripts
        self.assertFalse(Quiz.objects.exists())

    def test_start_moves_to_making_and_queues_one_job_only_once(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.url + "start/")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.url + "start/")  # a double click or a second tab
        quiz = Quiz.objects.get()
        self.assertEqual(quiz.status, Quiz.MAKING)
        self.assertEqual(jobs.queued_arguments(), [("core.jobs.run_job", ("quiz", quiz.id))])
        html = self.client.get(self.url).content.decode()
        self.assertIn("We are making your questions.", html)
        self.assertIn(f'hx-get="/status/quiz/{self.lecture.id}/"', html)
        self.assertNotIn('hx-trigger="load"', html)

    def test_status_address_returns_the_panel_and_then_the_first_question(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.url + "start/")
        quiz = Quiz.objects.get()
        status = f"/status/quiz/{self.lecture.id}/"
        making = self.client.get(status, HTTP_HX_REQUEST="true").content.decode()
        self.assertIn("In progress", making)
        self.assertNotIn("<html", making)
        run_quiz_job(quiz, FakeProvider(raw(good_output(self.lecture))))
        ready = self.client.get(status, HTTP_HX_REQUEST="true").content.decode()
        self.assertIn("Question 1 of 10", ready)
        self.assertNotIn("data-poll", ready)  # polling stops by itself: the new panel has no trigger

    def test_a_failed_quiz_offers_try_again_up_to_three_times(self):
        self.client.post(self.url + "start/")
        quiz = Quiz.objects.get()
        for number in range(1, 4):
            Quiz.objects.filter(pk=quiz.pk).update(status=Quiz.FAILED, claimed_by="")
            html = self.client.get(self.url).content.decode()
            self.assertIn("We could not make the questions. Please try again.", html)
            self.assertIn("Try again", html)
            with self.captureOnCommitCallbacks(execute=True):
                self.client.post(self.url + "retry/")
            self.assertEqual(Quiz.objects.get().retry_count, number)
        Quiz.objects.filter(pk=quiz.pk).update(status=Quiz.FAILED, claimed_by="")
        response = self.client.post(self.url + "retry/")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Quiz.objects.get().status, Quiz.FAILED)

    def test_at_the_retry_limit_there_is_no_try_again_button(self):
        self.client.post(self.url + "start/")
        Quiz.objects.update(status=Quiz.FAILED, claimed_by="", retry_count=3)
        html = self.client.get(self.url).content.decode()
        self.assertNotIn("Try again", html)
        self.assertIn("tried again 3 times", html)

    def test_the_start_text_uses_n_mc(self):
        with override_settings(N_MC=7):
            self.assertIn("into 7 questions", self.client.get(self.url).content.decode())

    @override_settings(AI_CALLS_PER_USER_PER_DAY=1)
    def test_no_budget_shows_a_message_and_does_not_post_itself_again(self):
        from .models import AiCallLog

        AiCallLog.objects.create(user=self.user, task="summary", local_day=services.local_today())
        response = self.client.post(self.url + "start/")
        self.assertEqual(response.status_code, 400)
        html = response.content.decode()
        self.assertIn("AI budget", html)
        self.assertNotIn('hx-trigger="load"', html)  # no loop of automatic posts
        self.assertFalse(Quiz.objects.filter(status=Quiz.MAKING).exists())


class OwnerOnlyTests(ScreenBase):
    def test_quiz_pages_owner_only(self):
        self.client.logout()
        for path in ("", "start/", "retry/", "answer/", "skip/", "next/", "again/"):
            for method in ("get", "post"):
                response = getattr(self.client, method)(self.url + path)
                self.assertEqual(response.status_code, 302, (method, path))
                self.assertIn("/login", response["Location"])
        make_user("b@example.com")
        self.client.login(email="b@example.com", password=STRONG_PASSWORD)
        missing = self.client.get("/lectures/999999/quiz/choice/")
        for path in ("", "start/", "retry/", "answer/", "skip/", "next/", "again/"):
            for method in ("get", "post"):
                response = getattr(self.client, method)(self.url + path)
                self.assertEqual(response.status_code, 404, (method, path))
                self.assertEqual(strip_token(response.content), strip_token(missing.content))  # the same bare 404 as a missing id
        self.assertEqual(self.client.get(f"/status/quiz/{self.lecture.id}/").status_code, 404)
        self.assertNotIn("Question number", self.client.get(self.url).content.decode())

    def test_another_user_cannot_start_or_answer_through_post_data(self):
        make_user("b@example.com")
        self.client.login(email="b@example.com", password=STRONG_PASSWORD)
        response = self.post("answer", self.questions[0], choice="A")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(Answer.objects.count(), 0)
        self.assertEqual(Attempt.objects.count(), 0)


class DoubleClickTests(ScreenBase):
    def test_a_double_click_on_start_again_opens_one_attempt(self):
        for question in self.questions:
            self.answer(question)
            self.post("next", question)
        from .progress import DatabaseProgressStore

        store = DatabaseProgressStore(self.user)
        store.start_again(self.quiz.id)
        # The second click arrives after the first opened a new attempt: it must not raise.
        store.start_again(self.quiz.id)
        self.assertEqual(Attempt.objects.filter(user=self.user, status=Attempt.IN_PROGRESS).count(), 1)
