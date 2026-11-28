from contextlib import asynccontextmanager
from os import environ

from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import ArgumentError

from app.auth.api import router as staff_router
from app.auth.domain import fresh_token, hash_password
from app.health import router as health_router


def create_app(
    *, auth_engine: Engine | None = None, auth_origin: str | None = None
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        owned_engine = None
        configured_url = environ.get("DATABASE_URL")
        try:
            if auth_engine is None and configured_url:
                try:
                    url = make_url(configured_url)
                except ArgumentError:
                    raise RuntimeError("Invalid staff database configuration") from None
                if url.drivername != "postgresql+psycopg":
                    raise RuntimeError("Staff database requires postgresql+psycopg")
                owned_engine = create_engine(
                    url, pool_pre_ping=True, hide_parameters=True
                )
            app.state.auth_engine = (
                auth_engine if auth_engine is not None else owned_engine
            )
            app.state.auth_origin = auth_origin or environ.get("AUTH_ORIGIN")
            app.state.dummy_hash = (
                hash_password(fresh_token())
                if app.state.auth_engine is not None
                else None
            )
            yield
        finally:
            if owned_engine is not None:
                owned_engine.dispose()

    app = FastAPI(title="Assessment Studio 2.0", version="0.1.0", lifespan=lifespan)
    app.state.auth_engine = None
    app.state.auth_origin = None
    app.include_router(health_router)
    app.include_router(staff_router)
    return app


app = create_app()
