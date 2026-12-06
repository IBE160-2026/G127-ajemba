"""Story 4.2: guards for the rules the quiz must keep (rules 1, 6 and 7 of the milestone).

Rule 1: the score comes only from core.scoring. Rule 6: AI text is always escaped. Rule 7: every quiz test
class blocks real provider calls. Each guard is shown to fail on a deliberately broken example.
"""

import ast
import re
import tempfile
import textwrap
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from .quiz_testing import QuizTestCase

BASE_DIR = Path(settings.BASE_DIR)
APP_FOLDERS = ("lectures", "config", "accounts")
KEY_NAMES = {"correct", "correct_key"}


def app_files(root):
    """Application python files: not tests, not the test helper, not core (scoring lives there)."""
    for folder in APP_FOLDERS:
        for path in sorted((Path(root) / folder).rglob("*.py")):
            if path.name.startswith("test") or path.name == "quiz_testing.py" or "migrations" in path.parts:
                continue
            yield path


def _mentions_key(node):
    for part in ast.walk(node):
        if isinstance(part, ast.Attribute) and part.attr in KEY_NAMES:
            return True
        if isinstance(part, ast.Name) and part.id in KEY_NAMES:
            return True
        if isinstance(part, ast.Constant) and part.value in KEY_NAMES:
            return True
    return False


def find_inline_scoring(root):
    """Plain-text problems: an answer compared with the key, or right answers counted, outside core.scoring."""
    problems = []
    for path in app_files(root):
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
        name = path.relative_to(root).as_posix()
        for node in ast.walk(tree):
            if isinstance(node, ast.Compare) and _mentions_key(node):
                problems.append(f"{name}:{node.lineno} compares something with the answer key")
            if isinstance(node, ast.Call):
                segment = ast.get_source_segment(text, node) or ""
                callee = ast.get_source_segment(text, node.func) or ""
                if "is_correct" in segment and re.search(r"(^|\.)(count|sum|len|Count|Sum|Avg)$", callee):
                    problems.append(f"{name}:{node.lineno} counts right answers itself")
                if isinstance(node.func, ast.Name) and node.func.id in {"Count", "Sum", "Avg"} and "correct" in segment:
                    problems.append(f"{name}:{node.lineno} aggregates right answers itself")
    return sorted(set(problems))


def calls_in(path, names):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)} & set(names)


TEMPLATE_KEY_COMPARE = re.compile(r"\{%\s*(?:if|elif)[^%]*correct\w*[^%]*(?:==|!=)|\{%\s*(?:if|elif)[^%]*(?:==|!=)[^%]*correct\w*")


def find_template_scoring(root):
    """Templates may show a stored result; they may not compare an answer with the key or do sums on it."""
    problems = []
    for path in sorted((Path(root) / "templates").rglob("*.html")):
        text = path.read_text(encoding="utf-8")
        if TEMPLATE_KEY_COMPARE.search(text) or re.search(r"widthratio|\|add:[^%}]*correct", text):
            problems.append(f"{path.name} compares with the answer key or sums answers")
    return problems


class ScoringGuardTests(SimpleTestCase):
    def test_no_template_scores_either(self):
        self.assertEqual(find_template_scoring(BASE_DIR), [])
        with tempfile.TemporaryDirectory() as folder:
            templates = Path(folder) / "templates"
            templates.mkdir()
            (templates / "bad.html").write_text("{% if option.key == q.correct_key %}x{% endif %}", encoding="utf-8")
            (templates / "fine.html").write_text("{% if q.is_correct %}Correct.{% endif %}", encoding="utf-8")
            self.assertEqual(find_template_scoring(folder), ["bad.html compares with the answer key or sums answers"])

    def test_no_view_or_service_computes_a_score_itself(self):
        self.assertEqual(find_inline_scoring(BASE_DIR), [])

    def test_the_quiz_service_uses_score_and_build_review_list(self):
        services = BASE_DIR / "lectures" / "services.py"
        self.assertEqual(calls_in(services, {"score", "build_review_list"}), {"score", "build_review_list"})
        text = services.read_text(encoding="utf-8")
        self.assertIn("from core.scoring import score", text)
        self.assertIn("from core.review_list import build_review_list", text)

    def test_the_guard_fails_on_a_view_that_scores_itself(self):
        with tempfile.TemporaryDirectory() as folder:
            lectures = Path(folder) / "lectures"
            lectures.mkdir()
            (lectures / "views.py").write_text(textwrap.dedent("""
                def finish(attempt, questions):
                    right = sum(1 for a in attempt.answers if a.value == a.question.correct)
                    also = Answer.objects.filter(is_correct=True).count()
                    return Count("answers", filter=Q(answers__is_correct=True)), right, also
                """), encoding="utf-8")
            (lectures / "fine.py").write_text("def show(answer):\n    return answer.is_correct\n", encoding="utf-8")
            problems = "\n".join(find_inline_scoring(folder))
        self.assertIn("views.py:3 compares something with the answer key", problems)
        self.assertIn("views.py:4 counts right answers itself", problems)
        self.assertIn("views.py:5 aggregates right answers itself", problems)
        self.assertNotIn("fine.py", problems)


class EscapingGuardTests(SimpleTestCase):
    def test_no_template_marks_ai_text_safe(self):
        for path in sorted((BASE_DIR / "templates").rglob("*.html")):
            text = path.read_text(encoding="utf-8")
            with self.subTest(template=path.name):
                self.assertNotRegex(text, r"\|\s*safe\b")
                self.assertNotIn("autoescape off", text)
                self.assertNotIn("{% autoescape", text)

    def test_no_app_code_marks_text_safe_or_renders_markdown(self):
        for path in app_files(BASE_DIR):
            text = path.read_text(encoding="utf-8")
            with self.subTest(file=path.name):
                self.assertNotRegex(text, r"mark_safe|SafeString|format_html_join|import markdown|\bmarkdown\(")


def unguarded_classes(source):
    """Names of test classes in `source` that do not block the real provider (rule 7)."""
    bad = []
    for node in ast.parse(source).body:
        if not isinstance(node, ast.ClassDef):
            continue
        bases = {ast.get_source_segment(source, b) for b in node.bases}
        if bases & {"QuizTestCase", "ScreenBase", "ResultsBase"}:
            continue
        setup = next((n for n in node.body if isinstance(n, ast.FunctionDef) and n.name == "setUp"), None)
        if setup is None or "no_real_calls" not in (ast.get_source_segment(source, setup) or ""):
            bad.append(node.name)
    return bad


class NoRealCallsGuardTests(SimpleTestCase):
    def test_every_quiz_test_class_blocks_real_calls(self):
        files = sorted((BASE_DIR / "lectures").glob("test_quiz_*.py")) + [BASE_DIR / "lectures" / "test_results.py"]
        self.assertGreaterEqual(len(files), 4)
        core_source = (BASE_DIR / "core" / "test_validation.py").read_text(encoding="utf-8")
        for name in ("QuestionValidatorTests", "ShuffleOptionsTests", "QuestionsPromptTests"):
            self.assertRegex(core_source, rf"class {name}\(NoRealCallsMixin, ")
        for path in files:
            source = path.read_text(encoding="utf-8")
            allowed = {"ScoringGuardTests", "EscapingGuardTests", "NoRealCallsGuardTests"} if path.name.endswith("guards.py") else set()
            with self.subTest(file=path.name):
                self.assertEqual([c for c in unguarded_classes(source) if c not in allowed], [])

    def test_the_guard_finds_a_class_that_does_not_block(self):
        source = textwrap.dedent("""
            class Good(QuizTestCase):
                pass
            class GoodToo(ResultsBase):
                pass
            class AlsoGood(TestCase):
                def setUp(self):
                    no_real_calls(self)
            class Bad(TestCase):
                def setUp(self):
                    pass
            class AlsoBad(TestCase):
                pass
            """)
        self.assertEqual(unguarded_classes(source), ["Bad", "AlsoBad"])


class BaseClassBlocksTests(QuizTestCase):
    def test_the_base_class_really_blocks_the_provider(self):
        from core import ai_client

        with self.assertRaises(AssertionError):
            ai_client._genai_transport("model", "prompt", None, 1)
