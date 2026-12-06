"""Story 4.3: Results, Review List and saved lectures (FR-18, FR-19, FR-20, SM-6; AD-2, AD-8, AD-18.5). No network."""

import re
from unittest import mock

from django.urls import reverse

from accounts.tests import STRONG_PASSWORD, make_user
from core import ai_client

from . import services
from .models import Answer, Attempt, Lecture, Question, Quiz, SummaryPart
from .quiz_testing import QuizTestCase, make_ready_lecture, make_ready_quiz, ordered_questions, right_key, wrong_key
from .test_quiz_screen import strip_token


class ResultsBase(QuizTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user("a@example.com")
        self.client.login(email="a@example.com", password=STRONG_PASSWORD)
        self.lecture, self.quiz = make_ready_quiz(self.user)
        self.questions = ordered_questions(self.quiz)
        self.quiz_url = f"/lectures/{self.lecture.id}/quiz/choice/"
        self.url = f"/lectures/{self.lecture.id}/results/"

    def post(self, name, question=None, **data):
        if question is not None:
            data["question"] = question.id
        return self.client.post(f"{self.quiz_url}{name}/", data)

    def play(self, right_count, skip_from=None):
        """Answer every question; the first `right_count` right, the rest wrong (or skipped from `skip_from`)."""
        for number, question in enumerate(self.questions):
            if skip_from is not None and number >= skip_from:
                self.post("skip", question)
            else:
                self.post("answer", question, choice=right_key(question) if number < right_count else wrong_key(question))
                self.post("next", question)

    def html(self):
        return self.client.get(self.url).content.decode()


class ResultsPageTests(ResultsBase):
    def test_fr18_results_score_matches_correct_answers(self):
        self.play(7)
        html = self.html()
        self.assertIn("<strong>7 of 10</strong>", html)
        self.assertEqual(html.count("Right."), 7)
        self.assertEqual(html.count("Not correct."), 3)
        first, last = self.questions[0], self.questions[-1]
        self.assertIn(f"Correct answer: {first.correct}. Right 1", html)
        self.assertIn("Slides 1 and 2", html)
        self.assertIn(f"Your answer: {wrong_key(last)}.", html)

    def test_the_last_question_leads_to_results_and_the_old_finish_card_is_gone(self):
        self.play(10)
        self.assertRedirects(self.client.get(self.quiz_url), self.url, fetch_redirect_response=False)

    def test_see_your_results_is_a_keyboard_button_that_goes_to_results(self):
        for question in self.questions[:-1]:
            self.post("answer", question, choice=right_key(question))
            self.post("next", question)
        last = self.questions[-1]
        self.post("answer", last, choice=right_key(last))
        html = self.client.get(self.quiz_url).content.decode()
        form = re.search(r'<form[^>]*action="[^"]*next/"[^>]*>.*?</form>', html, re.S).group(0)
        self.assertIn('<button type="submit" class="primary">See your results</button>', form)
        plain = self.client.post(f"{self.quiz_url}next/", {"question": last.id}, follow=True)  # no scripts
        self.assertEqual(plain.redirect_chain[-1][0], self.url)
        self.assertIn("Your results", plain.content.decode())
        self.assertEqual(Attempt.objects.get(user=self.user).status, Attempt.FINISHED)

    def test_see_your_results_with_htmx_sends_a_redirect_header(self):
        for number, question in enumerate(self.questions):
            self.post("answer", question, choice=right_key(question))
            response = self.client.post(f"{self.quiz_url}next/", {"question": question.id}, HTTP_HX_REQUEST="true")
        self.assertEqual(response["HX-Redirect"], self.url)

    def test_the_results_heading_takes_focus_for_the_keyboard(self):
        self.play(10)
        html = self.html()
        self.assertIn('<h2 id="results-heading" tabindex="-1">', html)
        self.assertIn("js/results.js", html)
        from django.contrib.staticfiles import finders
        script = finders.find("js/results.js")
        self.assertIn("getElementById(\"results-heading\")", open(script, encoding="utf-8").read())

    def test_fr19_review_entry_links_to_summary_part_with_source_ref(self):
        self.play(0)
        html = self.html()
        summary = reverse("lecture_summary", args=[self.lecture.id])
        self.assertIn(f'href="{summary}#part-1"', html)
        self.assertIn(f'href="{summary}#part-2"', html)
        self.assertIn("Read this part again: Clean hands (Slides 1 and 2)", html)
        self.assertIn("Read this part again: Dirty hands (Slides 2 and 3)", html)

    def test_several_wrong_answers_on_one_part_give_one_review_entry(self):
        self.play(0)
        review = self.html().split("Review list")[1].split("Your answers")[0]
        self.assertEqual(review.count("<li>"), 2)  # 10 wrong questions, 2 parts
        self.assertIn("You missed questions 1, 3, 5, 7, 9.", review)

    def test_fr19_message_when_no_wrong_answers(self):
        self.play(10)
        html = self.html()
        self.assertIn("<strong>10 of 10</strong>", html)
        self.assertIn("You answered everything correctly. There is nothing to review.", html)
        self.assertNotIn('class="review"', html)

    def test_sm6_every_wrong_answer_leads_to_review_entry(self):
        self.play(0, skip_from=3)  # three wrong, seven skipped
        page = services.attempt_results(self.user, self.lecture.id)
        parts_in_review = {entry["part_number"] for entry in page["review"]}
        wrong_parts = {row["part_number"] for row in page["rows"] if row["status"] != "right"}
        self.assertEqual(parts_in_review, wrong_parts)
        self.assertEqual(sorted(n for e in page["review"] for n in e["questions"]), list(range(1, 11)))

    def test_skipped_and_unvisited_questions_are_wrong_and_say_so(self):
        self.post("answer", self.questions[0], choice=right_key(self.questions[0]))
        self.post("next", self.questions[0])
        for question in self.questions[1:5]:
            self.post("skip", question)
        # Close the attempt without visiting questions 6 to 10 (Start again would also do it).
        attempt = Attempt.objects.get(user=self.user)
        Attempt.objects.filter(pk=attempt.pk).update(status=Attempt.FINISHED)
        html = self.html()
        self.assertIn("<strong>1 of 10</strong>", html)
        self.assertEqual(html.count("Skipped."), 4)
        self.assertEqual(html.count("Not answered."), 5)
        self.assertIn("You missed questions 2, 4, 6, 8, 10.", html)

    def test_ai_text_is_escaped_on_the_results_page(self):
        Question.objects.filter(pk=self.questions[0].pk).update(text="<script>alert(1)</script>")
        SummaryPart.objects.filter(lecture=self.lecture, order=1).update(heading="<b>Bold</b> & co")
        self.play(0)
        html = self.html()
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertNotIn("<b>Bold</b>", html)
        Lecture.objects.filter(pk=self.lecture.pk).update(title="<i>Title</i>")
        self.assertNotIn("<i>Title</i>", self.html())

    def test_past_attempts_list_date_quiz_and_score_newest_first(self):
        self.play(7)
        self.client.post(self.url + "again/")
        self.questions = ordered_questions(self.quiz)
        self.play(10)
        html = self.html()
        past = html.split("Past attempts")[1]
        self.assertLess(past.index("10 of 10"), past.index("7 of 10"))
        self.assertEqual(past.count("Multiple choice"), 2)
        self.assertRegex(past, r"\d{1,2} \w+ \d{4}")


class NoResultsYetTests(ResultsBase):
    def test_ready_lecture_with_no_finished_attempt_says_no_results_yet(self):
        response = self.client.get(self.url)
        html = response.content.decode()
        self.assertEqual(response.status_code, 200)
        self.assertIn("No results yet", html)
        self.assertIn(f'href="{self.quiz_url}"', html)
        self.assertIn("Go to the quiz", html)
        self.assertFalse(Attempt.objects.exists())  # a GET writes nothing

    def test_an_open_attempt_offers_to_continue(self):
        self.post("answer", self.questions[0], choice=right_key(self.questions[0]))
        self.assertIn("Continue the quiz", self.html())

    def test_a_lecture_with_no_quiz_made_still_gets_the_message(self):
        lecture = make_ready_lecture(self.user, title="Other")
        html = self.client.get(f"/lectures/{lecture.id}/results/").content.decode()
        self.assertIn("No results yet", html)
        self.assertEqual(Quiz.objects.filter(lecture=lecture).count(), 0)


class StartAgainTests(ResultsBase):
    def test_start_again_uses_stored_questions_and_makes_no_ai_call_or_job(self):
        self.play(7)
        ids = [q.id for q in ordered_questions(self.quiz)]
        boom = mock.Mock(side_effect=AssertionError("an AI call or a job on a retake"))
        with mock.patch.object(ai_client, "_genai_transport", boom), mock.patch.object(ai_client, "call", boom), \
                mock.patch("lectures.views.jobs.enqueue", boom):
            response = self.client.post(self.url + "again/")
            html = self.client.get(self.quiz_url).content.decode()
        self.assertRedirects(response, self.quiz_url, fetch_redirect_response=False)
        self.assertIn("Question 1 of 10", html)
        self.assertEqual(ids, [q.id for q in ordered_questions(self.quiz)])
        self.assertEqual(Attempt.objects.filter(user=self.user, status=Attempt.IN_PROGRESS).count(), 1)
        self.assertEqual(Attempt.objects.filter(user=self.user, status=Attempt.FINISHED).count(), 1)
        self.assertEqual(Answer.objects.count(), 10)

    def test_start_again_twice_quickly_keeps_one_open_attempt_and_no_empty_finished_one(self):
        self.play(7)
        self.client.post(self.url + "again/")
        self.client.post(self.url + "again/")  # the second click
        self.assertEqual(Attempt.objects.filter(user=self.user, status=Attempt.IN_PROGRESS).count(), 1)
        self.assertEqual(Attempt.objects.filter(user=self.user, status=Attempt.FINISHED).count(), 1)
        self.assertIn("<strong>7 of 10</strong>", self.html())  # still the real attempt, not an empty one

    def test_start_again_in_the_middle_of_a_new_attempt_finishes_it(self):
        self.play(7)
        self.client.post(self.url + "again/")
        self.post("answer", self.questions[0], choice=right_key(self.questions[0]))
        self.client.post(self.url + "again/")
        self.assertEqual(Attempt.objects.filter(user=self.user, status=Attempt.IN_PROGRESS).count(), 1)
        self.assertEqual(Attempt.objects.filter(user=self.user, status=Attempt.FINISHED).count(), 2)

    def test_the_old_quiz_again_address_is_gone(self):
        self.assertEqual(self.client.post(self.quiz_url + "again/").status_code, 404)
        with self.assertRaises(Exception):
            reverse("quiz_again", args=[self.lecture.id])

    def test_results_again_refuses_get_and_other_owner(self):
        self.assertEqual(self.client.get(self.url + "again/").status_code, 405)
        make_user("b@example.com")
        self.client.login(email="b@example.com", password=STRONG_PASSWORD)
        for method in (self.client.get, self.client.post):
            self.assertEqual(method(self.url + "again/").status_code, 404)
        self.assertEqual(Attempt.objects.filter(status=Attempt.IN_PROGRESS).count(), 0)


class PrivacyTests(ResultsBase):
    def test_another_user_and_a_missing_id_get_the_same_404(self):
        self.play(7)
        make_user("b@example.com")
        self.client.login(email="b@example.com", password=STRONG_PASSWORD)
        other = self.client.get(self.url)
        missing = self.client.get("/lectures/99999/results/")
        self.assertEqual((other.status_code, missing.status_code), (404, 404))
        self.assertEqual(strip_token(other.content), strip_token(missing.content))
        self.assertNotIn(b"Hands", other.content)

    def test_logged_out_is_sent_to_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.assertIn("/accounts/login", self.client.get(self.url)["Location"])


class MyLecturesTests(ResultsBase):
    def test_fr20_list_shows_only_own_lectures(self):
        other = make_user("b@example.com")
        make_ready_lecture(other, title="Secret of b")
        html = self.client.get("/lectures/").content.decode()
        self.assertIn("Hands", html)
        self.assertNotIn("Secret of b", html)

    def test_row_shows_status_latest_result_and_quiz_link_for_ready(self):
        self.play(7)
        self.client.post(self.url + "again/")
        self.questions = ordered_questions(self.quiz)
        self.play(9)
        html = self.client.get("/lectures/").content.decode()
        self.assertIn("Status: Ready", html)
        self.assertIn("Latest quiz: Multiple choice, 9 of 10.", html)
        self.assertIn(f'href="{self.quiz_url}"', html)
        self.assertIn('aria-label="Open quiz, Hands"', html)

    def test_ready_lecture_without_attempts_says_no_quiz_taken_yet(self):
        html = self.client.get("/lectures/").content.decode()
        self.assertIn("No quiz taken yet.", html)
        self.assertIn(f'href="{self.quiz_url}"', html)

    def test_processing_and_failed_rows_have_no_quiz_link(self):
        from .test_processing import make_lecture
        busy = make_lecture(self.user, title="Busy", status=Lecture.PROCESSING)
        broken = make_lecture(self.user, title="Broken", status=Lecture.FAILED)
        html = self.client.get("/lectures/").content.decode()
        for lecture in (busy, broken):
            self.assertNotIn(f"/lectures/{lecture.id}/quiz/choice/", html)
        self.assertNotIn('aria-label="Open quiz, Busy"', html)

    def test_the_polled_row_keeps_the_result_and_link(self):
        self.play(7)
        response = self.client.get(f"/status/lecture/{self.lecture.id}/?row=1", HTTP_HX_REQUEST="true")
        html = response.content.decode()
        self.assertIn("Latest quiz: Multiple choice, 7 of 10.", html)
        self.assertIn("Open quiz, Hands", html)

    def test_the_list_does_not_show_another_users_result(self):
        self.play(7)
        make_user("b@example.com")
        self.client.login(email="b@example.com", password=STRONG_PASSWORD)
        self.assertNotIn("7 of 10", self.client.get("/lectures/").content.decode())


class SavedLectureTests(ResultsBase):
    def test_fr20_open_saved_lecture_makes_no_ai_call(self):
        self.play(7)
        boom = mock.Mock(side_effect=AssertionError("an AI call while opening a saved lecture"))
        with mock.patch.object(ai_client, "_genai_transport", boom), mock.patch.object(ai_client, "call", boom), \
                mock.patch.object(ai_client, "generate_summary", boom), mock.patch.object(ai_client, "generate_questions", boom), \
                mock.patch("lectures.views.jobs.enqueue", boom):
            lecture_list = self.client.get("/lectures/")
            opened = self.client.get(f"/lectures/{self.lecture.id}/", follow=True)
            summary = self.client.get(f"/lectures/{self.lecture.id}/summary/")
            quiz = self.client.get(self.quiz_url, follow=True)
            results = self.client.get(self.url)
        for response in (lecture_list, opened, summary, quiz, results):
            self.assertEqual(response.status_code, 200)
        self.assertIn("Clean hands", summary.content.decode())
        self.assertIn("7 of 10", results.content.decode())
        self.assertIn("Results", summary.content.decode())  # the tab is on the Summary page too
