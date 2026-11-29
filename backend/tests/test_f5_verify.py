"""Independent F5 verification probes."""

from __future__ import annotations

import json
import re
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
import qrcode
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from qrcode.image.svg import SvgPathImage
from sqlalchemy import create_engine, text

API = "/api/v1"
ORIGIN = "https://probe.example.test"
PASSWORD = "synthetic probe credential"

QUESTIONS = [
    {
        "type": "single_choice",
        "stem": "Elige uno <b> & listo",
        "body": {
            "options": [
                {"id": "o1", "text": "Alfa"},
                {"id": "o2", "text": "Beta"},
                {"id": "o3", "text": "Gamma"},
            ]
        },
        "answer_key": {"correct": "o1"},
    },
    {
        "type": "single_choice",
        "stem": "Elige dos",
        "body": {
            "options": [
                {"id": "p1", "text": "Uno"},
                {"id": "p2", "text": "Dos"},
                {"id": "p3", "text": "Tres"},
                {"id": "p4", "text": "Cuatro"},
            ]
        },
        "answer_key": {"correct": "p2"},
    },
    {
        "type": "multiple_choice",
        "stem": "Elige las correctas",
        "body": {
            "options": [
                {"id": "m1", "text": "M uno"},
                {"id": "m2", "text": "M dos"},
                {"id": "m3", "text": "M tres"},
                {"id": "m4", "text": "M cuatro"},
            ]
        },
        "answer_key": {"correct": ["m1", "m3"]},
    },
    {
        "type": "true_false",
        "stem": "La tierra es plana",
        "body": {},
        "answer_key": {"correct": True},
    },
    {
        "type": "short_answer",
        "stem": "Saludo",
        "body": {},
        "answer_key": {"accepted": ["hola", "hi"], "case_sensitive": False},
    },
    {
        "type": "numeric",
        "stem": "Dos y medio",
        "body": {},
        "answer_key": {"value": "2.5", "tolerance": "0.01"},
    },
    {
        "type": "fill_blank",
        "stem": "Uno {{b1}} y dos {{b2}}",
        "body": {"blanks": [{"id": "b1"}, {"id": "b2"}]},
        "answer_key": {
            "blanks": {"b1": ["uno"], "b2": ["dos"]},
            "case_sensitive": False,
        },
    },
    {
        "type": "ordering",
        "stem": "Ordena los pasos",
        "body": {
            "items": [
                {"id": "i1", "text": "Paso uno"},
                {"id": "i2", "text": "Paso dos"},
                {"id": "i3", "text": "Paso tres"},
            ]
        },
        "answer_key": {"order": ["i2", "i1", "i3"]},
    },
    {
        "type": "matching",
        "stem": "Relaciona columnas",
        "body": {
            "left": [{"id": "l1", "text": "Izq uno"}, {"id": "l2", "text": "Izq dos"}],
            "right": [{"id": "r1", "text": "Der uno"}, {"id": "r2", "text": "Der dos"}],
        },
        "answer_key": {"pairs": {"l1": "r2", "l2": "r1"}},
    },
]


def database_url() -> str:
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL")
    return url


@contextmanager
def schema_environment(*, target="head"):
    from app.auth.domain import hash_password
    from app.main import create_app

    url = database_url()
    schema = f"f5probe_{uuid4().hex}"
    admin = create_engine(url, hide_parameters=True)
    engine = create_engine(
        url, connect_args={"options": f"-csearch_path={schema}"}, hide_parameters=True
    )
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    try:
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        keys = (
            "north",
            "south",
            "teacher",
            "teacher2",
            "admin",
            "director",
            "supervisor",
            "south_admin",
            "south_teacher",
            "math",
            "math_south",
            "group",
            "group_south",
            "s1",
            "s2",
            "s3",
            "s4",
            "south1",
        )
        ids = {name: uuid4() for name in keys}
        emails = {
            "teacher": "probe.teacher@example.test",
            "teacher2": "probe.teacher2@example.test",
            "admin": "probe.admin@example.test",
            "director": "probe.director@example.test",
            "supervisor": "probe.supervisor@example.test",
            "south_admin": "probe.south_admin@example.test",
            "south_teacher": "probe.south_teacher@example.test",
        }
        with engine.begin() as conn:
            config.attributes["connection"] = conn
            command.upgrade(config, target)
            conn.execute(
                text(
                    "INSERT INTO tenants (id, slug, name) VALUES "
                    "(:north, 'pn', 'Instituto <Norte> & Cía'), (:south, 'ps', 'Sur')"
                ),
                ids,
            )
            for name, email in emails.items():
                conn.execute(
                    text(
                        "INSERT INTO users (id, email_normalized, password_hash) "
                        "VALUES (:id, :email, :pw)"
                    ),
                    {"id": ids[name], "email": email, "pw": hash_password(PASSWORD)},
                )
            for name, tenant, role in (
                ("teacher", "north", "teacher"),
                ("teacher2", "north", "teacher"),
                ("admin", "north", "admin"),
                ("director", "north", "director"),
                ("supervisor", "north", "supervisor"),
                ("south_admin", "south", "admin"),
                ("south_teacher", "south", "teacher"),
            ):
                conn.execute(
                    text(
                        "INSERT INTO memberships (id, tenant_id, user_id, role) "
                        "VALUES (gen_random_uuid(), :t, :u, :r)"
                    ),
                    {"t": ids[tenant], "u": ids[name], "r": role},
                )
            conn.execute(
                text(
                    "INSERT INTO subjects (id, tenant_id, code, name) VALUES "
                    "(:math, :north, 'MAT', 'Matemática'), "
                    "(:math_south, :south, 'MAT', 'Matemática')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO groups (id, tenant_id, subject_id, owner_user_id, "
                    "school_year, grade, section) VALUES "
                    "(:group, :north, :math, :teacher, 2026, '7', 'A'), "
                    "(:group_south, :south, :math_south, :south_admin, 2026, '7', 'A')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO students (id, tenant_id, external_id, first_name, "
                    "last_name) VALUES "
                    "(:s1, :north, '900001', 'Ana', 'Zeledón'), "
                    "(:s2, :north, '900002', 'Beto', 'Quintero'), "
                    "(:s3, :north, '900003', 'Carla', 'Yanes'), "
                    "(:s4, :north, '900004', 'Diego', 'Xuárez'), "
                    "(:south1, :south, '900001', 'Sofía', 'Sur')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO enrollments (id, tenant_id, group_id, student_id) VALUES "
                    "(gen_random_uuid(), :north, :group, :s1), "
                    "(gen_random_uuid(), :north, :group, :s2), "
                    "(gen_random_uuid(), :north, :group, :s3), "
                    "(gen_random_uuid(), :north, :group, :s4), "
                    "(gen_random_uuid(), :south, :group_south, :south1)"
                ),
                ids,
            )
        app = create_app(auth_engine=engine, auth_origin=ORIGIN)
        # Lifespan state, set directly because probes use bare TestClient.
        app.state.auth_engine = engine
        app.state.auth_origin = ORIGIN
        app.state.dummy_hash = hash_password("probe dummy hash")
        _ENGINE["engine"] = engine
        clients = {}
        for role in (
            "teacher",
            "teacher2",
            "director",
            "supervisor",
            "south_admin",
            "south_teacher",
        ):
            role_client = TestClient(app, base_url=ORIGIN)
            clients[role] = (role_client, login(role_client, ids, role))
        yield app, ids, engine, clients
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin.dispose()


@pytest.fixture(scope="module")
def world():
    with schema_environment() as value:
        yield value


def login(client: TestClient, ids, name: str) -> str:
    response = client.post(
        f"{API}/auth/login",
        json={
            "email": f"probe.{name}@example.test",
            "password": PASSWORD,
            "tenant_id": str(
                ids["south"] if name.startswith("south_") else ids["north"]
            ),
        },
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def headers(csrf: str | None = None) -> dict[str, str]:
    base = {"Origin": ORIGIN}
    if csrf:
        base["X-CSRF-Token"] = csrf
    return base


def seed_exam(client: TestClient, csrf: str, ids, questions=QUESTIONS) -> dict:
    tenant = ids["north"]
    created = client.post(
        f"{API}/tenants/{tenant}/assessments",
        json={"subject_id": str(ids["math"]), "name": f"Probe {uuid4().hex[:6]}"},
        headers=headers(csrf),
    )
    assert created.status_code == 201, created.text
    assessment_id = created.json()["id"]
    version_ids = []
    for question in questions:
        made = client.post(
            f"{API}/tenants/{tenant}/questions",
            json={
                "subject_id": str(ids["math"]),
                "type": question["type"],
                "stem": question["stem"],
                "points": "5.00",
                "bloom": "apply",
                "difficulty": 3,
                "tags": ["probe"],
                "body": question["body"],
                "answer_key": question["answer_key"],
            },
            headers=headers(csrf),
        )
        assert made.status_code == 201, made.text
        version_ids.append(made.json()["version_id"])
    version = client.post(
        f"{API}/tenants/{tenant}/assessments/{assessment_id}/versions",
        json={
            "items": [
                {"question_version_id": vid, "position": index, "max_points": "5.00"}
                for index, vid in enumerate(version_ids)
            ]
        },
        headers=headers(csrf),
    )
    assert version.status_code == 201, version.text
    published = client.post(
        f"{API}/tenants/{tenant}/assessments/{assessment_id}/versions/1/publish",
        headers=headers(csrf),
    )
    assert published.status_code == 200, published.text
    with client.app.state.auth_engine.connect() as conn:
        exam_version = conn.execute(
            text(
                "SELECT id FROM exam_versions WHERE tenant_id = :t AND assessment_id = :a"
            ),
            {"t": tenant, "a": assessment_id},
        ).scalar_one()
    now = datetime.now(timezone.utc)
    assignment = client.post(
        f"{API}/tenants/{tenant}/assignments",
        json={
            "group_id": str(ids["group"]),
            "exam_version_id": str(exam_version),
            "starts_at": (now - timedelta(minutes=5)).isoformat(),
            "ends_at": (now + timedelta(hours=3)).isoformat(),
            "duration_seconds": 3600,
            "max_attempts": 2,
            "policy": {"order": "fixed", "feedback": "score"},
        },
        headers=headers(csrf),
    )
    assert assignment.status_code == 201, assignment.text
    body = assignment.json()
    body["question_versions"] = version_ids
    body["exam_version_id"] = str(exam_version)
    return body


def make_variants(client, csrf, tenant, assignment_id, labels) -> list[dict]:
    response = client.post(
        f"{API}/tenants/{tenant}/assignments/{assignment_id}/variants",
        json={"labels": labels},
        headers=headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()


def variant_detail(client, tenant, assignment_id, variant_id) -> dict:
    response = client.get(
        f"{API}/tenants/{tenant}/assignments/{assignment_id}/variants/{variant_id}"
    )
    assert response.status_code == 200, response.text
    return response.json()


def make_sheet(
    client, csrf, tenant, assignment_id, variant_id, student_id=None
) -> dict:
    payload = {"variant_id": str(variant_id)}
    if student_id is not None:
        payload["student_id"] = str(student_id)
    response = client.post(
        f"{API}/tenants/{tenant}/assignments/{assignment_id}/sheets",
        json=payload,
        headers=headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()


def entry(client, csrf, tenant, code, answers, key):
    return client.post(
        f"{API}/tenants/{tenant}/paper/sheets/{code}/entries",
        json={"answers": answers},
        headers=headers(csrf) | {"Idempotency-Key": key},
    )


_ENGINE = {}

STATE_SQL = (
    "SELECT (SELECT count(*) FROM paper_entries "
    "WHERE tenant_id = :t AND sheet_id = :sheet), "
    "(SELECT count(*) FROM attempts WHERE tenant_id = :t AND id = :att), "
    "(SELECT count(*) FROM answers AS a WHERE a.tenant_id = :t "
    "AND a.attempt_item_id IN (SELECT id FROM attempt_items "
    "WHERE tenant_id = :t AND attempt_id = :att)), "
    "(SELECT coalesce(sum(a.revision), 0) FROM answers AS a WHERE a.tenant_id = :t "
    "AND a.attempt_item_id IN (SELECT id FROM attempt_items "
    "WHERE tenant_id = :t AND attempt_id = :att)), "
    "(SELECT count(*) FROM grade_revisions AS g WHERE g.tenant_id = :t "
    "AND g.answer_id IN (SELECT a.id FROM answers AS a WHERE a.tenant_id = :t "
    "AND a.attempt_item_id IN (SELECT id FROM attempt_items "
    "WHERE tenant_id = :t AND attempt_id = :att))), "
    "(SELECT count(*) FROM audit_events WHERE tenant_id = :t "
    "AND action = 'paper.entry' AND target_id = :sheet)"
)

REVISIONS_SQL = (
    "SELECT g.answer_id, g.points, g.source, g.status FROM grade_revisions AS g "
    "WHERE g.tenant_id = :t AND g.answer_id IN ("
    "SELECT a.id FROM answers AS a WHERE a.tenant_id = :t "
    "AND a.attempt_item_id IN (SELECT id FROM attempt_items "
    "WHERE tenant_id = :t AND attempt_id = :att)) "
    "ORDER BY g.answer_id, g.created_at, g.id"
)


def q(sql, **params):
    engine = _ENGINE["engine"]
    with engine.connect() as conn:
        return conn.execute(text(sql), params).all()


def response_for(question, item, *, wrong=False):
    """Answer as a student would: pick the printed letter, map back to option id."""
    answer_key = question["answer_key"]
    kind = question["type"]
    if kind in ("single_choice", "multiple_choice"):
        order = item["option_order"]
        correct = answer_key["correct"]
        correct_list = [correct] if isinstance(correct, str) else list(correct)
        if wrong:
            pool = [
                identifier for identifier in order if identifier not in correct_list
            ]
            picked = pool[:1] if kind == "single_choice" else pool[:1]
        else:
            picked = correct_list
        letters = [order.index(identifier) + 1 for identifier in picked]
        identifiers = [
            order[letter - 1] for letter in letters
        ]  # digitizer: letter -> id
        if kind == "single_choice":
            return {"option_id": identifiers[0]}
        return {"option_ids": identifiers}
    if kind == "true_false":
        return {
            "value": (not answer_key["correct"]) if wrong else answer_key["correct"]
        }
    if kind == "short_answer":
        return {"text": "zzz" if wrong else "  HOLA "}
    if kind == "numeric":
        return {"value": "9" if wrong else "2,50"}
    if kind == "fill_blank":
        return {"blanks": {"b1": "mal" if wrong else "UNO", "b2": "dos"}}
    if kind == "ordering":
        return {"order": ["i1", "i2", "i3"] if wrong else answer_key["order"]}
    if kind == "matching":
        return {"pairs": {"l1": "r1", "l2": "r2"} if wrong else answer_key["pairs"]}
    raise AssertionError(kind)


def build_answers(detail, questions, qv_ids, *, wrong=(), skip=()):
    by_qv = {item["question_version_id"]: item for item in detail["items"]}
    answers = []
    for index, question in enumerate(questions):
        if index in skip:
            continue
        item = by_qv[qv_ids[index]]
        answers.append(
            {
                "item_id": item["item_id"],
                "response": response_for(question, item, wrong=index in wrong),
            }
        )
    return answers


def expected_total(detail):
    return sum((Decimal(item["max_points"]) for item in detail["items"]), Decimal(0))


# --------------------------------------------------------------------------- #
# Variants
# --------------------------------------------------------------------------- #


def test_probe_variants_deterministic_and_distinct(world):
    app, ids, engine, clients = world
    client, csrf = clients["teacher"]
    tenant = ids["north"]
    assignment = seed_exam(client, csrf, ids)
    a, b = make_variants(client, csrf, tenant, assignment["id"], ["A", "B"])

    detail_a = variant_detail(client, tenant, assignment["id"], a["id"])
    detail_b = variant_detail(client, tenant, assignment["id"], b["id"])
    again_a = variant_detail(client, tenant, assignment["id"], a["id"])

    # Deterministic: same seed and label yield the same mapping on every read.
    assert detail_a["items"] == again_a["items"]
    order_a = [
        (item["question_version_id"], item["option_order"])
        for item in detail_a["items"]
    ]
    order_b = [
        (item["question_version_id"], item["option_order"])
        for item in detail_b["items"]
    ]
    assert order_a != order_b, "A and B must not share the whole mapping"
    assert {item["question_version_id"] for item in detail_a["items"]} == {
        item["question_version_id"] for item in detail_b["items"]
    }
    # `item_id` is the variant row id: stable per variant, never shared across A/B.
    assert {item["item_id"] for item in detail_a["items"]}.isdisjoint(
        {item["item_id"] for item in detail_b["items"]}
    )
    # Frozen seed is reproducible from the documented inputs alone.
    from app.hybrid.domain import variant_seed

    expected_seed = variant_seed(tenant, assignment["exam_version_id"], "A")
    seed = q(
        "SELECT seed FROM print_variants WHERE tenant_id = :t AND id = :v",
        t=tenant,
        v=a["id"],
    )[0][0]
    assert seed == expected_seed
    # Distinct permutations across the whole mapping (item order or option order).
    assert detail_a["items"] != detail_b["items"]
    # Every item position is a permutation of 0..n-1.
    assert sorted(item["position"] for item in detail_a["items"]) == list(
        range(len(QUESTIONS))
    )
    # Option order is a permutation of the printed identifiers.
    option_order = next(
        item["option_order"] for item in detail_a["items"] if item["option_order"]
    )
    assert sorted(option_order) == sorted(set(option_order))


def test_probe_variants_idempotent_and_immutable(world):
    app, ids, engine, clients = world
    client, csrf = clients["teacher"]
    tenant = ids["north"]
    assignment = seed_exam(client, csrf, ids)
    first = make_variants(client, csrf, tenant, assignment["id"], ["A", "B"])
    snapshot = q(
        "SELECT id, seed, label FROM print_variants WHERE tenant_id = :t "
        "AND exam_version_id = :e ORDER BY label",
        t=tenant,
        e=assignment["exam_version_id"],
    )
    items_snapshot = q(
        "SELECT variant_id, position, question_version_id, option_order "
        "FROM print_variant_items WHERE tenant_id = :t ORDER BY variant_id, position",
        t=tenant,
    )
    version_blueprint = q(
        "SELECT blueprint, status FROM exam_versions WHERE tenant_id = :t AND id = :e",
        t=tenant,
        e=assignment["exam_version_id"],
    )
    second = make_variants(client, csrf, tenant, assignment["id"], ["A", "B"])
    assert [v["id"] for v in first] == [v["id"] for v in second]
    assert (
        q(
            "SELECT id, seed, label FROM print_variants WHERE tenant_id = :t "
            "AND exam_version_id = :e ORDER BY label",
            t=tenant,
            e=assignment["exam_version_id"],
        )
        == snapshot
    )
    assert (
        q(
            "SELECT variant_id, position, question_version_id, option_order "
            "FROM print_variant_items WHERE tenant_id = :t ORDER BY variant_id, position",
            t=tenant,
        )
        == items_snapshot
    )
    assert (
        q(
            "SELECT blueprint, status FROM exam_versions WHERE tenant_id = :t AND id = :e",
            t=tenant,
            e=assignment["exam_version_id"],
        )
        == version_blueprint
    )
    # No mutation surface for a frozen variant.
    for method in ("patch", "put", "delete"):
        kwargs = {"headers": headers(csrf)}
        if method != "delete":
            kwargs["json"] = {"labels": ["C"]}
        response = getattr(client, method)(
            f"{API}/tenants/{tenant}/assignments/{assignment['id']}/variants/{first[0]['id']}",
            **kwargs,
        )
        assert response.status_code in (404, 405), (method, response.status_code)
    after = q(
        "SELECT variant_id, position, question_version_id, option_order "
        "FROM print_variant_items WHERE tenant_id = :t ORDER BY variant_id, position",
        t=tenant,
    )
    assert after == items_snapshot


def test_probe_variant_responses_expose_no_answer_keys(world):
    app, ids, engine, clients = world
    client, csrf = clients["teacher"]
    tenant = ids["north"]
    assignment = seed_exam(client, csrf, ids)
    variants = make_variants(client, csrf, tenant, assignment["id"], ["A", "B"])
    listed = client.get(
        f"{API}/tenants/{tenant}/assignments/{assignment['id']}/variants",
        headers=headers(),
    )
    assert listed.status_code == 200
    detail = variant_detail(client, tenant, assignment["id"], variants[0]["id"])
    payload = json.dumps(listed.json()) + json.dumps(detail)
    for forbidden in (
        "answer_key",
        "accepted",
        "correct",
        "tolerance",
        "pairs",
        "order",
    ):
        assert f'"{forbidden}"' not in payload, forbidden
    assert set(listed.json()[0]) == {"id", "label", "item_count", "created_at"}
    assert set(detail) == {"id", "exam_version_id", "label", "created_at", "items"}
    assert set(detail["items"][0]) == {
        "item_id",
        "position",
        "question_version_id",
        "type",
        "max_points",
        "option_order",
    }
    assert all("stem" not in item and "body" not in item for item in detail["items"])


def test_probe_label_validation(world):
    app, ids, engine, clients = world
    client, csrf = clients["teacher"]
    tenant = ids["north"]
    assignment = seed_exam(client, csrf, ids)
    url = f"{API}/tenants/{tenant}/assignments/{assignment['id']}/variants"
    lower = client.post(url, json={"labels": ["a"]}, headers=headers(csrf))
    assert lower.status_code == 422, lower.text
    assert lower.json()["code"] == "invalid_variants"
    assert (
        lower.json()["message"] == "variant labels are one to eight uppercase letters"
    )
    duplicate = client.post(url, json={"labels": ["A", "A"]}, headers=headers(csrf))
    assert duplicate.status_code == 422
    assert duplicate.json()["message"] == "variant labels must be unique"
    empty = client.post(url, json={"labels": []}, headers=headers(csrf))
    assert empty.status_code == 422
    too_many = client.post(
        url, json={"labels": ["A", "B", "C", "D", "E"]}, headers=headers(csrf)
    )
    assert too_many.status_code == 422
    long_label = client.post(url, json={"labels": ["ABCDEFGHI"]}, headers=headers(csrf))
    assert long_label.status_code == 422
    assert (
        q(
            "SELECT count(*) FROM print_variants WHERE tenant_id = :t "
            "AND exam_version_id = :e",
            t=tenant,
            e=assignment["exam_version_id"],
        )[0][0]
        == 0
    )


# --------------------------------------------------------------------------- #
# Print
# --------------------------------------------------------------------------- #


def _print(client, tenant, assignment_id, variant_id):
    response = client.get(
        f"{API}/tenants/{tenant}/assignments/{assignment_id}/print/{variant_id}",
        headers=headers(),
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/html")
    return response.text


def test_probe_print_escaping_and_style_markers(world):
    app, ids, engine, clients = world
    client, csrf = clients["teacher"]
    tenant = ids["north"]
    assignment = seed_exam(client, csrf, ids)
    variant = make_variants(client, csrf, tenant, assignment["id"], ["A"])[0]
    make_sheet(client, csrf, tenant, assignment["id"], variant["id"], ids["s1"])
    document = _print(client, tenant, assignment["id"], variant["id"])

    assert "<b>" not in document and "Elige uno &lt;b&gt; &amp; listo" in document
    assert "Instituto &lt;Norte&gt; &amp; Cía" in document
    assert "<Norte>" not in document
    assert "@page { size: A4; margin: 15mm; }" in document
    assert "@media print" in document
    assert "break-before: page" in document
    assert document.count('class="answer-sheet"') == 1
    assert document.startswith("<!doctype html>")
    for marker in ('charset="utf-8"', 'lang="es"'):
        assert marker in document
    # No inline event handlers or unescaped script tags emerge from user text.
    assert not re.search(r"<script", document, re.I)
    assert "onerror=" not in document
    # Print obeys the same tenant, ownership and role scoping as the rest of F5.
    url = f"{API}/tenants/{tenant}/assignments/{assignment['id']}/print/{variant['id']}"
    for role in ("supervisor", "south_teacher", "teacher2"):
        role_client, role_token = clients[role]
        denied = role_client.get(
            url.replace(
                str(tenant),
                str(ids["south"]) if role == "south_teacher" else str(tenant),
            ),
            headers=headers(role_token),
        )
        assert denied.status_code in (403, 404), (role, denied.status_code)
    missing = client.get(
        f"{API}/tenants/{tenant}/assignments/{assignment['id']}/print/{uuid4()}",
        headers=headers(),
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "variant_not_found"


def _escaped_stem(question):
    import html as html_module
    import re as re_module

    stem = html_module.escape(question["stem"].strip())
    if question["type"] == "fill_blank":
        stem = re_module.sub(r"\{\{[^{}]*\}\}", "________", stem)
    return stem


def test_probe_print_order_matches_variant_mapping(world):
    app, ids, engine, clients = world
    client, csrf = clients["teacher"]
    tenant = ids["north"]
    assignment = seed_exam(client, csrf, ids)
    a, b = make_variants(client, csrf, tenant, assignment["id"], ["A", "B"])
    qv_index = {qv: index for index, qv in enumerate(assignment["question_versions"])}
    for variant in (a, b):
        detail = variant_detail(client, tenant, assignment["id"], variant["id"])
        document = _print(client, tenant, assignment["id"], variant["id"])
        positions = [
            int(value) for value in re.findall(r'data-position="(\d+)"', document)
        ]
        assert positions == [item["position"] for item in detail["items"]]
        stems = re.findall(r'<p class="stem">(.*?)</p>', document)
        expected = [
            _escaped_stem(QUESTIONS[qv_index[item["question_version_id"]]])
            for item in detail["items"]
        ]
        assert stems == expected
        # Options are printed in the frozen order for the first choice item.
        printed = re.findall(r"<li>([A-Z])\. (.*?)</li>", document)
        assert printed
        first_choice = next(item for item in detail["items"] if item["option_order"])
        spec = QUESTIONS[qv_index[first_choice["question_version_id"]]]
        texts = {option["id"]: option["text"] for option in spec["body"]["options"]}
        shown = printed[: len(first_choice["option_order"])]
        assert [letter for letter, _ in shown] == ["A", "B", "C", "D"][
            : len(first_choice["option_order"])
        ]
        assert [text for _, text in shown] == [
            texts[identifier] for identifier in first_choice["option_order"]
        ]


def test_probe_print_qr_payload_and_answer_pages(world):
    app, ids, engine, clients = world
    client, csrf = clients["teacher"]
    tenant = ids["north"]
    assignment = seed_exam(client, csrf, ids)
    variant = make_variants(client, csrf, tenant, assignment["id"], ["A"])[0]
    sheets = [
        make_sheet(client, csrf, tenant, assignment["id"], variant["id"], ids["s1"]),
        make_sheet(client, csrf, tenant, assignment["id"], variant["id"], ids["s2"]),
        make_sheet(client, csrf, tenant, assignment["id"], variant["id"], ids["s3"]),
    ]
    document = _print(client, tenant, assignment["id"], variant["id"])
    assert document.count('class="answer-sheet"') == 3
    payloads = re.findall(r"data-payload=\'([^\']*)\'", document)
    assert len(payloads) == 3
    by_code = {sheet["code"]: sheet for sheet in sheets}
    for raw in payloads:
        import html as html_module

        payload = json.loads(html_module.unescape(raw))
        assert set(payload) == {
            "tenant",
            "assignment",
            "exam_version",
            "variant",
            "sheet",
        }
        assert payload["tenant"] == str(tenant)
        assert payload["assignment"] == str(assignment["id"])
        assert payload["exam_version"] == assignment["exam_version_id"]
        assert payload["variant"] == str(variant["id"])
        assert payload["sheet"] in by_code
        # The QR image is exactly the encoder output for that payload.
        expected = qrcode.make(
            json.dumps(payload, separators=(",", ":"), sort_keys=True),
            image_factory=SvgPathImage,
        ).to_string(encoding="unicode")
        assert expected in document
    # Same variant printed twice is byte-identical.
    assert _print(client, tenant, assignment["id"], variant["id"]) == document


def test_probe_print_omits_personal_data_and_keys(world):
    app, ids, engine, clients = world
    client, csrf = clients["teacher"]
    tenant = ids["north"]
    assignment = seed_exam(client, csrf, ids)
    variant = make_variants(client, csrf, tenant, assignment["id"], ["A"])[0]
    make_sheet(client, csrf, tenant, assignment["id"], variant["id"], ids["s1"])
    document = _print(client, tenant, assignment["id"], variant["id"])
    for forbidden in ("Ana", "Zeledón", "900001", "external_id", "student_id"):
        assert forbidden not in document, forbidden
    for forbidden in ('"correct"', "answer_key", "accepted", "tolerance"):
        assert forbidden not in document, forbidden
    assert "NIE" not in document


def test_probe_print_renders_supported_question_bodies(world):
    """Matching/ordering bodies must appear so the sheet can be answered."""
    app, ids, engine, clients = world
    client, csrf = clients["teacher"]
    tenant = ids["north"]
    assignment = seed_exam(client, csrf, ids)
    variant = make_variants(client, csrf, tenant, assignment["id"], ["A"])[0]
    make_sheet(client, csrf, tenant, assignment["id"], variant["id"], ids["s1"])
    document = _print(client, tenant, assignment["id"], variant["id"])
    assert "Ordena los pasos" in document
    missing = []
    for label in ("Paso uno", "Paso dos", "Paso tres", "Izq uno", "Der uno"):
        if label not in document:
            missing.append(label)
    assert missing == [], f"print omits item body text: {missing}"


# --------------------------------------------------------------------------- #
# Paper entry
# --------------------------------------------------------------------------- #


def _scenario(app, ids, clients, student_key):
    client, csrf = clients["teacher"]
    tenant = ids["north"]
    assignment = seed_exam(client, csrf, ids)
    variant = make_variants(client, csrf, tenant, assignment["id"], ["A"])[0]
    sheet = make_sheet(
        client, csrf, tenant, assignment["id"], variant["id"], ids[student_key]
    )
    detail = variant_detail(client, tenant, assignment["id"], variant["id"])
    return client, csrf, tenant, assignment, variant, sheet, detail


def test_probe_paper_first_entry_grades_and_audits(world):
    app, ids, engine, clients = world
    client, csrf, tenant, assignment, variant, sheet, detail = _scenario(
        app, ids, clients, "s1"
    )
    answers = build_answers(detail, QUESTIONS, assignment["question_versions"])
    response = entry(client, csrf, tenant, sheet["code"], answers, "probe-key-0001")
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["outcome"] == "created"
    assert result["status"] == "graded"
    assert result["item_count"] == len(QUESTIONS)
    assert Decimal(result["earned_points"]) == expected_total(detail)
    assert Decimal(result["score"]) == Decimal("10.0")
    assert set(result) == {
        "sheet_code",
        "attempt_id",
        "status",
        "earned_points",
        "max_points",
        "score",
        "graded_at",
        "item_count",
        "outcome",
    }
    # The attempt uses the variant mapping.
    mapping = q(
        "SELECT position, question_version_id FROM attempt_items "
        "WHERE tenant_id = :t AND attempt_id = :a ORDER BY position",
        t=tenant,
        a=result["attempt_id"],
    )
    assert [(row[0], str(row[1])) for row in mapping] == [
        (item["position"], item["question_version_id"]) for item in detail["items"]
    ]
    # One audit event per entry.
    audit = q(
        "SELECT action, target_id, result, metadata FROM audit_events "
        "WHERE tenant_id = :t AND action = 'paper.entry' AND target_id = :sheet",
        t=tenant,
        sheet=sheet["id"],
    )
    assert len(audit) == 1
    assert str(audit[0][1]) == sheet["id"]
    assert audit[0][2] == "success"
    assert audit[0][3]["outcome"] == "created"


def test_probe_paper_replay_is_idempotent(world):
    app, ids, engine, clients = world
    client, csrf, tenant, assignment, variant, sheet, detail = _scenario(
        app, ids, clients, "s1"
    )
    answers = build_answers(detail, QUESTIONS, assignment["question_versions"])
    first = entry(client, csrf, tenant, sheet["code"], answers, "probe-replay-01")
    assert first.status_code == 200, first.text
    state = q(STATE_SQL, t=tenant, sheet=sheet["id"], att=first.json()["attempt_id"])
    replay = entry(client, csrf, tenant, sheet["code"], answers, "probe-replay-01")
    assert replay.status_code == 200
    assert replay.json() == first.json()
    assert (
        q(STATE_SQL, t=tenant, sheet=sheet["id"], att=first.json()["attempt_id"])
        == state
    )


def test_probe_paper_changed_body_same_key_conflicts(world):
    app, ids, engine, clients = world
    client, csrf, tenant, assignment, variant, sheet, detail = _scenario(
        app, ids, clients, "s1"
    )
    answers = build_answers(detail, QUESTIONS, assignment["question_versions"])
    assert (
        entry(
            client, csrf, tenant, sheet["code"], answers, "probe-conflict-1"
        ).status_code
        == 200
    )
    before = q(
        "SELECT (SELECT count(*) FROM paper_entries WHERE tenant_id = :t), "
        "(SELECT count(*) FROM grade_revisions WHERE tenant_id = :t), "
        "(SELECT sum(revision) FROM answers WHERE tenant_id = :t)",
        t=tenant,
    )
    changed = build_answers(
        detail, QUESTIONS, assignment["question_versions"], wrong=(0,)
    )
    conflict = entry(client, csrf, tenant, sheet["code"], changed, "probe-conflict-1")
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["code"] == "entry_conflict"
    assert conflict.json()["message"] == "Paper entry conflicts with a prior request"
    assert (
        q(
            "SELECT (SELECT count(*) FROM paper_entries WHERE tenant_id = :t), "
            "(SELECT count(*) FROM grade_revisions WHERE tenant_id = :t), "
            "(SELECT sum(revision) FROM answers WHERE tenant_id = :t)",
            t=tenant,
        )
        == before
    )


def test_probe_paper_correction_keeps_previous_revision(world):
    app, ids, engine, clients = world
    client, csrf, tenant, assignment, variant, sheet, detail = _scenario(
        app, ids, clients, "s1"
    )
    answers = build_answers(detail, QUESTIONS, assignment["question_versions"])
    first = entry(client, csrf, tenant, sheet["code"], answers, "probe-correct-1")
    assert first.status_code == 200, first.text
    attempt_id = first.json()["attempt_id"]
    revisions_before = q(REVISIONS_SQL, t=tenant, att=attempt_id)
    changed = build_answers(
        detail, QUESTIONS, assignment["question_versions"], wrong=(0, 1)
    )
    second = entry(client, csrf, tenant, sheet["code"], changed, "probe-correct-2")
    assert second.status_code == 200, second.text
    corrected = second.json()
    assert corrected["outcome"] == "corrected"
    assert corrected["attempt_id"] == first.json()["attempt_id"]
    assert Decimal(corrected["earned_points"]) == expected_total(detail) - Decimal(
        "10.00"
    )
    # Every previous grade revision is still stored unchanged.
    revisions_after = q(REVISIONS_SQL, t=tenant, att=attempt_id)
    for row in revisions_before:
        assert row in revisions_after, row
    # Only answers whose stored response changed gain a revision and a new
    # grade revision; the untouched ones keep exactly one.
    changed_answers = 2
    assert len(revisions_after) == len(revisions_before) + changed_answers
    latest = {}
    for answer_id, points, _source, _status in revisions_after:
        latest.setdefault(answer_id, []).append(points)
    assert sum(1 for values in latest.values() if len(values) == 2) == changed_answers
    assert sum(1 for values in latest.values() if len(values) == 1) == (
        len(QUESTIONS) - changed_answers
    )
    # One attempt and one audit event per successful entry only.
    assert (
        q(
            "SELECT count(*) FROM attempts WHERE tenant_id = :t AND assignment_id = :a "
            "AND student_id = :s",
            t=tenant,
            a=assignment["id"],
            s=ids["s1"],
        )[0][0]
        == 1
    )
    assert (
        q(
            "SELECT count(*) FROM audit_events WHERE tenant_id = :t "
            "AND action = 'paper.entry' AND target_id = :sheet",
            t=tenant,
            sheet=sheet["id"],
        )[0][0]
        == 2
    )
    assert (
        q(
            "SELECT count(*) FROM paper_entries WHERE tenant_id = :t AND sheet_id = :s",
            t=tenant,
            s=sheet["id"],
        )[0][0]
        == 2
    )


def test_probe_paper_invalid_entry_writes_nothing(world):
    app, ids, engine, clients = world
    client, csrf, tenant, assignment, variant, sheet, detail = _scenario(
        app, ids, clients, "s1"
    )
    valid = build_answers(detail, QUESTIONS, assignment["question_versions"])[:2]
    assert (
        entry(
            client, csrf, tenant, sheet["code"], valid, "probe-invalid-01"
        ).status_code
        == 200
    )
    first_attempt = q(
        "SELECT attempt_id FROM paper_entries WHERE tenant_id = :t AND sheet_id = :sheet",
        t=tenant,
        sheet=sheet["id"],
    )[0][0]
    state = q(STATE_SQL, t=tenant, sheet=sheet["id"], att=first_attempt)
    unknown = entry(
        client,
        csrf,
        tenant,
        sheet["code"],
        [{"item_id": str(uuid4()), "response": {"option_id": "o1"}}],
        "probe-invalid-02",
    )
    assert unknown.status_code == 422, unknown.text
    assert unknown.json()["code"] == "invalid_entry"
    assert unknown.json()["message"] == "unknown item for this variant"
    duplicate = entry(
        client,
        csrf,
        tenant,
        sheet["code"],
        [valid[0], valid[0]],
        "probe-invalid-03",
    )
    assert duplicate.status_code == 422
    assert duplicate.json()["message"] == "duplicate item in the entry"
    bad_type = entry(
        client,
        csrf,
        tenant,
        sheet["code"],
        [{"item_id": valid[0]["item_id"], "response": "texto"}],
        "probe-invalid-04",
    )
    assert bad_type.status_code == 422
    assert bad_type.json()["message"] == "response must be a JSON object or array"
    no_key = client.post(
        f"{API}/tenants/{tenant}/paper/sheets/{sheet['code']}/entries",
        json={"answers": valid},
        headers=headers(csrf),
    )
    assert no_key.status_code == 422
    assert no_key.json()["code"] == "invalid_idempotency_key"
    short_key = entry(client, csrf, tenant, sheet["code"], valid, "short")
    assert short_key.status_code == 422
    assert q(STATE_SQL, t=tenant, sheet=sheet["id"], att=first_attempt) == state


def test_probe_paper_permissions_and_cross_tenant(world):
    app, ids, engine, clients = world
    client, csrf, tenant, assignment, variant, sheet, detail = _scenario(
        app, ids, clients, "s1"
    )
    answers = build_answers(detail, QUESTIONS, assignment["question_versions"])[:1]
    south_client, south = clients["south_teacher"]
    south_admin_client, south_admin = clients["south_admin"]
    non_owner_client, teacher2 = clients["teacher2"]
    supervisor_client, supervisor = clients["supervisor"]
    director_client, director = clients["director"]

    other_tenant = entry(
        south_admin_client,
        south_admin,
        ids["north"],
        sheet["code"],
        answers,
        "probe-perm-0001",
    )
    assert other_tenant.status_code == 404
    assert other_tenant.json()["code"] == "tenant_not_found"
    south_own = entry(
        south_client, south, ids["south"], sheet["code"], answers, "probe-perm-0002"
    )
    assert south_own.status_code == 404
    assert south_own.json()["code"] == "sheet_not_found"
    # An institution admin is staff but cannot digitize.
    admin_digitize = entry(
        south_admin_client,
        south_admin,
        ids["south"],
        sheet["code"],
        answers,
        "probe-perm-0005",
    )
    assert admin_digitize.status_code == 403
    non_owner = entry(
        non_owner_client, teacher2, tenant, sheet["code"], answers, "probe-perm-0003"
    )
    assert non_owner.status_code == 404, non_owner.text
    assert non_owner.json()["code"] == "assignment_not_found"
    not_teacher = entry(
        supervisor_client, supervisor, tenant, sheet["code"], answers, "probe-perm-0004"
    )
    assert not_teacher.status_code == 403
    assert not_teacher.json()["code"] == "permission_denied"
    # Reading: supervisor cannot read a sheet outside its summary role.
    read = client.get(
        f"{API}/tenants/{tenant}/paper/sheets/{sheet['code']}", headers=headers()
    )
    assert read.status_code == 200
    read_super = supervisor_client.get(
        f"{API}/tenants/{tenant}/paper/sheets/{sheet['code']}",
        headers=headers(supervisor),
    )
    assert read_super.status_code == 403
    read_director = director_client.get(
        f"{API}/tenants/{tenant}/paper/sheets/{sheet['code']}",
        headers=headers(director),
    )
    assert read_director.status_code == 200
    missing_read = client.get(
        f"{API}/tenants/{tenant}/paper/sheets/ZZZZZZZZZZ", headers=headers()
    )
    assert missing_read.status_code == 404
    assert missing_read.json()["message"] == "Paper sheet not found"
    # No writes slipped through.
    assert (
        q(
            "SELECT count(*) FROM paper_entries WHERE tenant_id = :t AND sheet_id = :s",
            t=tenant,
            s=sheet["id"],
        )[0][0]
        == 0
    )
    assert (
        q(
            "SELECT count(*) FROM attempts WHERE tenant_id = :t AND assignment_id = :a",
            t=tenant,
            a=assignment["id"],
        )[0][0]
        == 0
    )


def test_probe_equivalence_same_pattern_same_score(world):
    app, ids, engine, clients = world
    client, csrf = clients["teacher"]
    tenant = ids["north"]
    assignment = seed_exam(client, csrf, ids)
    a, b = make_variants(client, csrf, tenant, assignment["id"], ["A", "B"])
    detail_a = variant_detail(client, tenant, assignment["id"], a["id"])
    detail_b = variant_detail(client, tenant, assignment["id"], b["id"])
    sheet_a = make_sheet(client, csrf, tenant, assignment["id"], a["id"], ids["s1"])
    sheet_b = make_sheet(client, csrf, tenant, assignment["id"], b["id"], ids["s2"])
    good = build_answers(detail_a, QUESTIONS, assignment["question_versions"])
    good_b = build_answers(detail_b, QUESTIONS, assignment["question_versions"])
    # The printed layout differs overall; the canonical ids agree.
    mapping_a = [
        (item["question_version_id"], item["option_order"])
        for item in detail_a["items"]
    ]
    mapping_b = [
        (item["question_version_id"], item["option_order"])
        for item in detail_b["items"]
    ]
    assert mapping_a != mapping_b
    result_a = entry(client, csrf, tenant, sheet_a["code"], good, "probe-equiv-0001")
    result_b = entry(client, csrf, tenant, sheet_b["code"], good_b, "probe-equiv-0002")
    assert result_a.status_code == 200, result_a.text
    assert result_b.status_code == 200, result_b.text
    for key in ("status", "earned_points", "max_points", "score"):
        assert result_a.json()[key] == result_b.json()[key], key
    assert Decimal(result_a.json()["score"]) == Decimal("10.0")

    wrong_a = build_answers(
        detail_a, QUESTIONS, assignment["question_versions"], wrong=(0, 2, 4)
    )
    wrong_b = build_answers(
        detail_b, QUESTIONS, assignment["question_versions"], wrong=(0, 2, 4)
    )
    sheet_c = make_sheet(client, csrf, tenant, assignment["id"], a["id"], ids["s3"])
    sheet_d = make_sheet(client, csrf, tenant, assignment["id"], b["id"], ids["s4"])
    res_a = entry(client, csrf, tenant, sheet_c["code"], wrong_a, "probe-equiv-0003")
    res_b = entry(client, csrf, tenant, sheet_d["code"], wrong_b, "probe-equiv-0004")
    assert res_a.status_code == 200 and res_b.status_code == 200
    for key in ("status", "earned_points", "max_points", "score"):
        assert res_a.json()[key] == res_b.json()[key], key
    assert Decimal(res_a.json()["earned_points"]) < expected_total(detail_a)


def test_probe_unassigned_sheet_cannot_be_digitized(world):
    app, ids, engine, clients = world
    client, csrf = clients["teacher"]
    tenant = ids["north"]
    assignment = seed_exam(client, csrf, ids)
    variant = make_variants(client, csrf, tenant, assignment["id"], ["A"])[0]
    detail = variant_detail(client, tenant, assignment["id"], variant["id"])
    blank = make_sheet(client, csrf, tenant, assignment["id"], variant["id"])
    assert blank["student"] is None
    answers = build_answers(detail, QUESTIONS, assignment["question_versions"])[:2]
    response = entry(client, csrf, tenant, blank["code"], answers, "probe-blank-0001")
    assert response.status_code == 422, response.text
    assert response.json()["message"] == "the sheet has no student assigned"
    # No supported way to associate a student afterwards.
    for method in ("patch", "put", "post"):
        retry = getattr(client, method)(
            f"{API}/tenants/{tenant}/assignments/{assignment['id']}/sheets/{blank['id']}",
            json={"student_id": str(ids["s1"])},
            headers=headers(csrf),
        )
        assert retry.status_code in (404, 405), (method, retry.status_code)
    assert (
        q(
            "SELECT count(*) FROM attempts WHERE tenant_id = :t AND assignment_id = :a",
            t=tenant,
            a=assignment["id"],
        )[0][0]
        == 0
    )
    # A sheet created with an enrolled student works, which is the UI path.
    linked = make_sheet(
        client, csrf, tenant, assignment["id"], variant["id"], ids["s1"]
    )
    ok = entry(client, csrf, tenant, linked["code"], answers, "probe-blank-0002")
    assert ok.status_code == 200, ok.text


def test_probe_sheet_listing_and_uniqueness(world):
    app, ids, engine, clients = world
    client, csrf = clients["teacher"]
    tenant = ids["north"]
    assignment = seed_exam(client, csrf, ids)
    variant = make_variants(client, csrf, tenant, assignment["id"], ["A"])[0]
    first = make_sheet(client, csrf, tenant, assignment["id"], variant["id"], ids["s1"])
    again = make_sheet(client, csrf, tenant, assignment["id"], variant["id"], ids["s1"])
    assert first["code"] == again["code"]
    listed = client.get(
        f"{API}/tenants/{tenant}/assignments/{assignment['id']}/sheets",
        headers=headers(),
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["attempt_status"] == "absent"
    generated = client.post(
        f"{API}/tenants/{tenant}/assignments/{assignment['id']}/sheets/generate",
        json={"variant_id": str(variant["id"])},
        headers=headers(csrf),
    )
    assert generated.status_code == 201, generated.text
    assert len(generated.json()) == 4
    assert {row["student"]["external_id"] for row in generated.json()} == {
        "900001",
        "900002",
        "900003",
        "900004",
    }
    # An unenrolled student is rejected.
    outsider = client.post(
        f"{API}/tenants/{tenant}/assignments/{assignment['id']}/sheets",
        json={"variant_id": str(variant["id"]), "student_id": str(ids["south1"])},
        headers=headers(csrf),
    )
    assert outsider.status_code == 422
    assert outsider.json()["code"] == "invalid_sheet"
    # A variant from another exam version is not accepted.
    other = seed_exam(client, csrf, ids)
    other_variant = make_variants(client, csrf, tenant, other["id"], ["X"])[0]
    mismatch = client.post(
        f"{API}/tenants/{tenant}/assignments/{assignment['id']}/sheets",
        json={"variant_id": str(other_variant["id"])},
        headers=headers(csrf),
    )
    assert mismatch.status_code == 404
    assert mismatch.json()["code"] == "variant_not_found"


def test_probe_frontend_contract_fields(world):
    app, ids, engine, clients = world
    client, csrf = clients["teacher"]
    tenant = ids["north"]
    assignment = seed_exam(client, csrf, ids)
    variant = make_variants(client, csrf, tenant, assignment["id"], ["A"])[0]
    sheet = make_sheet(client, csrf, tenant, assignment["id"], variant["id"], ids["s1"])
    detail = variant_detail(client, tenant, assignment["id"], variant["id"])
    paper = client.get(
        f"{API}/tenants/{tenant}/paper/sheets/{sheet['code']}", headers=headers()
    ).json()
    assert set(paper) == {
        "code",
        "assignment_id",
        "assignment_code",
        "exam_version_id",
        "variant_id",
        "variant_label",
        "student",
        "attempt",
    }
    assert paper["assignment_code"]
    assert paper["exam_version_id"] == assignment["exam_version_id"]
    assert set(sheet) == {
        "id",
        "code",
        "variant_id",
        "variant_label",
        "student",
        "attempt_id",
        "attempt_status",
    }
    assert sheet["attempt_id"] is None
    assert any(item["option_order"] for item in detail["items"])
    # The frontend consumes `paper.id`; the paper view does not provide it.
    assert "id" not in paper
