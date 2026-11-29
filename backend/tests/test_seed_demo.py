"""Verify the synthetic F2 demo seed against a migrated disposable schema."""

import json
import os
import re
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.assessments import api as assessments_api
from app.assessments import store as assessments_store
from app.attempts.domain import deadline, pin_digest
from app.grading import store as grading_store

BACKEND = Path(__file__).resolve().parents[1]
SCRIPT = BACKEND / "scripts" / "seed_demo.py"

NORTH = UUID("00000000-0000-4000-8000-000000000001")
GROUP_NORTH = UUID("20000000-0000-4000-8000-000000000001")
ASSESSMENT = UUID("93000000-0000-4000-8000-000000000001")
EXAM_VERSION = UUID("94000000-0000-4000-8000-000000000001")
ASSIGNMENT = UUID("96000000-0000-4000-8000-000000000001")
LUIS_ATTEMPT = UUID("97000000-0000-4000-8000-000000000001")
CARLOS_ATTEMPT = UUID("9b000000-0000-4000-8000-000000000001")
ANA = "00123"
LUIS = "00124"
CARLOS = "00125"
PIN_LINE = re.compile(r"PIN de (\d+) [^:\n]+: (\S+)")
CODE_LINE = re.compile(r"Código de asignación: (\S+)")

QUESTION_TYPES = {
    "single_choice",
    "multiple_choice",
    "true_false",
    "short_answer",
    "numeric",
    "fill_blank",
    "matching",
    "ordering",
}

SEEDED_TABLES = (
    "tenants",
    "users",
    "memberships",
    "subjects",
    "groups",
    "students",
    "enrollments",
    "questions",
    "question_versions",
    "assessments",
    "exam_versions",
    "version_items",
    "assignments",
    "enrollment_pins",
    "attempts",
    "attempt_items",
    "answers",
    "grade_revisions",
    "audit_events",
    "attempt_events",
    "incidents",
    "attempt_messages",
    "attempt_commands",
    "assignment_sequences",
    "library_items",
    "ai_jobs",
    "ai_candidates",
    "grading_policies",
    "gradebook_entries",
)


@pytest.fixture
def database():
    raw = os.environ.get("TEST_DATABASE_URL")
    if not raw:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")
    schema = f"seed_demo_{uuid4().hex}"
    admin_engine = create_engine(raw, hide_parameters=True)
    with admin_engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    url = make_url(raw).update_query_dict({"options": f"-csearch_path={schema}"})
    engine = create_engine(url, hide_parameters=True)
    try:
        config = Config(str(BACKEND / "alembic.ini"))
        with engine.begin() as conn:
            config.attributes["connection"] = conn
            command.upgrade(config, "head")
        yield engine, url.render_as_string(hide_password=False)
    finally:
        engine.dispose()
        with admin_engine.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin_engine.dispose()


def _seed(url: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT)],
        env={
            **os.environ,
            "DATABASE_URL": url,
            "SEED_DEMO": "1",
            "APP_ENV": "development",
        },
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


def _snapshot(engine) -> tuple:
    with engine.connect() as conn:
        counts = {
            table: conn.scalar(text(f"SELECT count(*) FROM {table}"))
            for table in SEEDED_TABLES
        }
        digests = [
            bytes(row)
            for row in conn.scalars(
                text("SELECT pin_digest FROM enrollment_pins ORDER BY pin_digest")
            )
        ]
        answers = [
            (row.id, row.revision)
            for row in conn.execute(
                text("SELECT id, revision FROM answers ORDER BY id")
            )
        ]
        attempt = conn.execute(
            text("""
                SELECT status, started_at, deadline_at, submitted_at
                FROM attempts WHERE tenant_id = :tenant AND id = :attempt
            """),
            {"tenant": NORTH, "attempt": LUIS_ATTEMPT},
        ).one_or_none()
    return counts, digests, answers, attempt


def test_seed_demo_publishes_f2_exam_and_prints_demo_access(database):
    engine, url = database
    seeded = _seed(url)
    assert seeded.returncode == 0, seeded.stderr
    assert seeded.stderr == ""

    code_match = CODE_LINE.search(seeded.stdout)
    assert code_match is not None
    code = code_match.group(1)
    assert re.fullmatch(r"[A-Z0-9]{8}", code)
    pins = dict(PIN_LINE.findall(seeded.stdout))
    assert set(pins) == {ANA, LUIS, CARLOS}
    assert all(re.fullmatch(r"[A-Za-z0-9_-]{12}", pin) for pin in pins.values())
    assert len(set(pins.values())) == 3
    for pin in pins.values():
        assert pin_digest(pin).hex() not in seeded.stdout
    assert "Ana inicia un intento" in seeded.stdout
    assert "Luis ya tiene un" in seeded.stdout

    counts, digests, answers, attempt = _snapshot(engine)
    assert counts == {
        "tenants": 2,
        "users": 5,
        "memberships": 5,
        "subjects": 2,
        "groups": 2,
        "students": 3,
        "enrollments": 3,
        "questions": 8,
        "question_versions": 8,
        "assessments": 1,
        "exam_versions": 1,
        "version_items": 8,
        "assignments": 1,
        "enrollment_pins": 3,
        "attempts": 2,
        "attempt_items": 16,
        "answers": 10,
        "grade_revisions": 0,
        "audit_events": 0,
        "attempt_events": 3,
        "incidents": 2,
        "attempt_messages": 1,
        "attempt_commands": 0,
        "assignment_sequences": 1,
        "library_items": 3,
        "ai_jobs": 1,
        "ai_candidates": 2,
        "grading_policies": 1,
        "gradebook_entries": 4,
    }

    with engine.connect() as conn:
        stored_pins = {
            row.external_id: bytes(row.pin_digest)
            for row in conn.execute(
                text("""
                    SELECT s.external_id, p.pin_digest
                    FROM enrollment_pins AS p
                    JOIN enrollments AS e
                      ON e.tenant_id = p.tenant_id AND e.id = p.enrollment_id
                    JOIN students AS s
                      ON s.tenant_id = e.tenant_id AND s.id = e.student_id
                    WHERE p.tenant_id = :tenant
                """),
                {"tenant": NORTH},
            )
        }
        items = conn.execute(
            text("""
                SELECT i.position, i.max_points, qv.type, qv.points
                FROM version_items AS i
                JOIN question_versions AS qv
                  ON qv.tenant_id = i.tenant_id
                 AND qv.id = i.question_version_id
                WHERE i.tenant_id = :tenant AND i.exam_version_id = :version
                ORDER BY i.position
            """),
            {"tenant": NORTH, "version": EXAM_VERSION},
        ).all()
        keyed = conn.scalar(
            text("""
                SELECT count(*) FROM question_versions
                WHERE tenant_id = :tenant AND answer_key <> '{}'::jsonb
            """),
            {"tenant": NORTH},
        )
        version = assessments_store.version(conn, NORTH, ASSESSMENT, 1)
        assert version is not None
        projection = assessments_api.version_view(conn, NORTH, version)
        assignment = assessments_store.assignment(conn, NORTH, ASSIGNMENT)
        assert assignment is not None
        now = conn.scalar(text("SELECT now()"))
        accommodation = conn.scalar(
            text("""
                SELECT e.accommodation
                FROM enrollments AS e
                JOIN students AS s
                  ON s.tenant_id = e.tenant_id AND s.id = e.student_id
                WHERE e.tenant_id = :tenant AND s.external_id = :nie
            """),
            {"tenant": NORTH, "nie": LUIS},
        )
        panel = grading_store.panel_rows(conn, NORTH, ASSIGNMENT, GROUP_NORTH)

    assert stored_pins == {
        ANA: pin_digest(pins[ANA]),
        LUIS: pin_digest(pins[LUIS]),
        CARLOS: pin_digest(pins[CARLOS]),
    }
    assert len(digests) == 3
    assert all(len(digest) == 32 for digest in digests)
    assert len(set(digests)) == 3

    assert [item.position for item in items] == list(range(8))
    assert {item.type for item in items} == QUESTION_TYPES
    assert [item.max_points for item in items] == [item.points for item in items]
    assert keyed == 8

    assert version.status == "published"
    assert version.published_at is not None
    assert len(projection["items"]) == 8
    assert "answer_key" not in json.dumps(projection)

    assert assignment.code == code
    assert assignment.duration_seconds == 3600
    assert assignment.max_attempts == 2
    assert assignment.policy == {"order": "fixed", "feedback": "score"}
    assert assignment.starts_at <= now < assignment.ends_at
    assert now + timedelta(seconds=3600) <= assignment.ends_at

    panel_status = {row.external_id: row.status for row in panel}
    assert panel_status == {ANA: "absent", LUIS: "submitted", CARLOS: "active"}
    assert all(
        (row.earned_points, row.max_points, row.score) == (None, None, None)
        for row in panel
    )

    assert attempt.status == "submitted"
    assert attempt.submitted_at is not None
    assert attempt.deadline_at == deadline(
        attempt.started_at, 3600, assignment.ends_at, accommodation
    )
    assert {revision for _, revision in answers} == {1}

    with engine.connect() as conn:
        totals = conn.execute(
            text("""
                SELECT earned_points, max_points, score FROM attempts
                WHERE tenant_id = :tenant AND id = :attempt
            """),
            {"tenant": NORTH, "attempt": LUIS_ATTEMPT},
        ).one()
        responses = [
            row.response
            for row in conn.execute(
                text("""
                    SELECT a.response
                    FROM answers AS a
                    JOIN attempt_items AS i
                      ON i.tenant_id = a.tenant_id AND i.id = a.attempt_item_id
                    WHERE i.tenant_id = :tenant AND i.attempt_id = :attempt
                """),
                {"tenant": NORTH, "attempt": LUIS_ATTEMPT},
            )
        ]
    assert (totals.earned_points, totals.max_points, totals.score) == (None, None, None)
    assert all(isinstance(response, dict) for response in responses)

    with engine.connect() as conn:
        active = conn.execute(
            text("""
                SELECT status, paused_at, extra_attempts
                FROM attempts
                WHERE tenant_id = :tenant AND id = :attempt
            """),
            {"tenant": NORTH, "attempt": CARLOS_ATTEMPT},
        ).one()
        active_answers = conn.scalar(
            text("""
                SELECT count(*)
                FROM answers AS a
                JOIN attempt_items AS i
                  ON i.tenant_id = a.tenant_id AND i.id = a.attempt_item_id
                WHERE i.tenant_id = :tenant AND i.attempt_id = :attempt
            """),
            {"tenant": NORTH, "attempt": CARLOS_ATTEMPT},
        )
        incidents = {
            row.kind: (row.state, row.occurrences)
            for row in conn.execute(
                text("""
                    SELECT kind, state, occurrences FROM incidents
                    WHERE tenant_id = :tenant AND attempt_id = :attempt
                """),
                {"tenant": NORTH, "attempt": CARLOS_ATTEMPT},
            )
        }
        message = conn.execute(
            text("""
                SELECT acknowledged_at, char_length(body) AS size
                FROM attempt_messages
                WHERE tenant_id = :tenant AND attempt_id = :attempt
            """),
            {"tenant": NORTH, "attempt": CARLOS_ATTEMPT},
        ).one()
        sequence = conn.scalar(
            text("""
                SELECT last_sequence FROM assignment_sequences
                WHERE tenant_id = :tenant AND assignment_id = :assignment
            """),
            {"tenant": NORTH, "assignment": ASSIGNMENT},
        )
        event_types = sorted(
            conn.scalars(
                text("""
                    SELECT type FROM attempt_events
                    WHERE tenant_id = :tenant AND attempt_id = :attempt
                """),
                {"tenant": NORTH, "attempt": CARLOS_ATTEMPT},
            )
        )

    assert (active.status, active.paused_at, active.extra_attempts) == (
        "active",
        None,
        0,
    )
    assert active_answers == 2
    assert incidents == {
        "focus_lost": ("open", 2),
        "connection_lost": ("resolved", 1),
    }
    assert message.acknowledged_at is None and message.size > 0
    assert sequence == 4
    assert event_types == ["network_lost", "visibility_hidden", "visibility_hidden"]

    with engine.connect() as conn:
        library = {
            row.status: (row.type, row.license, row.answer_key)
            for row in conn.execute(
                text("SELECT status, type, license, answer_key FROM library_items")
            )
        }
        job = conn.execute(text("SELECT status, kind, error_code FROM ai_jobs")).one()
        candidates = conn.execute(
            text("SELECT status, position FROM ai_candidates ORDER BY position")
        ).all()

    assert set(library) == {"approved", "in_review", "draft"}
    assert library["approved"][0] == "single_choice"
    assert library["approved"][1] == "CC BY-SA 4.0"
    assert library["approved"][2] == {"correct": "a"}
    assert (job.status, job.kind, job.error_code) == (
        "succeeded",
        "generate_items",
        None,
    )
    assert [(row.status, row.position) for row in candidates] == [
        ("proposed", 0),
        ("proposed", 1),
    ]

    with engine.connect() as conn:
        policy = conn.execute(
            text(
                "SELECT status, version, weights, absent_as_zero FROM grading_policies"
            )
        ).one()
        entries = {
            row.status: row.count
            for row in conn.execute(
                text(
                    "SELECT status, count(*) AS count FROM gradebook_entries "
                    "GROUP BY status"
                )
            )
        }

    assert (policy.status, policy.version) == ("published", 1)
    assert policy.weights == [
        {"category": "evaluaciones", "weight": 40},
        {"category": "tareas", "weight": 60},
    ]
    assert policy.absent_as_zero is False
    assert entries == {"confirmed": 2, "pending": 1, "absent": 1}


def test_seed_demo_second_run_adds_no_rows(database):
    engine, url = database
    first = _seed(url)
    assert first.returncode == 0, first.stderr
    before = _snapshot(engine)

    second = _seed(url)
    assert second.returncode == 0, second.stderr
    after = _snapshot(engine)

    assert after == before
    assert CODE_LINE.search(second.stdout).group(1) == CODE_LINE.search(
        first.stdout
    ).group(1)
    assert dict(PIN_LINE.findall(second.stdout)) == dict(PIN_LINE.findall(first.stdout))
