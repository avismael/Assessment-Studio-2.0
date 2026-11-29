"""Guarded item statistics and reliability for assignment analytics.

Indicators always report their denominators. An indicator without a valid
denominator returns ``None`` with a machine-readable reason instead of a
number, so the UI never presents an invalid index.
"""

import math
from dataclasses import dataclass, field
from decimal import Decimal
from hashlib import sha256
from typing import Any

CORRECT_TYPES = frozenset(
    {
        "single_choice",
        "multiple_choice",
        "true_false",
        "short_answer",
        "numeric",
    }
)
CHOICE_TYPES = frozenset({"single_choice", "multiple_choice"})
DISCRIMINATION_MIN_N = 10
ALPHA_MIN_N = 20
ALPHA_MIN_K = 2
HARD_THRESHOLD = 0.35
RATE_DIGITS = 4
INDEX_DIGITS = 3

INSUFFICIENT_N = "insufficient_n"
NO_VARIANCE = "no_variance"
INSUFFICIENT_ITEMS = "insufficient_items"


@dataclass(frozen=True)
class ItemSpec:
    id: Any
    question_version_id: Any
    position: int
    type: str
    max_points: Decimal
    options: tuple[str, ...] = ()


@dataclass(frozen=True)
class ItemResult:
    answered: bool
    points: Decimal | None
    response: Any
    max_points: Decimal | None = None


@dataclass(frozen=True)
class AttemptRecord:
    id: Any
    student_id: Any
    attempt_no: int
    score: Decimal | None
    results: dict[Any, ItemResult] = field(default_factory=dict)


def _fraction(result: ItemResult, max_points: Decimal) -> float:
    if not result.answered or max_points <= 0:
        return 0.0
    points = result.points if result.points is not None else Decimal(0)
    return float(Decimal(points) / Decimal(max_points))


def variance(values: list[float]) -> float:
    if not values:
        return 0.0
    mean = sum(values) / len(values)
    return sum((value - mean) ** 2 for value in values) / len(values)


def correlation(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) != len(ys) or len(xs) < 2:
        return None
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    covariance = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True))
    spread_x = math.sqrt(sum((x - mean_x) ** 2 for x in xs))
    spread_y = math.sqrt(sum((y - mean_y) ** 2 for y in ys))
    if spread_x == 0 or spread_y == 0:
        return None
    return covariance / (spread_x * spread_y)


def _answered(attempts: list[AttemptRecord], item: ItemSpec) -> list[ItemResult]:
    results = []
    for attempt in attempts:
        result = attempt.results.get(item.question_version_id)
        if result is not None and result.answered:
            results.append(result)
    return results


def _distractors(
    item: ItemSpec, answered: list[ItemResult]
) -> list[dict[str, Any]] | None:
    if item.type not in CHOICE_TYPES or not item.options:
        return None
    counts = {option: 0 for option in item.options}
    for result in answered:
        response = result.response
        if not isinstance(response, dict):
            continue
        if item.type == "single_choice":
            selected = response.get("option_id")
            if isinstance(selected, str) and selected in counts:
                counts[selected] += 1
        else:
            selected = response.get("option_ids")
            if isinstance(selected, list):
                for option in set(selected):
                    if isinstance(option, str) and option in counts:
                        counts[option] += 1
    total = len(answered)
    return [
        {
            "option_id": option,
            "count": counts[option],
            "share": round(counts[option] / total, RATE_DIGITS) if total else 0.0,
        }
        for option in item.options
    ]


def _discrimination(
    items: list[ItemSpec], item: ItemSpec, attempts: list[AttemptRecord]
) -> tuple[float | None, str | None]:
    if len(items) < ALPHA_MIN_K:
        return None, INSUFFICIENT_ITEMS
    pairs: list[tuple[float, float]] = []
    for attempt in attempts:
        result = attempt.results.get(item.question_version_id)
        if result is None or not result.answered:
            continue
        fractions = [
            _fraction(attempt.results[spec.question_version_id], spec.max_points)
            for spec in items
            if attempt.results.get(spec.question_version_id) is not None
            and attempt.results[spec.question_version_id].answered
        ]
        if len(fractions) < 2:
            continue
        value = _fraction(result, item.max_points)
        total = sum(fractions) - value
        pairs.append((value, total / (len(fractions) - 1)))
    if len(pairs) < DISCRIMINATION_MIN_N:
        return None, INSUFFICIENT_N
    xs = [value for value, _ in pairs]
    corrected = [total for _, total in pairs]
    if variance(xs) <= 0 or variance(corrected) <= 0:
        return None, NO_VARIANCE
    value = correlation(xs, corrected)
    if value is None:
        return None, NO_VARIANCE
    return round(value, INDEX_DIGITS), None


def item_statistics(
    items: list[ItemSpec],
    item: ItemSpec,
    attempts: list[AttemptRecord],
) -> dict[str, Any]:
    answered = _answered(attempts, item)
    count = len(answered)
    partial = (
        round(
            sum(_fraction(result, item.max_points) for result in answered) / count,
            RATE_DIGITS,
        )
        if count
        else None
    )
    correct = None
    if count and item.type in CORRECT_TYPES:
        exact = sum(
            1
            for result in answered
            if result.points is not None
            and Decimal(result.points) == Decimal(item.max_points)
        )
        correct = round(exact / count, RATE_DIGITS)
    discrimination, reason = _discrimination(items, item, attempts)
    flags: list[str] = []
    if partial is not None and partial <= HARD_THRESHOLD:
        flags.append("hard")
    if discrimination is not None and discrimination < 0:
        flags.append("review")
    return {
        "item_id": item.id,
        "position": item.position,
        "type": item.type,
        "max_points": _points_text(item.max_points),
        "correct_rate": correct,
        "partial_rate": partial,
        "answered": count,
        "distractors": _distractors(item, answered),
        "difficulty": partial,
        "discrimination": discrimination,
        "flags": flags,
        "reason": reason,
    }


def reliability(items: list[ItemSpec], attempts: list[AttemptRecord]) -> dict[str, Any]:
    k = len(items)
    complete = [
        attempt
        for attempt in attempts
        if all(
            (result := attempt.results.get(item.question_version_id)) is not None
            and result.answered
            for item in items
        )
    ]
    n = len(complete)
    result = {"alpha": None, "k": k, "n": n, "reason": None}
    if k < ALPHA_MIN_K:
        result["reason"] = INSUFFICIENT_ITEMS
        return result
    if n < ALPHA_MIN_N:
        result["reason"] = INSUFFICIENT_N
        return result
    rows = [
        [
            _fraction(attempt.results[item.question_version_id], item.max_points)
            for item in items
        ]
        for attempt in complete
    ]
    totals = [sum(row) for row in rows]
    total_variance = variance(totals)
    if total_variance <= 0:
        result["reason"] = NO_VARIANCE
        return result
    item_variance = sum(variance([row[index] for row in rows]) for index in range(k))
    alpha = (k / (k - 1)) * (1 - item_variance / total_variance)
    result["alpha"] = round(alpha, RATE_DIGITS)
    return result


def selection_hash(item_ids: list[Any]) -> str:
    """Deterministic digest of the normalized, position-ordered item selection."""
    payload = ",".join(str(identifier) for identifier in item_ids)
    return sha256(payload.encode("utf-8")).hexdigest()


def _points_text(value: Decimal) -> str:
    return format(Decimal(value), ".2f")


def official_attempts(
    attempts: list[AttemptRecord], policy: str
) -> list[AttemptRecord]:
    """Select one official attempt per student without rewriting stored grades."""
    if policy == "selected":
        return attempts
    best: dict[Any, AttemptRecord] = {}
    for attempt in attempts:
        current = best.get(attempt.student_id)
        if current is None:
            best[attempt.student_id] = attempt
            continue
        if policy == "last":
            if (attempt.attempt_no, str(attempt.id)) > (
                current.attempt_no,
                str(current.id),
            ):
                best[attempt.student_id] = attempt
        else:
            score = attempt.score if attempt.score is not None else Decimal(-1)
            best_score = current.score if current.score is not None else Decimal(-1)
            if (score, attempt.attempt_no) > (best_score, current.attempt_no):
                best[attempt.student_id] = attempt
    return list(best.values())
