"""The score (AD-2.3, FR-13). Pure: no models, no request, no network.

The one entry function is `score`. The denominator is the number of questions in the quiz, never
the number of answers. A skipped or unvisited question counts as wrong. This is the only place
that decides whether an answer is right.
"""

from .types import KIND_MC, AttemptResult


def score(questions, answers):
    """Return an AttemptResult. Raise ValueError on input that cannot be scored.

    `questions` and `answers` are lists or tuples (any iterable is read once into a list).
    """
    questions, answers = list(questions), list(answers)
    if not questions:
        raise ValueError("no questions")
    keys = {}
    for question in questions:
        if question.id in keys:
            raise ValueError(f"duplicate question id {question.id}")
        if question.kind != KIND_MC:
            raise ValueError(f"unsupported question kind {question.kind!r}")
        if not isinstance(question.correct, str) or not question.correct:
            raise ValueError(f"question {question.id} has no correct key")
        keys[question.id] = question.correct

    given = {}
    for answer in answers:
        if answer.question_id not in keys:
            raise ValueError(f"answer for unknown question {answer.question_id}")
        if answer.given is not None and not isinstance(answer.given, str):
            raise ValueError(f"answer to question {answer.question_id} is not text")
        if answer.question_id in given:
            raise ValueError(f"two answers to question {answer.question_id}")
        given[answer.question_id] = answer.given

    wrong_ids = tuple(
        question.id
        for question in questions
        if given.get(question.id) is None or given[question.id] != question.correct
    )
    return AttemptResult(len(questions) - len(wrong_ids), len(questions), wrong_ids)
