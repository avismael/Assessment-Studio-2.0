"""Classroom provider contract.

The adapter exists so the product can describe, preview and (only after an
explicit confirmation) apply a Classroom publication without ever pretending a
real integration is configured. Credentials are never stored, read or logged;
only environment names select the provider.
"""

from dataclasses import dataclass
from typing import Protocol

MANUAL_EXPORT = "manual_export"


class ClassroomError(Exception):
    """An error the API can translate into a stable JSON contract."""

    def __init__(
        self,
        code: str,
        message: str,
        status: int = 409,
        *,
        alternative: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.alternative = alternative


class ProviderDisabled(ClassroomError):
    def __init__(self) -> None:
        super().__init__(
            "provider_disabled",
            "Classroom no está habilitado en esta instalación. Requiere "
            "credenciales del proyecto y autorización institucional; mientras "
            "tanto, usá la exportación manual del enlace y de las notas.",
            409,
            alternative=MANUAL_EXPORT,
        )


class TaskNotOwned(ClassroomError):
    """T12: the task belongs to another OAuth project, or does not exist here."""

    def __init__(self) -> None:
        super().__init__(
            "task_not_owned",
            "La tarea indicada pertenece a otro proyecto de Classroom o no "
            "existe en el proyecto configurado. No se modificó nada: usá la "
            "exportación manual.",
            409,
            alternative=MANUAL_EXPORT,
        )


class CourseNotFound(ClassroomError):
    def __init__(self) -> None:
        super().__init__(
            "course_not_found",
            "El curso indicado no existe en el proyecto configurado.",
            404,
        )


@dataclass(frozen=True)
class ProviderStatus:
    configured: bool
    provider: str
    reason: str


@dataclass(frozen=True)
class Course:
    course_id: str
    name: str
    state: str


@dataclass(frozen=True)
class Coursework:
    item_id: str
    course_id: str
    title: str


@dataclass(frozen=True)
class Preview:
    course: Course
    coursework: Coursework | None
    title: str


@dataclass(frozen=True)
class Publication:
    reference: str
    published_at: str
    applied: bool = True


class ClassroomProvider(Protocol):
    """Minimal surface: inspect, preview, then apply on confirmation."""

    name: str
    configured: bool

    def status(self) -> ProviderStatus: ...

    def course(self, course_id: str) -> Course: ...

    def coursework(self, course_id: str, task_id: str | None) -> Coursework | None: ...

    def prepare(
        self, course: Course, coursework: Coursework | None, assignment_code: str
    ) -> Preview: ...

    def publish(self, preview: Preview) -> Publication: ...

    def send_grades(
        self, course: Course, assignment_code: str, grades: list[dict[str, str]]
    ) -> Publication: ...
