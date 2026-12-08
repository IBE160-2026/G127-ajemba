"""Checks for AI output (AD-4.4, AD-5). Pure: no models, no request, no network.

A failure carries a short reason code and at most a part number, never any text from the answer
or from the slides, so it is safe to log and to show (AD-15.2).
"""

from .text_utils import normalize_text
from .types import SourceRef

LANGUAGES = ("en", "nb")
MAX_PARTS = 30
MAX_TERMS_PER_PART = 12
MAX_HEADING = 300
MAX_TEXT = 4000
MAX_TERM = 200
MAX_EXPLANATION = 1000
# Real links, angle brackets and htmx attributes (user decision, 2026-11-25): the plain word "HTTP" is allowed,
# so a lecture about HTTP can work (AD-5.4 narrowed).
FORBIDDEN_FRAGMENTS = ("http://", "https://", "www.", "<", ">", "hx-")


class ValidationFailed(Exception):
    """The answer is not usable. `reason` is a short code; `str()` is the same code."""

    def __init__(self, reason, part=None):
        self.reason = reason
        self.part = part
        super().__init__(reason if part is None else f"{reason} (part {part})")


def _text(value, limit, reason, part):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValidationFailed(reason, part)
    lowered = value.lower()
    if any(fragment in lowered for fragment in FORBIDDEN_FRAGMENTS):
        raise ValidationFailed("forbidden_text", part)
    return value.strip()


def validate_summary(output, page_texts, check_terms=True):
    """Return the checked Summary as plain dicts, or raise ValidationFailed.

    `page_texts` is the extracted text of each slide in order, so its length is the page count.
    Result: {"language", "parts": [{"order", "heading", "text", "source_refs", "key_terms": [...]}]}.

    `check_terms=False` skips only the "key term appears in the slides" rule, for the Example Lecture data
    file, which holds no slide text. AI output is always checked with it.
    """
    page_count = len(page_texts)
    if not isinstance(output, dict) or set(output) != {"language", "parts"}:
        raise ValidationFailed("structure")
    if output["language"] not in LANGUAGES:
        raise ValidationFailed("language")
    parts = output["parts"]
    if not isinstance(parts, list) or not 1 <= len(parts) <= MAX_PARTS:
        raise ValidationFailed("structure")
    lecture_text = normalize_text(" ".join(page_texts))

    checked = []
    for number, part in enumerate(parts, start=1):
        if not isinstance(part, dict) or set(part) != {"heading", "text", "slides", "key_terms"}:
            raise ValidationFailed("structure", number)
        heading = _text(part["heading"], MAX_HEADING, "heading", number)
        text = _text(part["text"], MAX_TEXT, "text", number)
        try:
            refs = SourceRef.from_numbers(part["slides"], page_count)
        except ValueError:
            raise ValidationFailed("slides", number) from None
        terms = part["key_terms"]
        if not isinstance(terms, list) or len(terms) > MAX_TERMS_PER_PART:
            raise ValidationFailed("structure", number)
        checked_terms = []
        for term in terms:
            if not isinstance(term, dict) or set(term) != {"term", "explanation"}:
                raise ValidationFailed("structure", number)
            name = _text(term["term"], MAX_TERM, "term", number)
            explanation = _text(term["explanation"], MAX_EXPLANATION, "explanation", number)
            if check_terms and normalize_text(name) not in lecture_text:
                raise ValidationFailed("term_not_in_lecture", number)
            checked_terms.append({"term": name, "explanation": explanation})
        checked.append(
            {"order": number, "heading": heading, "text": text,
             "source_refs": refs.as_list(), "key_terms": checked_terms}
        )
    return {"language": output["language"], "parts": checked}


# --- Multiple choice questions (story 4.2, AD-5.9, FR-12) ---------------------------------------

OPTION_KEYS = ("A", "B", "C", "D")
MAX_QUESTION = 500
MAX_OPTION = 300


def validate_questions(output, parts, n):
    """Return the checked questions as plain dicts, or raise ValidationFailed.

    `parts` maps each real Summary Part id of this lecture to its slide numbers, so a question can only
    link to a part that exists, and its Source Reference is copied from that part (the model never
    writes slide numbers). `n` is the number of questions the quiz must have.
    Result: {"questions": [{"part_id", "text", "options": [{"key", "text"}x4], "correct", "source_refs"}]}.
    """
    if not isinstance(output, dict) or set(output) != {"questions"}:
        raise ValidationFailed("structure")
    questions = output["questions"]
    if not isinstance(questions, list) or len(questions) != n:
        raise ValidationFailed("count")

    checked, seen_questions = [], set()
    for number, question in enumerate(questions, start=1):
        if not isinstance(question, dict) or set(question) != {"part_id", "question", "options", "correct"}:
            raise ValidationFailed("structure", number)
        part_id = question["part_id"]
        if isinstance(part_id, bool) or not isinstance(part_id, int) or part_id not in parts:
            raise ValidationFailed("part_id", number)
        text = _text(question["question"], MAX_QUESTION, "question", number)
        if normalize_text(text) in seen_questions:
            raise ValidationFailed("duplicate_question", number)
        seen_questions.add(normalize_text(text))

        options = question["options"]
        if not isinstance(options, list) or len(options) != len(OPTION_KEYS):
            raise ValidationFailed("options", number)
        option_texts = [_text(option, MAX_OPTION, "option", number) for option in options]
        if len({normalize_text(option) for option in option_texts}) != len(option_texts):
            raise ValidationFailed("duplicate_option", number)

        correct = question["correct"]
        if not isinstance(correct, str) or correct not in OPTION_KEYS:
            raise ValidationFailed("correct", number)
        checked.append({
            "part_id": part_id,
            "text": text,
            "options": [{"key": key, "text": option} for key, option in zip(OPTION_KEYS, option_texts)],
            "correct": correct,
            "source_refs": sorted(set(parts[part_id])),
        })
    return {"questions": checked}


def shuffle_options(questions, rng):
    """Return the questions with their options in a new order, keys A to D given again in that order and
    `correct` still pointing at the same option text. `rng` has a `shuffle` method (a random.Random).

    Pure and meant to run once, when the questions are stored; the saved order is the only order.
    """
    shuffled = []
    for question in questions:
        correct_text = next(o["text"] for o in question["options"] if o["key"] == question["correct"])
        texts = [o["text"] for o in question["options"]]
        rng.shuffle(texts)
        options = [{"key": key, "text": text} for key, text in zip(OPTION_KEYS, texts)]
        correct = next(o["key"] for o in options if o["text"] == correct_text)
        shuffled.append({**question, "options": options, "correct": correct})
    return shuffled
