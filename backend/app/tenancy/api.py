from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy.exc import IntegrityError

from app.auth import store as auth_store
from app.auth.api import (
    StaffHTTPError,
    StaffRoute,
    auth_engine,
    permission_context,
    require_csrf,
    require_origin,
)
from app.auth.domain import fresh_token
from app.auth.store import Staff
from app.observability.clientip import client_ip
from app.tenancy import domain, store

InvitationRole = Literal["director", "teacher", "supervisor", "committee", "curator"]


class InvitationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: Annotated[str, Field(min_length=3, max_length=254)]
    role: InvitationRole


class InvitationView(BaseModel):
    id: UUID
    email: str
    role: str
    created_at: datetime
    expires_at: datetime
    accepted_at: datetime | None


class InvitationCreated(BaseModel):
    id: UUID
    email: str
    role: str
    expires_at: datetime
    token: str


class AcceptanceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: Annotated[str, Field(min_length=1, max_length=128)]
    password: Annotated[SecretStr, Field(min_length=12, max_length=1024)]


class AcceptanceView(BaseModel):
    tenant_id: UUID
    email: str
    roles: tuple[str, ...]


router = APIRouter(prefix="/api/v1", tags=["tenancy"], route_class=StaffRoute)


def scoped_staff(tenant_id: UUID, staff: Staff) -> Staff:
    if tenant_id != staff.tenant_id:
        raise StaffHTTPError(404, "tenant_not_found", "Institution not found")
    return staff


def forbidden() -> StaffHTTPError:
    return StaffHTTPError(403, "permission_denied", "Permission denied")


def _view(invitation: store.Invitation) -> InvitationView:
    return InvitationView(
        id=invitation.id,
        email=invitation.email,
        role=invitation.role,
        created_at=invitation.created_at,
        expires_at=invitation.expires_at,
        accepted_at=invitation.accepted_at,
    )


@router.get("/tenants/{tenant_id}/invitations")
def list_invitations(
    tenant_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> list[InvitationView]:
    staff = scoped_staff(tenant_id, context[0])
    if not domain.can_manage_invitations(staff.roles):
        raise forbidden()
    with auth_engine(request).connect() as conn:
        return [
            _view(invitation) for invitation in store.invitations(conn, staff.tenant_id)
        ]


@router.post("/tenants/{tenant_id}/invitations", status_code=201)
def create_invitation(
    tenant_id: UUID,
    data: InvitationInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> InvitationCreated:
    staff = scoped_staff(tenant_id, context[0])
    require_origin(request)
    require_csrf(request, context[1])
    if not domain.can_manage_invitations(staff.roles):
        raise forbidden()
    email = domain.normalize_email(data.email)
    if not domain.valid_email(email):
        raise StaffHTTPError(422, "invalid_request", "Invalid request")
    token = fresh_token()
    try:
        with auth_engine(request).begin() as conn:
            if store.membership_exists(conn, staff.tenant_id, email, data.role):
                raise StaffHTTPError(
                    409, "membership_exists", "Membership already exists"
                )
            invitation = store.create_invitation(
                conn,
                staff.tenant_id,
                email,
                data.role,
                staff.user_id,
                domain.invitation_digest(token),
            )
    except IntegrityError as error:
        if getattr(error.orig, "sqlstate", None) == "23505":
            raise StaffHTTPError(
                409, "invitation_exists", "Invitation already exists"
            ) from None
        raise
    return InvitationCreated(
        id=invitation.id,
        email=invitation.email,
        role=invitation.role,
        expires_at=invitation.expires_at,
        token=token,
    )


@router.post("/auth/invitations/accept")
def accept_invitation(data: AcceptanceInput, request: Request) -> AcceptanceView:
    engine = auth_engine(request)
    peer = client_ip(request)
    retry = auth_store.consume_login_attempt(engine, domain.invitation_digest(peer))
    if retry is not None:
        raise StaffHTTPError(
            429,
            "invitation_limited",
            "Too many invitation attempts",
            retry=retry,
        )
    with engine.begin() as conn:
        accepted = store.accept_invitation(
            conn,
            domain.invitation_digest(data.token),
            data.password.get_secret_value(),
        )
    if accepted is None:
        raise StaffHTTPError(401, "invalid_invitation", "Invalid invitation")
    return AcceptanceView(
        tenant_id=accepted.tenant_id,
        email=accepted.email,
        roles=accepted.roles,
    )
