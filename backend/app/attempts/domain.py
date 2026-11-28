"""Validation and deterministic rules for student access and attempts."""

import random
import re
from datetime import datetime, timedelta
from hashlib import sha256
from secrets import choice, randbits
from typing import Any
from uuid import UUID

PIN_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
PIN_LENGTH = 12
RESPONSE_TYPES = (dict, list)
IDEMPOTENCY_KEY = re.compile(r"^[\x21-\x7e]{8,128}$")
MAX_EXTRA_TIME_PERCENT = 100


class InvalidAttempt(ValueError):
    """Raised when a student payload breaks the attempt contract."""


def fail(message: str) -> None:
    raise InvalidAttempt(message)


def new_pin() -> str:
    return "".join(choice(PIN_ALPHABET) for _ in range(PIN_LENGTH))


def pin_digest(pin: str) -> bytes:
    return sha256(pin.encode()).digest()


def extra_time_percent(accommodation: Any) -> int:
    if not isinstance(accommodation, dict):
        return 0
    value = accommodation.get("extra_time_percent", 0)
    if type(value) is not int or not 0 <= value <= MAX_EXTRA_TIME_PERCENT:
        return 0
    return value


def adjusted_duration(duration_seconds: int, accommodation: Any) -> int:
    extra = extra_time_percent(accommodation)
    return duration_seconds * (100 + extra) // 100


def deadline(
    started_at: datetime, duration_seconds: int, ends_at: datetime, accommodation: Any
) -> datetime:
    adjusted = adjusted_duration(duration_seconds, accommodation)
    candidate = started_at + timedelta(seconds=adjusted)
    return min(candidate, ends_at)


def ordered_items(items: list[Any], policy: Any) -> list[Any]:
    ordered = list(items)
    if isinstance(policy, dict) and policy.get("order") == "random":
        random.Random(randbits(64)).shuffle(ordered)
    return ordered


def answer_response(value: Any) -> Any:
    if not isinstance(value, RESPONSE_TYPES):
        fail("response must be a JSON object or array")
    return value


def idempotency_key(value: str | None) -> str:
    if not value or IDEMPOTENCY_KEY.fullmatch(value) is None:
        fail("invalid idempotency key")
    return value


def submit_request_hash(attempt_id: UUID, body: bytes) -> str:
    payload = b"submit:" + str(attempt_id).encode() + b":" + body
    return sha256(payload).hexdigest()
