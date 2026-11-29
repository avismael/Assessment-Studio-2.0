"""Create disposable synthetic data for the F1 and F2 demos.

Run only against a disposable development database with migrations applied:

    SEED_DEMO=1 DATABASE_URL=postgresql+psycopg://... uv run python scripts/seed_demo.py

The script prints a random demo password, fixed synthetic tenant IDs, and the
F2 assignment code plus one PIN per student. F2 adds one published exam, an
open assignment and one submitted attempt to grade. It does not create real
people or real institutional data.
"""

from datetime import timedelta
from decimal import Decimal
from json import dumps as json_dumps
from os import environ
from pathlib import Path
from secrets import token_urlsafe
from sys import path as sys_path
from typing import Any, NamedTuple
from uuid import UUID

from sqlalchemy import create_engine, text

sys_path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.attempts.domain import deadline, pin_digest  # noqa: E402
from app.attempts.store import group_enrollments  # noqa: E402
from app.auth.domain import hash_password  # noqa: E402

NORTH = UUID("00000000-0000-4000-8000-000000000001")
SOUTH = UUID("00000000-0000-4000-8000-000000000002")
SUBJECT_NORTH = UUID("10000000-0000-4000-8000-000000000001")
SUBJECT_SOUTH = UUID("10000000-0000-4000-8000-000000000002")
GROUP_NORTH = UUID("20000000-0000-4000-8000-000000000001")
GROUP_SOUTH = UUID("20000000-0000-4000-8000-000000000002")
VERSION = UUID("30000000-0000-4000-8000-000000000001")
UNIT = UUID("40000000-0000-4000-8000-000000000001")
OBJECTIVE = UUID("50000000-0000-4000-8000-000000000001")
INDICATOR = UUID("60000000-0000-4000-8000-000000000001")

USERS = {
    "admin": (UUID("70000000-0000-4000-8000-000000000001"), "admin@demo.test"),
    "teacher": (UUID("70000000-0000-4000-8000-000000000002"), "docente@demo.test"),
    "director": (UUID("70000000-0000-4000-8000-000000000003"), "direccion@demo.test"),
    "south": (UUID("70000000-0000-4000-8000-000000000004"), "admin.sur@demo.test"),
    "curator": (UUID("70000000-0000-4000-8000-000000000005"), "curador@demo.test"),
}

STUDENTS = (
    (UUID("80000000-0000-4000-8000-000000000001"), "00123", "Ana", "Lopez"),
    (UUID("80000000-0000-4000-8000-000000000002"), "00124", "Luis", "Perez"),
    (UUID("80000000-0000-4000-8000-000000000003"), "00125", "Carlos", "Mejia"),
)
ANA_STUDENT = STUDENTS[0][0]
LUIS_STUDENT = STUDENTS[1][0]
CARLOS_STUDENT = STUDENTS[2][0]

F2_QUESTION_BASE = "91000000"
F2_QUESTION_VERSION_BASE = "92000000"
F2_ASSESSMENT = UUID("93000000-0000-4000-8000-000000000001")
F2_EXAM_VERSION = UUID("94000000-0000-4000-8000-000000000001")
F2_VERSION_ITEM_BASE = "95000000"
F2_ASSIGNMENT = UUID("96000000-0000-4000-8000-000000000001")
F2_ATTEMPT = UUID("97000000-0000-4000-8000-000000000001")
F2_ATTEMPT_ITEM_BASE = "98000000"
F2_ANSWER_BASE = "99000000"
F2_PIN_BASE = "9a000000"
F2_ASSIGNMENT_CODE = "F2DEMO26"
F2_DURATION_SECONDS = 3600
F2_MAX_ATTEMPTS = 2

# Synthetic PINs of 12 URL-safe characters; only their digests are stored.
F2_PINS = {
    "00123": "DemoAna2026x",
    "00124": "DemoLuis2026",
    "00125": "DemoCarlos26",
}

F3_ATTEMPT = UUID("9b000000-0000-4000-8000-000000000001")
F3_ATTEMPT_ITEM_BASE = "9c000000"
F3_ANSWER_BASE = "9d000000"
F3_EVENT_BASE = "9e000000"
F3_INCIDENT_BASE = "9f000000"
F3_MESSAGE = UUID("a0000000-0000-4000-8000-000000000001")
F6_POLICY = UUID("b1000000-0000-4000-8000-000000000001")
F6_ENTRY_BASE = "b2000000"
F4_LIBRARY_BASE = "a1000000"
F4_JOB = UUID("a2000000-0000-4000-8000-000000000001")
F4_CANDIDATE_BASE = "a3000000"
F3_MESSAGE_TEXT = (
    "Si se corta la conexión, tus respuestas ya guardadas se conservan. "
    "Volvé a entrar con tu PIN y seguí donde estabas."
)


def demo_id(base: str, index: int) -> UUID:
    """Return a fixed demo UUID such as ``91000000-...-000000000003``."""
    return UUID(f"{base}-0000-4000-8000-{index:012x}")


class F2Question(NamedTuple):
    type: str
    stem: str
    body: dict[str, Any]
    answer_key: dict[str, Any]
    points: Decimal
    bloom: str
    difficulty: int
    tags: tuple[str, ...]


# One item per objective type, all about the same synthetic 7th-grade class.
F2_QUESTIONS = (
    F2Question(
        type="single_choice",
        stem="¿Cuál es el resultado de 7 × 8?",
        body={
            "options": [
                {"id": "a", "text": "54"},
                {"id": "b", "text": "56"},
                {"id": "c", "text": "62"},
                {"id": "d", "text": "64"},
            ]
        },
        answer_key={"correct": "b"},
        points=Decimal("1.00"),
        bloom="remember",
        difficulty=1,
        tags=("diagnóstico", "números"),
    ),
    F2Question(
        type="multiple_choice",
        stem="Selecciona todos los números primos de la lista.",
        body={
            "options": [
                {"id": "a", "text": "2"},
                {"id": "b", "text": "4"},
                {"id": "c", "text": "5"},
                {"id": "d", "text": "9"},
            ]
        },
        answer_key={"correct": ["a", "c"]},
        points=Decimal("2.00"),
        bloom="understand",
        difficulty=2,
        tags=("diagnóstico", "números"),
    ),
    F2Question(
        type="true_false",
        stem="El número 1 es un número primo.",
        body={},
        answer_key={"correct": False},
        points=Decimal("1.00"),
        bloom="understand",
        difficulty=2,
        tags=("diagnóstico", "números"),
    ),
    F2Question(
        type="short_answer",
        stem="Escribe el resultado de 45 ÷ 9.",
        body={},
        answer_key={"accepted": ["5", "cinco"], "case_sensitive": False},
        points=Decimal("1.00"),
        bloom="apply",
        difficulty=2,
        tags=("diagnóstico", "operaciones"),
    ),
    F2Question(
        type="numeric",
        stem=(
            "Calcula el área de un rectángulo de 6 cm por 4 cm. "
            "Escribe solo el número, en centímetros cuadrados."
        ),
        body={},
        answer_key={"value": "24", "tolerance": "0.5"},
        points=Decimal("1.50"),
        bloom="apply",
        difficulty=3,
        tags=("diagnóstico", "geometría"),
    ),
    F2Question(
        type="fill_blank",
        stem=(
            "Un triángulo tiene {{lados}} lados y la suma de sus ángulos "
            "internos es {{grados}} grados."
        ),
        body={"blanks": [{"id": "lados"}, {"id": "grados"}]},
        answer_key={
            "blanks": {"lados": ["3", "tres"], "grados": ["180"]},
            "case_sensitive": False,
        },
        points=Decimal("2.00"),
        bloom="understand",
        difficulty=2,
        tags=("diagnóstico", "geometría"),
    ),
    F2Question(
        type="matching",
        stem="Relaciona cada operación con su resultado.",
        body={
            "left": [
                {"id": "l1", "text": "12 ÷ 3"},
                {"id": "l2", "text": "9 + 6"},
                {"id": "l3", "text": "5 × 5"},
            ],
            "right": [
                {"id": "r1", "text": "4"},
                {"id": "r2", "text": "15"},
                {"id": "r3", "text": "25"},
            ],
        },
        answer_key={"pairs": {"l1": "r1", "l2": "r2", "l3": "r3"}},
        points=Decimal("2.00"),
        bloom="apply",
        difficulty=3,
        tags=("diagnóstico", "operaciones"),
    ),
    F2Question(
        type="ordering",
        stem="Ordena las fracciones de menor a mayor.",
        body={
            "items": [
                {"id": "f1", "text": "1/2"},
                {"id": "f2", "text": "3/4"},
                {"id": "f3", "text": "5/8"},
                {"id": "f4", "text": "7/8"},
            ]
        },
        answer_key={"order": ["f1", "f3", "f2", "f4"]},
        points=Decimal("1.50"),
        bloom="analyze",
        difficulty=4,
        tags=("diagnóstico", "fracciones"),
    ),
)

# Position-aligned with F2_QUESTIONS: one answer wrong and two partial, so
# objective grading yields 7.58 of 12.00 (score 6.3) for the teacher to grade.
F2_ANSWERS = (
    {"option_id": "b"},
    {"option_ids": ["a"]},
    {"value": False},
    {"text": "Cinco"},
    {"value": "24"},
    {"blanks": {"lados": "3", "grados": "360"}},
    {"pairs": {"l1": "r1", "l2": "r3", "l3": "r3"}},
    {"order": ["f1", "f2", "f3", "f4"]},
)


def main() -> None:
    if environ.get("SEED_DEMO") != "1":
        raise SystemExit("Set SEED_DEMO=1 to confirm this disposable-data seed.")
    if environ.get("APP_ENV", "development").lower() in {"production", "prod"}:
        raise SystemExit("Refusing to seed demo data with APP_ENV=production.")
    url = environ.get("DATABASE_URL", "")
    if not url.startswith("postgresql+psycopg://"):
        raise SystemExit("DATABASE_URL must use the postgresql+psycopg driver.")

    password = token_urlsafe(12)
    encoded = hash_password(password)
    engine = create_engine(url, hide_parameters=True)
    try:
        with engine.begin() as conn:
            conn.execute(
                text("""
                    INSERT INTO tenants (id, slug, name) VALUES
                    (:north, 'demo-north', 'Institución Demo Norte'),
                    (:south, 'demo-south', 'Institución Demo Sur')
                    ON CONFLICT (id) DO NOTHING
                """),
                {"north": NORTH, "south": SOUTH},
            )
            for key, (user_id, email) in USERS.items():
                conn.execute(
                    text("""
                        INSERT INTO users (id, email_normalized, password_hash)
                        VALUES (:id, :email, :password)
                        ON CONFLICT (id) DO UPDATE
                        SET email_normalized = EXCLUDED.email_normalized,
                            password_hash = EXCLUDED.password_hash
                    """),
                    {"id": user_id, "email": email, "password": encoded},
                )
            roles = (
                ("admin", NORTH, "admin"),
                ("teacher", NORTH, "teacher"),
                ("director", NORTH, "director"),
                ("south", SOUTH, "admin"),
                ("curator", NORTH, "curator"),
            )
            for key, tenant, role in roles:
                conn.execute(
                    text("""
                        INSERT INTO memberships (id, tenant_id, user_id, role)
                        VALUES (gen_random_uuid(), :tenant, :user, :role)
                        ON CONFLICT (tenant_id, user_id, role) DO NOTHING
                    """),
                    {"tenant": tenant, "user": USERS[key][0], "role": role},
                )
            for subject_id, tenant, code in (
                (SUBJECT_NORTH, NORTH, "MATH"),
                (SUBJECT_SOUTH, SOUTH, "MATH"),
            ):
                conn.execute(
                    text("""
                        INSERT INTO subjects (id, tenant_id, code, name)
                        VALUES (:id, :tenant, :code, 'Matemática')
                        ON CONFLICT (id) DO NOTHING
                    """),
                    {"id": subject_id, "tenant": tenant, "code": code},
                )
            for group_id, tenant, subject in (
                (GROUP_NORTH, NORTH, SUBJECT_NORTH),
                (GROUP_SOUTH, SOUTH, SUBJECT_SOUTH),
            ):
                conn.execute(
                    text("""
                        INSERT INTO groups
                            (id, tenant_id, subject_id, owner_user_id, school_year, grade, section)
                        VALUES (:id, :tenant, :subject, :owner, 2026, '7', 'A')
                        ON CONFLICT (id) DO NOTHING
                    """),
                    {
                        "id": group_id,
                        "tenant": tenant,
                        "subject": subject,
                        "owner": USERS["teacher" if tenant == NORTH else "south"][0],
                    },
                )
            for student_id, nie, first, last in STUDENTS:
                conn.execute(
                    text("""
                        INSERT INTO students (id, tenant_id, external_id, first_name, last_name)
                        VALUES (:id, :tenant, :nie, :first, :last)
                        ON CONFLICT (id) DO NOTHING
                    """),
                    {
                        "id": student_id,
                        "tenant": NORTH,
                        "nie": nie,
                        "first": first,
                        "last": last,
                    },
                )
            for student_id, _, _, _ in STUDENTS:
                conn.execute(
                    text("""
                        INSERT INTO enrollments (id, tenant_id, group_id, student_id)
                        VALUES (gen_random_uuid(), :tenant, :group, :student)
                        ON CONFLICT (tenant_id, group_id, student_id) DO NOTHING
                    """),
                    {"tenant": NORTH, "group": GROUP_NORTH, "student": student_id},
                )
            conn.execute(
                text("""
                    UPDATE enrollments
                    SET accommodation = CAST(:value AS jsonb)
                    WHERE tenant_id = :tenant AND group_id = :group
                """),
                {
                    "tenant": NORTH,
                    "group": GROUP_NORTH,
                    "value": '{"extra_time_percent":25,"read_aloud":true}',
                },
            )
            conn.execute(
                text("""
                    INSERT INTO curriculum_versions
                        (id, tenant_id, subject_id, label, version)
                    VALUES (:id, :tenant, :subject, 'Malla demo 2026', 1)
                    ON CONFLICT (id) DO NOTHING
                """),
                {"id": VERSION, "tenant": NORTH, "subject": SUBJECT_NORTH},
            )
            conn.execute(
                text("""
                    INSERT INTO curriculum_units
                        (id, tenant_id, version_id, code, name, position)
                    VALUES (:id, :tenant, :version, 'U1', 'Números y operaciones', 0)
                    ON CONFLICT (id) DO NOTHING
                """),
                {"id": UNIT, "tenant": NORTH, "version": VERSION},
            )
            conn.execute(
                text("""
                    INSERT INTO curriculum_objectives
                        (id, tenant_id, unit_id, statement, position)
                    VALUES (:id, :tenant, :unit, 'Resolver operaciones básicas', 0)
                    ON CONFLICT (id) DO NOTHING
                """),
                {"id": OBJECTIVE, "tenant": NORTH, "unit": UNIT},
            )
            conn.execute(
                text("""
                    INSERT INTO curriculum_indicators
                        (id, tenant_id, objective_id, statement, position)
                    VALUES (:id, :tenant, :objective, 'Calcula sumas y restas', 0)
                    ON CONFLICT (id) DO NOTHING
                """),
                {"id": INDICATOR, "tenant": NORTH, "objective": OBJECTIVE},
            )
            # F2: one published exam with eight frozen items, one open
            # assignment, one PIN per student and one submitted attempt.
            # Fixed IDs plus conflict-safe inserts keep the seed re-runnable.
            seeded_at = conn.scalar(text("SELECT now()"))
            starts_at = seeded_at - timedelta(minutes=10)
            ends_at = seeded_at + timedelta(hours=6)
            for position, question in enumerate(F2_QUESTIONS):
                index = position + 1
                question_id = demo_id(F2_QUESTION_BASE, index)
                conn.execute(
                    text("""
                        INSERT INTO questions
                            (id, tenant_id, subject_id, owner_user_id)
                        VALUES (:id, :tenant, :subject, :owner)
                        ON CONFLICT (id) DO NOTHING
                    """),
                    {
                        "id": question_id,
                        "tenant": NORTH,
                        "subject": SUBJECT_NORTH,
                        "owner": USERS["teacher"][0],
                    },
                )
                conn.execute(
                    text("""
                        INSERT INTO question_versions
                            (id, tenant_id, question_id, version, type, stem,
                             body, answer_key, points, bloom, difficulty, tags)
                        VALUES
                            (:id, :tenant, :question, 1, :type, :stem,
                             CAST(:body AS jsonb), CAST(:answer_key AS jsonb),
                             CAST(:points AS numeric(6, 2)), :bloom,
                             :difficulty, CAST(:tags AS jsonb))
                        ON CONFLICT (id) DO NOTHING
                    """),
                    {
                        "id": demo_id(F2_QUESTION_VERSION_BASE, index),
                        "tenant": NORTH,
                        "question": question_id,
                        "type": question.type,
                        "stem": question.stem,
                        "body": json_dumps(question.body, ensure_ascii=False),
                        "answer_key": json_dumps(
                            question.answer_key, ensure_ascii=False
                        ),
                        "points": question.points,
                        "bloom": question.bloom,
                        "difficulty": question.difficulty,
                        "tags": json_dumps(list(question.tags), ensure_ascii=False),
                    },
                )
            conn.execute(
                text("""
                    INSERT INTO assessments
                        (id, tenant_id, subject_id, owner_user_id, name)
                    VALUES (:id, :tenant, :subject, :owner, :name)
                    ON CONFLICT (id) DO NOTHING
                """),
                {
                    "id": F2_ASSESSMENT,
                    "tenant": NORTH,
                    "subject": SUBJECT_NORTH,
                    "owner": USERS["teacher"][0],
                    "name": "Diagnóstico sintético F2",
                },
            )
            # The item trigger rejects inserts into a published version, so the
            # snapshot is written while still a draft and published afterwards.
            conn.execute(
                text("""
                    INSERT INTO exam_versions
                        (id, tenant_id, assessment_id, version, status,
                         blueprint, feedback_policy, published_at)
                    VALUES
                        (:id, :tenant, :assessment, 1, 'draft',
                         CAST(:blueprint AS jsonb), CAST(:policy AS jsonb), NULL)
                    ON CONFLICT (id) DO NOTHING
                """),
                {
                    "id": F2_EXAM_VERSION,
                    "tenant": NORTH,
                    "assessment": F2_ASSESSMENT,
                    "blueprint": json_dumps(
                        {"instructions": "Resuelve cada ítem y entrega una vez."},
                        ensure_ascii=False,
                    ),
                    "policy": json_dumps({"show_score": True, "show_keys": False}),
                },
            )
            for position, question in enumerate(F2_QUESTIONS):
                conn.execute(
                    text("""
                        INSERT INTO version_items
                            (id, tenant_id, exam_version_id,
                             question_version_id, position, max_points)
                        SELECT :id, :tenant, :version, :question_version,
                               :position, CAST(:max_points AS numeric(6, 2))
                        WHERE NOT EXISTS (
                            SELECT 1 FROM version_items
                            WHERE tenant_id = :tenant AND id = :id
                        )
                    """),
                    {
                        "id": demo_id(F2_VERSION_ITEM_BASE, position + 1),
                        "tenant": NORTH,
                        "version": F2_EXAM_VERSION,
                        "question_version": demo_id(
                            F2_QUESTION_VERSION_BASE, position + 1
                        ),
                        "position": position,
                        "max_points": question.points,
                    },
                )
            conn.execute(
                text("""
                    UPDATE exam_versions
                    SET status = 'published', published_at = now()
                    WHERE tenant_id = :tenant AND id = :version
                      AND status = 'draft'
                """),
                {"tenant": NORTH, "version": F2_EXAM_VERSION},
            )
            conn.execute(
                text("""
                    INSERT INTO assignments
                        (id, tenant_id, group_id, exam_version_id, code,
                         starts_at, ends_at, duration_seconds, max_attempts,
                         policy)
                    VALUES
                        (:id, :tenant, :group, :version, :code, :starts_at,
                         :ends_at, :duration, :attempts, CAST(:policy AS jsonb))
                    ON CONFLICT (id) DO NOTHING
                """),
                {
                    "id": F2_ASSIGNMENT,
                    "tenant": NORTH,
                    "group": GROUP_NORTH,
                    "version": F2_EXAM_VERSION,
                    "code": F2_ASSIGNMENT_CODE,
                    "starts_at": starts_at,
                    "ends_at": ends_at,
                    "duration": F2_DURATION_SECONDS,
                    "attempts": F2_MAX_ATTEMPTS,
                    "policy": json_dumps({"order": "fixed", "feedback": "score"}),
                },
            )
            enrollments = {
                target.external_id: target
                for target in group_enrollments(conn, NORTH, GROUP_NORTH)
            }
            for index, (nie, pin) in enumerate(F2_PINS.items(), start=1):
                conn.execute(
                    text("""
                        INSERT INTO enrollment_pins
                            (id, tenant_id, enrollment_id, pin_digest)
                        VALUES (:id, :tenant, :enrollment, :digest)
                        ON CONFLICT (tenant_id, enrollment_id) DO NOTHING
                    """),
                    {
                        "id": demo_id(F2_PIN_BASE, index),
                        "tenant": NORTH,
                        "enrollment": enrollments[nie].enrollment_id,
                        "digest": pin_digest(pin),
                    },
                )
            luis = enrollments["00124"]
            accommodation = conn.scalar(
                text("""
                    SELECT accommodation FROM enrollments
                    WHERE tenant_id = :tenant AND id = :enrollment
                """),
                {"tenant": NORTH, "enrollment": luis.enrollment_id},
            )
            attempt_started_at = seeded_at - timedelta(minutes=30)
            submitted_at = seeded_at - timedelta(minutes=5)
            conn.execute(
                text("""
                    INSERT INTO attempts
                        (id, tenant_id, assignment_id, enrollment_id, student_id,
                         attempt_no, status, started_at, deadline_at,
                         submitted_at, last_seen_at)
                    VALUES
                        (:id, :tenant, :assignment, :enrollment, :student, 1,
                         'submitted', :started_at, :deadline_at, :submitted_at,
                         :submitted_at)
                    ON CONFLICT (id) DO NOTHING
                """),
                {
                    "id": F2_ATTEMPT,
                    "tenant": NORTH,
                    "assignment": F2_ASSIGNMENT,
                    "enrollment": luis.enrollment_id,
                    "student": luis.student_id,
                    "started_at": attempt_started_at,
                    "deadline_at": deadline(
                        attempt_started_at,
                        F2_DURATION_SECONDS,
                        ends_at,
                        accommodation,
                    ),
                    "submitted_at": submitted_at,
                },
            )
            for position, (question, response) in enumerate(
                zip(F2_QUESTIONS, F2_ANSWERS, strict=True)
            ):
                item_id = demo_id(F2_ATTEMPT_ITEM_BASE, position + 1)
                conn.execute(
                    text("""
                        INSERT INTO attempt_items
                            (id, tenant_id, attempt_id, question_version_id,
                             position, max_points)
                        VALUES (:id, :tenant, :attempt, :question_version,
                                :position, CAST(:max_points AS numeric(6, 2)))
                        ON CONFLICT (id) DO NOTHING
                    """),
                    {
                        "id": item_id,
                        "tenant": NORTH,
                        "attempt": F2_ATTEMPT,
                        "question_version": demo_id(
                            F2_QUESTION_VERSION_BASE, position + 1
                        ),
                        "position": position,
                        "max_points": question.points,
                    },
                )
                conn.execute(
                    text("""
                        INSERT INTO answers
                            (id, tenant_id, attempt_item_id, response, revision,
                             server_received_at, updated_at)
                        VALUES
                            (:id, :tenant, :item, CAST(:response AS jsonb), 1,
                             :received_at, :received_at)
                        ON CONFLICT (attempt_item_id) DO NOTHING
                    """),
                    {
                        "id": demo_id(F2_ANSWER_BASE, position + 1),
                        "tenant": NORTH,
                        "item": item_id,
                        "response": json_dumps(response, ensure_ascii=False),
                        "received_at": submitted_at,
                    },
                )

            # F3 live support: an active attempt, technical incidents and a
            # message so the panel has real state to supervise.
            carlos = enrollments["00125"]
            active_started_at = seeded_at - timedelta(minutes=20)
            conn.execute(
                text("""
                    INSERT INTO attempts
                        (id, tenant_id, assignment_id, enrollment_id, student_id,
                         attempt_no, status, started_at, deadline_at,
                         submitted_at, last_seen_at)
                    VALUES
                        (:id, :tenant, :assignment, :enrollment, :student, 1,
                         'active', :started_at, :deadline_at, NULL, :last_seen)
                    ON CONFLICT (id) DO NOTHING
                """),
                {
                    "id": F3_ATTEMPT,
                    "tenant": NORTH,
                    "assignment": F2_ASSIGNMENT,
                    "enrollment": carlos.enrollment_id,
                    "student": carlos.student_id,
                    "started_at": active_started_at,
                    "deadline_at": deadline(
                        active_started_at, F2_DURATION_SECONDS, ends_at, None
                    ),
                    "last_seen": seeded_at - timedelta(seconds=30),
                },
            )
            for position, question in enumerate(F2_QUESTIONS):
                item_id = demo_id(F3_ATTEMPT_ITEM_BASE, position + 1)
                conn.execute(
                    text("""
                        INSERT INTO attempt_items
                            (id, tenant_id, attempt_id, question_version_id,
                             position, max_points)
                        VALUES (:id, :tenant, :attempt, :question_version,
                                :position, CAST(:max_points AS numeric(6, 2)))
                        ON CONFLICT (id) DO NOTHING
                    """),
                    {
                        "id": item_id,
                        "tenant": NORTH,
                        "attempt": F3_ATTEMPT,
                        "question_version": demo_id(
                            F2_QUESTION_VERSION_BASE, position + 1
                        ),
                        "position": position,
                        "max_points": question.points,
                    },
                )
                if position >= 2:
                    continue
                conn.execute(
                    text("""
                        INSERT INTO answers
                            (id, tenant_id, attempt_item_id, response, revision,
                             server_received_at, updated_at)
                        VALUES
                            (:id, :tenant, :item, CAST(:response AS jsonb), 1,
                             :received_at, :received_at)
                        ON CONFLICT (attempt_item_id) DO NOTHING
                    """),
                    {
                        "id": demo_id(F3_ANSWER_BASE, position + 1),
                        "tenant": NORTH,
                        "item": item_id,
                        "response": json_dumps(
                            F2_ANSWERS[position], ensure_ascii=False
                        ),
                        "received_at": seeded_at - timedelta(minutes=15),
                    },
                )

            focus_incident = demo_id(F3_INCIDENT_BASE, 1)
            connection_incident = demo_id(F3_INCIDENT_BASE, 2)
            conn.execute(
                text("""
                    INSERT INTO incidents
                        (id, tenant_id, attempt_id, kind, severity,
                         first_occurred_at, last_occurred_at, occurrences, state)
                    VALUES
                        (:id, :tenant, :attempt, 'focus_lost', 'notice',
                         :first_at, :last_at, 2, 'open')
                    ON CONFLICT (id) DO NOTHING
                """),
                {
                    "id": focus_incident,
                    "tenant": NORTH,
                    "attempt": F3_ATTEMPT,
                    "first_at": seeded_at - timedelta(minutes=10),
                    "last_at": seeded_at - timedelta(minutes=5),
                },
            )
            conn.execute(
                text("""
                    INSERT INTO incidents
                        (id, tenant_id, attempt_id, kind, severity,
                         first_occurred_at, last_occurred_at, occurrences, state,
                         resolved_by, resolved_at, resolution_note)
                    VALUES
                        (:id, :tenant, :attempt, 'connection_lost', 'info',
                         :at, :at, 1, 'resolved', :actor, :at,
                         'Se restableció la conexión y el intento siguió sin '
                         'perder respuestas.')
                    ON CONFLICT (id) DO NOTHING
                """),
                {
                    "id": connection_incident,
                    "tenant": NORTH,
                    "attempt": F3_ATTEMPT,
                    "at": seeded_at - timedelta(minutes=8),
                    "actor": USERS["teacher"][0],
                },
            )
            for index, event_type in enumerate(
                ("visibility_hidden", "visibility_hidden", "network_lost"), start=1
            ):
                conn.execute(
                    text("""
                        INSERT INTO attempt_events
                            (id, tenant_id, attempt_id, event_uuid, type,
                             occurred_at, received_at, payload)
                        VALUES
                            (:id, :tenant, :attempt, :event_uuid, :type,
                             :occurred_at, :occurred_at, '{}'::jsonb)
                        ON CONFLICT (tenant_id, attempt_id, event_uuid) DO NOTHING
                    """),
                    {
                        "id": demo_id(F3_EVENT_BASE, index),
                        "tenant": NORTH,
                        "attempt": F3_ATTEMPT,
                        "event_uuid": demo_id(F3_EVENT_BASE, index),
                        "type": event_type,
                        "occurred_at": seeded_at
                        - timedelta(minutes=10 if index == 1 else 6),
                    },
                )
            conn.execute(
                text("""
                    INSERT INTO attempt_messages
                        (id, tenant_id, attempt_id, author_user_id, body,
                         created_at, acknowledged_at)
                    VALUES
                        (:id, :tenant, :attempt, :author, :body, :created_at, NULL)
                    ON CONFLICT (id) DO NOTHING
                """),
                {
                    "id": F3_MESSAGE,
                    "tenant": NORTH,
                    "attempt": F3_ATTEMPT,
                    "author": USERS["teacher"][0],
                    "body": F3_MESSAGE_TEXT,
                    "created_at": seeded_at - timedelta(minutes=3),
                },
            )
            conn.execute(
                text("""
                    INSERT INTO assignment_sequences
                        (tenant_id, assignment_id, last_sequence)
                    VALUES (:tenant, :assignment, 4)
                    ON CONFLICT (tenant_id, assignment_id) DO UPDATE
                    SET last_sequence = GREATEST(
                        assignment_sequences.last_sequence, EXCLUDED.last_sequence
                    )
                """),
                {"tenant": NORTH, "assignment": F2_ASSIGNMENT},
            )

            # F4 curated library and a finished synthetic generation job.
            library_rows = (
                {
                    "position": 1,
                    "type": "single_choice",
                    "stem": "¿Qué fracción equivale a 0,5?",
                    "body": {
                        "options": [
                            {"id": "a", "text": "1/2"},
                            {"id": "b", "text": "1/3"},
                            {"id": "c", "text": "2/5"},
                        ]
                    },
                    "answer_key": {"correct": "a"},
                    "points": Decimal("1.00"),
                    "bloom": "remember",
                    "difficulty": 1,
                    "tags": ["fracciones", "biblioteca"],
                    "license": "CC BY-SA 4.0",
                    "alt_text": None,
                    "source": "Banco sintético de demostración",
                    "status": "approved",
                },
                {
                    "position": 2,
                    "type": "short_answer",
                    "stem": "Escribe el resultado de 9 × 4.",
                    "body": {},
                    "answer_key": {
                        "accepted": ["36", "treinta y seis"],
                        "case_sensitive": False,
                    },
                    "points": Decimal("1.50"),
                    "bloom": "apply",
                    "difficulty": 2,
                    "tags": ["multiplicación", "biblioteca"],
                    "license": "CC BY 4.0",
                    "alt_text": None,
                    "source": "Banco sintético de demostración",
                    "status": "in_review",
                },
                {
                    "position": 3,
                    "type": "numeric",
                    "stem": "Calcula el perímetro de un cuadrado de 5 cm de lado.",
                    "body": {},
                    "answer_key": {"value": "20", "tolerance": "0.01"},
                    "points": Decimal("2.00"),
                    "bloom": "apply",
                    "difficulty": 3,
                    "tags": ["geometría", "biblioteca"],
                    "license": "CC BY 4.0",
                    "alt_text": None,
                    "source": "Banco sintético de demostración",
                    "status": "draft",
                },
            )
            for row in library_rows:
                approved = row["status"] == "approved"
                conn.execute(
                    text("""
                        INSERT INTO library_items
                            (id, tenant_id, subject_id, created_by, type, stem,
                             body, answer_key, points, bloom, difficulty, tags,
                             license, alt_text, source, status, reviewed_by,
                             reviewed_at, review_note)
                        VALUES
                            (:id, :tenant, :subject, :author, :type, :stem,
                             CAST(:body AS jsonb), CAST(:answer_key AS jsonb),
                             CAST(:points AS numeric(6, 2)), :bloom, :difficulty,
                             :tags, :license, :alt_text, :source, :status,
                             :reviewer, :reviewed_at, :review_note)
                        ON CONFLICT (id) DO NOTHING
                    """),
                    {
                        "id": demo_id(F4_LIBRARY_BASE, row["position"]),
                        "tenant": NORTH,
                        "subject": SUBJECT_NORTH,
                        "author": USERS["teacher"][0],
                        "type": row["type"],
                        "stem": row["stem"],
                        "body": json_dumps(row["body"], ensure_ascii=False),
                        "answer_key": json_dumps(row["answer_key"], ensure_ascii=False),
                        "points": row["points"],
                        "bloom": row["bloom"],
                        "difficulty": row["difficulty"],
                        "tags": row["tags"],
                        "license": row["license"],
                        "alt_text": row["alt_text"],
                        "source": row["source"],
                        "status": row["status"],
                        "reviewer": USERS["curator"][0] if approved else None,
                        "reviewed_at": seeded_at - timedelta(minutes=40)
                        if approved
                        else None,
                        "review_note": "Aprobado en la demo sintética."
                        if approved
                        else None,
                    },
                )

            conn.execute(
                text("""
                    INSERT INTO ai_jobs
                        (id, tenant_id, kind, status, actor_user_id, request,
                         result, attempts, latency_ms, tokens, cost_micros,
                         correlation_id, created_at, started_at, finished_at)
                    VALUES
                        (:id, :tenant, 'generate_items', 'succeeded', :actor,
                         CAST(:request AS jsonb), CAST(:result AS jsonb), 1, 12,
                         0, 0, gen_random_uuid(), :created_at, :created_at,
                         :created_at)
                    ON CONFLICT (id) DO NOTHING
                """),
                {
                    "id": F4_JOB,
                    "tenant": NORTH,
                    "actor": USERS["teacher"][0],
                    "request": json_dumps(
                        {
                            "topic": "Fracciones equivalentes",
                            "subject_id": str(SUBJECT_NORTH),
                            "bloom": "remember",
                            "difficulty": 2,
                            "count": 2,
                            "types": ["single_choice", "true_false"],
                            "language": "es-SV",
                            "points": "1.00",
                        },
                        ensure_ascii=False,
                    ),
                    "result": json_dumps({"candidates": 2}),
                    "created_at": seeded_at - timedelta(minutes=25),
                },
            )
            for position, payload in enumerate(
                (
                    {
                        "type": "single_choice",
                        "stem": "¿Cuál de estas fracciones equivale a 1/2?",
                        "body": {
                            "options": [
                                {"id": "a", "text": "2/4"},
                                {"id": "b", "text": "2/3"},
                                {"id": "c", "text": "3/5"},
                            ]
                        },
                        "answer_key": {"correct": "a"},
                        "points": "1.00",
                        "bloom": "remember",
                        "difficulty": 1,
                        "tags": ["fracciones"],
                    },
                    {
                        "type": "true_false",
                        "stem": "3/6 y 1/2 representan la misma cantidad.",
                        "body": {},
                        "answer_key": {"correct": True},
                        "points": "1.00",
                        "bloom": "understand",
                        "difficulty": 2,
                        "tags": ["fracciones"],
                    },
                ),
                start=1,
            ):
                conn.execute(
                    text("""
                        INSERT INTO ai_candidates
                            (id, tenant_id, job_id, position, payload, status)
                        VALUES
                            (:id, :tenant, :job, :position,
                             CAST(:payload AS jsonb), 'proposed')
                        ON CONFLICT (tenant_id, job_id, position) DO NOTHING
                    """),
                    {
                        "id": demo_id(F4_CANDIDATE_BASE, position),
                        "tenant": NORTH,
                        "job": F4_JOB,
                        "position": position - 1,
                        "payload": json_dumps(payload, ensure_ascii=False),
                    },
                )

            # F6 gradebook: one published policy and entries that exercise
            # confirmed, pending and absent states (8x0.4 + 7x0.6 = 7.40).
            conn.execute(
                text("""
                    INSERT INTO grading_policies
                        (id, tenant_id, period_label, version, status, weights,
                         absent_as_zero, recovery_precedence, created_by,
                         created_at, published_at)
                    VALUES
                        (:id, :tenant, '2026-1', 1, 'published',
                         CAST(:weights AS jsonb), FALSE, 'original', :author,
                         :created_at, :created_at)
                    ON CONFLICT (id) DO NOTHING
                """),
                {
                    "id": F6_POLICY,
                    "tenant": NORTH,
                    "weights": json_dumps(
                        [
                            {"category": "evaluaciones", "weight": 40},
                            {"category": "tareas", "weight": 60},
                        ]
                    ),
                    "author": USERS["admin"][0],
                    "created_at": seeded_at - timedelta(days=1),
                },
            )
            gradebook_rows = (
                (
                    ANA_STUDENT,
                    "evaluaciones",
                    "Diagnóstico sintético F2",
                    "8.00",
                    "10.00",
                    "confirmed",
                ),
                (
                    ANA_STUDENT,
                    "tareas",
                    "Tarea de fracciones",
                    "7.00",
                    "10.00",
                    "confirmed",
                ),
                (
                    CARLOS_STUDENT,
                    "tareas",
                    "Tarea pendiente de corrección",
                    None,
                    "10.00",
                    "pending",
                ),
                (
                    LUIS_STUDENT,
                    "evaluaciones",
                    "Evaluación no rendida",
                    None,
                    "10.00",
                    "absent",
                ),
            )
            for index, row in enumerate(gradebook_rows, start=1):
                student_id, category, label, points, maximum, status = row
                conn.execute(
                    text("""
                        INSERT INTO gradebook_entries
                            (id, tenant_id, policy_id, student_id, period_label,
                             category, source, label, points, max_points, status,
                             created_by, created_at)
                        VALUES
                            (:id, :tenant, :policy, :student, '2026-1',
                             :category, 'manual', :label,
                             CAST(:points AS numeric(6, 2)),
                             CAST(:max_points AS numeric(6, 2)), :status,
                             :author, :created_at)
                        ON CONFLICT (id) DO NOTHING
                    """),
                    {
                        "id": demo_id(F6_ENTRY_BASE, index),
                        "tenant": NORTH,
                        "policy": F6_POLICY,
                        "student": student_id,
                        "category": category,
                        "label": label,
                        "points": points,
                        "max_points": maximum,
                        "status": status,
                        "author": USERS["teacher"][0],
                        "created_at": seeded_at - timedelta(hours=2),
                    },
                )
    finally:
        engine.dispose()

    print("Datos sintéticos de F1 y F2 listos. No usar en producción.")
    print(f"Contraseña para todos los usuarios: {password}")
    print(f"Institución Norte: {NORTH} (slug demo-north)")
    print(f"Institución Sur:   {SOUTH} (slug demo-south)")
    print(
        "Usuarios: admin@demo.test, docente@demo.test, direccion@demo.test, admin.sur@demo.test"
    )
    print(f"Materia y grupo Norte: {SUBJECT_NORTH} / {GROUP_NORTH}")
    print(f"Currículo Norte: {VERSION}")
    print("API interactiva: http://127.0.0.1:8000/docs")
    print("")
    print("F2 · Diagnóstico sintético publicado para el grupo Norte.")
    print(f"Código de asignación: {F2_ASSIGNMENT_CODE}")
    names = {nie: (first, last) for _, nie, first, last in STUDENTS}
    for nie, pin in F2_PINS.items():
        first, last = names[nie]
        print(f"PIN de {nie} {first} {last}: {pin}")
    print(
        "Ana inicia un intento desde el portal estudiantil; Luis ya tiene un "
        "intento entregado listo para calificar."
    )
    print("")
    print("F3 · Soporte en vivo sobre la misma asignación.")
    print(
        "Carlos tiene un intento activo con dos respuestas, una incidencia "
        "abierta (2 ocurrencias), una resuelta y un mensaje sin leer."
    )
    print("Abrí el panel en http://localhost:5173/app/f3 con la cuenta docente.")
    print("")
    print("F4 · IA y biblioteca curada.")
    print(
        "Hay un job sintético terminado con dos candidatos propuestos y tres "
        "ítems de biblioteca: aprobado, en revisión y borrador."
    )
    print(
        "Cuenta de curaduría: curador@demo.test (aprueba o rechaza ítems). "
        "Abrí http://localhost:5173/app/f4"
    )
    print("")
    print("F6 · Libro y analítica.")
    print(
        "Política publicada 2026-1 (40 % evaluaciones, 60 % tareas) con Ana "
        "confirmada (7.40), Carlos pendiente y Luis ausente."
    )
    print("Abrí http://localhost:5173/app/f6")


if __name__ == "__main__":
    main()
