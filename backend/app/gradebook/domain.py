"""Policy, entry and weighted-total rules for the gradebook.

Weights are percentages that must sum to 100. Confirmed entries are the only
ones used for the weighted grade; pending and absent stay distinct states and
become zero only when the published policy declares it.
"""

import csv
import io
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from app.grading.domain import csv_cell

POINT_QUANTUM = Decimal("0.01")
MAX_POINTS = Decimal("1000")
MAX_WEIGHT = Decimal("100")
STATUSES = ("absent", "pending", "confirmed")
SOURCES = ("evaluation", "manual", "recovery")
PRECEDENCES = ("original", "recovery")
CATEGORY_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
CSV_HEADER = (
    "external_id",
    "first",
    "last",
    "period",
    "category",
    "label",
    "points",
    "max",
    "status",
    "weighted",
)


class InvalidPolicy(ValueError):
    """Raised when a policy breaks the versioned weight contract."""


class InvalidEntry(ValueError):
    """Raised when a gradebook entry breaks its contract."""


def fail_policy(message: str) -> None:
    raise InvalidPolicy(message)


def fail_entry(message: str) -> None:
    raise InvalidEntry(message)


def _decimal(value: Any, *, maximum: Decimal, allow_zero: bool) -> Decimal:
    if isinstance(value, bool) or value is None:
        fail_entry("invalid points")
    if isinstance(value, str) and "e" in value.lower():
        fail_entry("invalid points")
    try:
        parsed = Decimal(str(value))
    except InvalidOperation, ValueError:
        fail_entry("invalid points")
    if not parsed.is_finite() or parsed < 0 or parsed > maximum:
        fail_entry("invalid points")
    if parsed == 0 and not allow_zero:
        fail_entry("invalid points")
    if parsed.as_tuple().exponent < -2:
        fail_entry("invalid points")
    return parsed.quantize(POINT_QUANTUM)


def period_label(value: Any) -> str:
    if not isinstance(value, str):
        fail_policy("invalid period")
    text = value.strip()
    if not 1 <= len(text) <= 64:
        fail_policy("invalid period")
    return text


def category(value: Any) -> str:
    if not isinstance(value, str):
        fail_entry("invalid category")
    text = value.strip()
    if CATEGORY_PATTERN.fullmatch(text) is None:
        fail_entry("invalid category")
    return text


def weights(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= 32:
        fail_policy("invalid weights")
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    total = Decimal(0)
    for entry in raw:
        if not isinstance(entry, dict) or set(entry) != {"category", "weight"}:
            fail_policy("invalid weights")
        name = entry["category"]
        if not isinstance(name, str):
            fail_policy("invalid weights")
        name = name.strip()
        if CATEGORY_PATTERN.fullmatch(name) is None or name in seen:
            fail_policy("invalid weights")
        seen.add(name)
        value = entry["weight"]
        if isinstance(value, bool) or value is None:
            fail_policy("invalid weights")
        try:
            weight = Decimal(str(value))
        except InvalidOperation, ValueError:
            fail_policy("invalid weights")
        if not weight.is_finite() or not 0 < weight <= MAX_WEIGHT:
            fail_policy("invalid weights")
        if weight.as_tuple().exponent < -2:
            fail_policy("invalid weights")
        weight = weight.quantize(POINT_QUANTUM)
        total += weight
        result.append({"category": name, "weight": float(weight)})
    if total != Decimal(100):
        fail_policy("weights must sum to 100")
    return result


def precedence(value: Any) -> str:
    if not isinstance(value, str) or value not in PRECEDENCES:
        fail_policy("invalid recovery precedence")
    return value


@dataclass(frozen=True)
class EntryRecord:
    id: Any
    policy_id: Any
    student_id: Any
    period_label: str
    category: str
    source: str
    assignment_id: Any
    attempt_id: Any
    label: str
    points: Decimal | None
    max_points: Decimal
    status: str
    supersedes_id: Any
    created_at: datetime
    external_id: str = ""
    first_name: str = ""
    last_name: str = ""


def entry_fields(
    data: dict[str, Any],
) -> tuple[Decimal | None, Decimal, str, str, str]:
    status = data.get("status")
    source = data.get("source")
    if status not in STATUSES:
        fail_entry("invalid status")
    if source not in SOURCES:
        fail_entry("invalid source")
    maximum = _decimal(data.get("max_points"), maximum=MAX_POINTS, allow_zero=False)
    points = data.get("points")
    if status == "confirmed":
        if points is None:
            fail_entry("confirmed entries require points")
        parsed = _decimal(points, maximum=maximum, allow_zero=True)
    else:
        if points is not None:
            fail_entry("only confirmed entries carry points")
        parsed = None
    if source == "recovery":
        if data.get("supersedes_id") is None:
            fail_entry("recovery entries require an original entry")
    elif data.get("supersedes_id") is not None:
        fail_entry("only recovery entries supersede an original")
    label = data.get("label")
    if not isinstance(label, str):
        fail_entry("invalid label")
    label = label.strip()
    if not 1 <= len(label) <= 120:
        fail_entry("invalid label")
    return parsed, maximum, status, source, label


def active_entries(
    entries: list[EntryRecord], recovery_precedence: str
) -> list[EntryRecord]:
    if recovery_precedence == "original":
        return [entry for entry in entries if entry.source != "recovery"]
    latest: dict[Any, EntryRecord] = {}
    for entry in entries:
        if entry.source != "recovery" or entry.supersedes_id is None:
            continue
        current = latest.get(entry.supersedes_id)
        if current is None or (entry.created_at, str(entry.id)) > (
            current.created_at,
            str(current.id),
        ):
            latest[entry.supersedes_id] = entry
    superseded = set(latest)
    return [entry for entry in entries if entry.id not in superseded]


def weighted_total(
    entries: list[EntryRecord],
    policy_weights: list[dict[str, Any]],
    absent_as_zero: bool,
    recovery_precedence: str,
) -> Decimal | None:
    if not policy_weights:
        return None
    active = active_entries(entries, recovery_precedence)
    counted: dict[str, list[Decimal]] = {}
    for entry in active:
        if entry.status == "confirmed" and entry.points is not None:
            earned = Decimal(entry.points)
        elif entry.status == "absent" and absent_as_zero:
            earned = Decimal(0)
        else:
            continue
        bucket = counted.setdefault(entry.category, [Decimal(0), Decimal(0)])
        bucket[0] += earned
        bucket[1] += Decimal(entry.max_points)
    total = Decimal(0)
    for row in policy_weights:
        bucket = counted.get(row["category"])
        if bucket is None or bucket[1] <= 0:
            return None
        weight = Decimal(str(row["weight"]))
        total += weight / Decimal(100) * Decimal(10) * bucket[0] / bucket[1]
    return total.quantize(POINT_QUANTUM, rounding=ROUND_HALF_UP)


def final_grade(
    weighted: Decimal | None, entries: list[EntryRecord], absent_as_zero: bool
) -> Decimal | None:
    if weighted is None:
        return None
    if any(entry.status == "pending" for entry in entries):
        return None
    if not absent_as_zero and any(entry.status == "absent" for entry in entries):
        return None
    return weighted


def points_text(value: Decimal | None) -> str | None:
    return None if value is None else format(Decimal(value), ".2f")


def gradebook_csv(rows: list[dict[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow([csv_cell(cell) for cell in CSV_HEADER])
    for row in rows:
        writer.writerow(
            [
                csv_cell(row["external_id"]),
                csv_cell(row["first_name"]),
                csv_cell(row["last_name"]),
                csv_cell(row["period_label"]),
                csv_cell(row["category"]),
                csv_cell(row["label"]),
                csv_cell(points_text(row["points"]) or ""),
                csv_cell(points_text(row["max_points"]) or ""),
                csv_cell(row["status"]),
                csv_cell(points_text(row["weighted"]) or ""),
            ]
        )
    return buffer.getvalue()
