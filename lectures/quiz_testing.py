"""Helpers for the quiz tests (story 4.2). Not a test file itself.

`QuizTestCase` is the base of every quiz test class: its setUp makes the provider transport raise, so no
test can reach the network whatever key the developer's own settings hold (rule 7). It sets a made-up key,
so the jobs take the fake provider's path also on a fresh clone with no `.env` (a class or method that
tests Demo Mode overrides it).
"""

import json
from unittest import mock

from django.test import TestCase, override_settings

from core import ai_client, jobs
from core.ai_client import RawAnswer

from .models import KeyTerm, Lecture, PageText, Question, Quiz, SummaryPart
from .test_processing import make_lecture

SECRET = "quantum cheese"  # appears only in lecture text: it must never reach a log, a queue row or an error
KEY = "fake-test-key-not-real-0123456789"
PAGES = [f"Hand rub is used on clean hands. {SECRET}", "Wash hands with soap when they are dirty.", "Dry hands well."]


@override_settings(GEMINI_API_KEY=KEY, GEMINI_KEY_PRESENT=True)
class QuizTestCase(TestCase):
    def setUp(self):
        super().setUp()

        def refuse(*args, **kwargs):
            raise AssertionError("a test tried a real provider call")

        patcher = mock.patch.object(ai_client, "_genai_transport", refuse)
        patcher.start()
        self.addCleanup(patcher.stop)


def make_ready_lecture(user, title="Hands"):
    """A Ready lecture with three pages and two Summary Parts (slides 1 and 2, and 2 and 3)."""
    lecture = make_lecture(user, title=title, status=Lecture.READY)
    PageText.objects.bulk_create([PageText(lecture=lecture, number=i, text=t) for i, t in enumerate(PAGES, 1)])
    one = SummaryPart.objects.create(lecture=lecture, order=1, heading="Clean hands", text=f"Use a hand rub. {SECRET}", source_refs=[1, 2])
    two = SummaryPart.objects.create(lecture=lecture, order=2, heading="Dirty hands", text="Wash with soap.", source_refs=[2, 3])
    KeyTerm.objects.create(summary_part=one, term="Hand rub", explanation="A rub for hands.")
    return lecture


def good_output(lecture, n=10):
    """A valid model answer for `lecture`: n questions over its parts, the first option is the right one."""
    part_ids = list(SummaryPart.objects.filter(lecture=lecture).order_by("order").values_list("pk", flat=True))
    return {"questions": [
        {"part_id": part_ids[i % len(part_ids)], "question": f"Question number {i + 1} about the lecture?",
         "options": [f"Right {i + 1}", f"Wrong {i + 1} one", f"Wrong {i + 1} two", f"Wrong {i + 1} three"], "correct": "A"}
        for i in range(n)
    ]}


def raw(data):
    return RawAnswer(text=data if isinstance(data, str) else json.dumps(data), input_tokens=10, output_tokens=5)


class FakeProvider:
    """Returns each queued answer in turn and records every prompt. An answer that is an Exception is raised."""

    def __init__(self, *answers, before=None):
        self.answers = list(answers)
        self.prompts = []
        self.before = before

    def __call__(self, model, prompt, schema, timeout):
        self.prompts.append(prompt)
        if self.before:
            self.before(len(self.prompts))
        item = self.answers.pop(0) if self.answers else raw("{}")
        if isinstance(item, Exception):
            raise item
        return item


def run_quiz_job(quiz, provider):
    """Run the quiz job as the worker does, with `provider` as the only way to the AI."""
    with mock.patch.object(ai_client, "_genai_transport", provider):
        jobs.run_job(jobs.QUIZ, quiz.id)
    return Quiz.objects.get(pk=quiz.pk)


def make_ready_quiz(user, lecture=None, rng=None):
    """A Ready quiz with 10 stored questions, made through the real service and job on a fake provider."""
    from . import services

    lecture = lecture or make_ready_lecture(user)
    quiz, started = services.start_quiz(user, lecture.id)
    assert started
    run_quiz_job(quiz, FakeProvider(raw(good_output(lecture))))
    return lecture, Quiz.objects.get(pk=quiz.pk)


def right_key(question):
    return question.correct


def wrong_key(question):
    return next(o["key"] for o in question.options if o["key"] != question.correct)


def ordered_questions(quiz):
    return list(Question.objects.filter(quiz=quiz).order_by("order"))
