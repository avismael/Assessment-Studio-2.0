"""Validation rules for assessments, immutable versions and assignments."""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from secrets import choice
from typing import Any
from uuid import UUID

MAX_INSTRUCTIONS_LENGTH = 2000
BLUEPRINT_KEYS = frozenset({"instructions"})
FEEDBACK_KEYS = frozenset({"show_score", "show_keys"})
POLICY_KEYS = frozenset({"order", "feedback"})
ORDER_VALUES = ("fixed", "random")
FEEDBACK_VALUES = ("score", "none")
CODE_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
CODE_LENGTH = 8
MIN_DURATION_SECONDS = 60
MAX_DURATION_SECONDS = 86400
MIN_ATTEMPTS = 1
MAX_ATTEMPTS = 10


class InvalidExam(ValueError):
    """Raised when an assessment, version or assignment breaks its contract."""


def fail(message: str) -> None:
    raise InvalidExam(message)


def canonical_points(value: Any) -> Decimal:
    if isinstance(value, bool):
        fail("invalid points")
    if isinstance(value, str) and "e" in value.lower():
        fail("invalid points")
    try:
        points = Decimal(str(value))
    except InvalidOperation, ValueError:
        fail("invalid points")
    if not points.is_finite() or not 0 < points <= 100:
        fail("invalid points")
    if points.as_tuple().exponent < -2:
        fail("invalid points")
    return points.quantize(Decimal("0.01"))


def blueprint(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        fail("blueprint must be an object")
    if not set(value) <= BLUEPRINT_KEYS:
        fail("blueprint has unsupported keys")
    result: dict[str, Any] = {}
    if "instructions" in value:
        text = value["instructions"]
        if not isinstance(text, str):
            fail("invalid blueprint instructions")
        stripped = text.strip()
        if not 1 <= len(stripped) <= MAX_INSTRUCTIONS_LENGTH:
            fail("invalid blueprint instructions")
        result["instructions"] = stripped
    return result


def feedback_policy(value: Any) -> dict[str, bool]:
    if not isinstance(value, dict):
        fail("feedback policy must be an object")
    if "show_score" not in value or not set(value) <= FEEDBACK_KEYS:
        fail("invalid feedback policy")
    show_score = value["show_score"]
    show_keys = value.get("show_keys", False)
    if type(show_score) is not bool or type(show_keys) is not bool:
        fail("invalid feedback policy")
    return {"show_score": show_score, "show_keys": show_keys}


def assignment_policy(value: Any) -> dict[str, str]:
    if not isinstance(value, dict) or set(value) != POLICY_KEYS:
        fail("invalid assignment policy")
    order = value["order"]
    feedback = value["feedback"]
    if not isinstance(order, str) or order not in ORDER_VALUES:
        fail("invalid assignment order")
    if not isinstance(feedback, str) or feedback not in FEEDBACK_VALUES:
        fail("invalid assignment feedback")
    return {"order": order, "feedback": feedback}


def window(
    starts_at: Any, ends_at: Any, duration_seconds: Any
) -> tuple[datetime, datetime]:
    if not isinstance(starts_at, datetime) or not isinstance(ends_at, datetime):
        fail("invalid assignment window")
    if starts_at.tzinfo is None or ends_at.tzinfo is None:
        fail("assignment window must include a timezone")
    if isinstance(duration_seconds, bool) or not isinstance(duration_seconds, int):
        fail("invalid duration")
    if not MIN_DURATION_SECONDS <= duration_seconds <= MAX_DURATION_SECONDS:
        fail("invalid duration")
    start = starts_at.astimezone(timezone.utc)
    end = ends_at.astimezone(timezone.utc)
    if start >= end:
        fail("assignment window is empty")
    if duration_seconds > (end - start).total_seconds():
        fail("duration exceeds the assignment window")
    return start, end


def attempts(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        fail("invalid max attempts")
    if not MIN_ATTEMPTS <= value <= MAX_ATTEMPTS:
        fail("invalid max attempts")
    return value


def items(raw: list[Any], points: dict[UUID, Decimal]) -> list[dict[str, Any]]:
    if not raw:
        fail("at least one item is required")
    result: list[dict[str, Any]] = []
    questions: set[UUID] = set()
    positions: list[int] = []
    for entry in raw:
        question_version_id = entry["question_version_id"]
        position = entry["position"]
        if isinstance(position, bool) or not isinstance(position, int) or position < 0:
            fail("invalid item position")
        if question_version_id in questions:
            fail("duplicate question version")
        questions.add(question_version_id)
        max_points = canonical_points(entry["max_points"])
        available = points.get(question_version_id)
        if available is None:
            fail("question version not found in this institution")
        if max_points > available:
            fail("item points exceed the question version points")
        positions.append(position)
        result.append(
            {
                "question_version_id": question_version_id,
                "position": position,
                "max_points": max_points,
            }
        )
    if sorted(positions) != list(range(len(result))):
        fail("item positions must be contiguous from 0")
    return result


def assignment_code() -> str:
    return "".join(choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
