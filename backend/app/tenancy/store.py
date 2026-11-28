from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.auth.domain import hash_password
from app.auth.store import roles_for
from app.tenancy.domain import INVITATION_SECONDS


@dataclass(frozen=True)
class Invitation:
    id: UUID
    email: str
    role: str
    created_at: datetime
    expires_at: datetime
    accepted_at: datetime | None


@dataclass(frozen=True)
class AcceptedInvitation:
    tenant_id: UUID
    email: str
    roles: tuple[str, ...]


@dataclass(frozen=True)
class ProvisionedTenant:
    tenant_id: UUID
    user_id: UUID
    email: str


def invitations(conn: Connection, tenant_id: UUID) -> list[Invitation]:
    rows = conn.execute(
        text("""
            SELECT id, email_normalized, role, created_at, expires_at, accepted_at
            FROM invitations
            WHERE tenant_id = :tenant
            ORDER BY created_at DESC, id
        """),
        {"tenant": tenant_id},
    )
    return [Invitation(*row) for row in rows]


def membership_exists(conn: Connection, tenant_id: UUID, email: str, role: str) -> bool:
    return bool(
        conn.scalar(
            text("""
                SELECT EXISTS (
                    SELECT 1
                    FROM memberships AS m
                    JOIN users AS u ON u.id = m.user_id
                    WHERE m.tenant_id = :tenant
                      AND m.role = :role
                      AND u.email_normalized = :email
                      AND u.status = 'active'
                )
            """),
            {"tenant": tenant_id, "role": role, "email": email},
        )
    )


def create_invitation(
    conn: Connection,
    tenant_id: UUID,
    email: str,
    role: str,
    created_by: UUID,
    token_digest: bytes,
) -> Invitation:
    # An expired pending invitation is dead; replacing it frees the partial
    # unique index without touching accepted rows.
    conn.execute(
        text("""
            DELETE FROM invitations
            WHERE tenant_id = :tenant
              AND email_normalized = :email
              AND role = :role
              AND accepted_at IS NULL
              AND expires_at <= now()
        """),
        {"tenant": tenant_id, "email": email, "role": role},
    )
    row = conn.execute(
        text("""
            INSERT INTO invitations
                (id, tenant_id, email_normalized, role, token_digest, created_by,
                 expires_at)
            VALUES
                (gen_random_uuid(), :tenant, :email, :role, :digest, :created_by,
                 now() + :lifetime * interval '1 second')
            RETURNING id, email_normalized, role, created_at, expires_at,
                      accepted_at
        """),
        {
            "tenant": tenant_id,
            "email": email,
            "role": role,
            "digest": token_digest,
            "created_by": created_by,
            "lifetime": INVITATION_SECONDS,
        },
    ).one()
    return Invitation(*row)


def accept_invitation(
    conn: Connection, token_digest: bytes, password: str
) -> AcceptedInvitation | None:
    invitation = conn.execute(
        text("""
            SELECT id, tenant_id, email_normalized, role
            FROM invitations
            WHERE token_digest = :digest
              AND accepted_at IS NULL
              AND expires_at > now()
            FOR UPDATE
        """),
        {"digest": token_digest},
    ).one_or_none()
    if invitation is None:
        return None

    encoded = None

    def password_for_new_user() -> str:
        nonlocal encoded
        if encoded is None:
            encoded = hash_password(password)
        return encoded

    user = conn.execute(
        text(
            "SELECT id, status, password_hash FROM users "
            "WHERE email_normalized = :email FOR UPDATE"
        ),
        {"email": invitation.email_normalized},
    ).one_or_none()
    if user is not None and user.status != "active":
        return None
    if user is None:
        created = conn.execute(
            text("""
                INSERT INTO users (id, email_normalized, password_hash)
                VALUES (gen_random_uuid(), :email, :encoded)
                ON CONFLICT (email_normalized) DO NOTHING
                RETURNING id
            """),
            {
                "email": invitation.email_normalized,
                "encoded": password_for_new_user(),
            },
        ).scalar_one_or_none()
        if created is not None:
            user_id = created
        else:
            # A concurrent acceptance created the same user.
            user = conn.execute(
                text(
                    "SELECT id, status, password_hash FROM users "
                    "WHERE email_normalized = :email FOR UPDATE"
                ),
                {"email": invitation.email_normalized},
            ).one()
            if user.status != "active":
                return None
            user_id = user.id
            if user.password_hash is None:
                conn.execute(
                    text("UPDATE users SET password_hash = :encoded WHERE id = :id"),
                    {"encoded": password_for_new_user(), "id": user_id},
                )
    else:
        user_id = user.id
        if user.password_hash is None:
            conn.execute(
                text("UPDATE users SET password_hash = :encoded WHERE id = :id"),
                {"encoded": password_for_new_user(), "id": user_id},
            )

    conn.execute(
        text("""
            INSERT INTO memberships (id, tenant_id, user_id, role)
            VALUES (gen_random_uuid(), :tenant, :user, :role)
            ON CONFLICT (tenant_id, user_id, role) DO NOTHING
        """),
        {
            "tenant": invitation.tenant_id,
            "user": user_id,
            "role": invitation.role,
        },
    )
    conn.execute(
        text("""
            UPDATE invitations
            SET accepted_at = now(), accepted_user_id = :user
            WHERE id = :invitation AND accepted_at IS NULL
        """),
        {"user": user_id, "invitation": invitation.id},
    )
    return AcceptedInvitation(
        tenant_id=invitation.tenant_id,
        email=invitation.email_normalized,
        roles=roles_for(conn, user_id, invitation.tenant_id),
    )


def provision_tenant(
    conn: Connection,
    slug: str,
    name: str,
    email: str,
    encoded_password: str,
) -> ProvisionedTenant:
    tenant_id = uuid4()
    user_id = uuid4()
    conn.execute(
        text("INSERT INTO tenants (id, slug, name) VALUES (:id, :slug, :name)"),
        {"id": tenant_id, "slug": slug, "name": name},
    )
    conn.execute(
        text(
            "INSERT INTO users (id, email_normalized, password_hash) "
            "VALUES (:id, :email, :encoded)"
        ),
        {"id": user_id, "email": email, "encoded": encoded_password},
    )
    conn.execute(
        text(
            "INSERT INTO memberships (id, tenant_id, user_id, role) "
            "VALUES (gen_random_uuid(), :tenant, :user, 'admin')"
        ),
        {"tenant": tenant_id, "user": user_id},
    )
    return ProvisionedTenant(tenant_id=tenant_id, user_id=user_id, email=email)
