"""No template syntax reaches a page (story 5.2, found by the fresh-clone check).

Django's `{# ... #}` comment works on one line only. A comment over two lines was printed on the Summary
and quiz pages. Two tests guard this: one reads the template files, one reads the rendered pages.
"""

import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase
from django.urls import reverse

from accounts.tests import STRONG_PASSWORD, make_user
from .models import Lecture
from .quiz_testing import make_ready_lecture
from .test_demo import ExampleTestCase

TEMPLATES = Path(settings.BASE_DIR) / "templates"
LEAKS = ("{#", "#}", "{%", "%}", "{{", "}}")


def leaks_in(content):
    """The template markers found in a page, with a little text around each, or an empty list."""
    found = []
    for marker in LEAKS:
        start = content.find(marker)
        if start != -1:
            found.append(f"{marker!r}: ...{content[max(0, start - 30):start + 60]!r}")
    return found


class TemplateSourceTests(SimpleTestCase):
    def test_no_hash_comment_runs_over_two_lines(self):
        files = sorted(TEMPLATES.rglob("*.html"))
        self.assertGreater(len(files), 10)
        for path in files:
            text = path.read_text(encoding="utf-8")
            for match in re.finditer(r"\{#(.*?)(?:#\}|$)", text, re.S):
                self.assertNotIn(
                    "\n", match.group(1),
                    f"{path.relative_to(TEMPLATES)}: a {{# #}} comment over several lines is shown on the page; "
                    "use {% comment %}",
                )


class RenderedPageTests(ExampleTestCase):
    def check(self, response, label):
        self.assertLess(response.status_code, 500, label)
        self.assertEqual(leaks_in(response.content.decode()), [], f"template text on the page: {label}")

    def test_demo_pages_in_every_state(self):
        self.check(self.client.get(reverse("home")), "home")
        self.check(self.client.get(reverse("login")), "login")
        self.check(self.client.get(reverse("register")), "register")
        self.check(self.client.get(reverse("demo"), follow=True), "demo")
        self.check(self.client.get(self.url("lecture_summary")), "summary")
        self.check(self.client.get(self.url("quiz_choice")), "quiz, first question")
        self.check(self.client.get(self.url("lecture_results")), "results, no attempt yet")
        first = self.questions()[0]
        self.check(self.answer(first, right=False), "quiz, answer not correct (fragment)")
        self.check(self.client.get(self.url("quiz_choice")), "quiz, after a wrong answer")
        self.check(self.move_on(first), "quiz, next question (fragment)")
        second = self.questions()[1]
        self.check(self.client.post(self.url("quiz_skip"), {"question": second.id}), "quiz, skipped (fragment)")
        self.finish_quiz(wrong=(1,))
        self.check(self.client.get(self.url("quiz_choice")), "quiz, finished")
        self.check(self.client.get(self.url("lecture_results")), "results with a score")
        self.check(self.client.get(reverse("lecture_results", args=[999999])), "404 page")

    def test_pages_of_a_logged_in_user(self):
        user = make_user("a@example.com")
        self.client.login(email="a@example.com", password=STRONG_PASSWORD)
        lecture = make_ready_lecture(user)
        self.check(self.client.get(reverse("lectures")), "my lectures")
        self.check(self.client.get(reverse("upload")), "upload with the notice")
        self.check(self.client.get(reverse("lecture_summary", args=[lecture.id])), "own summary")
        self.check(self.client.get(reverse("quiz_choice", args=[lecture.id])), "quiz not made yet")
        self.check(self.client.get(reverse("lecture_results", args=[lecture.id])), "own results")
        processing = Lecture.objects.create(user=user, title="Busy", status=Lecture.PROCESSING)
        self.check(self.client.get(reverse("lecture_detail", args=[processing.id])), "processing page")
        self.check(self.client.get(reverse("lecture_status", args=[processing.id])), "status fragment")
