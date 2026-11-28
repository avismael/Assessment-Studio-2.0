import re

from app.auth.domain import session_digest

INVITABLE_ROLES = ("committee", "curator", "director", "supervisor", "teacher")
INVITATION_SECONDS = 7 * 24 * 60 * 60

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def can_manage_invitations(roles: tuple[str, ...]) -> bool:
    return "admin" in roles


def normalize_email(email: str) -> str:
    return email.strip().lower()


def valid_email(email: str) -> bool:
    return len(email) <= 254 and _EMAIL.fullmatch(email) is not None


def invitation_digest(token: str) -> bytes:
    return session_digest(token)
