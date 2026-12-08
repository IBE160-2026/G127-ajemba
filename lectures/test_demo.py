"""Story 5.1: the Example Lecture and Demo Mode (FR-2, FR-23, SM-9, AD-8, AD-10).

No test here reaches the AI: `QuizTestCase` makes the provider transport raise.
"""

import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.core.management import CommandError, call_command
from django.http import Http404
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

import run
from accounts.tests import STRONG_PASSWORD, make_user
from config.test_url_access import all_routes, fill_in
from core import ai_client, jobs
from core.pdf_text import extract_pages
from core.validation import validate_summary

from . import services
from .example import ExampleDataError, load_example, read_example
from .models import AiCallLog, Answer, Attempt, KeyTerm, Lecture, Question, Quiz, RateLimitState, SummaryPart, UploadLog
from .quiz_testing import KEY, QuizTestCase, make_ready_quiz
from .tests import GOOD_LINE, mask_tokens, pdf_bytes, upload_file

BASE_DIR = Path(settings.BASE_DIR)
NEEDS_KEY = "Processing needs an API key. See the README."
BANNER = "Demo mode: this is example data."

FIXTURE = {
    "example_key": "fixture",
    "title": "Fixture (example lecture)",
    "language": "en",
    "slide_count": 3,
    "provenance": {
        "source": "Made for the tests.",
        "author": "a test",
        "summary_run": {"date": "2026-01-01", "model": "test-model", "prompt_version": "1"},
        "questions_run": {"date": "2026-01-01", "model": "test-model", "prompt_version": "1"},
        "reviewer": "a test",
        "review_date": "2026-01-01",
        "review_notes": "None.",
    },
    "edits": [],
    "summary": [
        {"heading": "Clean hands", "text": "Use a hand rub.", "slides": [1],
         "key_terms": [{"term": "Hand rub", "explanation": "A rub for hands."}]},
        {"heading": "Dirty hands", "text": "Wash with soap.", "slides": [2, 3], "key_terms": []},
    ],
    "questions": [
        {"part": 1, "question": "What do you use on clean hands?",
         "options": ["Rub right", "Rub wrong one", "Rub wrong two", "Rub wrong three"], "correct": "A"},
        {"part": 2, "question": "What do you use on dirty hands?",
         "options": ["Soap wrong one", "Soap right", "Soap wrong two", "Soap wrong three"], "correct": "B"},
        {"part": 2, "question": "What do you do after washing?",
         "options": ["Dry wrong one", "Dry wrong two", "Dry wrong three", "Dry right"], "correct": "D"},
    ],
}


class ExampleTestCase(QuizTestCase):
    """A loaded example made from the fixture, with no key."""

    def setUp(self):
        super().setUp()
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        self.path = Path(folder) / "example.json"
        override = override_settings(
            EXAMPLE_LECTURE_FILE=str(self.path), GEMINI_API_KEY="", GEMINI_KEY_PRESENT=False
        )
        override.enable()
        self.addCleanup(override.disable)
        self.write(FIXTURE)
        load_example(self.path)
        self.example = Lecture.objects.get(is_example=True)

    def write(self, data):
        self.path.write_text(json.dumps(data), encoding="utf-8")

    def url(self, name):
        return reverse(name, args=[self.example.id])

    def questions(self):
        return list(Question.objects.filter(quiz__lecture=self.example).order_by("order"))

    def answer(self, question, right=True, client=None):
        key = question.correct if right else next(o["key"] for o in question.options if o["key"] != question.correct)
        return (client or self.client).post(self.url("quiz_answer"), {"question": question.id, "choice": key})

    def move_on(self, question, client=None):
        return (client or self.client).post(self.url("quiz_next"), {"question": question.id})

    def finish_quiz(self, wrong=()):
        for number, question in enumerate(self.questions(), 1):
            self.answer(question, right=number not in wrong)
            self.move_on(question)


class OpenDemoTests(ExampleTestCase):
    def test_fr23_try_demo_opens_example_without_login(self):
        login = self.client.get(reverse("login"))
        self.assertContains(login, f'href="{reverse("demo")}">Try the demo</a>')
        response = self.client.get(reverse("demo"), follow=True)
        self.assertEqual(response.redirect_chain, [(self.url("lecture_summary"), 302)])
        self.assertContains(response, "Use a hand rub.")
        self.assertContains(response, "Hand rub")

    def test_the_first_page_has_the_demo_link(self):
        # A plain link with an href and no tabindex, so Tab reaches it. The whole tag is matched.
        link = f'<a class="demo-button" href="{reverse("demo")}">Try the demo</a>'
        self.assertContains(self.client.get(reverse("home")), link, count=1)
        make_user("a@example.com")
        self.client.login(email="a@example.com", password=STRONG_PASSWORD)
        self.assertContains(self.client.get(reverse("home")), link, count=1)

    def test_the_demo_button_is_there_with_a_key_and_the_login_banner_is_not(self):
        self.assertContains(self.client.get(reverse("login")), "Demo mode: no API key is set.")
        with override_settings(GEMINI_API_KEY=KEY, GEMINI_KEY_PRESENT=True):
            page = self.client.get(reverse("login"))
        self.assertContains(page, "Try the demo")
        self.assertNotContains(page, "no API key is set")
        self.assertNotContains(page, KEY)

    def test_the_example_is_found_by_its_mark_not_by_its_id(self):
        owner = make_user("a@example.com")
        real = Lecture.objects.create(user=owner, title="Private", status=Lecture.READY)
        self.example.delete()
        load_example(self.path)  # a new row with a new id, after the private one
        example = Lecture.objects.get(is_example=True)
        self.assertGreater(example.id, real.id)
        self.assertRedirects(self.client.get(reverse("demo")), reverse("lecture_summary", args=[example.id]))
        self.assertEqual(self.client.get(reverse("lecture_summary", args=[real.id])).status_code, 302)
        # A row with an owner is never public, even if it were marked as an example by mistake.
        Lecture.objects.filter(pk=real.pk).update(is_example=True)
        response = self.client.get(reverse("lecture_summary", args=[real.id]))
        self.assertTrue(response["Location"].startswith(settings.LOGIN_URL))

    def test_without_a_loaded_example_the_demo_says_how_to_load_it(self):
        self.example.delete()
        self.assertContains(self.client.get(reverse("demo")), "python run.py")

    def test_the_example_is_not_in_my_lectures_and_an_empty_list_links_to_the_demo(self):
        make_user("a@example.com")
        self.client.login(email="a@example.com", password=STRONG_PASSWORD)
        page = self.client.get(reverse("lectures"))
        self.assertNotContains(page, "Fixture (example lecture)")
        self.assertContains(page, "Try the demo")


class BannerTests(ExampleTestCase):
    def assert_banner(self, response):
        self.assertContains(response, BANNER)
        self.assertContains(response, "<summary>What is different in demo mode?</summary>", html=True)
        self.assertContains(response, "Only the example lecture is available.")
        self.assertContains(response, "Uploading your own slides needs an API key.")

    def test_fr23_banner_on_every_example_page(self):
        self.assert_banner(self.client.get(self.url("lecture_summary")))
        self.assert_banner(self.client.get(self.url("quiz_choice")))
        self.assert_banner(self.client.get(self.url("lecture_results")))  # "No results yet"
        first = self.questions()[0]
        self.answer(first)
        self.assert_banner(self.client.get(self.url("quiz_choice")))
        self.move_on(first)
        self.assert_banner(self.client.get(self.url("quiz_choice") + "?q=1"))  # the Back view
        for question in self.questions()[1:]:
            self.answer(question)
            self.move_on(question)
        self.assert_banner(self.client.get(self.url("lecture_results")))
        self.assert_banner(self.client.get(self.url("lecture_status")))
        # A refusal that renders a whole page keeps the banner too.
        self.client.post(self.url("results_again"))
        refused = self.client.post(self.url("quiz_answer"), {"question": first.id})  # nothing chosen
        self.assertContains(refused, BANNER, status_code=400)

    def test_a_private_lecture_has_no_banner(self):
        user = make_user("a@example.com")
        self.client.login(email="a@example.com", password=STRONG_PASSWORD)
        lecture = Lecture.objects.create(user=user, title="Mine", status=Lecture.READY)
        self.assertNotContains(self.client.get(reverse("lecture_summary", args=[lecture.id])), BANNER)

    def test_demo_pages_are_not_kept_by_the_browser(self):
        for name in ("lecture_summary", "quiz_choice", "lecture_results"):
            self.assertEqual(self.client.get(self.url(name))["Cache-Control"], "no-store", name)

    def test_example_text_is_escaped(self):
        nasty = '<script>alert("x")</script>'
        SummaryPart.objects.filter(lecture=self.example).update(heading=nasty, text=nasty)
        KeyTerm.objects.filter(summary_part__lecture=self.example).update(term=nasty, explanation=nasty)
        Question.objects.filter(quiz__lecture=self.example).update(text=nasty)
        for name in ("lecture_summary", "quiz_choice"):
            page = self.client.get(self.url(name)).content.decode()
            self.assertNotIn("<script>alert", page, name)
            self.assertIn("&lt;script&gt;alert", page, name)
        for question in self.questions():
            self.client.post(self.url("quiz_skip"), {"question": question.id})
        page = self.client.get(self.url("lecture_results")).content.decode()
        self.assertNotIn("<script>alert", page)
        self.assertIn("&lt;script&gt;alert", page)


class SessionProgressTests(ExampleTestCase):
    def assert_no_rows(self):
        for model in (Attempt, Answer, AiCallLog, UploadLog, RateLimitState):
            self.assertEqual(model.objects.count(), 0, model.__name__)

    def test_demo_progress_stored_in_session_only(self):
        self.finish_quiz(wrong={2})
        self.assertIn("demo_progress", self.client.session)
        results = self.client.get(self.url("lecture_results"))
        self.assertContains(results, "<strong>2 of 3</strong>")
        self.assertContains(results, "Read this part again: Dirty hands")
        self.assert_no_rows()

    def test_get_writes_no_progress(self):
        for name in ("lecture_summary", "quiz_choice", "lecture_results"):
            self.client.get(self.url(name))
        self.assertNotIn("demo_progress", self.client.session)

    def test_skip_start_again_and_past_attempts(self):
        for question in self.questions():
            self.client.post(self.url("quiz_skip"), {"question": question.id})
        self.assertContains(self.client.get(self.url("lecture_results")), "<strong>0 of 3</strong>")
        self.assertRedirects(self.client.get(self.url("quiz_choice")), self.url("lecture_results"))
        self.assertRedirects(self.client.post(self.url("results_again")), self.url("quiz_choice"))
        self.assertContains(self.client.get(self.url("quiz_choice")), "Question 1 of 3")
        self.finish_quiz()
        results = self.client.get(self.url("lecture_results"))
        self.assertContains(results, "<strong>3 of 3</strong>")
        self.assertEqual([row["correct"] for row in results.context["past"]], [3, 0])
        self.assert_no_rows()

    def test_an_answer_is_written_once(self):
        first = self.questions()[0]
        self.answer(first, right=False)
        response = self.answer(first, right=True)
        self.assertContains(response, services.MSG_ALREADY_ANSWERED, status_code=400)
        self.assertContains(self.client.get(self.url("quiz_choice")), "Not correct yet.")

    def test_two_visitors_do_not_share_progress(self):
        first = self.questions()[0]
        self.answer(first)
        self.move_on(first)
        other = self.client_class()
        self.assertContains(other.get(self.url("quiz_choice")), "Question 1 of 3")
        self.assertContains(self.client.get(self.url("quiz_choice")), "Question 2 of 3")

    def test_a_logged_in_student_also_gets_session_progress(self):
        make_user("a@example.com")
        self.client.login(email="a@example.com", password=STRONG_PASSWORD)
        self.finish_quiz()
        self.assertContains(self.client.get(self.url("lecture_results")), "<strong>3 of 3</strong>")
        self.assert_no_rows()


class ReadOnlyAndNoAiTests(ExampleTestCase):
    WRITES = ("lecture_retry", "quiz_start", "quiz_retry")

    def snapshot(self):
        return (
            list(Lecture.objects.filter(is_example=True).values()),
            list(Quiz.objects.filter(lecture=self.example).values()),
            list(Question.objects.filter(quiz__lecture=self.example).values()),
            list(SummaryPart.objects.filter(lecture=self.example).values()),
        )

    def test_fr2_example_is_public_but_read_only(self):
        make_user("a@example.com")
        before = self.snapshot()
        for who in ("anonymous", "user"):
            if who == "user":
                self.client.login(email="a@example.com", password=STRONG_PASSWORD)
            for name in self.WRITES:
                for method in (self.client.get, self.client.post):
                    with self.subTest(who=who, name=name, method=method.__name__):
                        self.assertEqual(method(self.url(name)).status_code, 404)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(jobs.queued_arguments(), [])
        for user in (AnonymousUser(), make_user("b@example.com")):
            with self.assertRaises(Http404):
                services.get_lecture_for_write(user, self.example.id)

    @override_settings(GEMINI_API_KEY=KEY, GEMINI_KEY_PRESENT=True)
    def test_ad10_example_lecture_never_calls_ai_client(self):
        """With a real-looking key: every address of the example, then both jobs forced onto it."""
        user = make_user("a@example.com")

        def refuse(*args, **kwargs):
            raise AssertionError("the AI was called for the example")

        for name in ("call", "replay", "generate_summary", "generate_questions", "_attempt"):
            patcher = mock.patch.object(ai_client, name, refuse)
            patcher.start()
            self.addCleanup(patcher.stop)
        first = self.questions()[0]
        routes = [fill_in(route, self.example.id) for _, route in all_routes()]
        with self.captureOnCommitCallbacks(execute=True):
            for logged_in in (False, True):
                if logged_in:
                    self.client.login(email="a@example.com", password=STRONG_PASSWORD)
                for url, has_params in routes:
                    if has_params:
                        self.client.get(url)
                        self.client.post(url, {"question": first.id, "choice": "A"})
        self.assertEqual(jobs.queued_arguments(), [])

        # Even a job that somebody queued by hand finds nothing to claim.
        quiz = Quiz.objects.get(lecture=self.example)
        Lecture.objects.filter(pk=self.example.pk).update(status=Lecture.PROCESSING)
        Quiz.objects.filter(pk=quiz.pk).update(status=Quiz.MAKING)
        jobs.run_job(jobs.SUMMARY, self.example.id)
        jobs.run_job(jobs.QUIZ, quiz.id)
        self.assertEqual(Lecture.objects.get(pk=self.example.pk).claimed_by, "")
        self.assertEqual(Quiz.objects.get(pk=quiz.pk).claimed_by, "")
        self.assertEqual(AiCallLog.objects.for_user(user).count(), 0)
        self.assertEqual((AiCallLog.objects.count(), RateLimitState.objects.count()), (0, 0))

    def test_fr2_nothing_else_opens_for_a_visitor_or_another_user(self):
        """Every address with a lecture id, for a private lecture that has a quiz and results; plus a
        missing id, a too large id and the upload and list pages."""
        owner = make_user("owner@example.com")
        with override_settings(GEMINI_API_KEY=KEY, GEMINI_KEY_PRESENT=True):
            lecture, _ = make_ready_quiz(owner)
        Lecture.objects.filter(pk=lecture.pk).update(title="Quantum Cheese Lecture")
        secrets = ("Quantum Cheese", "quantum cheese", "Question number", "Clean hands")
        make_user("other@example.com")
        ids = (lecture.id, lecture.id + 1000, 10**30)
        routes = [route for _, route in all_routes() if "<int:lecture_id>" in route]
        self.assertTrue(any("quiz" in r for r in routes) and any("results" in r for r in routes))

        for lecture_id in ids:
            for route in routes:
                url, _ = fill_in(route, lecture_id)
                for method in (self.client.get, self.client.post):
                    with self.subTest(who="anonymous", url=url, method=method.__name__):
                        response = method(url)
                        self.assertEqual(response.status_code, 302)
                        self.assertTrue(response["Location"].startswith(settings.LOGIN_URL))
        for url in (reverse("upload"), reverse("lectures")):
            for method in (self.client.get, self.client.post):
                self.assertTrue(method(url)["Location"].startswith(settings.LOGIN_URL))

        self.client.login(email="other@example.com", password=STRONG_PASSWORD)
        for lecture_id in ids:
            for route in routes:
                url, _ = fill_in(route, lecture_id)
                for method in (self.client.get, self.client.post):
                    with self.subTest(who="other user", url=url, method=method.__name__):
                        response = method(url)
                        self.assertEqual(response.status_code, 404)
                        for secret in secrets:
                            self.assertNotIn(secret, response.content.decode())
        for url in (reverse("upload"), reverse("lectures")):
            page = self.client.get(url).content.decode()
            for secret in secrets:
                self.assertNotIn(secret, page)

    def test_a_question_of_a_private_quiz_cannot_be_answered_through_the_example(self):
        owner = make_user("owner@example.com")
        with override_settings(GEMINI_API_KEY=KEY, GEMINI_KEY_PRESENT=True):
            _, quiz = make_ready_quiz(owner)
        private = Question.objects.filter(quiz=quiz).first()
        response = self.client.post(self.url("quiz_answer"), {"question": private.id, "choice": "A"})
        self.assertEqual(response.status_code, 404)
        missing = self.client.post(self.url("quiz_answer"), {"question": private.id + 1000, "choice": "A"})
        self.assertEqual(mask_tokens(response.content.decode()), mask_tokens(missing.content.decode()))


class KeylessUploadTests(ExampleTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user("a@example.com")
        self.client.login(email="a@example.com", password=STRONG_PASSWORD)

    def test_fr23_upload_without_key_shows_needs_key_message(self):
        self.assertContains(self.client.get(reverse("upload")), NEEDS_KEY)
        services.acknowledge_notice(self.user)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("upload"), {"pdf": upload_file(pdf_bytes([GOOD_LINE, GOOD_LINE]))})
        self.assertContains(response, NEEDS_KEY, status_code=400)
        self.assertEqual((Lecture.objects.for_user(self.user).count(), UploadLog.objects.count()), (0, 0))
        self.assertEqual(jobs.queued_arguments(), [])

    @override_settings(GEMINI_API_KEY=KEY, GEMINI_KEY_PRESENT=True, UPLOADS_PER_DAY=1)
    def test_the_demo_uses_no_upload_or_ai_budget(self):
        self.finish_quiz()
        services.acknowledge_notice(self.user)
        self.assertEqual(services.uploads_left_today(self.user), 1)
        self.assertTrue(services.ai_budget_left(self.user))
        self.assertNotContains(self.client.get(reverse("upload")), NEEDS_KEY)
        response = self.client.post(reverse("upload"), {"pdf": upload_file(pdf_bytes([GOOD_LINE, GOOD_LINE]))})
        self.assertEqual(response.status_code, 302)  # a real upload with a key still works


class LoadExampleTests(ExampleTestCase):
    def test_ad10_load_example_is_idempotent(self):
        before = (self.example.id, list(Question.objects.values()))
        call_command("load_example", stdout=mock.MagicMock())
        call_command("load_example", stdout=mock.MagicMock())
        self.assertEqual(Lecture.objects.filter(is_example=True).count(), 1)
        self.assertEqual((Lecture.objects.get(is_example=True).id, list(Question.objects.values())), before)
        self.assertEqual((SummaryPart.objects.count(), KeyTerm.objects.count(), Quiz.objects.count()), (2, 1, 1))

    def test_a_changed_file_replaces_the_example(self):
        changed = copy.deepcopy(FIXTURE)
        changed["questions"][0]["question"] = "A new question?"
        self.write(changed)
        self.assertEqual(load_example(self.path), "replaced")
        self.assertEqual(Lecture.objects.filter(is_example=True).count(), 1)
        self.assertEqual(self.questions_text()[0], "A new question?")

    def test_a_visitor_mid_quiz_is_not_stuck_after_the_example_is_replaced(self):
        first = self.questions()[0]
        self.answer(first)
        self.move_on(first)  # an open attempt in the session
        changed = copy.deepcopy(FIXTURE)
        changed["title"] = "Fixture, new version"
        self.write(changed)
        load_example(self.path)
        self.example = Lecture.objects.get(is_example=True)
        first = self.questions()[0]
        self.answer(first)
        self.assertContains(self.client.get(self.url("quiz_choice")), "Correct.")
        self.move_on(first)
        self.assertContains(self.client.get(self.url("quiz_choice")), "Question 2 of 3")

    def test_loading_never_deletes_an_owned_lecture_marked_as_example(self):
        owner = make_user("a@example.com")
        mine = Lecture.objects.create(user=owner, is_example=True, title="Mine", status=Lecture.READY)
        changed = copy.deepcopy(FIXTURE)
        changed["title"] = "Fixture, new version"
        self.write(changed)
        self.assertEqual(load_example(self.path), "replaced")
        self.assertTrue(Lecture.objects.filter(pk=mine.pk).exists())
        self.assertEqual(Lecture.objects.examples().count(), 1)

    def questions_text(self):
        return list(Question.objects.order_by("order").values_list("text", flat=True))

    def test_a_broken_file_fails_and_keeps_the_old_example(self):
        before = self.questions_text()
        for change in (
            lambda d: d["questions"][0].update(correct="E"),
            lambda d: d["questions"][0].update(part=9),
            lambda d: d["summary"][0].update(text="See https://example.com"),
            lambda d: d["summary"][0].update(slides=[4]),
            lambda d: d["provenance"].update(reviewer=""),
            lambda d: d.pop("questions"),
        ):
            broken = copy.deepcopy(FIXTURE)
            change(broken)
            self.write(broken)
            with self.assertRaises(CommandError):
                call_command("load_example", stdout=mock.MagicMock())
        self.path.write_text("not json", encoding="utf-8")
        with self.assertRaises(ExampleDataError):
            load_example(self.path)
        self.assertEqual(self.questions_text(), before)

    def test_the_correct_key_follows_its_text_through_the_shuffle(self):
        for stored, source in zip(self.questions(), FIXTURE["questions"]):
            texts = {o["key"]: o["text"] for o in stored.options}
            wanted = source["options"]["ABCD".index(source["correct"])]
            self.assertEqual(texts[stored.correct], wanted)
            self.assertEqual(sorted(texts.values()), sorted(source["options"]))

    def test_run_py_loads_the_example_before_it_starts(self):
        with mock.patch.object(run.subprocess, "run", return_value=mock.Mock(returncode=0)) as ran, \
             mock.patch.object(run, "port_in_use", return_value=False), \
             mock.patch.object(run, "bind_children_to_this_process"), \
             mock.patch.object(run.signal, "signal"), \
             mock.patch.object(run.subprocess, "Popen", side_effect=KeyboardInterrupt):
            run.serve(port=1)
        commands = [c.args[0][-1] for c in ran.call_args_list]
        self.assertEqual(commands, ["migrate", "createcachetable", "load_example", "reap_stale"])


class ExampleFileTests(SimpleTestCase):
    """The committed data file itself: reviewed content of the builder's own deck, with provenance."""

    def setUp(self):
        self.path = Path(settings.EXAMPLE_LECTURE_FILE)
        self.text = self.path.read_text(encoding="utf-8")
        self.data = json.loads(self.text)

    def test_it_passes_the_checks_and_its_key_terms_are_in_the_deck(self):
        read_example(self.path)
        pages = extract_pages(BASE_DIR / "evaluation" / "testset" / "test-lecture-1.pdf")
        self.assertEqual(self.data["slide_count"], len(pages))
        validate_summary({"language": self.data["language"], "parts": self.data["summary"]}, pages)
        self.assertEqual(len(self.data["questions"]), 10)

    def test_the_correct_text_survives_the_shuffle(self):
        stored = read_example(self.path)["questions"]
        for after, before in zip(stored, self.data["questions"]):
            texts = {o["key"]: o["text"] for o in after["options"]}
            self.assertEqual(texts[after["correct"]], before["options"]["ABCD".index(before["correct"])])

    def test_every_edit_is_recorded_and_matches_the_content(self):
        self.assertTrue(self.data["edits"])
        content = json.dumps([self.data["summary"], self.data["questions"]])
        for edit in self.data["edits"]:
            self.assertTrue(all(edit[k] for k in ("where", "original", "corrected", "slides", "reason")), edit["where"])
            if "whole question" not in edit["where"]:
                self.assertIn(json.dumps(edit["corrected"])[1:-1], content, edit["where"])

    def test_provenance_and_no_personal_details(self):
        self.assertEqual(self.data["provenance"]["reviewer"], "registered nurse")
        lowered = self.text.lower()
        for word in ("augustina", "ajemba", "hpr", "@", "tester"):
            self.assertNotIn(word, lowered)


# Runs in a new Python with a new database, no .env file and no key, with the AI and the network blocked.
_FRESH_CLONE_WALK = """
import os, socket
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
import django
django.setup()

def refuse(*args, **kwargs):
    raise AssertionError("the demo used the AI or the network")

socket.socket.connect = socket.socket.connect_ex = refuse
socket.getaddrinfo = socket.create_connection = refuse
from core import ai_client
for name in ("_genai_transport", "call", "replay", "generate_summary", "generate_questions"):
    setattr(ai_client, name, refuse)

from django.conf import settings
from django.test import Client
from lectures.models import AiCallLog, Answer, Attempt, Lecture, Question, RateLimitState, UploadLog

assert settings.GEMINI_API_KEY == "" and not settings.GEMINI_KEY_PRESENT
client = Client(HTTP_HOST="localhost", raise_request_exception=True)
login = client.get("/accounts/login/").content.decode()
assert "Demo mode: no API key is set." in login and "Try the demo" in login

example = Lecture.objects.get()
base = f"/lectures/{example.id}/"
opened = client.get("/demo/", follow=True)
assert opened.redirect_chain == [(base + "summary/", 302)], opened.redirect_chain
assert "Demo mode: this is example data." in opened.content.decode()
questions = list(Question.objects.filter(quiz__lecture=example).order_by("order"))
for question in questions:
    assert client.get(base + "quiz/choice/").status_code == 200
    client.post(base + "quiz/choice/answer/", {"question": question.id, "choice": question.correct})
    client.post(base + "quiz/choice/next/", {"question": question.id})
results = client.get(base + "results/").content.decode()
assert f"<strong>{len(questions)} of {len(questions)}</strong>" in results
assert client.post(base + "results/again/").status_code == 302
assert client.post(base + "quiz/choice/skip/", {"question": questions[0].id}).status_code == 302
for model in (Attempt, Answer, AiCallLog, UploadLog, RateLimitState):
    assert model.objects.count() == 0, model.__name__
print("DEMO OK")
"""


class FreshCloneTests(SimpleTestCase):
    def test_fr23_app_starts_without_key(self):
        """SM-9: the steps of run.py on an empty database, then the whole demo."""
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        env = {
            **os.environ,
            "DATABASE_FILE": str(Path(folder) / "fresh.sqlite3"),
            "RECALL_ENV_FILE": str(Path(folder) / "no-env-file"),
        }
        for name in ("GEMINI_API_KEY", "RECALL_ENV", "SECRET_KEY", "ALLOWED_HOSTS"):
            env.pop(name, None)

        def step(*args):
            return subprocess.run([sys.executable, *args], cwd=BASE_DIR, env=env, capture_output=True, text=True)

        for command in (["migrate", "-v", "0"], ["createcachetable"], ["load_example"], ["load_example"]):
            done = step("manage.py", *command)
            self.assertEqual(done.returncode, 0, done.stderr)
        walked = step("-c", _FRESH_CLONE_WALK)
        self.assertIn("DEMO OK", walked.stdout, walked.stderr[-3000:])

    def test_the_data_file_is_not_ignored_by_git(self):
        """A fresh clone must get it."""
        if shutil.which("git") is None:
            self.skipTest("git is not installed")
        done = subprocess.run(["git", "check-ignore", "-q", "example_lecture.json"], cwd=BASE_DIR)
        self.assertEqual(done.returncode, 1)
