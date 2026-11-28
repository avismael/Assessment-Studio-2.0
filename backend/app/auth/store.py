from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from app.auth.domain import (
    LOGIN_LIMIT,
    LOGIN_WINDOW_SECONDS,
    SESSION_SECONDS,
    STAFF_ROLES,
)


@dataclass(frozen=True)
class Staff:
    user_id: UUID
    tenant_id: UUID
    roles: tuple[str, ...]


def consume_login_attempt(engine: Engine, peer_digest: bytes) -> int | None:
    # A single upsert serializes attempts per peer across workers.
    with engine.begin() as conn:
        attempts, retry_after = conn.execute(
            text("""
                INSERT INTO staff_login_limits AS limits (peer_digest, window_started, attempts)
                VALUES (:peer, now(), 1)
                ON CONFLICT (peer_digest) DO UPDATE SET
                    window_started = CASE WHEN limits.window_started <= now() - :window * interval '1 second'
                        THEN now() ELSE limits.window_started END,
                    attempts = CASE WHEN limits.window_started <= now() - :window * interval '1 second'
                        THEN 1 ELSE least(limits.attempts + 1, :cap) END
                RETURNING attempts, greatest(1, ceil(extract(epoch FROM (window_started - now())) + :window))
            """),
            {
                "peer": peer_digest,
                "window": LOGIN_WINDOW_SECONDS,
                "cap": LOGIN_LIMIT + 1,
            },
        ).one()
        return int(retry_after) if attempts > LOGIN_LIMIT else None


def credentials(conn: Connection, email: str):
    return conn.execute(
        text(
            "SELECT id, password_hash, status FROM users WHERE email_normalized = :email"
        ),
        {"email": email},
    ).one_or_none()


def roles_for(conn: Connection, user_id: UUID, tenant_id: UUID) -> tuple[str, ...]:
    roles = conn.scalars(
        text("""
            SELECT m.role FROM memberships AS m
            JOIN tenants AS t ON t.id = m.tenant_id AND t.status = 'active'
            JOIN users AS u ON u.id = m.user_id AND u.status = 'active'
            WHERE m.user_id = :user AND m.tenant_id = :tenant
            ORDER BY m.role
        """),
        {"user": user_id, "tenant": tenant_id},
    )
    return tuple(role for role in roles if role in STAFF_ROLES)


def create_session(conn: Connection, token: bytes, staff: Staff) -> None:
    conn.execute(
        text("""
            INSERT INTO staff_sessions (token_digest, user_id, tenant_id, expires_at)
            VALUES (:token, :user, :tenant, now() + :lifetime * interval '1 second')
        """),
        {
            "token": token,
            "user": staff.user_id,
            "tenant": staff.tenant_id,
            "lifetime": SESSION_SECONDS,
        },
    )


def read_session(conn: Connection, token: bytes) -> Staff | None:
    rows = conn.execute(
        text("""
            SELECT s.user_id, s.tenant_id, m.role
            FROM staff_sessions AS s
            JOIN users AS u ON u.id = s.user_id AND u.status = 'active'
            JOIN tenants AS t ON t.id = s.tenant_id AND t.status = 'active'
            JOIN memberships AS m ON m.user_id = s.user_id AND m.tenant_id = s.tenant_id
            WHERE s.token_digest = :token AND s.revoked_at IS NULL AND s.expires_at > now()
            ORDER BY m.role
        """),
        {"token": token},
    ).all()
    roles = tuple(row.role for row in rows if row.role in STAFF_ROLES)
    return Staff(rows[0].user_id, rows[0].tenant_id, roles) if roles else None


def revoke_session(conn: Connection, token: bytes) -> None:
    conn.execute(
        text(
            "UPDATE staff_sessions SET revoked_at = now() WHERE token_digest = :token AND revoked_at IS NULL"
        ),
        {"token": token},
    )
