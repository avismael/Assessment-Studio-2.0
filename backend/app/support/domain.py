"""Validation and deterministic rules for live support and commands."""

import json
from datetime import datetime
from hashlib import sha256
from typing import Any
from uuid import UUID

EVENT_TYPES = frozenset(
    {
        "visibility_hidden",
        "visibility_visible",
        "fullscreen_exit",
        "fullscreen_enter",
        "heartbeat_missed",
        "network_lost",
        "network_restored",
        "camera_unavailable",
        "permission_denied",
        "preflight_failed",
    }
)

# Only these technical signals open a logical incident. The rest are raw events.
INCIDENT_BY_EVENT = {
    "visibility_hidden": "focus_lost",
    "fullscreen_exit": "focus_lost",
    "heartbeat_missed": "connection_lost",
    "network_lost": "connection_lost",
    "camera_unavailable": "camera_issue",
    "permission_denied": "camera_issue",
    "preflight_failed": "preflight_issue",
}

INCIDENT_SEVERITY = {
    "focus_lost": "notice",
    "connection_lost": "alert",
    "camera_issue": "notice",
    "preflight_issue": "notice",
}

COMMAND_KINDS = frozenset(
    {"pause", "resume", "message", "extend", "new_attempt", "replace_item"}
)

MAX_EVENTS = 50
MAX_EVENT_PAYLOAD_BYTES = 2048
MAX_BODY = 500
MAX_MOTIVE = 500
MIN_EXTENSION_SECONDS = 60
MAX_EXTENSION_SECONDS = 3600
MESSAGE_PAGE_SIZE = 20
TIMELINE_EVENT_LIMIT = 200
REPLACEMENT_CANDIDATE_LIMIT = 20
REPLACEMENT_STEM_LIMIT = 200
LIVE_STALE_SECONDS = 90
LIVE_OFFLINE_SECONDS = 300


class InvalidSupport(ValueError):
    """Raised when a support payload breaks the contract."""


def fail(message: str) -> None:
    raise InvalidSupport(message)


def aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        fail("timestamps must include a time zone")
    return value


def validate_event_payload(payload: dict[str, Any]) -> None:
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    if len(encoded.encode("utf-8")) > MAX_EVENT_PAYLOAD_BYTES:
        fail("event payload exceeds 2 KB")


def event_kind(event_type: str) -> str | None:
    if event_type not in EVENT_TYPES:
        fail("unknown event type")
    return INCIDENT_BY_EVENT.get(event_type)


def normalize_motive(value: str) -> str:
    motive = value.strip()
    if not 1 <= len(motive) <= MAX_MOTIVE:
        fail("motive is required and must be 1-500 characters")
    return motive


def normalize_note(value: str) -> str:
    note = value.strip()
    if not 1 <= len(note) <= MAX_BODY:
        fail("note is required and must be 1-500 characters")
    return note


def normalize_body(value: Any) -> str:
    if not isinstance(value, str):
        fail("message body must be text")
    body = value.strip()
    if not 1 <= len(body) <= MAX_BODY:
        fail("message body must be 1-500 characters")
    return body


def command_payload(kind: str, value: dict[str, Any]) -> dict[str, Any]:
    if kind not in COMMAND_KINDS:
        fail("unknown command kind")
    if kind in {"pause", "resume", "new_attempt"}:
        if value:
            fail("this command takes an empty payload")
        return {}
    if kind == "message":
        if set(value) != {"body"}:
            fail("message payload requires only a body")
        return {"body": normalize_body(value["body"])}
    if kind == "extend":
        if set(value) != {"seconds"}:
            fail("extend payload requires only seconds")
        seconds = value["seconds"]
        if type(seconds) is not int or isinstance(seconds, bool):
            fail("seconds must be an integer")
        if not MIN_EXTENSION_SECONDS <= seconds <= MAX_EXTENSION_SECONDS:
            fail("seconds must be between 60 and 3600")
        return {"seconds": seconds}
    if set(value) != {"item_id", "question_version_id"}:
        fail("replace_item payload requires item_id and question_version_id")
    for key in ("item_id", "question_version_id"):
        try:
            UUID(str(value[key]))
        except TypeError, ValueError:
            fail(f"{key} must be a UUID")
    return {
        "item_id": str(value["item_id"]),
        "question_version_id": str(value["question_version_id"]),
    }


def command_request_hash(
    attempt_id: UUID, kind: str, motive: str, payload: dict[str, Any]
) -> str:
    canonical = json.dumps(
        {
            "attempt_id": str(attempt_id),
            "kind": kind,
            "motive": motive,
            "payload": payload,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return sha256(canonical.encode("utf-8")).hexdigest()


def connection_state(last_seen_at: datetime | None, status: str, now: datetime) -> str:
    if last_seen_at is None:
        return "offline"
    age = (now - last_seen_at).total_seconds()
    if age > LIVE_OFFLINE_SECONDS:
        return "offline"
    if status == "active" and age > LIVE_STALE_SECONDS:
        return "stale"
    return "connected"
