"""Default provider: Classroom is not configured and never simulates success."""

from app.integrations.classroom.provider import (
    ClassroomProvider,
    Course,
    Coursework,
    Preview,
    ProviderDisabled,
    ProviderStatus,
    Publication,
)

REASON = (
    "Classroom no está configurado. El adaptador se entrega deshabilitado y "
    "no contacta servicios externos; usá la exportación manual."
)


class DisabledClassroomProvider(ClassroomProvider):
    """Refuses every remote operation with a clear, stable error."""

    name = "disabled"
    configured = False

    def status(self) -> ProviderStatus:
        return ProviderStatus(configured=False, provider=self.name, reason=REASON)

    def course(self, course_id: str) -> Course:
        raise ProviderDisabled()

    def coursework(self, course_id: str, task_id: str | None) -> Coursework | None:
        raise ProviderDisabled()

    def prepare(
        self, course: Course, coursework: Coursework | None, assignment_code: str
    ) -> Preview:
        raise ProviderDisabled()

    def publish(self, preview: Preview) -> Publication:
        raise ProviderDisabled()

    def send_grades(
        self, course: Course, assignment_code: str, grades: list[dict[str, str]]
    ) -> Publication:
        raise ProviderDisabled()
