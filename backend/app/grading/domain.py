"""Exact objective grading, attempt totals and sanitized audit metadata."""

import csv
import io
import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

POINT_QUANTUM = Decimal("0.01")
SCORE_QUANTUM = Decimal("0.1")
MAX_SCORE = Decimal("10")
MAX_MANUAL_POINTS = Decimal("100")
ZERO = Decimal(0)
ONE = Decimal(1)

_PLAIN_DECIMAL = re.compile(r"[+-]?\d+(?:[.,]\d+)?")
_FRACTION = re.compile(r"([+-]?\d+(?:[.,]\d+)?)/([+-]?\d+(?:[.,]\d+)?)")

GRADE_SOURCES = ("objective", "manual")
GRADE_STATUSES = ("pending", "confirmed")

SENSITIVE_KEYS = frozenset(
    {
        "answer",
        "answers",
        "answer_key",
        "accepted",
        "correct",
        "digest",
        "nie",
        "order",
        "pairs",
        "password",
        "pin",
        "response",
        "secret",
        "token",
    }
)

CSV_HEADER = ("external_id", "first", "last", "status", "earned", "max", "score")
_FORMULA_PREFIXES = "=+-@"


class InvalidGrade(ValueError):
    """Raised when a grading command breaks the revision contract."""


def fail(message: str) -> None:
    raise InvalidGrade(message)


def _plain_decimal(value: str) -> Decimal | None:
    if _PLAIN_DECIMAL.fullmatch(value) is None:
        return None
    try:
        parsed = Decimal(value.replace(",", "."))
    except InvalidOperation:
        return None
    if not parsed.is_finite():
        return None
    return parsed


def parse_decimal(value: Any) -> Decimal | None:
    """Parse only plain dot/comma decimals or a simple a/b fraction."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    fraction = _FRACTION.fullmatch(text)
    if fraction is not None:
        numerator = _plain_decimal(fraction.group(1))
        denominator = _plain_decimal(fraction.group(2))
        if numerator is None or denominator is None or denominator == 0:
            return None
        result = numerator / denominator
    else:
        result = _plain_decimal(text)
    if result is None or not result.is_finite():
        return None
    return result


def normalize_text(value: str, case_sensitive: bool) -> str:
    text = unicodedata.normalize("NFC", value.strip())
    return text if case_sensitive else text.casefold()


def _single(answer_key: dict, response: Any) -> Decimal:
    if not isinstance(response, dict):
        return ZERO
    supplied = response.get("option_id")
    correct = answer_key.get("correct")
    if not isinstance(supplied, str) or not isinstance(correct, str):
        return ZERO
    return ONE if supplied == correct else ZERO


def _multiple(answer_key: dict, response: Any) -> Decimal:
    if not isinstance(response, dict):
        return ZERO
    supplied = response.get("option_ids")
    correct = answer_key.get("correct")
    if not isinstance(supplied, list) or not all(
        isinstance(item, str) for item in supplied
    ):
        return ZERO
    if not isinstance(correct, list) or not all(
        isinstance(item, str) for item in correct
    ):
        return ZERO
    return ONE if set(supplied) == set(correct) else ZERO


def _true_false(answer_key: dict, response: Any) -> Decimal:
    if not isinstance(response, dict):
        return ZERO
    supplied = response.get("value")
    correct = answer_key.get("correct")
    if type(supplied) is not bool or type(correct) is not bool:
        return ZERO
    return ONE if supplied == correct else ZERO


def _short_answer(answer_key: dict, response: Any) -> Decimal:
    if not isinstance(response, dict):
        return ZERO
    supplied = response.get("text")
    accepted = answer_key.get("accepted")
    case_sensitive = answer_key.get("case_sensitive")
    if (
        not isinstance(supplied, str)
        or not isinstance(accepted, list)
        or type(case_sensitive) is not bool
    ):
        return ZERO
    normalized = normalize_text(supplied, case_sensitive)
    for candidate in accepted:
        if isinstance(candidate, str) and (
            normalize_text(candidate, case_sensitive) == normalized
        ):
            return ONE
    return ZERO


def _numeric(answer_key: dict, response: Any) -> Decimal:
    if not isinstance(response, dict):
        return ZERO
    supplied = parse_decimal(response.get("value"))
    expected = parse_decimal(answer_key.get("value"))
    tolerance = parse_decimal(answer_key.get("tolerance"))
    if supplied is None or expected is None or tolerance is None or tolerance < 0:
        return ZERO
    return ONE if abs(supplied - expected) <= tolerance else ZERO


def _fill_blank(answer_key: dict, response: Any) -> Decimal:
    blanks = answer_key.get("blanks")
    case_sensitive = answer_key.get("case_sensitive")
    if (
        not isinstance(blanks, dict)
        or not blanks
        or type(case_sensitive) is not bool
        or not isinstance(response, dict)
    ):
        return ZERO
    supplied = response.get("blanks")
    if not isinstance(supplied, dict):
        return ZERO
    correct = 0
    for blank_id, accepted in blanks.items():
        if not isinstance(accepted, list):
            return ZERO
        value = supplied.get(blank_id)
        if not isinstance(value, str):
            continue
        normalized = normalize_text(value, case_sensitive)
        if any(
            isinstance(candidate, str)
            and normalize_text(candidate, case_sensitive) == normalized
            for candidate in accepted
        ):
            correct += 1
    return Decimal(correct) / Decimal(len(blanks))


def _matching(answer_key: dict, response: Any) -> Decimal:
    pairs = answer_key.get("pairs")
    if not isinstance(pairs, dict) or not pairs or not isinstance(response, dict):
        return ZERO
    supplied = response.get("pairs")
    if not isinstance(supplied, dict):
        return ZERO
    correct = sum(
        1
        for left, right in pairs.items()
        if isinstance(right, str) and supplied.get(left) == right
    )
    return min(Decimal(correct) / Decimal(len(pairs)), ONE)


def _ordering(answer_key: dict, response: Any) -> Decimal:
    expected = answer_key.get("order")
    if (
        not isinstance(expected, list)
        or not expected
        or not all(isinstance(item, str) for item in expected)
        or not isinstance(response, dict)
    ):
        return ZERO
    supplied = response.get("order")
    if not isinstance(supplied, list) or not all(
        isinstance(item, str) for item in supplied
    ):
        return ZERO
    correct = sum(
        1
        for position, identifier in enumerate(expected)
        if position < len(supplied) and supplied[position] == identifier
    )
    return min(Decimal(correct) / Decimal(len(expected)), ONE)


_RULES = {
    "single_choice": _single,
    "multiple_choice": _multiple,
    "true_false": _true_false,
    "short_answer": _short_answer,
    "numeric": _numeric,
    "fill_blank": _fill_blank,
    "matching": _matching,
    "ordering": _ordering,
}


def fraction(question_type: str, answer_key: Any, response: Any) -> Decimal:
    rule = _RULES.get(question_type)
    if rule is None or not isinstance(answer_key, dict) or response is None:
        return ZERO
    return rule(answer_key, response)


def points(
    question_type: str,
    answer_key: Any,
    response: Any,
    max_points: Decimal,
) -> Decimal:
    maximum = Decimal(max_points)
    earned = maximum * fraction(question_type, answer_key, response)
    earned = earned.quantize(POINT_QUANTUM, rounding=ROUND_HALF_UP)
    return max(ZERO, min(earned, maximum))


def attempt_score(earned: Decimal, max_points: Decimal) -> Decimal:
    maximum = Decimal(max_points)
    if maximum <= 0:
        return Decimal("0.0")
    score = (MAX_SCORE * Decimal(earned) / maximum).quantize(
        SCORE_QUANTUM, rounding=ROUND_HALF_UP
    )
    return max(Decimal("0.0"), score)


def manual_points(value: Any) -> Decimal:
    if isinstance(value, bool) or value is None:
        fail("invalid points")
    if isinstance(value, str) and "e" in value.lower():
        fail("invalid points")
    try:
        parsed = Decimal(str(value))
    except InvalidOperation, ValueError:
        fail("invalid points")
    if not parsed.is_finite() or not 0 <= parsed <= MAX_MANUAL_POINTS:
        fail("invalid points")
    if parsed.as_tuple().exponent < -2:
        fail("invalid points")
    return parsed.quantize(POINT_QUANTUM)


def manual_revision(
    status: Any, points_value: Any, max_points: Decimal
) -> tuple[str, Decimal | None]:
    if status not in GRADE_STATUSES:
        fail("invalid status")
    if status == "pending":
        if points_value is not None:
            fail("pending revisions cannot carry points")
        return status, None
    if points_value is None:
        fail("confirmed revisions require points")
    value = manual_points(points_value)
    if value > Decimal(max_points):
        fail("points exceed the item maximum")
    return status, value


def sanitize_metadata(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: sanitize_metadata(item)
            for key, item in value.items()
            if str(key).casefold() not in SENSITIVE_KEYS
        }
    if isinstance(value, list):
        return [sanitize_metadata(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def csv_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    if not text:
        return text
    first = text[0]
    if first in _FORMULA_PREFIXES or ord(first) < 32 or ord(first) == 127:
        return "'" + text
    return text


def _decimal_text(value: Any, places: int) -> str:
    if value is None:
        return ""
    return format(Decimal(value), f".{places}f")


def grades_csv(rows: list[Any]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow([csv_cell(cell) for cell in CSV_HEADER])
    for row in rows:
        status = "pending" if row.status == "under_review" else row.status
        writer.writerow(
            [
                csv_cell(row.external_id),
                csv_cell(row.first_name),
                csv_cell(row.last_name),
                csv_cell(status),
                csv_cell(_decimal_text(row.earned_points, 2)),
                csv_cell(_decimal_text(row.max_points, 2)),
                csv_cell(_decimal_text(row.score, 1)),
            ]
        )
    return buffer.getvalue()
