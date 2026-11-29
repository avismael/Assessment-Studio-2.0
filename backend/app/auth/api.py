from hmac import compare_digest
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.auth import store
from app.auth.domain import (
    SESSION_SECONDS,
    csrf_token,
    fresh_token,
    session_digest,
    verify_password,
)
from app.observability.clientip import client_ip

COOKIE = "__Host-staff_session"


class StaffHTTPError(Exception):
    def __init__(
        self, status: int, code: str, message: str, *, retry: int | None = None
    ):
        self.status = status
        self.code = code
        self.message = message
        self.retry = retry


class StaffRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def route(request: Request) -> Response:
            try:
                response = await handle(request)
            except StaffHTTPError as error:
                response = error_response(error)
            except RequestValidationError:
                response = error_response(
                    StaffHTTPError(422, "invalid_request", "Invalid request")
                )
            except SQLAlchemyError:
                response = error_response(unavailable())
            response.headers["Cache-Control"] = "no-store"
            return response

        return route


def error_response(error: StaffHTTPError) -> JSONResponse:
    return JSONResponse(
        {
            "code": error.code,
            "message": error.message,
            "request_id": None,
            "details": None,
        },
        status_code=error.status,
        headers={"Retry-After": str(error.retry)} if error.retry is not None else None,
    )


def unavailable() -> StaffHTTPError:
    return StaffHTTPError(503, "staff_unavailable", "Staff authentication unavailable")


def invalid_session() -> StaffHTTPError:
    return StaffHTTPError(401, "invalid_session", "Valid staff session required")


def require_origin(request: Request) -> None:
    origin = request.app.state.auth_origin
    if not origin:
        raise unavailable()
    if request.headers.get("Origin") != origin:
        raise StaffHTTPError(403, "invalid_origin", "Origin not allowed")


def auth_engine(request: Request) -> Engine:
    engine = request.app.state.auth_engine
    if engine is None:
        raise unavailable()
    return engine


def require_cookie(request: Request) -> str:
    token = request.cookies.get(COOKIE)
    if not token or len(token) != 43 or not token.isascii():
        raise invalid_session()
    return token


def require_csrf(request: Request, token: str) -> None:
    supplied = request.headers.get("X-CSRF-Token", "")
    if not supplied.isascii() or not compare_digest(supplied, csrf_token(token)):
        raise StaffHTTPError(403, "invalid_csrf", "Invalid CSRF token")


def permission_context(request: Request) -> tuple[store.Staff, str]:
    token = require_cookie(request)
    with auth_engine(request).connect() as conn:
        staff = store.read_session(conn, session_digest(token))
    if staff is None:
        raise invalid_session()
    return staff, token


class LoginInput(BaseModel):
    email: Annotated[str, Field(min_length=1, max_length=254)]
    password: Annotated[SecretStr, Field(min_length=1, max_length=1024)]
    tenant_id: UUID


class Permissions(BaseModel):
    tenant_id: UUID
    roles: tuple[str, ...]


class Session(Permissions):
    user_id: UUID
    csrf_token: str


def session_view(staff: store.Staff, token: str) -> Session:
    return Session(
        user_id=staff.user_id,
        tenant_id=staff.tenant_id,
        roles=staff.roles,
        csrf_token=csrf_token(token),
    )


router = APIRouter(
    prefix="/api/v1", tags=["staff authentication"], route_class=StaffRoute
)


@router.post("/auth/login")
def login(data: LoginInput, request: Request, response: Response) -> Session:
    require_origin(request)
    engine = auth_engine(request)
    peer = client_ip(request)
    retry = store.consume_login_attempt(engine, session_digest(peer))
    if retry is not None:
        raise StaffHTTPError(
            429, "login_limited", "Too many login attempts", retry=retry
        )
    email = data.email.strip().lower()
    with engine.begin() as conn:
        user = store.credentials(conn, email)
        encoded = (
            user.password_hash
            if user and user.password_hash
            else request.app.state.dummy_hash
        )
        verified = verify_password(encoded, data.password.get_secret_value())
        roles = store.roles_for(conn, user.id, data.tenant_id) if user else ()
        if not (user and user.password_hash and verified and roles):
            raise StaffHTTPError(401, "invalid_credentials", "Invalid credentials")
        staff = store.Staff(user.id, data.tenant_id, roles)
        token = fresh_token()
        old_token = request.cookies.get(COOKIE)
        if old_token and len(old_token) == 43 and old_token.isascii():
            store.revoke_session(conn, session_digest(old_token))
        store.create_session(conn, session_digest(token), staff)
    response.set_cookie(
        COOKIE,
        token,
        max_age=SESSION_SECONDS,
        path="/",
        secure=True,
        httponly=True,
        samesite="strict",
    )
    return session_view(staff, token)


@router.get("/auth/me")
def me(
    context: Annotated[tuple[store.Staff, str], Depends(permission_context)],
) -> Session:
    return session_view(*context)


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response) -> None:
    require_origin(request)
    token = require_cookie(request)
    require_csrf(request, token)
    with auth_engine(request).begin() as conn:
        store.revoke_session(conn, session_digest(token))
    response.delete_cookie(
        COOKIE, path="/", secure=True, httponly=True, samesite="strict"
    )


@router.get("/tenants/{tenant_id}/permissions")
def permissions(
    tenant_id: UUID,
    context: Annotated[tuple[store.Staff, str], Depends(permission_context)],
) -> Permissions:
    staff, _ = context
    if tenant_id != staff.tenant_id:
        raise StaffHTTPError(404, "tenant_not_found", "Institution not found")
    return Permissions(tenant_id=staff.tenant_id, roles=staff.roles)
