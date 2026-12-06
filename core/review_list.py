"""The Review List (AD-2.3, FR-19). Pure: no models, no request, no network.

The one entry function is `build_review_list`. It does not judge answers; it groups the wrong ones
that `scoring.score` found, one entry per Summary Part, in ascending part order.
"""

from .types import ReviewEntry


def build_review_list(questions, result):
    """Return a tuple of ReviewEntry for the wrong, skipped and unvisited questions in `result`.

    Raise ValueError when `result` does not fit `questions`: an unknown or repeated question id,
    or questions of one part that disagree about the part's Source Reference.
    """
    questions = list(questions)
    by_id = {}
    for question in questions:
        if question.id in by_id:
            raise ValueError(f"duplicate question id {question.id}")
        by_id[question.id] = question
    if len(set(result.wrong_ids)) != len(result.wrong_ids):
        raise ValueError("result repeats a question id")
    if result.total != len(questions):
        raise ValueError("result does not belong to these questions")

    grouped = {}
    for question_id in result.wrong_ids:
        if question_id not in by_id:
            raise ValueError(f"result names unknown question {question_id}")
        grouped.setdefault(by_id[question_id].part_id, []).append(by_id[question_id])
    for part_id, wrong in grouped.items():
        if len({q.part_source for q in wrong}) > 1:
            raise ValueError(f"questions of part {part_id} disagree about its Source Reference")
    return tuple(
        ReviewEntry(part_id, wrong[0].part_source, tuple(q.id for q in wrong))
        for part_id, wrong in sorted(grouped.items())
    )
