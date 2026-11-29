"""Sanitized AI requests, provider output validation and rubric caps."""

import unicodedata
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from app.questions import domain as question_domain

KINDS = ("generate_items", "suggest_grade")
STATUSES = ("queued", "running", "succeeded", "failed", "cancelled")
TERMINAL_STATUSES = frozenset({"succeeded", "failed", "cancelled"})
ERROR_CODES = (
    "provider_disabled",
    "timeout",
    "invalid_output",
    "invalid_suggestion",
    "invalid_request",
)
UNCERTAINTIES = ("low", "medium", "high")

MAX_TOPIC = 500
MAX_INSTRUCTIONS = 2000
MAX_OBJECTIVE = 300
MAX_INDICATOR = 300
MAX_LEVEL = 64
MAX_SUBJECT_LABEL = 160
MAX_LANGUAGE = 16
MAX_COUNT = 10
MAX_STEM = 2000
MAX_CRITERIA = 20
MAX_CRITERION_ID = 32
MAX_CRITERION_DESCRIPTION = 500
MAX_ANSWER = 4000
MAX_JUSTIFICATION = 2000

POINT_QUANTUM = Decimal("0.01")
ZERO = Decimal(0)
MAX_POINTS = Decimal("100")
DEFAULT_POINTS = "1.00"

CANDIDATE_KEYS = frozenset(
    {"type", "stem", "body", "answer_key", "points", "bloom", "difficulty", "tags"}
)
GENERATION_KEYS = frozenset(
    {
        "topic",
        "instructions",
        "objective",
        "indicator",
        "subject_id",
        "subject",
        "level",
        "bloom",
        "difficulty",
        "count",
        "types",
        "language",
        "points",
    }
)
GRADING_KEYS = frozenset({"stem", "criteria", "answer"})


class InvalidRequest(ValueError):
    """Raised when a job request exceeds the sanitized request contract."""


class InvalidOutput(ValueError):
    """Raised when provider output does not form a valid candidate."""


class InvalidSuggestion(ValueError):
    """Raised when a rubric suggestion exceeds or omits a rubric invariant."""


def clean_text(value: Any, maximum: int, *, minimum: int = 1) -> str:
    """Treat incoming text as data: drop control characters and cap length."""
    if not isinstance(value, str):
        raise InvalidRequest("invalid text")
    without_controls = "".join(
        " " if unicodedata.category(character) == "Cc" else character
        for character in value
    )
    text = " ".join(without_controls.split())
    if len(text) < minimum:
        raise InvalidRequest("invalid text")
    if len(text) > maximum:
        raise InvalidRequest("text too long")
    return text


def _optional_text(value: Any, maximum: int) -> str | None:
    if value is None:
        return None
    return clean_text(value, maximum)


def _curriculum_text(value: Any, maximum: int, field: str) -> str | None:
    """Objective and indicator are optional, single-line and control-free."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidRequest(f"invalid {field}")
    if any(unicodedata.category(character) == "Cc" for character in value):
        raise InvalidRequest(f"invalid {field}")
    text = " ".join(value.split())
    if len(text) < 1:
        raise InvalidRequest(f"invalid {field}")
    if len(text) > maximum:
        raise InvalidRequest(f"{field} too long")
    return text


def _strict_int(value: Any, minimum: int, maximum: int, message: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidRequest(message)
    if not minimum <= value <= maximum:
        raise InvalidRequest(message)
    return value


def decimal_value(
    value: Any,
    *,
    maximum: Decimal = MAX_POINTS,
    allow_zero: bool = False,
) -> Decimal:
    """Parse a plain decimal with at most two places, as the bank validator does."""
    if isinstance(value, bool) or value is None:
        raise InvalidRequest("invalid points")
    if isinstance(value, float):
        raise InvalidRequest("invalid points")
    if isinstance(value, str) and "e" in value.lower():
        raise InvalidRequest("invalid points")
    try:
        parsed = Decimal(str(value))
    except InvalidOperation, ValueError:
        raise InvalidRequest("invalid points") from None
    if not parsed.is_finite():
        raise InvalidRequest("invalid points")
    if parsed.as_tuple().exponent < -2:
        raise InvalidRequest("invalid points")
    if allow_zero:
        if not ZERO <= parsed <= maximum:
            raise InvalidRequest("invalid points")
    elif not ZERO < parsed <= maximum:
        raise InvalidRequest("invalid points")
    return parsed.quantize(POINT_QUANTUM)


def _canonical_points(value: Any) -> str:
    return format(decimal_value(value), ".2f")


def _uuid_text(value: Any) -> str:
    if not isinstance(value, str):
        raise InvalidRequest("invalid subject")
    try:
        return str(UUID(value))
    except ValueError:
        raise InvalidRequest("invalid subject") from None


def normalize_request(kind: str, raw: Any) -> dict[str, Any]:
    if kind not in KINDS:
        raise InvalidRequest("invalid job kind")
    if not isinstance(raw, dict):
        raise InvalidRequest("invalid request")
    if kind == "generate_items":
        return _generation_request(raw)
    return _grading_request(raw)


def _generation_request(raw: dict[str, Any]) -> dict[str, Any]:
    if set(raw) - GENERATION_KEYS:
        raise InvalidRequest("unexpected request field")
    if "topic" not in raw:
        raise InvalidRequest("missing topic")
    request: dict[str, Any] = {
        "topic": clean_text(raw["topic"], MAX_TOPIC),
        "instructions": _optional_text(raw.get("instructions"), MAX_INSTRUCTIONS),
        "objective": _curriculum_text(raw.get("objective"), MAX_OBJECTIVE, "objective"),
        "indicator": _curriculum_text(raw.get("indicator"), MAX_INDICATOR, "indicator"),
        "subject": _optional_text(raw.get("subject"), MAX_SUBJECT_LABEL),
        "level": _optional_text(raw.get("level"), MAX_LEVEL),
        "language": _optional_text(raw.get("language"), MAX_LANGUAGE) or "es-SV",
        "count": _strict_int(raw.get("count", 3), 1, MAX_COUNT, "invalid count"),
        "points": _canonical_points(raw.get("points", DEFAULT_POINTS)),
    }
    subject_id = raw.get("subject_id")
    request["subject_id"] = None if subject_id is None else _uuid_text(subject_id)
    bloom = raw.get("bloom")
    if bloom is not None:
        if bloom not in question_domain.BLOOMS:
            raise InvalidRequest("invalid bloom level")
        request["bloom"] = bloom
    difficulty = raw.get("difficulty")
    if difficulty is not None:
        request["difficulty"] = _strict_int(difficulty, 1, 5, "invalid difficulty")
    types = raw.get("types", ["single_choice"])
    if (
        not isinstance(types, list)
        or not 1 <= len(types) <= len(question_domain.TYPES)
        or any(question_type not in question_domain.TYPES for question_type in types)
    ):
        raise InvalidRequest("invalid question types")
    if len(set(types)) != len(types):
        raise InvalidRequest("invalid question types")
    request["types"] = list(types)
    return request


def _grading_request(raw: dict[str, Any]) -> dict[str, Any]:
    if set(raw) - GRADING_KEYS:
        raise InvalidRequest("unexpected request field")
    if "stem" not in raw or "criteria" not in raw or "answer" not in raw:
        raise InvalidRequest("missing grading field")
    criteria = raw["criteria"]
    if not isinstance(criteria, list) or not 1 <= len(criteria) <= MAX_CRITERIA:
        raise InvalidRequest("invalid criteria")
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in criteria:
        if not isinstance(item, dict) or set(item) != {
            "criterion_id",
            "description",
            "max_points",
        }:
            raise InvalidRequest("invalid criteria")
        criterion_id = clean_text(item["criterion_id"], MAX_CRITERION_ID)
        if criterion_id in seen:
            raise InvalidRequest("duplicate criterion")
        seen.add(criterion_id)
        normalized.append(
            {
                "criterion_id": criterion_id,
                "description": clean_text(
                    item["description"], MAX_CRITERION_DESCRIPTION
                ),
                "max_points": _canonical_points(item["max_points"]),
            }
        )
    return {
        "stem": clean_text(raw["stem"], MAX_STEM),
        "criteria": normalized,
        "answer": clean_text(raw["answer"], MAX_ANSWER, minimum=0),
    }


def candidate_content(payload: Any) -> dict[str, Any]:
    """Validate provider or teacher content through the question domain rules."""
    if not isinstance(payload, dict) or set(payload) != CANDIDATE_KEYS:
        raise InvalidOutput("invalid candidate payload")
    if isinstance(payload["points"], bool) or not isinstance(
        payload["points"], (str, int, Decimal)
    ):
        raise InvalidOutput("invalid points")
    try:
        points = decimal_value(payload["points"])
    except InvalidRequest:
        raise InvalidOutput("invalid points") from None
    try:
        question_domain.validate(
            type=payload["type"],
            stem=payload["stem"],
            body=payload["body"],
            answer_key=payload["answer_key"],
            points=points,
            bloom=payload["bloom"],
            difficulty=payload["difficulty"],
            tags=payload["tags"],
        )
    except question_domain.InvalidQuestion as error:
        raise InvalidOutput(str(error)) from None
    return {
        "type": payload["type"],
        "stem": payload["stem"].strip(),
        "body": payload["body"],
        "answer_key": payload["answer_key"],
        "points": format(points, ".2f"),
        "bloom": payload["bloom"],
        "difficulty": payload["difficulty"],
        "tags": list(payload["tags"]),
    }


def candidate_list(value: Any, expected: int) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise InvalidOutput("invalid candidate list")
    if len(value) != expected:
        raise InvalidOutput("unexpected candidate count")
    return [candidate_content(item) for item in value]


def _suggestion_points(value: Any) -> Decimal:
    try:
        return decimal_value(value, allow_zero=True)
    except InvalidRequest:
        raise InvalidSuggestion("invalid points") from None


def grading_result(suggestion: Any, criteria: list[dict[str, Any]]) -> dict[str, Any]:
    """Recompute totals and reject any suggestion outside the rubric contract."""
    if not isinstance(suggestion, dict):
        raise InvalidSuggestion("invalid suggestion")
    items = suggestion.get("criteria")
    if not isinstance(items, list) or len(items) != len(criteria):
        raise InvalidSuggestion("invalid suggestion")
    maxima = {
        criterion["criterion_id"]: Decimal(criterion["max_points"])
        for criterion in criteria
    }
    decided: dict[str, dict[str, Any]] = {}
    total = ZERO
    for item in items:
        if not isinstance(item, dict):
            raise InvalidSuggestion("invalid suggestion")
        criterion_id = item.get("criterion_id")
        if not isinstance(criterion_id, str) or criterion_id not in maxima:
            raise InvalidSuggestion("unknown criterion")
        if criterion_id in decided:
            raise InvalidSuggestion("duplicate criterion")
        points = _suggestion_points(item.get("points"))
        if points > maxima[criterion_id]:
            raise InvalidSuggestion("points exceed the criterion maximum")
        justification = item.get("justification")
        if not isinstance(justification, str):
            raise InvalidSuggestion("missing justification")
        justification = " ".join(justification.split())
        if not 1 <= len(justification) <= MAX_JUSTIFICATION:
            raise InvalidSuggestion("missing justification")
        uncertainty = item.get("uncertainty", "medium")
        if uncertainty not in UNCERTAINTIES:
            raise InvalidSuggestion("invalid uncertainty")
        decided[criterion_id] = {
            "criterion_id": criterion_id,
            "points": format(points, ".2f"),
            "justification": justification,
            "uncertainty": uncertainty,
        }
        total += points
    if set(decided) != set(maxima):
        raise InvalidSuggestion("missing criterion")
    total_max = sum(maxima.values(), ZERO).quantize(POINT_QUANTUM)
    total = total.quantize(POINT_QUANTUM)
    if total > total_max:
        raise InvalidSuggestion("total exceeds the rubric total")
    reported = suggestion.get("total_points")
    if reported is not None:
        try:
            if decimal_value(reported, allow_zero=True) > total_max:
                raise InvalidSuggestion("total exceeds the rubric total")
        except InvalidRequest:
            raise InvalidSuggestion("invalid total") from None
    return {
        "criteria": [decided[criterion["criterion_id"]] for criterion in criteria],
        "total_points": format(total, ".2f"),
        "total_max": format(total_max, ".2f"),
    }
