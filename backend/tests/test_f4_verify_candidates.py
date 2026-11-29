"""Independent probes: candidate decisions, ownership, audit and key visibility."""

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.ai.providers import SyntheticProvider
from f4_verify_support import API, environment, generation, headers, jobs_path, login

ORIGIN = "https://demo.example.test"


def job_with_candidates(client, csrf, tenant, subject):
    created = client.post(
        jobs_path(tenant),
        json=generation(2, subject_id=str(subject)),
        headers=headers(csrf),
    )
    assert created.status_code == 202, created.text
    job_id = created.json()["id"]
    rows = client.get(f"{jobs_path(tenant)}/{job_id}/candidates").json()
    assert len(rows) == 2, rows
    return job_id, rows


def candidate_path(tenant, cid, action):
    return f"{API}/tenants/{tenant}/ai/candidates/{cid}/{action}"


def test_accept_creates_question_version_owned_by_teacher_with_audit() -> None:
    with environment(provider=SyntheticProvider()) as (app, ids, emails, engine):
        with TestClient(app, base_url=ORIGIN) as client:
            csrf = login(client, emails["teacher"], ids["north"])
            job_id, rows = job_with_candidates(client, csrf, ids["north"], ids["math"])
            accepted = client.post(
                candidate_path(ids["north"], rows[0]["id"], "accept"),
                json={},
                headers=headers(csrf),
            )
            assert accepted.status_code == 200, accepted.text
            body = accepted.json()
            assert body["status"] == "accepted"
            assert body["decided_by"] == str(ids["teacher"])
            assert body["question_id"] and body["question_version_id"]
            with engine.connect() as conn:
                owner, subject = conn.execute(
                    text(
                        "SELECT owner_user_id, subject_id FROM questions WHERE id = :id"
                    ),
                    {"id": body["question_id"]},
                ).one()
                assert str(owner) == str(ids["teacher"]) and str(subject) == str(
                    ids["math"]
                )
                version = conn.execute(
                    text(
                        "SELECT version, points, stem FROM question_versions WHERE id = :id"
                    ),
                    {"id": body["question_version_id"]},
                ).one()
                assert version[0] == 1 and str(version[1]) == "2.50"
                audit = conn.execute(
                    text(
                        "SELECT actor_user_id, action, result FROM audit_events WHERE target_id = :id"
                    ),
                    {"id": rows[0]["id"]},
                ).one()
                assert (
                    audit[0] == ids["teacher"]
                    and audit[1] == "ai_candidate.accept"
                    and audit[2] == "success"
                )
                # never published automatically: nothing marks the question public
                assert (
                    conn.execute(text("SELECT count(*) FROM questions")).scalar_one()
                    == 1
                )
            listed = client.get(f"{jobs_path(ids['north'])}/{job_id}/candidates").json()
            assert [row["status"] for row in listed] == ["accepted", "proposed"]


def test_accept_with_edited_payload_is_validated_and_stored() -> None:
    with environment(provider=SyntheticProvider()) as (app, ids, emails, engine):
        with TestClient(app, base_url=ORIGIN) as client:
            csrf = login(client, emails["teacher"], ids["north"])
            _, rows = job_with_candidates(client, csrf, ids["north"], ids["math"])
            original = rows[0]["payload"]
            edited = dict(original, stem="Pregunta editada por la docente")
            accepted = client.post(
                candidate_path(ids["north"], rows[0]["id"], "accept"),
                json={"payload": edited, "rationale": "Ajusté el enunciado"},
                headers=headers(csrf),
            )
            assert accepted.status_code == 200, accepted.text
            assert accepted.json()["edited"] is True
            with engine.connect() as conn:
                stem = conn.execute(
                    text("SELECT stem FROM question_versions WHERE id = :id"),
                    {"id": accepted.json()["question_version_id"]},
                ).scalar_one()
                assert stem == "Pregunta editada por la docente"
                rationale = conn.execute(
                    text("SELECT rationale FROM ai_candidates WHERE id = :id"),
                    {"id": rows[0]["id"]},
                ).scalar_one()
                assert rationale == "Ajusté el enunciado"


def test_invalid_edited_payload_is_422_without_partial_write() -> None:
    with environment(provider=SyntheticProvider()) as (app, ids, emails, engine):
        with TestClient(app, base_url=ORIGIN) as client:
            csrf = login(client, emails["teacher"], ids["north"])
            _, rows = job_with_candidates(client, csrf, ids["north"], ids["math"])
            broken = dict(rows[0]["payload"], points="0", answer_key={"correct": "zzz"})
            rejected = client.post(
                candidate_path(ids["north"], rows[0]["id"], "accept"),
                json={"payload": broken},
                headers=headers(csrf),
            )
            assert rejected.status_code == 422, rejected.text
            assert rejected.json()["code"] == "invalid_question"
            with engine.connect() as conn:
                assert (
                    conn.execute(text("SELECT count(*) FROM questions")).scalar_one()
                    == 0
                )
                status, payload = conn.execute(
                    text("SELECT status, payload FROM ai_candidates WHERE id = :id"),
                    {"id": rows[0]["id"]},
                ).one()
                assert status == "proposed"
                assert payload["stem"] == rows[0]["payload"]["stem"]
                assert (
                    conn.execute(
                        text(
                            "SELECT count(*) FROM audit_events WHERE action LIKE 'ai_candidate.%'"
                        )
                    ).scalar_one()
                    == 0
                )


def test_double_decision_is_409_and_patch_only_while_proposed() -> None:
    with environment(provider=SyntheticProvider()) as (app, ids, emails, engine):
        with TestClient(app, base_url=ORIGIN) as client:
            csrf = login(client, emails["teacher"], ids["north"])
            _, rows = job_with_candidates(client, csrf, ids["north"], ids["math"])
            first = client.post(
                candidate_path(ids["north"], rows[0]["id"], "accept"),
                json={},
                headers=headers(csrf),
            )
            assert first.status_code == 200
            second = client.post(
                candidate_path(ids["north"], rows[0]["id"], "accept"),
                json={},
                headers=headers(csrf),
            )
            assert (
                second.status_code == 409
                and second.json()["code"] == "candidate_decided"
            ), second.text
            rejected_after = client.post(
                candidate_path(ids["north"], rows[0]["id"], "reject"),
                json={"rationale": "late"},
                headers=headers(csrf),
            )
            assert rejected_after.status_code == 409
            patched = client.patch(
                f"{API}/tenants/{ids['north']}/ai/candidates/{rows[0]['id']}",
                json={"payload": dict(rows[0]["payload"], stem="otro")},
                headers=headers(csrf),
            )
            assert patched.status_code == 409, patched.text
            with engine.connect() as conn:
                assert (
                    conn.execute(text("SELECT count(*) FROM questions")).scalar_one()
                    == 1
                )


def test_reject_records_actor_rationale_and_requires_reason() -> None:
    with environment(provider=SyntheticProvider()) as (app, ids, emails, engine):
        with TestClient(app, base_url=ORIGIN) as client:
            csrf = login(client, emails["teacher"], ids["north"])
            _, rows = job_with_candidates(client, csrf, ids["north"], ids["math"])
            missing = client.post(
                candidate_path(ids["north"], rows[0]["id"], "reject"),
                json={},
                headers=headers(csrf),
            )
            assert missing.status_code == 422, missing.text
            blank = client.post(
                candidate_path(ids["north"], rows[0]["id"], "reject"),
                json={"rationale": "   "},
                headers=headers(csrf),
            )
            assert blank.status_code == 422, blank.text
            rejected = client.post(
                candidate_path(ids["north"], rows[0]["id"], "reject"),
                json={"rationale": " Fuera del indicador "},
                headers=headers(csrf),
            )
            assert rejected.status_code == 200, rejected.text
            body = rejected.json()
            assert body["status"] == "rejected"
            assert body["decided_by"] == str(ids["teacher"])
            assert body["rationale"] == "Fuera del indicador"
            assert body["question_id"] is None
            with engine.connect() as conn:
                action, metadata = conn.execute(
                    text(
                        "SELECT action, metadata FROM audit_events WHERE target_id = :id"
                    ),
                    {"id": rows[0]["id"]},
                ).one()
                assert action == "ai_candidate.reject"
                assert metadata["rationale"] == "Fuera del indicador"
                assert (
                    conn.execute(text("SELECT count(*) FROM questions")).scalar_one()
                    == 0
                )


def test_answer_key_hidden_from_admin_and_director_but_not_owner() -> None:
    with environment(provider=SyntheticProvider()) as (app, ids, emails, engine):
        with TestClient(app, base_url=ORIGIN) as teacher_client:
            csrf = login(teacher_client, emails["teacher"], ids["north"])
            job_id, rows = job_with_candidates(
                teacher_client, csrf, ids["north"], ids["math"]
            )
            assert "answer_key" in rows[0]["payload"]
        for role in ("admin", "director"):
            with TestClient(app, base_url=ORIGIN) as other:
                login(other, emails[role], ids["north"])
                listed = other.get(f"{jobs_path(ids['north'])}/{job_id}/candidates")
                assert listed.status_code == 200, listed.text
                for row in listed.json():
                    assert "answer_key" not in row["payload"], (role, row)
                detail = other.get(f"{jobs_path(ids['north'])}/{job_id}").json()
                assert "request" not in detail, detail
            with TestClient(app, base_url=ORIGIN) as teacher2:
                _csrf2 = login(teacher2, emails["teacher2"], ids["north"])
                assert (
                    teacher2.get(
                        f"{jobs_path(ids['north'])}/{job_id}/candidates"
                    ).status_code
                    == 404
                )


def test_cross_tenant_and_foreign_actor_are_404() -> None:
    with environment(provider=SyntheticProvider()) as (app, ids, emails, engine):
        with TestClient(app, base_url=ORIGIN) as teacher_client:
            csrf = login(teacher_client, emails["teacher"], ids["north"])
            job_id, rows = job_with_candidates(
                teacher_client, csrf, ids["north"], ids["math"]
            )
            with TestClient(app, base_url=ORIGIN) as south:
                south_csrf = login(south, emails["south_teacher"], ids["south"])
                wrong_tenant = south.post(
                    candidate_path(ids["north"], rows[0]["id"], "accept"),
                    json={},
                    headers=headers(south_csrf),
                )
                assert wrong_tenant.status_code == 404, wrong_tenant.text
                own_path = south.post(
                    candidate_path(ids["south"], rows[0]["id"], "accept"),
                    json={},
                    headers=headers(south_csrf),
                )
                assert (
                    own_path.status_code == 404
                    and own_path.json()["code"] == "candidate_not_found"
                ), own_path.text
                assert (
                    south.get(f"{jobs_path(ids['south'])}/{job_id}").json()["code"]
                    == "job_not_found"
                )
            with TestClient(app, base_url=ORIGIN) as admin:
                login(admin, emails["south_admin"], ids["south"])
                assert admin.post(
                    candidate_path(ids["south"], rows[0]["id"], "accept"),
                    json={},
                    headers=headers("x"),
                ).status_code in {403, 404}
            with engine.connect() as conn:
                assert (
                    conn.execute(text("SELECT count(*) FROM questions")).scalar_one()
                    == 0
                )


def test_accept_requires_subject_and_rejects_foreign_subject() -> None:
    with environment(provider=SyntheticProvider()) as (app, ids, emails, engine):
        with TestClient(app, base_url=ORIGIN) as client:
            csrf = login(client, emails["teacher"], ids["north"])
            created = client.post(
                jobs_path(ids["north"]), json=generation(1), headers=headers(csrf)
            )
            job_id = created.json()["id"]
            rows = client.get(f"{jobs_path(ids['north'])}/{job_id}/candidates").json()
            missing = client.post(
                candidate_path(ids["north"], rows[0]["id"], "accept"),
                json={},
                headers=headers(csrf),
            )
            assert missing.status_code == 422, missing.text
            from uuid import uuid4

            foreign = client.post(
                candidate_path(ids["north"], rows[0]["id"], "accept"),
                json={"subject_id": str(uuid4())},
                headers=headers(csrf),
            )
            assert (
                foreign.status_code == 404
                and foreign.json()["code"] == "subject_not_found"
            ), foreign.text
            override = client.post(
                candidate_path(ids["north"], rows[0]["id"], "accept"),
                json={"subject_id": str(ids["science"])},
                headers=headers(csrf),
            )
            assert override.status_code == 200, override.text
