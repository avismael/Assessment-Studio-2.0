from hashlib import sha256
from hmac import digest
from secrets import token_urlsafe

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

STAFF_ROLES = frozenset(
    {"admin", "director", "teacher", "supervisor", "committee", "curator"}
)
SESSION_SECONDS = 8 * 60 * 60
LOGIN_LIMIT = 10
LOGIN_WINDOW_SECONDS = 60
_passwords = PasswordHasher()


def hash_password(password: str) -> str:
    return _passwords.hash(password)


def verify_password(encoded: str, password: str) -> bool:
    if not encoded.startswith("$argon2id$"):
        return False
    try:
        return _passwords.verify(encoded, password)
    except InvalidHashError, VerificationError:
        return False


def fresh_token() -> str:
    return token_urlsafe(32)


def session_digest(token: str) -> bytes:
    return sha256(token.encode()).digest()


def csrf_token(token: str) -> str:
    return digest(token.encode(), b"assessment-studio/staff-csrf/v1", "sha256").hex()
