"""Deterministic local provider used by tests; it never calls the network.

The synthetic adapter models the parts of the contract that F7 must prove:
course validation, a confirmed publish, draft grades, and the T12 refusal when a
task belongs to another OAuth project. References are prefixed with
``synthetic:`` so no caller can mistake them for a real Classroom URL.
"""

from datetime import UTC, datetime

from app.integrations.classroom.provider import (
    ClassroomProvider,
    Course,
    CourseNotFound,
    Coursework,
    Preview,
    ProviderStatus,
    Publication,
    TaskNotOwned,
)

CONFIGURED_PROJECT = "synthetic-project"
REASON = (
    "Proveedor sintético local habilitado sólo para pruebas; no contacta "
    "Classroom ni usa credenciales."
)

COURSES = {
    "course-math-7a": Course("course-math-7a", "Matemática 7A", "ACTIVE"),
    "course-science-8b": Course("course-science-8b", "Ciencia 8B", "ACTIVE"),
}

TASKS = {
    "task-own-1": (CONFIGURED_PROJECT, "Diagnóstico sintético"),
    "task-foreign-1": ("other-oauth-project", "Tarea de otro proyecto"),
}


class SyntheticClassroomProvider(ClassroomProvider):
    name = "synthetic"
    configured = True

    def __init__(self) -> None:
        self.published: list[str] = []
        self.grade_pushes: list[str] = []
        self.attempted: list[str] = []
        self.grades_received: list[dict[str, str]] = []

    def status(self) -> ProviderStatus:
        return ProviderStatus(configured=True, provider=self.name, reason=REASON)

    def course(self, course_id: str) -> Course:
        course = COURSES.get(course_id)
        if course is None:
            raise CourseNotFound()
        return course

    def coursework(self, course_id: str, task_id: str | None) -> Coursework | None:
        if task_id is None:
            return None
        owned = TASKS.get(task_id)
        if owned is None or owned[0] != CONFIGURED_PROJECT:
            # T12: another project's task is never read, changed or published.
            raise TaskNotOwned()
        return Coursework(item_id=task_id, course_id=course_id, title=owned[1])

    def prepare(
        self, course: Course, coursework: Coursework | None, assignment_code: str
    ) -> Preview:
        title = f"{assignment_code} · {course.name}"
        return Preview(course=course, coursework=coursework, title=title)

    def publish(self, preview: Preview) -> Publication:
        reference = f"synthetic:publish:{preview.course.course_id}:{preview.title}"
        self.published.append(reference)
        if preview.coursework is not None:
            self.attempted.append(preview.coursework.item_id)
        return Publication(reference=reference, published_at=_now(), applied=True)

    def send_grades(
        self, course: Course, assignment_code: str, grades: list[dict[str, str]]
    ) -> Publication:
        reference = f"synthetic:grades:{course.course_id}:{assignment_code}"
        self.grade_pushes.append(reference)
        self.grades_received.extend(grades)
        return Publication(reference=reference, published_at=_now(), applied=True)


def _now() -> str:
    return datetime.now(UTC).isoformat()
