"""Create disposable synthetic data for the F1 preview.

Run only against a disposable development database with migrations applied:

    SEED_DEMO=1 DATABASE_URL=postgresql+psycopg://... uv run python scripts/seed_demo.py

The script prints a random demo password and fixed synthetic tenant IDs. It
does not create real people or real institutional data.
"""

from os import environ
from pathlib import Path
from secrets import token_urlsafe
from sys import path as sys_path
from uuid import UUID

from sqlalchemy import create_engine, text

sys_path.insert(0, str(Path(__file__).resolve().parents[1]))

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
}

STUDENTS = (
    (UUID("80000000-0000-4000-8000-000000000001"), "00123", "Ana", "Lopez"),
    (UUID("80000000-0000-4000-8000-000000000002"), "00124", "Luis", "Perez"),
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
    finally:
        engine.dispose()

    print("Datos sintéticos de F1 listos. No usar en producción.")
    print(f"Contraseña para todos los usuarios: {password}")
    print(f"Institución Norte: {NORTH} (slug demo-north)")
    print(f"Institución Sur:   {SOUTH} (slug demo-south)")
    print(
        "Usuarios: admin@demo.test, docente@demo.test, direccion@demo.test, admin.sur@demo.test"
    )
    print(f"Materia y grupo Norte: {SUBJECT_NORTH} / {GROUP_NORTH}")
    print(f"Currículo Norte: {VERSION}")
    print("API interactiva: http://127.0.0.1:8000/docs")


if __name__ == "__main__":
    main()
