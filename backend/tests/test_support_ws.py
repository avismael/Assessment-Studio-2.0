import concurrent.futures
import time
from contextlib import ExitStack, contextmanager

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from starlette.websockets import WebSocketDisconnect
from test_support_events import (
    API,
    ORIGIN,
    answer,
    begin,
    command,
    event,
    generate_pins,
    login,
    make_exam,
    post_events,
    support_environment,
    support_state,
    write_headers,
)


@pytest.fixture
def scenario():
    yield from support_environment()


def socket_path(assignment_id: str) -> str:
    return f"/ws/v1/assignments/{assignment_id}"


def ws_headers(client: TestClient) -> dict[str, str]:
    cookies = []
    for name in ("__Host-staff_session", "__Host-student_session"):
        value = client.cookies.get(name)
        if value:
            cookies.append(f"{name}={value}")
    return {"cookie": "; ".join(cookies)} if cookies else {}


@contextmanager
def connect(client: TestClient, path: str):
    """Open a socket, retrying the Starlette TestClient portal race.

    ``WebSocketTestSession.__enter__`` starts a blocking portal per socket.
    When another portal is still shutting down, that start future can be
    cancelled before the handshake, which surfaces as ``CancelledError`` at
    entry. The retry is bounded and only covers the entry; once the socket is
    open the block runs exactly once, so no assertion or mutation repeats.
    """

    last_error: BaseException | None = None
    for _ in range(8):
        session = client.websocket_connect(path, headers=ws_headers(client))
        try:
            session.__enter__()
        except concurrent.futures.CancelledError as error:  # pragma: no cover - race
            last_error = error
            time.sleep(0.05)
            continue
        try:
            yield session
        finally:
            session.__exit__(None, None, None)
        return
    raise last_error  # type: ignore[misc]


def expect_close(client: TestClient, path: str, code: int) -> None:
    with connect(client, path) as socket:
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == code


def test_websocket_authentication_and_authorization(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        path = socket_path(assignment["id"])

        anonymous = stack.enter_context(TestClient(app, base_url=ORIGIN))
        expect_close(anonymous, path, 4401)

        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        begin(student, "north", assignment, "00123", pins)
        expect_close(student, path, 4401)

        for email, code in (
            ("teacher2", 4403),
            ("committee", 4403),
        ):
            actor = stack.enter_context(TestClient(app, base_url=ORIGIN))
            login(actor, emails[email], ids["north"])
            expect_close(actor, path, code)

        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        login(south, emails["south_admin"], ids["south"])
        expect_close(south, path, 4404)
        expect_close(teacher, socket_path(str(ids["north"])), 4404)


def test_websocket_snapshot_frames_and_sequence(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, emails["admin"], ids["north"])

        with connect(teacher, socket_path(assignment["id"])) as socket:
            snapshot = socket.receive_json()
            assert set(snapshot) == {
                "event_id",
                "type",
                "sequence",
                "occurred_at",
                "payload",
            }
            assert snapshot["type"] == "snapshot"
            assert isinstance(snapshot["sequence"], int)
            assert snapshot["payload"]["assignment"]["id"] == assignment["id"]
            assert len(snapshot["payload"]["attempts"]) == 1
            sequence = snapshot["sequence"]

            response = answer(
                student,
                student_csrf,
                attempt["attempt_id"],
                attempt["items"][0]["item_id"],
                {"response": {"value": True}},
            )
            assert response.status_code == 200, response.text
            updated = socket.receive_json()
            assert updated["type"] == "attempt_updated"
            assert updated["sequence"] > sequence
            assert updated["payload"]["attempt_id"] == attempt["attempt_id"]
            sequence = updated["sequence"]

            paused = command(
                admin,
                admin_csrf,
                ids["north"],
                attempt["attempt_id"],
                "ws-pause-key-0001",
                "pause",
            )
            assert paused.status_code == 200, paused.text
            frame = socket.receive_json()
            assert frame["type"] == "command"
            assert frame["sequence"] > sequence
            assert frame["payload"]["command"]["kind"] == "pause"
            assert frame["payload"]["attempt"]["paused"] is True
            sequence = frame["sequence"]

            socket.send_json({"type": "ping"})
            pong = socket.receive_json()
            assert pong == {"type": "pong", "sequence": sequence}

            response = answer(
                student,
                student_csrf,
                attempt["attempt_id"],
                attempt["items"][1]["item_id"],
                {"response": {"value": False}},
            )
            assert response.status_code == 409
            assert response.json()["code"] == "attempt_paused"

            resumed = command(
                admin,
                admin_csrf,
                ids["north"],
                attempt["attempt_id"],
                "ws-resume-key-0001",
                "resume",
            )
            assert resumed.status_code == 200, resumed.text
            frame = socket.receive_json()
            assert frame["type"] == "command"
            assert frame["sequence"] > sequence
            assert frame["payload"]["command"]["kind"] == "resume"

            response = answer(
                student,
                student_csrf,
                attempt["attempt_id"],
                attempt["items"][1]["item_id"],
                {"response": {"value": False}},
            )
            assert response.status_code == 200, response.text
            frame = socket.receive_json()
            assert frame["type"] == "attempt_updated"
            assert frame["sequence"] > sequence


def test_websocket_emits_incident_frames(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, emails["admin"], ids["north"])

        with connect(teacher, socket_path(assignment["id"])) as socket:
            snapshot = socket.receive_json()
            sequence = snapshot["sequence"]
            response = post_events(
                student,
                student_csrf,
                attempt["attempt_id"],
                [event("visibility_hidden")],
            )
            assert response.status_code == 200, response.text
            opened = socket.receive_json()
            assert opened["type"] == "incident_open"
            assert opened["sequence"] > sequence
            assert opened["payload"]["incident"]["kind"] == "focus_lost"
            assert opened["payload"]["incident"]["state"] == "open"
            incident = opened["payload"]["incident"]["id"]
            sequence = opened["sequence"]

            resolved = admin.post(
                f"{API}/tenants/{ids['north']}/incidents/{incident}/resolve",
                json={"note": "Synthetic resolution"},
                headers=write_headers(admin_csrf),
            )
            assert resolved.status_code == 200, resolved.text
            frame = socket.receive_json()
            assert frame["type"] == "incident_resolved"
            assert frame["sequence"] > sequence
            assert frame["payload"]["incident"]["state"] == "resolved"


def test_websocket_session_revocation_closes_the_socket(
    scenario,
) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        _, attempt = begin(student, "north", assignment, "00123", pins)
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, emails["admin"], ids["north"])

        with connect(teacher, socket_path(assignment["id"])) as socket:
            socket.receive_json()
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "UPDATE staff_sessions SET revoked_at = now() "
                        "WHERE user_id = :user AND revoked_at IS NULL"
                    ),
                    {"user": ids["teacher"]},
                )
            assert (
                command(
                    admin,
                    admin_csrf,
                    ids["north"],
                    attempt["attempt_id"],
                    "ws-revoke-key-0001",
                    "pause",
                ).status_code
                == 200
            )
            with pytest.raises(WebSocketDisconnect) as closed:
                socket.receive_json()
            assert closed.value.code == 4408


def test_websocket_membership_revocation_closes_the_socket(
    scenario,
) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        _, attempt = begin(student, "north", assignment, "00123", pins)
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, emails["admin"], ids["north"])

        with connect(teacher, socket_path(assignment["id"])) as socket:
            socket.receive_json()
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "DELETE FROM memberships "
                        "WHERE user_id = :user AND tenant_id = :tenant"
                    ),
                    {"user": ids["teacher"], "tenant": ids["north"]},
                )
            assert (
                command(
                    admin,
                    admin_csrf,
                    ids["north"],
                    attempt["attempt_id"],
                    "ws-member-key-0001",
                    "pause",
                ).status_code
                == 200
            )
            with pytest.raises(WebSocketDisconnect) as closed:
                socket.receive_json()
            assert closed.value.code == 4408


def test_websocket_reconnect_resyncs_from_rest(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        _, attempt = begin(student, "north", assignment, "00123", pins)
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, emails["admin"], ids["north"])
        path = socket_path(assignment["id"])

        with connect(teacher, path) as socket:
            first = socket.receive_json()
            assert (
                command(
                    admin,
                    admin_csrf,
                    ids["north"],
                    attempt["attempt_id"],
                    "ws-resync-key-0001",
                    "pause",
                ).status_code
                == 200
            )
            frame = socket.receive_json()
            assert frame["type"] == "command"
            last_sequence = frame["sequence"]

        rest = teacher.get(
            f"{API}/tenants/{ids['north']}/assignments/{assignment['id']}/live"
        )
        assert rest.status_code == 200, rest.text
        row = next(
            item
            for item in rest.json()["attempts"]
            if item["attempt_id"] == attempt["attempt_id"]
        )
        assert row["paused"] is True

        with connect(teacher, path) as socket:
            snapshot = socket.receive_json()
            assert snapshot["type"] == "snapshot"
            assert snapshot["sequence"] > last_sequence
            assert snapshot["sequence"] >= first["sequence"]
            current = next(
                item
                for item in snapshot["payload"]["attempts"]
                if item["attempt_id"] == attempt["attempt_id"]
            )
            assert current["paused"] is True
            assert current["paused_at"] is not None

            assert (
                command(
                    admin,
                    admin_csrf,
                    ids["north"],
                    attempt["attempt_id"],
                    "ws-resync-key-0002",
                    "resume",
                ).status_code
                == 200
            )
            frame = socket.receive_json()
            assert frame["type"] == "command"
            assert frame["sequence"] > snapshot["sequence"]
            assert frame["payload"]["command"]["kind"] == "resume"

        assert support_state(student, attempt["attempt_id"]).status_code == 200
