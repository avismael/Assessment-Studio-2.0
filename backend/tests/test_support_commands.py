from contextlib import ExitStack
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import uuid4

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


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


def test_pause_resume_deadline_and_autosave(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]
        items = attempt["items"]

        assert (
            answer(
                student,
                student_csrf,
                attempt_id,
                items[0]["item_id"],
                {"response": {"value": True}},
            ).status_code
            == 200
        )
        before = support_state(student, attempt_id).json()

        paused = command(
            teacher, csrf, ids["north"], attempt_id, "pause-key-0001", "pause"
        )
        assert paused.status_code == 200, paused.text
        assert paused.json()["kind"] == "pause"
        assert paused.json()["result"]["paused_at"] is not None
        paused_state = support_state(student, attempt_id).json()
        assert paused_state["paused"] is True
        assert paused_state["paused_at"] is not None
        assert paused_state["deadline_at"] == before["deadline_at"]

        blocked = answer(
            student,
            student_csrf,
            attempt_id,
            items[1]["item_id"],
            {"response": {"value": False}},
        )
        assert blocked.status_code == 409
        assert blocked.json()["code"] == "attempt_paused"
        with engine.connect() as conn:
            revisions = conn.execute(
                text(
                    "SELECT count(*) FROM answers AS ans "
                    "JOIN attempt_items AS i ON i.id = ans.attempt_item_id "
                    "WHERE i.attempt_id = :attempt"
                ),
                {"attempt": attempt_id},
            ).scalar_one()
        assert revisions == 1

        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE attempts SET paused_at = now() - interval '30 seconds' "
                    "WHERE id = :attempt"
                ),
                {"attempt": attempt_id},
            )
        resumed = command(
            teacher, csrf, ids["north"], attempt_id, "resume-key-0001", "resume"
        )
        assert resumed.status_code == 200, resumed.text
        result = resumed.json()["result"]
        assert result["paused_seconds"] >= 30
        shift = _parse(result["deadline_at"]) - _parse(before["deadline_at"])
        assert shift == timedelta(seconds=result["paused_seconds"])
        resumed_state = support_state(student, attempt_id).json()
        assert resumed_state["paused"] is False
        assert resumed_state["paused_at"] is None
        assert _parse(resumed_state["deadline_at"]) == _parse(result["deadline_at"])

        assert (
            answer(
                student,
                student_csrf,
                attempt_id,
                items[1]["item_id"],
                {"response": {"value": False}},
            ).status_code
            == 200
        )

        assert (
            command(
                teacher, csrf, ids["north"], attempt_id, "pause-key-0002", "pause"
            ).status_code
            == 200
        )
        again = command(
            teacher, csrf, ids["north"], attempt_id, "pause-key-0003", "pause"
        )
        assert again.status_code == 409
        assert again.json()["code"] == "invalid_command_state"
        assert (
            command(
                teacher, csrf, ids["north"], attempt_id, "resume-key-0002", "resume"
            ).status_code
            == 200
        )
        not_paused = command(
            teacher, csrf, ids["north"], attempt_id, "resume-key-0003", "resume"
        )
        assert not_paused.status_code == 409
        assert not_paused.json()["code"] == "invalid_command_state"

        response = submit(student, student_csrf, attempt_id, "submit-key-0001")
        assert response.status_code == 200, response.text
        closed = command(
            teacher, csrf, ids["north"], attempt_id, "pause-key-0004", "pause"
        )
        assert closed.status_code == 409
        assert closed.json()["code"] == "invalid_command_state"


def test_extend_bounds_and_active_only(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]
        before = support_state(student, attempt_id).json()["deadline_at"]

        extended = command(
            teacher,
            csrf,
            ids["north"],
            attempt_id,
            "extend-key-0001",
            "extend",
            payload={"seconds": 60},
        )
        assert extended.status_code == 200, extended.text
        assert _parse(extended.json()["result"]["deadline_at"]) - _parse(
            before
        ) == timedelta(seconds=60)

        for index, payload in enumerate(
            (
                {"seconds": 59},
                {"seconds": 3601},
                {"seconds": "60"},
                {"seconds": 60, "extra": True},
                {},
            )
        ):
            response = command(
                teacher,
                csrf,
                ids["north"],
                attempt_id,
                f"extend-bad-{index:04d}",
                "extend",
                payload=payload,
            )
            assert response.status_code == 422, response.text

        response = submit(student, student_csrf, attempt_id, "submit-key-0002")
        assert response.status_code == 200, response.text
        closed = command(
            teacher,
            csrf,
            ids["north"],
            attempt_id,
            "extend-key-0002",
            "extend",
            payload={"seconds": 60},
        )
        assert closed.status_code == 409
        assert closed.json()["code"] == "invalid_command_state"


def test_new_attempt_enables_an_extra_try(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine, questions=1, attempts=1)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        first_id = attempt["attempt_id"]
        assert (
            submit(student, student_csrf, first_id, "submit-key-0003").status_code
            == 200
        )
        assert (
            student.post(
                "/api/v1/student/attempts", headers=write_headers(student_csrf)
            ).status_code
            == 409
        )

        granted = command(
            teacher,
            csrf,
            ids["north"],
            first_id,
            "new-attempt-key-0001",
            "new_attempt",
        )
        assert granted.status_code == 200, granted.text
        assert granted.json()["result"]["extra_attempts"] == 1
        assert support_state(student, first_id).json()["extra_attempts"] == 1

        second = student.post(
            "/api/v1/student/attempts", headers=write_headers(student_csrf)
        )
        assert second.status_code == 200, second.text
        second_id = second.json()["attempt_id"]
        assert second_id != first_id

        granted_again = command(
            teacher,
            csrf,
            ids["north"],
            first_id,
            "new-attempt-key-0002",
            "new_attempt",
        )
        assert granted_again.status_code == 200
        assert granted_again.json()["result"]["extra_attempts"] == 2
        assert support_state(student, first_id).json()["extra_attempts"] == 2


def test_replace_item_only_before_answering_and_with_the_same_type(
    scenario,
) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine, questions=2)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]
        first_item = attempt["items"][0]["item_id"]
        second_item = attempt["items"][1]["item_id"]

        replacement = make_question(
            teacher,
            csrf,
            ids["north"],
            ids["math"],
            "Replacement true false",
            qtype="true_false",
            points="3.00",
        )
        replaced = command(
            teacher,
            csrf,
            ids["north"],
            attempt_id,
            "replace-key-0001",
            "replace_item",
            payload={
                "item_id": first_item,
                "question_version_id": replacement["version_id"],
            },
        )
        assert replaced.status_code == 200, replaced.text
        assert replaced.json()["result"] == {
            "item_id": first_item,
            "question_version_id": replacement["version_id"],
        }
        with engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT question_version_id, max_points, position "
                    "FROM attempt_items WHERE id = :item"
                ),
                {"item": first_item},
            ).one()
            other = conn.execute(
                text(
                    "SELECT question_version_id, max_points, position "
                    "FROM attempt_items WHERE id = :item"
                ),
                {"item": second_item},
            ).one()
        assert str(row.question_version_id) == replacement["version_id"]
        assert row.max_points == Decimal("3.00")
        assert row.position == 0
        assert other.max_points == Decimal("2.00")

        short_answer = make_question(
            teacher,
            csrf,
            ids["north"],
            ids["math"],
            "Replacement short answer",
            qtype="short_answer",
            points="2.00",
            body={},
            answer_key={"accepted": ["synthetic"], "case_sensitive": True},
        )
        mismatch = command(
            teacher,
            csrf,
            ids["north"],
            attempt_id,
            "replace-key-0002",
            "replace_item",
            payload={
                "item_id": second_item,
                "question_version_id": short_answer["version_id"],
            },
        )
        assert mismatch.status_code == 422
        assert mismatch.json()["code"] == "question_type_mismatch"

        in_use = command(
            teacher,
            csrf,
            ids["north"],
            attempt_id,
            "replace-key-0003",
            "replace_item",
            payload={
                "item_id": second_item,
                "question_version_id": replacement["version_id"],
            },
        )
        assert in_use.status_code == 409
        assert in_use.json()["code"] == "item_conflict"

        third = make_question(
            teacher,
            csrf,
            ids["north"],
            ids["math"],
            "Replacement third",
        )
        missing_item = command(
            teacher,
            csrf,
            ids["north"],
            attempt_id,
            "replace-key-0004",
            "replace_item",
            payload={
                "item_id": str(uuid4()),
                "question_version_id": third["version_id"],
            },
        )
        assert missing_item.status_code == 404
        assert missing_item.json()["code"] == "item_not_found"
        unknown_version = command(
            teacher,
            csrf,
            ids["north"],
            attempt_id,
            "replace-key-0005",
            "replace_item",
            payload={
                "item_id": second_item,
                "question_version_id": str(uuid4()),
            },
        )
        assert unknown_version.status_code == 404
        assert unknown_version.json()["code"] == "question_version_not_found"

        assert (
            answer(
                student,
                student_csrf,
                attempt_id,
                second_item,
                {"response": {"value": True}},
            ).status_code
            == 200
        )
        answered = command(
            teacher,
            csrf,
            ids["north"],
            attempt_id,
            "replace-key-0006",
            "replace_item",
            payload={
                "item_id": second_item,
                "question_version_id": third["version_id"],
            },
        )
        assert answered.status_code == 409
        assert answered.json()["code"] == "item_answered"


def test_commands_are_idempotent_and_conflict(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        _, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]

        first = command(
            teacher,
            csrf,
            ids["north"],
            attempt_id,
            "idem-key-0001",
            "message",
            motive="Synthetic motive",
            payload={"body": "Hola"},
        )
        assert first.status_code == 200, first.text
        message_id = first.json()["result"]["message_id"]
        replay = command(
            teacher,
            csrf,
            ids["north"],
            attempt_id,
            "idem-key-0001",
            "message",
            motive="Synthetic motive",
            payload={"body": "Hola"},
        )
        assert replay.status_code == 200, replay.text
        assert replay.json()["result"]["message_id"] == message_id
        assert counts(
            engine, ("attempt_commands", "attempt_messages", "audit_events")
        ) == (1, 1, 1)

        for motive, payload in (
            ("Different motive", {"body": "Hola"}),
            ("Synthetic motive", {"body": "Adiós"}),
        ):
            conflict = command(
                teacher,
                csrf,
                ids["north"],
                attempt_id,
                "idem-key-0001",
                "message",
                motive=motive,
                payload=payload,
            )
            assert conflict.status_code == 409
            assert conflict.json()["code"] == "command_conflict"

        second = command(
            teacher,
            csrf,
            ids["north"],
            attempt_id,
            "idem-key-0002",
            "message",
            motive="Synthetic motive",
            payload={"body": "Hola"},
        )
        assert second.status_code == 200
        assert second.json()["result"]["message_id"] != message_id
        assert counts(
            engine, ("attempt_commands", "attempt_messages", "audit_events")
        ) == (2, 2, 2)

        paused = command(
            teacher, csrf, ids["north"], attempt_id, "idem-pause-0001", "pause"
        )
        assert paused.status_code == 200
        paused_again = command(
            teacher, csrf, ids["north"], attempt_id, "idem-pause-0001", "pause"
        )
        assert paused_again.status_code == 200
        assert paused_again.json()["result"] == paused.json()["result"]
        assert counts(
            engine, ("attempt_commands", "attempt_messages", "audit_events")
        ) == (3, 2, 3)


def test_command_validation_permissions_and_no_partial_writes(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        _, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]
        baseline = counts(
            engine, ("attempt_commands", "attempt_messages", "audit_events")
        )

        for index, (kind, motive, payload) in enumerate(
            (
                ("unknown", "Synthetic motive", {}),
                ("pause", "  ", {}),
                ("message", "Synthetic motive", {}),
                ("message", "Synthetic motive", {"body": " "}),
                ("extend", "Synthetic motive", {"seconds": 10}),
                ("replace_item", "Synthetic motive", {}),
                ("pause", "Synthetic motive", {"extra": True}),
            )
        ):
            response = command(
                teacher,
                csrf,
                ids["north"],
                attempt_id,
                f"invalid-key-{index:04d}",
                kind,
                motive=motive,
                payload=payload,
            )
            assert response.status_code == 422, response.text
        long_motive = command(
            teacher,
            csrf,
            ids["north"],
            attempt_id,
            "invalid-key-0100",
            "pause",
            motive="x" * 501,
        )
        assert long_motive.status_code == 422

        for key in (None, "short"):
            headers = write_headers(csrf)
            if key is not None:
                headers["Idempotency-Key"] = key
            response = teacher.post(
                f"/api/v1/tenants/{ids['north']}/attempts/{attempt_id}/commands",
                json={"kind": "pause", "motive": "Synthetic motive", "payload": {}},
                headers=headers,
            )
            assert response.status_code == 422
            assert response.json()["code"] == "invalid_idempotency_key"

        for client_name, email, tenant, status, code in (
            ("director", emails["director"], "north", 403, "permission_denied"),
            ("committee", emails["committee"], "north", 403, "permission_denied"),
            ("teacher2", emails["teacher2"], "north", 404, "attempt_not_found"),
            ("south", emails["south_admin"], "south", 404, "attempt_not_found"),
        ):
            actor = stack.enter_context(TestClient(app, base_url=ORIGIN))
            actor_csrf = login(actor, email, ids[tenant])
            response = command(
                actor,
                actor_csrf,
                ids["north"],
                attempt_id,
                f"perm-key-{client_name:0>4}",
                "pause",
            )
            assert response.status_code == status, response.text
            assert response.json()["code"] == code

        for headers, code in (
            ({"X-CSRF-Token": csrf}, "invalid_origin"),
            ({"Origin": ORIGIN}, "invalid_csrf"),
        ):
            response = teacher.post(
                f"/api/v1/tenants/{ids['north']}/attempts/{attempt_id}/commands",
                json={"kind": "pause", "motive": "Synthetic motive", "payload": {}},
                headers={**headers, "Idempotency-Key": "csrf-key-0001"},
            )
            assert response.status_code == 403
            assert response.json()["code"] == code

        staff = command(
            teacher, csrf, ids["north"], attempt_id, "staff-key-0001", "pause"
        )
        assert staff.status_code == 200
        assert counts(
            engine, ("attempt_commands", "attempt_messages", "audit_events")
        ) == (baseline[0] + 1, baseline[1], baseline[2] + 1)

        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, emails["admin"], ids["north"])
        assert (
            command(
                admin,
                admin_csrf,
                ids["north"],
                attempt_id,
                "admin-key-0001",
                "resume",
            ).status_code
            == 200
        )
        supervisor = stack.enter_context(TestClient(app, base_url=ORIGIN))
        supervisor_csrf = login(supervisor, emails["supervisor"], ids["north"])
        assert (
            command(
                supervisor,
                supervisor_csrf,
                ids["north"],
                attempt_id,
                "sup-key-0001",
                "pause",
            ).status_code
            == 200
        )


def test_every_command_appends_audit_metadata(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine, questions=2)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        _, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]
        replacement = make_question(
            teacher,
            csrf,
            ids["north"],
            ids["math"],
            "Audit replacement",
            points="2.00",
        )

        steps = (
            ("pause", {}),
            ("resume", {}),
            ("extend", {"seconds": 60}),
            ("message", {"body": "Synthetic"}),
            ("new_attempt", {}),
            (
                "replace_item",
                {
                    "item_id": attempt["items"][0]["item_id"],
                    "question_version_id": replacement["version_id"],
                },
            ),
        )
        for index, (kind, payload) in enumerate(steps):
            response = command(
                teacher,
                csrf,
                ids["north"],
                attempt_id,
                f"audit-key-{index:04d}",
                kind,
                motive="Audit motive",
                payload=payload,
            )
            assert response.status_code == 200, response.text

        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT action, actor_user_id, target_type, target_id, "
                    "result, metadata FROM audit_events "
                    "WHERE target_id = :attempt ORDER BY created_at, id"
                ),
                {"attempt": attempt_id},
            ).all()
        assert {row.action for row in rows} == {f"attempt.{kind}" for kind, _ in steps}
        assert len(rows) == len(steps)
        for row in rows:
            assert str(row.actor_user_id) == str(ids["teacher"])
            assert row.target_type == "attempt"
            assert str(row.target_id) == attempt_id
            assert row.result == "success"
            assert row.metadata["motive"] == "Audit motive"
            assert "command_id" in row.metadata


def test_rejected_commands_leave_no_rows(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        _, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]

        assert (
            command(
                teacher, csrf, ids["north"], attempt_id, "no-partial-0001", "pause"
            ).status_code
            == 200
        )
        before = counts(
            engine, ("attempt_commands", "attempt_messages", "audit_events")
        )
        rejected = command(
            teacher, csrf, ids["north"], attempt_id, "no-partial-0002", "pause"
        )
        assert rejected.status_code == 409
        assert rejected.json()["code"] == "invalid_command_state"
        assert (
            counts(engine, ("attempt_commands", "attempt_messages", "audit_events"))
            == before
        )
        with engine.connect() as conn:
            paused_at = conn.execute(
                text("SELECT paused_at FROM attempts WHERE id = :attempt"),
                {"attempt": attempt_id},
            ).scalar_one()
        assert paused_at is not None

        bad = command(
            teacher,
            csrf,
            ids["north"],
            attempt_id,
            "no-partial-0003",
            "extend",
            payload={"seconds": 10},
        )
        assert bad.status_code == 422
        assert (
            counts(engine, ("attempt_commands", "attempt_messages", "audit_events"))
            == before
        )


def test_event_emission_does_not_create_commands(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        assert (
            post_events(
                student,
                student_csrf,
                attempt["attempt_id"],
                [event("visibility_hidden")],
            ).status_code
            == 200
        )
        assert counts(
            engine, ("attempt_commands", "attempt_messages", "audit_events")
        ) == (0, 0, 0)


def test_submit_while_paused_succeeds_and_preserves_answers(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine, questions=2)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]
        saved_item = attempt["items"][0]["item_id"]
        blocked_item = attempt["items"][1]["item_id"]

        saved = answer(
            student,
            student_csrf,
            attempt_id,
            saved_item,
            {"response": {"value": True}},
        )
        assert saved.status_code == 200, saved.text
        assert (
            command(
                teacher, csrf, ids["north"], attempt_id, "submit-pause-0001", "pause"
            ).status_code
            == 200
        )
        blocked = answer(
            student,
            student_csrf,
            attempt_id,
            blocked_item,
            {"response": {"value": False}},
        )
        assert blocked.status_code == 409
        assert blocked.json()["code"] == "attempt_paused"

        receipt = submit(student, student_csrf, attempt_id, "submit-key-0201")
        assert receipt.status_code == 200, receipt.text
        assert receipt.json()["status"] == "submitted"
        assert support_state(student, attempt_id).json()["paused"] is False

        state = student.get(f"/api/v1/student/attempts/{attempt_id}")
        assert state.status_code == 200, state.text
        body = state.json()
        assert body["status"] == "submitted"
        assert body["answers"] == [
            {
                "item_id": saved_item,
                "response": {"value": True},
                "revision": saved.json()["revision"],
                "server_received_at": saved.json()["server_received_at"],
            }
        ]

        resume = command(
            teacher, csrf, ids["north"], attempt_id, "submit-resume-0001", "resume"
        )
        assert resume.status_code == 409
        assert resume.json()["code"] == "attempt_not_active"
