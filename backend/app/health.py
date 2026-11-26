from typing import Literal, TypedDict

from fastapi import APIRouter

router = APIRouter(tags=["operations"])


class HealthStatus(TypedDict):
    status: Literal["ok"]


@router.get("/health", summary="Process liveness")
async def health() -> HealthStatus:
    return {"status": "ok"}
