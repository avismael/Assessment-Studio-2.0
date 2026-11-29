import json
import re
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from test_support_events import (
    ORIGIN,
    answer,
    begin,
    command,
    counts,
    event,
    generate_pins,
    login,
    make_exam,
    make_question,
    post_events,
    submit,
    support_environment,
    support_state,
    write_headers,
)


@pytest.fixture
def scenario():
    yield from support_environment()


LIVE_FIELDS = {
    "id",
    "code",
    "starts_at",
    "ends_at",
    "duration_seconds",
    "max_attempts",
}
ATTEMPT_FIELDS = {
    "attempt_id",
    "status",
    "student",
    "connection",
    "last_seen_at",
    "paused",
    "paused_at",
    "deadline_at",
    "answered",
    "total",
    "open_incidents",
    "unread_messages",
}
STUDENT_FIELDS = {"external_id", "first_name", "last_name"}
INCIDENT_FIELDS = {
    "id",
    "kind",
    "severity",
    "state",
    "occurrences",
    "last_occurred_at",
}


def live(client: TestClient, tenant_id, assignment_id: str):
    return client.get(f"/api/v1/tenants/{tenant_id}/assignments/{assignment_id}/live")


def timeline(client: TestClient, tenant_id, attempt_id: str):
    return client.get(f"/api/v1/tenants/{tenant_id}/attempts/{attempt_id}/timeline")


def incident_id(client: TestClient, tenant_id, attempt_id: str) -> str:
    response = timeline(client, tenant_id, attempt_id)
    assert response.status_code == 200, response.text
    return next(
        row["id"] for row in response.json()["incidents"] if row["state"] == "open"
    )


def resolve(
    client: TestClient, csrf: str, tenant_id, incident: str, note: str = "Synthetic"
):
    return client.post(
        f"/api/v1/tenants/{tenant_id}/incidents/{incident}/resolve",
        json={"note": note},
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
    )


def attempt_by_external(body: dict, external_id: str) -> dict:
    return next(
        row for row in body["attempts"] if row["student"]["external_id"] == external_id
    )


def test_live_snapshot_contract_and_counters(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine, questions=2)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        first = stack.enter_context(TestClient(app, base_url=ORIGIN))
        first_csrf, first_attempt = begin(first, "north", assignment, "00123", pins)
        second = stack.enter_context(TestClient(app, base_url=ORIGIN))
        begin(second, "north", assignment, "00124", pins)

        attempt_id = first_attempt["attempt_id"]
        assert (
            answer(
                first,
                first_csrf,
                attempt_id,
                first_attempt["items"][0]["item_id"],
                {"response": {"value": True}},
            ).status_code
            == 200
        )
        assert (
            post_events(
                first,
                first_csrf,
                attempt_id,
                [event("visibility_hidden"), event("visibility_hidden")],
            ).status_code
            == 200
        )
        assert (
            command(
                teacher,
                csrf,
                ids["north"],
                attempt_id,
                "live-message-0001",
                "message",
                payload={"body": "Mensaje visible"},
            ).status_code
            == 200
        )

        response = live(teacher, ids["north"], assignment["id"])
        assert response.status_code == 200, response.text
        body = response.json()
        assert set(body) == {"assignment", "generated_at", "attempts"}
        assert set(body["assignment"]) == LIVE_FIELDS
        assert body["assignment"]["id"] == assignment["id"]
        assert body["assignment"]["code"] == assignment["code"]
        assert len(body["attempts"]) == 2
        for row in body["attempts"]:
            assert set(row) == ATTEMPT_FIELDS
            assert set(row["student"]) == STUDENT_FIELDS
            assert row["paused"] is False
            assert row["paused_at"] is None
            assert row["total"] == 2
            for incident in row["open_incidents"]:
                assert set(incident) == INCIDENT_FIELDS

        ana = attempt_by_external(body, "00123")
        beto = attempt_by_external(body, "00124")
        assert ana["student"] == {
            "external_id": "00123",
            "first_name": "Ana",
            "last_name": "Lopez",
        }
        assert ana["answered"] == 1
        assert ana["unread_messages"] == 1
        assert ana["open_incidents"] == [
            {
                "id": ana["open_incidents"][0]["id"],
                "kind": "focus_lost",
                "severity": "notice",
                "state": "open",
                "occurrences": 2,
                "last_occurred_at": ana["open_incidents"][0]["last_occurred_at"],
            }
        ]
        assert beto["answered"] == 0
        assert beto["unread_messages"] == 0
        assert beto["open_incidents"] == []

        text_body = json.dumps(body)
        for secret in ("nie", "pin", "answer_key", "response", "score"):
            assert secret not in text_body


def test_connection_classification_thresholds(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]

        def connection(age_seconds: int, status: str | None = None) -> str:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "UPDATE attempts SET last_seen_at = "
                        "now() - make_interval(secs => :age) WHERE id = :attempt"
                    ),
                    {"age": age_seconds, "attempt": attempt_id},
                )
                if status is not None:
                    conn.execute(
                        text(
                            "UPDATE attempts SET status = :status WHERE id = :attempt"
                        ),
                        {"status": status, "attempt": attempt_id},
                    )
            response = live(teacher, ids["north"], assignment["id"])
            assert response.status_code == 200, response.text
            return attempt_by_external(response.json(), "00123")["connection"]

        assert connection(30) == "connected"
        assert connection(100) == "stale"
        assert connection(400) == "offline"
        assert connection(100, status="submitted") == "connected"
        assert connection(400, status="submitted") == "offline"


def test_live_and_timeline_permissions(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        _, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]

        for email, status in (
            ("admin", 200),
            ("director", 200),
            ("supervisor", 200),
        ):
            actor = stack.enter_context(TestClient(app, base_url=ORIGIN))
            login(actor, emails[email], ids["north"])
            assert live(actor, ids["north"], assignment["id"]).status_code == status
            assert timeline(actor, ids["north"], attempt_id).status_code == status

        for email, live_status, live_code, time_status, time_code in (
            (
                "teacher2",
                404,
                "assignment_not_found",
                404,
                "attempt_not_found",
            ),
            ("committee", 403, "permission_denied", 403, "permission_denied"),
        ):
            actor = stack.enter_context(TestClient(app, base_url=ORIGIN))
            login(actor, emails[email], ids["north"])
            response = live(actor, ids["north"], assignment["id"])
            assert response.status_code == live_status
            assert response.json()["code"] == live_code
            response = timeline(actor, ids["north"], attempt_id)
            assert response.status_code == time_status
            assert response.json()["code"] == time_code

        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        login(south, emails["south_admin"], ids["south"])
        response = live(south, ids["north"], assignment["id"])
        assert response.status_code == 404
        assert response.json()["code"] == "assignment_not_found"
        response = timeline(south, ids["north"], attempt_id)
        assert response.status_code == 404
        assert response.json()["code"] == "attempt_not_found"

        anonymous = stack.enter_context(TestClient(app, base_url=ORIGIN))
        assert live(anonymous, ids["north"], assignment["id"]).status_code == 401
        assert timeline(anonymous, ids["north"], attempt_id).status_code == 401
        assert live(teacher, ids["north"], str(ids["north"])).status_code == 404


def test_timeline_order_and_redaction(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]
        current = datetime.now(timezone.utc)
        events = [
            event("visibility_hidden", current, {"source": "synthetic"}),
            event("camera_unavailable", current + timedelta(seconds=1)),
            event("visibility_visible", current + timedelta(seconds=2)),
        ]
        assert post_events(student, student_csrf, attempt_id, events).status_code == 200
        assert (
            answer(
                student,
                student_csrf,
                attempt_id,
                attempt["items"][0]["item_id"],
                {"response": {"value": True}},
            ).status_code
            == 200
        )
        assert (
            command(
                teacher,
                csrf,
                ids["north"],
                attempt_id,
                "timeline-message-0001",
                "message",
                payload={"body": "Mensaje"},
            ).status_code
            == 200
        )
        assert (
            command(
                teacher,
                csrf,
                ids["north"],
                attempt_id,
                "timeline-pause-0001",
                "pause",
            ).status_code
            == 200
        )

        response = timeline(teacher, ids["north"], attempt_id)
        assert response.status_code == 200, response.text
        body = response.json()
        assert set(body) == {
            "attempt",
            "events",
            "incidents",
            "messages",
            "commands",
        }
        assert set(body["attempt"]) == ATTEMPT_FIELDS | {"unanswered_items"}
        unanswered = body["attempt"]["unanswered_items"]
        assert [item["item_id"] for item in unanswered] == [
            attempt["items"][1]["item_id"]
        ]
        for item in unanswered:
            assert set(item) == {
                "item_id",
                "position",
                "type",
                "stem",
                "question_version_id",
                "replacement_candidates",
            }
            assert item["position"] == 1
            assert len(item["stem"]) <= 200
            assert "answer_key" not in item
            assert "body" not in item
        assert len(body["events"]) == 3
        for item in body["events"]:
            assert set(item) == {
                "type",
                "occurred_at",
                "received_at",
                "payload",
            }
        occurred = [item["occurred_at"] for item in body["events"]]
        assert occurred == sorted(occurred)
        incidents = [item["first_occurred_at"] for item in body["incidents"]]
        assert incidents == sorted(incidents)
        messages = [item["created_at"] for item in body["messages"]]
        assert messages == sorted(messages)
        commands = [item["created_at"] for item in body["commands"]]
        assert commands == sorted(commands)
        assert {item["kind"] for item in body["commands"]} == {
            "message",
            "pause",
        }
        for item in body["commands"]:
            assert set(item) == {
                "id",
                "attempt_id",
                "kind",
                "motive",
                "actor_user_id",
                "status",
                "result",
                "created_at",
            }
            assert item["motive"] == "Synthetic motive"
            assert item["actor_user_id"] == str(ids["teacher"])
        assert {item["kind"] for item in body["incidents"]} == {
            "focus_lost",
            "camera_issue",
        }
        text_body = json.dumps(body)
        for secret in (
            "answer_key",
            "response",
            "score",
            "nie",
            "pin",
            "event_uuid",
        ):
            assert secret not in text_body


def test_incident_resolution_is_audited_and_permissioned(
    scenario,
) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]
        assert (
            post_events(
                student,
                student_csrf,
                attempt_id,
                [event("visibility_hidden"), event("visibility_hidden")],
            ).status_code
            == 200
        )
        incident = incident_id(teacher, ids["north"], attempt_id)

        for email, status, code in (
            ("director", 403, "permission_denied"),
            ("committee", 403, "permission_denied"),
            ("teacher2", 404, "incident_not_found"),
            ("south_admin", 404, "incident_not_found"),
        ):
            actor = stack.enter_context(TestClient(app, base_url=ORIGIN))
            tenant = "south" if email == "south_admin" else "north"
            actor_csrf = login(actor, emails[email], ids[tenant])
            response = resolve(actor, actor_csrf, ids["north"], incident)
            assert response.status_code == status, response.text
            assert response.json()["code"] == code

        for note in (" ", ""):
            response = resolve(teacher, csrf, ids["north"], incident, note=note)
            assert response.status_code == 422
        assert counts(engine, ("audit_events",)) == (0,)

        resolved = resolve(teacher, csrf, ids["north"], incident)
        assert resolved.status_code == 200, resolved.text
        body = resolved.json()
        assert body["state"] == "resolved"
        assert body["resolved_by"] == str(ids["teacher"])
        assert body["resolved_at"] is not None
        assert body["resolution_note"] == "Synthetic"
        assert body["occurrences"] == 2

        repeat = resolve(teacher, csrf, ids["north"], incident)
        assert repeat.status_code == 409
        assert repeat.json()["code"] == "incident_already_resolved"
        assert counts(engine, ("audit_events",)) == (1,)

        with engine.connect() as conn:
            audit = conn.execute(
                text(
                    "SELECT action, actor_user_id, target_type, target_id, "
                    "metadata FROM audit_events"
                )
            ).one()
        assert audit.action == "incident.resolve"
        assert str(audit.actor_user_id) == str(ids["teacher"])
        assert audit.target_type == "incident"
        assert str(audit.target_id) == incident
        assert audit.metadata["note"] == "Synthetic"

        snapshot = live(teacher, ids["north"], assignment["id"]).json()
        assert attempt_by_external(snapshot, "00123")["open_incidents"] == []
        history = timeline(teacher, ids["north"], attempt_id).json()
        assert history["incidents"][0]["state"] == "resolved"

        unknown = resolve(teacher, csrf, ids["north"], str(ids["north"]))
        assert unknown.status_code == 404
        assert unknown.json()["code"] == "incident_not_found"

        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, emails["admin"], ids["north"])
        supervisor = stack.enter_context(TestClient(app, base_url=ORIGIN))
        supervisor_csrf = login(supervisor, emails["supervisor"], ids["north"])
        assert (
            post_events(
                student,
                student_csrf,
                attempt_id,
                [event("network_lost")],
            ).status_code
            == 200
        )
        second_incident = incident_id(teacher, ids["north"], attempt_id)
        assert (
            resolve(admin, admin_csrf, ids["north"], second_incident).status_code == 200
        )
        assert (
            post_events(
                student,
                student_csrf,
                attempt_id,
                [event("preflight_failed")],
            ).status_code
            == 200
        )
        third_incident = incident_id(teacher, ids["north"], attempt_id)
        assert (
            resolve(
                supervisor, supervisor_csrf, ids["north"], third_incident
            ).status_code
            == 200
        )


def test_paused_attempt_shows_in_live_and_support(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]
        assert (
            command(
                teacher, csrf, ids["north"], attempt_id, "live-pause-0001", "pause"
            ).status_code
            == 200
        )
        body = live(teacher, ids["north"], assignment["id"]).json()
        row = attempt_by_external(body, "00123")
        assert row["paused"] is True
        assert row["paused_at"] is not None
        assert support_state(student, attempt_id).json()["paused"] is True
        assert (
            submit(student, student_csrf, attempt_id, "submit-key-0009").status_code
            == 200
        )


def _append_true_false_version(
    client: TestClient,
    csrf: str,
    tenant_id,
    subject_id,
    question_id,
    stem: str,
    *,
    points: str = "2.50",
):
    response = client.post(
        f"/api/v1/tenants/{tenant_id}/questions/{question_id}/versions",
        json={
            "subject_id": str(subject_id),
            "type": "true_false",
            "stem": stem,
            "points": points,
            "bloom": "apply",
            "difficulty": 3,
            "tags": ["synthetic"],
            "body": {},
            "answer_key": {"correct": True},
        },
        headers=write_headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()


CANDIDATE_FIELDS = {
    "question_version_id",
    "question_id",
    "version",
    "stem",
    "type",
    "points",
}


def test_timeline_replacement_candidates_are_typed_bounded_and_safe(
    scenario,
) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine, questions=2)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        _, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]

        long_stem = "Candidata extensa " + "x" * 240
        candidate = make_question(
            teacher, csrf, ids["north"], ids["math"], long_stem, points="3.00"
        )
        evolving = make_question(
            teacher, csrf, ids["north"], ids["math"], "Versión sintética uno"
        )
        latest = _append_true_false_version(
            teacher,
            csrf,
            ids["north"],
            ids["math"],
            evolving["id"],
            "Versión sintética dos",
        )
        make_question(
            teacher,
            csrf,
            ids["north"],
            ids["math"],
            "Respuesta corta sintética",
            qtype="short_answer",
            answer_key={"accepted": ["synthetic"], "case_sensitive": True},
        )
        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        south_csrf = login(south, emails["south_teacher"], ids["south"])
        south_question = make_question(
            south, south_csrf, ids["south"], ids["math_south"], "Sur verdadero falso"
        )

        response = timeline(teacher, ids["north"], attempt_id)
        assert response.status_code == 200, response.text
        unanswered = response.json()["attempt"]["unanswered_items"]
        assert len(unanswered) == 2
        by_position = {item["position"]: item for item in unanswered}
        all_versions: set[str] = set()
        for item in unanswered:
            assert set(item) == {
                "item_id",
                "position",
                "type",
                "stem",
                "question_version_id",
                "replacement_candidates",
            }
            candidates = item["replacement_candidates"]
            assert len(candidates) == 3
            for entry in candidates:
                assert set(entry) == CANDIDATE_FIELDS
                assert entry["type"] == item["type"] == "true_false"
                assert len(entry["stem"]) <= 200
                assert re.fullmatch(r"\d+\.\d{2}", entry["points"])
                all_versions.add(entry["question_version_id"])
            order = [(entry["question_id"], entry["version"]) for entry in candidates]
            assert order == sorted(order)

        assert candidate["version_id"] in all_versions
        assert latest["version_id"] in all_versions
        assert evolving["version_id"] not in all_versions
        assert south_question["version_id"] not in all_versions

        chosen = next(
            entry
            for entry in by_position[0]["replacement_candidates"]
            if entry["question_version_id"] == candidate["version_id"]
        )
        assert chosen["points"] == "3.00"
        assert chosen["stem"] == long_stem[:200]
        assert len(chosen["stem"]) == 200
        upgraded = next(
            entry
            for entry in by_position[0]["replacement_candidates"]
            if entry["question_id"] == evolving["id"]
        )
        assert upgraded["question_version_id"] == latest["version_id"]
        assert upgraded["version"] == 2

        first = by_position[0]
        second = by_position[1]
        first_ids = {
            entry["question_version_id"] for entry in first["replacement_candidates"]
        }
        second_ids = {
            entry["question_version_id"] for entry in second["replacement_candidates"]
        }
        assert first["question_version_id"] not in first_ids
        assert second["question_version_id"] not in second_ids
        assert first_ids - second_ids == {second["question_version_id"]}
        assert second_ids - first_ids == {first["question_version_id"]}

        encoded = json.dumps(unanswered)
        for secret in ("answer_key", "correct", "accepted", "body"):
            assert secret not in encoded

        for index in range(25):
            make_question(
                teacher,
                csrf,
                ids["north"],
                ids["math"],
                f"Candidata masiva {index:02d}",
            )
        capped = timeline(teacher, ids["north"], attempt_id).json()["attempt"][
            "unanswered_items"
        ]
        for item in capped:
            candidates = item["replacement_candidates"]
            assert len(candidates) == 20
            assert len({entry["question_version_id"] for entry in candidates}) == 20
            order = [(entry["question_id"], entry["version"]) for entry in candidates]
            assert order == sorted(order)


def test_paused_submit_clears_pause_state(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]
        assert (
            answer(
                student,
                student_csrf,
                attempt_id,
                attempt["items"][0]["item_id"],
                {"response": {"value": True}},
            ).status_code
            == 200
        )
        assert (
            command(
                teacher, csrf, ids["north"], attempt_id, "pause-submit-0001", "pause"
            ).status_code
            == 200
        )
        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE attempts SET paused_at = now() - interval '30 seconds' "
                    "WHERE id = :attempt"
                ),
                {"attempt": attempt_id},
            )

        receipt = submit(student, student_csrf, attempt_id, "submit-key-0101")
        assert receipt.status_code == 200, receipt.text
        assert receipt.json()["status"] == "submitted"

        support = support_state(student, attempt_id).json()
        assert support["status"] == "submitted"
        assert support["paused"] is False
        assert support["paused_at"] is None

        row = attempt_by_external(
            live(teacher, ids["north"], assignment["id"]).json(), "00123"
        )
        assert row["paused"] is False
        assert row["paused_at"] is None

        history = timeline(teacher, ids["north"], attempt_id).json()["attempt"]
        assert history["paused"] is False
        assert history["paused_at"] is None

        with engine.connect() as conn:
            stored = conn.execute(
                text(
                    "SELECT status, paused_at, paused_seconds FROM attempts "
                    "WHERE id = :attempt"
                ),
                {"attempt": attempt_id},
            ).one()
        assert stored.status == "submitted"
        assert stored.paused_at is None
        assert stored.paused_seconds >= 30


def test_incident_first_occurred_at_tracks_earliest_event(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]
        base = datetime.now(timezone.utc)
        later = base + timedelta(seconds=30)
        earlier = base

        assert (
            post_events(
                student,
                student_csrf,
                attempt_id,
                [event("visibility_hidden", later)],
            ).status_code
            == 200
        )
        assert (
            post_events(
                student,
                student_csrf,
                attempt_id,
                [event("visibility_hidden", earlier)],
            ).status_code
            == 200
        )

        incidents = timeline(teacher, ids["north"], attempt_id).json()["incidents"]
        incident = next(item for item in incidents if item["kind"] == "focus_lost")
        assert incident["occurrences"] == 2
        assert datetime.fromisoformat(incident["first_occurred_at"]) == earlier
        assert datetime.fromisoformat(incident["last_occurred_at"]) == later

        snapshot = live(teacher, ids["north"], assignment["id"]).json()
        open_incident = attempt_by_external(snapshot, "00123")["open_incidents"][0]
        assert open_incident["last_occurred_at"] == incident["last_occurred_at"]
