from decimal import Decimal, InvalidOperation
from re import compile as compile_pattern
from typing import Any

TYPES = (
    "single_choice",
    "multiple_choice",
    "true_false",
    "short_answer",
    "numeric",
    "fill_blank",
    "matching",
    "ordering",
)
BLOOMS = ("remember", "understand", "apply", "analyze", "evaluate", "create")
MAX_TAGS = 10
MAX_TAG_LENGTH = 32
MAX_TEXT_LENGTH = 500
MAX_STEM_LENGTH = 2000
MAX_ACCEPTED_LENGTH = 200

_DECIMAL = compile_pattern(r"-?\d+(?:\.\d+)?")
_PLACEHOLDER = compile_pattern(r"\{\{([^{}]*)\}\}")


class InvalidQuestion(ValueError):
    """Raised when authored content does not match the question contract."""


def fail(message: str) -> None:
    raise InvalidQuestion(message)


def validate(
    *,
    type: str,
    stem: str,
    body: Any,
    answer_key: Any,
    points: Any,
    bloom: str,
    difficulty: Any,
    tags: Any,
) -> None:
    if type not in TYPES:
        fail("invalid question type")
    _check_stem(stem)
    _check_points(points)
    if bloom not in BLOOMS:
        fail("invalid bloom level")
    if isinstance(difficulty, bool) or not isinstance(difficulty, int):
        fail("invalid difficulty")
    if not 1 <= difficulty <= 5:
        fail("invalid difficulty")
    _check_tags(tags)
    if not isinstance(body, dict) or not isinstance(answer_key, dict):
        fail("invalid question content")
    _VALIDATORS[type](stem, body, answer_key)


def _check_stem(stem: Any) -> None:
    if not isinstance(stem, str):
        fail("invalid stem")
    text = stem.strip()
    if not 1 <= len(text) <= MAX_STEM_LENGTH:
        fail("invalid stem")


def _check_points(points: Any) -> None:
    if not isinstance(points, Decimal) or not points.is_finite():
        fail("invalid points")
    if not 0 < points <= 100:
        fail("invalid points")
    if points.as_tuple().exponent < -2:
        fail("invalid points")


def _check_tags(tags: Any) -> None:
    if not isinstance(tags, list) or len(tags) > MAX_TAGS:
        fail("invalid tags")
    seen: set[str] = set()
    for tag in tags:
        if not isinstance(tag, str) or not 1 <= len(tag) <= MAX_TAG_LENGTH:
            fail("invalid tags")
        if tag in seen:
            fail("invalid tags")
        seen.add(tag)


def _check_id(value: Any) -> None:
    if not isinstance(value, str) or not 1 <= len(value) <= 32:
        fail("invalid identifier")


def _check_text(value: Any) -> None:
    if not isinstance(value, str) or not 1 <= len(value) <= MAX_TEXT_LENGTH:
        fail("invalid text")


def _check_keys(value: dict, expected: set[str]) -> None:
    if set(value) != expected:
        fail("invalid answer key")


def _unique_strings(value: Any, minimum: int, maximum: int, max_length: int) -> None:
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        fail("invalid accepted answers")
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str) or not 1 <= len(item) <= max_length:
            fail("invalid accepted answers")
        if item in seen:
            fail("invalid accepted answers")
        seen.add(item)


def _collection(value: Any, minimum: int, maximum: int) -> list[dict]:
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        fail("invalid question body")
    return value


def _identifiers(items: Any, minimum: int, maximum: int) -> set[str]:
    entries = _collection(items, minimum, maximum)
    identifiers: set[str] = set()
    for item in entries:
        if not isinstance(item, dict) or set(item) != {"id", "text"}:
            fail("invalid question body")
        _check_id(item["id"])
        _check_text(item["text"])
        if item["id"] in identifiers:
            fail("invalid question body")
        identifiers.add(item["id"])
    return identifiers


def _single_choice(_stem: Any, body: dict, answer_key: dict) -> None:
    if set(body) != {"options"}:
        fail("invalid question body")
    identifiers = _identifiers(body["options"], 2, 20)
    _check_keys(answer_key, {"correct"})
    correct = answer_key["correct"]
    if not isinstance(correct, str) or correct not in identifiers:
        fail("invalid answer key")


def _multiple_choice(_stem: Any, body: dict, answer_key: dict) -> None:
    if set(body) != {"options"}:
        fail("invalid question body")
    identifiers = _identifiers(body["options"], 2, 20)
    _check_keys(answer_key, {"correct"})
    correct = answer_key["correct"]
    if not isinstance(correct, list) or not 2 <= len(correct) <= 20:
        fail("invalid answer key")
    if any(not isinstance(item, str) for item in correct):
        fail("invalid answer key")
    if len(set(correct)) != len(correct) or not set(correct) <= identifiers:
        fail("invalid answer key")


def _true_false(_stem: Any, body: dict, answer_key: dict) -> None:
    if body:
        fail("invalid question body")
    _check_keys(answer_key, {"correct"})
    if not isinstance(answer_key["correct"], bool):
        fail("invalid answer key")


def _short_answer(_stem: Any, body: dict, answer_key: dict) -> None:
    if body:
        fail("invalid question body")
    _check_keys(answer_key, {"accepted", "case_sensitive"})
    _unique_strings(answer_key["accepted"], 1, 20, MAX_ACCEPTED_LENGTH)
    if not isinstance(answer_key["case_sensitive"], bool):
        fail("invalid answer key")


def _decimal_string(value: Any) -> Decimal:
    if not isinstance(value, str) or _DECIMAL.fullmatch(value) is None:
        fail("invalid decimal")
    try:
        parsed = Decimal(value)
    except InvalidOperation:
        fail("invalid decimal")
    if not parsed.is_finite():
        fail("invalid decimal")
    return parsed


def _numeric(_stem: Any, body: dict, answer_key: dict) -> None:
    if body:
        fail("invalid question body")
    _check_keys(answer_key, {"value", "tolerance"})
    _decimal_string(answer_key["value"])
    tolerance = _decimal_string(answer_key["tolerance"])
    if tolerance < 0:
        fail("invalid tolerance")


def _fill_blank(stem: Any, body: dict, answer_key: dict) -> None:
    if set(body) != {"blanks"}:
        fail("invalid question body")
    blanks = _collection(body["blanks"], 1, 10)
    identifiers: list[str] = []
    for blank in blanks:
        if not isinstance(blank, dict) or not {"id"} <= set(blank) <= {"id", "prompt"}:
            fail("invalid question body")
        _check_id(blank["id"])
        if "prompt" in blank:
            _check_text(blank["prompt"])
        identifiers.append(blank["id"])
    if len(set(identifiers)) != len(identifiers):
        fail("invalid question body")

    found = _PLACEHOLDER.findall(stem)
    if len(found) != len(identifiers):
        fail("invalid stem placeholders")
    if any(found.count(identifier) != 1 for identifier in identifiers):
        fail("invalid stem placeholders")
    leftover = _PLACEHOLDER.sub("", stem)
    if "{{" in leftover or "}}" in leftover:
        fail("invalid stem placeholders")

    _check_keys(answer_key, {"blanks", "case_sensitive"})
    answers = answer_key["blanks"]
    if not isinstance(answers, dict) or set(answers) != set(identifiers):
        fail("invalid answer key")
    for accepted in answers.values():
        _unique_strings(accepted, 1, 10, MAX_ACCEPTED_LENGTH)
    if not isinstance(answer_key["case_sensitive"], bool):
        fail("invalid answer key")


def _matching(_stem: Any, body: dict, answer_key: dict) -> None:
    if set(body) != {"left", "right"}:
        fail("invalid question body")
    left = _identifiers(body["left"], 2, 20)
    right = _identifiers(body["right"], 2, 20)
    _check_keys(answer_key, {"pairs"})
    pairs = answer_key["pairs"]
    if not isinstance(pairs, dict) or set(pairs) != left:
        fail("invalid answer key")
    values = list(pairs.values())
    if any(not isinstance(value, str) for value in values):
        fail("invalid answer key")
    if len(values) != len(right) or set(values) != right:
        fail("invalid answer key")


def _ordering(_stem: Any, body: dict, answer_key: dict) -> None:
    if set(body) != {"items"}:
        fail("invalid question body")
    identifiers = _identifiers(body["items"], 2, 20)
    _check_keys(answer_key, {"order"})
    order = answer_key["order"]
    if not isinstance(order, list) or any(not isinstance(item, str) for item in order):
        fail("invalid answer key")
    if len(order) != len(identifiers) or set(order) != identifiers:
        fail("invalid answer key")


_VALIDATORS = {
    "single_choice": _single_choice,
    "multiple_choice": _multiple_choice,
    "true_false": _true_false,
    "short_answer": _short_answer,
    "numeric": _numeric,
    "fill_blank": _fill_blank,
    "matching": _matching,
    "ordering": _ordering,
}
