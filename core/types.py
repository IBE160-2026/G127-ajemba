"""Shared shapes for the pure modules (AD-2.3, AD-21). Frozen dataclasses; no models, no network.

Story 4.1 added QuestionRecord, AnswerRecord, AttemptResult and ReviewEntry. Only multiple choice
exists in v1 (the fill-in and essay epics were dropped on 2026-11-25).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class SourceRef:
    """The sorted, de-duplicated slide numbers a part rests on: every number, never range ends."""

    slides: tuple

    @classmethod
    def from_numbers(cls, numbers, page_count):
        """Build a SourceRef, or raise ValueError when a number is not a whole slide in 1..page_count."""
        if not isinstance(numbers, (list, tuple)) or not numbers:
            raise ValueError("no slide numbers")
        for number in numbers:
            if isinstance(number, bool) or not isinstance(number, int) or not 1 <= number <= page_count:
                raise ValueError("slide number out of range")
        return cls(tuple(sorted(set(numbers))))

    def as_list(self):
        return list(self.slides)


KIND_MC = "mc"


@dataclass(frozen=True)
class QuestionRecord:
    """One quiz question as the pure modules see it. `correct` is the key of the right option."""

    id: int
    part_id: int
    part_source: SourceRef
    kind: str
    correct: str


@dataclass(frozen=True)
class AnswerRecord:
    """The student's answer to one question. `given=None` means the question was skipped."""

    question_id: int
    given: object


@dataclass(frozen=True)
class AttemptResult:
    """`correct` of `total` questions; `wrong_ids` are the wrong, skipped and unvisited ones, in quiz order."""

    correct: int
    total: int
    wrong_ids: tuple


@dataclass(frozen=True)
class ReviewEntry:
    """One Review List entry: a Summary Part, its Source Reference and the questions that were wrong."""

    part_id: int
    source: SourceRef
    question_ids: tuple
