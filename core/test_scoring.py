"""Tests for scoring.py and review_list.py (story 4.1; FR-13, FR-19, SM-3, SM-6, AD-2).

The rules are written once as `check_*` functions. The real modules must pass them, and a copy
of each module with one rule broken on purpose must fail them. That shows the checks can fail.
"""

import ast
import tempfile
import types
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from . import review_list, scoring
from .tests import find_import_violations, project_python_files
from .types import KIND_MC, AnswerRecord, AttemptResult, QuestionRecord, ReviewEntry, SourceRef

BASE_DIR = Path(settings.BASE_DIR)


def question(qid, part=1, correct="A", kind=KIND_MC, slides=None):
    ref = SourceRef(tuple(slides or (part,)))
    return QuestionRecord(qid, part, ref, kind, correct)


def quiz(count, parts=None):
    """`count` questions whose right answer is always "A"; `parts` gives each one's part id."""
    parts = parts or [1] * count
    return [question(i + 1, parts[i]) for i in range(count)]


def answer(qid, given="A"):
    return AnswerRecord(qid, given)


def _raises(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def _equal(actual, expected, what):
    if actual != expected:
        raise AssertionError(f"{what}: got {actual!r}, expected {expected!r}")


# ---- the rules, as checks any implementation can be run against ----

def check_seven_of_ten(score):
    qs = quiz(10)
    answers = [answer(i, "A" if i <= 7 else "B") for i in range(1, 11)]
    result = score(qs, answers)
    _equal((result.correct, result.total), (7, 10), "seven of ten")


def check_denominator_is_questions(score):
    qs = quiz(10)
    result = score(qs, [answer(1), answer(2), answer(3)])
    _equal((result.correct, result.total), (3, 10), "denominator")


def check_skipped_and_unvisited_are_wrong(score):
    qs = quiz(10)
    answers = [answer(1), answer(2), answer(3), answer(4, None), answer(5, None)]
    result = score(qs, answers)
    _equal((result.correct, result.total), (3, 10), "skipped and unvisited")
    _equal(result.wrong_ids, (4, 5, 6, 7, 8, 9, 10), "wrong ids in quiz order")


def check_bad_input_raises(score):
    _raises(score, [], [])
    _raises(score, [question(1), question(1)], [])
    _raises(score, [question(1, kind="essay")], [])
    _raises(score, quiz(2), [answer(99)])
    _raises(score, quiz(2), [answer(1), answer(1, "B")])
    _raises(score, [question(1, correct="")], [])
    _raises(score, [question(1, correct=None)], [])
    _raises(score, quiz(2), [answer(1, 3)])


def check_review_groups_by_part(build):
    qs = quiz(4, parts=[2, 1, 2, 3])  # the first wrong question is in part 2, but part 1 comes first
    result = AttemptResult(1, 4, (1, 2, 3))
    entries = build(qs, result)
    _equal(
        entries,
        (
            ReviewEntry(1, SourceRef((1,)), (2,)),
            ReviewEntry(2, SourceRef((2,)), (1, 3)),
        ),
        "one entry per part, in part order",
    )


def check_review_bad_input_raises(build):
    qs = quiz(3, parts=[1, 1, 2])
    _raises(build, qs + [question(1)], AttemptResult(0, 4, (1,)))  # repeated question id
    _raises(build, qs, AttemptResult(1, 3, (1, 1)))  # repeated wrong id
    _raises(build, qs, AttemptResult(2, 3, (9,)))  # unknown question
    _raises(build, qs, AttemptResult(0, 10, (1,)))  # result of another quiz
    mixed = [question(1, part=1, slides=(1,)), question(2, part=1, slides=(2,))]
    _raises(build, mixed, AttemptResult(0, 2, (1, 2)))  # one part, two Source References


def check_review_empty_when_nothing_wrong(build):
    _equal(build(quiz(3), AttemptResult(3, 3, ())), (), "empty list")


def check_review_uses_part_source(build):
    qs = [question(1, part=5, slides=(3, 4, 9))]
    entries = build(qs, AttemptResult(0, 1, (1,)))
    _equal(entries[0].source, SourceRef((3, 4, 9)), "part source")


SCORE_CHECKS = (
    check_seven_of_ten,
    check_denominator_is_questions,
    check_skipped_and_unvisited_are_wrong,
    check_bad_input_raises,
)
REVIEW_CHECKS = (check_review_groups_by_part, check_review_bad_input_raises, check_review_empty_when_nothing_wrong, check_review_uses_part_source)


def load_mutant(module, old, new):
    """Return a copy of `module` with the one piece of source `old` replaced by `new`."""
    source = Path(module.__file__).read_text(encoding="utf-8")
    if source.count(old) != 1:
        raise AssertionError(f"mutation target not found exactly once in {module.__name__}: {old!r}")
    mutant = types.ModuleType(module.__name__ + "_mutant")
    mutant.__package__ = module.__package__
    exec(compile(source.replace(old, new), module.__file__, "exec"), mutant.__dict__)
    return mutant


class ScoringTests(SimpleTestCase):
    def test_sm3_score_seven_of_ten(self):
        check_seven_of_ten(scoring.score)
        result = scoring.score(quiz(10), [answer(i, "A" if i <= 7 else "C") for i in range(1, 11)])
        self.assertEqual(result, AttemptResult(7, 10, (8, 9, 10)))

    def test_fr13_denominator_is_number_of_questions(self):
        check_denominator_is_questions(scoring.score)

    def test_fr13_skipped_and_unvisited_count_as_wrong(self):
        check_skipped_and_unvisited_are_wrong(scoring.score)

    def test_fr13_bad_input_raises(self):
        check_bad_input_raises(scoring.score)

    def test_all_right_and_all_wrong(self):
        self.assertEqual(scoring.score(quiz(2), [answer(1), answer(2)]), AttemptResult(2, 2, ()))
        self.assertEqual(scoring.score(quiz(2), []), AttemptResult(0, 2, (1, 2)))

    def test_generators_are_read_once(self):
        self.assertEqual(scoring.score((q for q in quiz(2)), (a for a in [answer(1)])).wrong_ids, (2,))

    def test_answers_may_come_in_any_order(self):
        self.assertEqual(scoring.score(quiz(3), [answer(3), answer(1), answer(2, "B")]).wrong_ids, (2,))

    def test_dataclasses_are_frozen(self):
        for item in (scoring.score(quiz(1), []), question(1), answer(1), ReviewEntry(1, SourceRef((1,)), (1,))):
            with self.assertRaises(AttributeError):
                item.__setattr__(next(iter(item.__dataclass_fields__)), 0)


class ReviewListTests(SimpleTestCase):
    def test_sm6_review_list_one_entry_per_summary_part(self):
        check_review_groups_by_part(review_list.build_review_list)
        check_review_uses_part_source(review_list.build_review_list)

    def test_fr19_skipped_question_creates_entry(self):
        qs = quiz(3, parts=[1, 2, 3])
        result = scoring.score(qs, [answer(1), answer(2, None)])  # 2 skipped, 3 never visited
        entries = review_list.build_review_list(qs, result)
        self.assertEqual([e.part_id for e in entries], [2, 3])

    def test_fr19_no_wrong_answers_gives_empty_list(self):
        check_review_empty_when_nothing_wrong(review_list.build_review_list)
        qs = quiz(2)
        self.assertEqual(review_list.build_review_list(qs, scoring.score(qs, [answer(1), answer(2)])), ())

    def test_review_list_bad_input_raises(self):
        check_review_bad_input_raises(review_list.build_review_list)

    def test_several_wrong_answers_in_one_part_give_one_entry(self):
        qs = quiz(5, parts=[1, 1, 1, 2, 2])
        result = scoring.score(qs, [answer(1, "B"), answer(2, None), answer(4)])  # 3 and 5 never visited
        entries = review_list.build_review_list(qs, result)
        self.assertEqual([(e.part_id, e.question_ids) for e in entries], [(1, (1, 2, 3)), (2, (5,))])


class MutationTests(SimpleTestCase):
    """Break one rule on purpose; the checks for that rule must then fail."""

    def assertMutantFails(self, module, old, new, entry, checks):
        mutant = load_mutant(module, old, new)
        function = getattr(mutant, entry)
        failed = []
        for check in checks:
            try:
                check(function)
            except Exception:  # a crash in the broken copy also counts as noticed
                failed.append(check.__name__)
        self.assertTrue(failed, f"no check noticed the broken rule: {new!r}")
        return failed

    def test_the_real_modules_pass_every_check(self):
        for check in SCORE_CHECKS:
            check(scoring.score)
        for check in REVIEW_CHECKS:
            check(review_list.build_review_list)

    def test_mutant_denominator_is_number_of_answers(self):
        failed = self.assertMutantFails(
            scoring, "len(questions) - len(wrong_ids), len(questions)",
            "len(questions) - len(wrong_ids), len(answers)", "score", SCORE_CHECKS)
        self.assertIn("check_denominator_is_questions", failed)

    def test_mutant_skipped_and_unvisited_count_as_right(self):
        failed = self.assertMutantFails(
            scoring, "given.get(question.id) is None or given[question.id] != question.correct",
            "given.get(question.id, question.correct) != question.correct", "score", SCORE_CHECKS)
        self.assertIn("check_skipped_and_unvisited_are_wrong", failed)

    def test_mutant_skipped_alone_counts_as_right(self):
        failed = self.assertMutantFails(
            scoring, "given.get(question.id) is None or given[question.id] != question.correct",
            "question.id not in given or given[question.id] not in (None, question.correct) and False",
            "score", SCORE_CHECKS)  # skipped (None) is no longer wrong; unvisited still is
        self.assertIn("check_skipped_and_unvisited_are_wrong", failed)

    def test_mutant_wrong_answer_counts_as_right(self):
        failed = self.assertMutantFails(
            scoring, "given[question.id] != question.correct", "given[question.id] is None", "score", SCORE_CHECKS)
        self.assertIn("check_seven_of_ten", failed)

    def test_mutant_duplicate_answers_accepted(self):
        failed = self.assertMutantFails(
            scoring, 'if answer.question_id in given:\n            raise ValueError(f"two answers to question {answer.question_id}")',
            "pass", "score", SCORE_CHECKS)
        self.assertIn("check_bad_input_raises", failed)

    def test_mutant_empty_quiz_accepted(self):
        failed = self.assertMutantFails(scoring, "if not questions:\n        raise ValueError",
                                        "if False:\n        raise ValueError", "score", SCORE_CHECKS)
        self.assertIn("check_bad_input_raises", failed)

    def test_mutant_one_entry_per_question(self):
        failed = self.assertMutantFails(
            review_list, "grouped.setdefault(by_id[question_id].part_id, [])", "grouped.setdefault(question_id, [])",
            "build_review_list", REVIEW_CHECKS)
        self.assertIn("check_review_groups_by_part", failed)

    def test_mutant_entries_not_in_part_order(self):
        failed = self.assertMutantFails(
            review_list, "sorted(grouped.items())", "grouped.items()", "build_review_list", REVIEW_CHECKS)
        self.assertIn("check_review_groups_by_part", failed)

    def test_mutant_lists_right_answers_too(self):
        failed = self.assertMutantFails(
            review_list, "for question_id in result.wrong_ids:", "for question_id in by_id:",
            "build_review_list", REVIEW_CHECKS)
        self.assertIn("check_review_empty_when_nothing_wrong", failed)

    def test_mutant_part_with_two_sources_accepted(self):
        failed = self.assertMutantFails(
            review_list, "if len({q.part_source for q in wrong}) > 1:", "if False:",
            "build_review_list", REVIEW_CHECKS)
        self.assertIn("check_review_bad_input_raises", failed)

    def test_mutant_repeated_wrong_id_accepted(self):
        failed = self.assertMutantFails(
            review_list, "if len(set(result.wrong_ids)) != len(result.wrong_ids):", "if False:",
            "build_review_list", REVIEW_CHECKS)
        self.assertIn("check_review_bad_input_raises", failed)

    def test_mutation_that_does_not_apply_is_reported(self):
        with self.assertRaises(AssertionError):
            load_mutant(scoring, "this text is not in the module", "x")


class PureModuleTests(SimpleTestCase):
    def test_ad2_pure_modules_have_no_forbidden_imports(self):
        self.assertEqual(find_import_violations(BASE_DIR), [])
        for name in ("scoring.py", "review_list.py", "types.py"):
            self.assertTrue((BASE_DIR / "core" / name).exists(), name)

    def test_ad2_import_check_catches_broken_scoring_and_review_list(self):
        with tempfile.TemporaryDirectory() as folder:
            core = Path(folder) / "core"
            core.mkdir()
            (core / "__init__.py").write_text("", encoding="utf-8")
            (core / "types.py").write_text("", encoding="utf-8")
            (core / "scoring.py").write_text("from .models import Answer\nimport requests\n", encoding="utf-8")
            (core / "review_list.py").write_text(
                "from lectures.models import SummaryPart\nimport google.genai\nfrom .types import ReviewEntry\n",
                encoding="utf-8")
            text = "\n".join(find_import_violations(folder))
        self.assertIn("core/scoring.py (pure module) imports models", text)
        self.assertIn("core/scoring.py (pure module) imports requests", text)
        self.assertIn("core/review_list.py (pure module) imports lectures.models", text)
        self.assertIn("core/review_list.py (pure module) imports google.genai", text)
        self.assertNotIn("imports .types", text)

    def test_ad2_only_the_pure_modules_define_the_entry_functions(self):
        owners = {"score": "core/scoring.py", "build_review_list": "core/review_list.py"}
        for path in project_python_files(BASE_DIR):
            relative = path.relative_to(BASE_DIR).as_posix()
            if path.name.startswith("test") or relative.startswith("evaluation/"):
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in owners:
                    self.assertEqual(relative, owners[node.name], f"{relative} defines {node.name}")

    def test_the_modules_only_accept_multiple_choice(self):
        self.assertEqual(KIND_MC, "mc")
        _raises(scoring.score, [question(1, kind="fill")], [])
