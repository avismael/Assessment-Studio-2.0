"""Curated library states, limits and import attribution."""

STATUSES = ("draft", "in_review", "approved", "rejected")
REVIEWED_STATUSES = frozenset({"approved", "rejected"})
ATTRIBUTION_TAG = "biblioteca"

MAX_LICENSE = 64
MAX_ALT_TEXT = 500
MAX_SOURCE = 300
MAX_REVIEW_NOTE = 500
MAX_NOTE = 500


class InvalidTransition(ValueError):
    """Raised when a library item is not in the state a command requires."""
