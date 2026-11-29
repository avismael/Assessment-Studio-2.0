"""Deterministic variant mappings, sheet codes and paper-entry hashing."""

import json
import re
from decimal import Decimal
from hashlib import sha256
from secrets import choice
from typing import Any
from uuid import UUID

LABEL = re.compile(r"^[A-Z]{1,8}$")
SHEET_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
SHEET_LENGTH = 10
MAX_LABELS = 4
MAX_ANSWERS = 500
CHOICE_TYPES = frozenset({"single_choice", "multiple_choice"})
SEED_MASK = 0x7FFFFFFFFFFFFFFF


class InvalidHybrid(ValueError):
    """Raised when a hybrid command breaks the paper contract."""


def fail(message: str) -> None:
    raise InvalidHybrid(message)


def labels(values: list[str]) -> list[str]:
    if not 1 <= len(values) <= MAX_LABELS:
        fail("between one and four variant labels are required")
    result: list[str] = []
    for value in values:
        if not isinstance(value, str) or LABEL.fullmatch(value) is None:
            fail("variant labels are one to eight uppercase letters")
        result.append(value)
    if len(set(result)) != len(result):
        fail("variant labels must be unique")
    return result


def variant_seed(tenant_id: UUID, exam_version_id: UUID, label: str) -> int:
    stream = f"variant:{tenant_id}:{exam_version_id}:{label}"
    digest = sha256(stream.encode()).digest()
    return int.from_bytes(digest[:8], "big") & SEED_MASK


def _permutation(seed: int, label: str, stream: str, size: int) -> list[int]:
    values = list(range(size))
    for index in range(size - 1, 0, -1):
        block = sha256(f"{seed}:{label}:{stream}:{index}".encode()).digest()
        target = int.from_bytes(block[:8], "big") % (index + 1)
        values[index], values[target] = values[target], values[index]
    return values


def item_order(seed: int, label: str, size: int) -> list[int]:
    return _permutation(seed, label, "items", size)


def option_order(
    seed: int, label: str, position: int, identifiers: list[str]
) -> list[str]:
    order = _permutation(seed, label, f"options:{position}", len(identifiers))
    return [identifiers[index] for index in order]


def sheet_code() -> str:
    return "".join(choice(SHEET_ALPHABET) for _ in range(SHEET_LENGTH))


def qr_payload(
    tenant_id: UUID,
    assignment_id: UUID,
    exam_version_id: UUID,
    variant_id: UUID,
    code: str,
) -> str:
    return json.dumps(
        {
            "tenant": str(tenant_id),
            "assignment": str(assignment_id),
            "exam_version": str(exam_version_id),
            "variant": str(variant_id),
            "sheet": code,
        },
        separators=(",", ":"),
        sort_keys=True,
    )


def request_hash(sheet_id: UUID, code: str, answers: list[dict[str, Any]]) -> str:
    payload = {
        "sheet_id": str(sheet_id),
        "sheet": code,
        "answers": [
            {"item_id": str(answer["item_id"]), "response": answer["response"]}
            for answer in answers
        ],
    }
    encoded = json.dumps(
        payload, separators=(",", ":"), sort_keys=True, ensure_ascii=False
    )
    return sha256(encoded.encode()).hexdigest()


def decimal_text(value: Decimal | None) -> str | None:
    return None if value is None else str(value)
