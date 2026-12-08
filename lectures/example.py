"""The Example Lecture (Demo Mode): read the reviewed data file and store it (AD-10.1, AD-10.8).

This is the only writer of example rows. It never calls the AI. The data file is checked with the same
rules as AI output before anything is written, so a broken edit leaves the stored example as it was.
"""

import json
import random

from django.db import transaction
from django.utils import timezone

from core.validation import ValidationFailed, shuffle_options, validate_questions, validate_summary

from .models import KeyTerm, Lecture, Question, Quiz, SummaryPart

REQUIRED_PROVENANCE = ("source", "author", "summary_run", "questions_run", "reviewer", "review_date", "review_notes")
REQUIRED_RUN = ("date", "model", "prompt_version")


class ExampleDataError(Exception):
    """The data file is missing something or breaks a rule. The message names what, never lecture text."""


def read_example(path):
    """Return the checked example as plain data, or raise ExampleDataError."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ExampleDataError(f"Cannot read {path.name}: {type(error).__name__}.") from None
    try:
        return _checked(data)
    except ValidationFailed as failed:
        raise ExampleDataError(f"{path.name} is not valid: {failed}.") from None
    except (KeyError, TypeError, AttributeError) as error:
        raise ExampleDataError(f"{path.name} is not valid: {type(error).__name__} {error}.") from None


def _checked(data):
    provenance = data["provenance"]
    for name in REQUIRED_PROVENANCE:
        if not provenance[name]:
            raise ExampleDataError(f"The provenance has no {name}.")
    for run in ("summary_run", "questions_run"):
        for name in REQUIRED_RUN:
            if not provenance[run][name]:
                raise ExampleDataError(f"The provenance {run} has no {name}.")
    key, title = data["example_key"], data["title"]
    if not key or not title:
        raise ExampleDataError("The file needs an example_key and a title.")
    # The slide text is not part of the data file, so key terms are not looked up here; a test does that
    # against the deck itself.
    summary = validate_summary(
        {"language": data["language"], "parts": data["summary"]}, [""] * data["slide_count"], check_terms=False
    )
    parts = {part["order"]: part["source_refs"] for part in summary["parts"]}
    questions = validate_questions(
        {"questions": [
            {"part_id": q["part"], "question": q["question"], "options": q["options"], "correct": q["correct"]}
            for q in data["questions"]
        ]},
        parts,
        len(data["questions"]),
    )["questions"]
    if not questions:
        raise ExampleDataError("The file has no questions.")
    return {
        "key": key,
        "title": title,
        "language": summary["language"],
        "summary_with": _generated_with(provenance["summary_run"], "summary"),
        "questions_with": _generated_with(provenance["questions_run"], "questions"),
        "parts": summary["parts"],
        # Shuffled as usual when stored. Seeded with the example key, so every computer and every reload
        # gets the same order and an unchanged file is recognised as unchanged.
        "questions": shuffle_options(questions, random.Random(key)),
    }


def _generated_with(run, label):
    return f"{run['model']}, {label} prompt v{run['prompt_version']}, reviewed"[:100]


def _stored(lecture):
    """The stored example in the same shape as `read_example`, to see whether anything changed."""
    quiz = lecture.quizzes.filter(type=Quiz.MC).first()
    parts = [
        {
            "order": part.order, "heading": part.heading, "text": part.text, "source_refs": part.source_refs,
            "key_terms": [{"term": t.term, "explanation": t.explanation} for t in part.key_terms.all()],
        }
        for part in lecture.summary_parts.all()
    ]
    questions = [
        {"part_id": q.summary_part.order, "text": q.text, "options": q.options, "correct": q.correct,
         "source_refs": q.source_refs}
        for q in (quiz.questions.select_related("summary_part") if quiz else [])
    ]
    return {
        "key": lecture.example_key,
        "title": lecture.title,
        "language": lecture.language,
        "summary_with": lecture.generated_with,
        "questions_with": quiz.generated_with if quiz else "",
        "parts": parts,
        "questions": questions,
    }


def load_example(path):
    """Make the database hold exactly the example of `path`. Returns "loaded", "unchanged" or "replaced".

    One transaction (the database starts it IMMEDIATE, AD-24), so two runs at once cannot make two
    examples. Nobody's progress is lost: attempts on the example live in browser sessions only.
    """
    data = read_example(path)
    with transaction.atomic():
        old = list(Lecture.objects.examples())  # ownerless only: a user's lecture is never deleted here
        if len(old) == 1 and old[0].status == Lecture.READY and _stored(old[0]) == data:
            return "unchanged"
        for lecture in old:
            lecture.delete()
        _create(data)
    return "replaced" if old else "loaded"


def _create(data):
    lecture = Lecture.objects.create(
        user=None, is_example=True, example_key=data["key"], title=data["title"], language=data["language"],
        status=Lecture.READY, status_changed_at=timezone.now(), generated_with=data["summary_with"],
    )
    parts = {}
    for part in data["parts"]:
        row = SummaryPart.objects.create(
            lecture=lecture, order=part["order"], heading=part["heading"], text=part["text"],
            source_refs=part["source_refs"],
        )
        parts[part["order"]] = row
        for term in part["key_terms"]:
            KeyTerm.objects.create(summary_part=row, term=term["term"], explanation=term["explanation"])
    quiz = Quiz.objects.create(lecture=lecture, type=Quiz.MC, status=Quiz.READY, generated_with=data["questions_with"])
    for number, question in enumerate(data["questions"], start=1):
        Question.objects.create(
            quiz=quiz, summary_part=parts[question["part_id"]], order=number, text=question["text"],
            options=question["options"], correct=question["correct"], source_refs=question["source_refs"],
        )
