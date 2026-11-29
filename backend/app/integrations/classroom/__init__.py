"""Classroom integration package.

``CLASSROOM_PROVIDER`` selects the adapter by environment name only: values
other than ``synthetic`` fall back to the disabled default, so a typo can never
enable a remote integration. No credential is read, stored or logged here.
"""

from os import environ
from typing import Mapping

from app.integrations.classroom.disabled import DisabledClassroomProvider
from app.integrations.classroom.provider import ClassroomProvider
from app.integrations.classroom.synthetic import SyntheticClassroomProvider


def build_provider(config: Mapping[str, str] | None = None) -> ClassroomProvider:
    values = environ if config is None else config
    name = (values.get("CLASSROOM_PROVIDER") or "disabled").strip().lower()
    if name == "synthetic":
        return SyntheticClassroomProvider()
    return DisabledClassroomProvider()


__all__ = ["build_provider", "ClassroomProvider"]
