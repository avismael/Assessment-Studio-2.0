"""Independent probes: curated library authorization, transitions, keys, import."""

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.ai.providers import SyntheticProvider
from f4_verify_support import API, environment, headers, login

ORIGIN = "https://demo.example.test"


def content(subject, **overrides):
    body = {
        "subject_id": str(subject),
        "type": "single_choice",
        "stem": "¿Cuál es 2 + 2?",
        "body": {"options": [{"id": "a", "text": "4"}, {"id": "b", "text": "5"}]},
        "answer_key": {"correct": "a"},
        "points": "1.00",
        "bloom": "remember",
        "difficulty": 1,
        "tags": ["suma"],
        "license": "CC-BY-4.0",
        "alt_text": None,
        "source": "Curaduría sintética",
    }
    body.update(overrides)
    return body


def library_path(tenant):
    return f"{API}/tenants/{tenant}/library"


def test_create_review_transitions_and_curator_only_approval() -> None:
    with environment(provider=SyntheticProvider()) as (app, ids, emails, engine):
        with TestClient(app, base_url=ORIGIN) as author:
            csrf = login(author, emails["teacher"], ids["north"])
            created = author.post(
                library_path(ids["north"]),
                json=content(ids["math"]),
                headers=headers(csrf),
            )
            assert created.status_code == 201, created.text
            item = created.json()
            assert item["status"] == "draft"
            assert "answer_key" in item
            item_id = item["id"]

            not_curator = author.post(
                f"{library_path(ids['north'])}/{item_id}/approve",
                json={},
                headers=headers(csrf),
            )
            assert not_curator.status_code == 403, not_curator.text
            approve_draft = None
        with TestClient(app, base_url=ORIGIN) as curator:
            curator_csrf = login(curator, emails["curator"], ids["north"])
            approve_draft = curator.post(
                f"{library_path(ids['north'])}/{item_id}/approve",
                json={},
                headers=headers(curator_csrf),
            )
            assert (
                approve_draft.status_code == 409
                and approve_draft.json()["code"] == "invalid_transition"
            ), approve_draft.text
        with TestClient(app, base_url=ORIGIN) as author:
            csrf = login(author, emails["teacher"], ids["north"])
            submitted = author.post(
                f"{library_path(ids['north'])}/{item_id}/submit", headers=headers(csrf)
            )
            assert (
                submitted.status_code == 200
                and submitted.json()["status"] == "in_review"
            ), submitted.text
            again = author.post(
                f"{library_path(ids['north'])}/{item_id}/submit", headers=headers(csrf)
            )
            assert again.status_code == 409
        with TestClient(app, base_url=ORIGIN) as curator:
            curator_csrf = login(curator, emails["curator"], ids["north"])
            rejected_without_note = curator.post(
                f"{library_path(ids['north'])}/{item_id}/reject",
                json={},
                headers=headers(curator_csrf),
            )
            assert rejected_without_note.status_code == 422, rejected_without_note.text
            approved = curator.post(
                f"{library_path(ids['north'])}/{item_id}/approve",
                json={"note": "Cumple la rúbrica editorial"},
                headers=headers(curator_csrf),
            )
            assert approved.status_code == 200, approved.text
            assert approved.json()["status"] == "approved"
            assert approved.json()["reviewed_by"] == str(ids["curator"])
            assert approved.json()["review_note"] == "Cumple la rúbrica editorial"
            with_engine = engine
            with with_engine.connect() as conn:
                action, metadata = conn.execute(
                    text(
                        "SELECT action, metadata FROM audit_events WHERE target_id = :id AND action = 'library.approve'"
                    ),
                    {"id": item_id},
                ).one()
                assert metadata["status"] == "approved"


def test_author_edits_only_draft_and_only_own() -> None:
    with environment(provider=SyntheticProvider()) as (app, ids, emails, engine):
        with TestClient(app, base_url=ORIGIN) as author:
            csrf = login(author, emails["teacher"], ids["north"])
            created = author.post(
                library_path(ids["north"]),
                json=content(ids["math"]),
                headers=headers(csrf),
            ).json()
            item_id = created["id"]
            patched = author.patch(
                f"{library_path(ids['north'])}/{item_id}",
                json={"stem": "Enunciado corregido"},
                headers=headers(csrf),
            )
            assert (
                patched.status_code == 200
                and patched.json()["stem"] == "Enunciado corregido"
            ), patched.text
            invalid = author.patch(
                f"{library_path(ids['north'])}/{item_id}",
                json={"points": "0"},
                headers=headers(csrf),
            )
            assert invalid.status_code == 422, invalid.text
            author.post(
                f"{library_path(ids['north'])}/{item_id}/submit", headers=headers(csrf)
            )
            frozen = author.patch(
                f"{library_path(ids['north'])}/{item_id}",
                json={"stem": "Otra"},
                headers=headers(csrf),
            )
            assert frozen.status_code == 409, frozen.text
        with TestClient(app, base_url=ORIGIN) as other:
            other_csrf = login(other, emails["teacher2"], ids["north"])
            hidden = other.patch(
                f"{library_path(ids['north'])}/{item_id}",
                json={"stem": "Robado"},
                headers=headers(other_csrf),
            )
            assert hidden.status_code == 404, hidden.text
            listed = other.get(library_path(ids["north"]))
            assert listed.status_code == 200
            assert all(row["id"] != item_id for row in listed.json())
            assert (
                other.post(
                    f"{library_path(ids['north'])}/{item_id}/submit",
                    headers=headers(other_csrf),
                ).status_code
                == 404
            )


def test_answer_key_visibility_and_curator_listing() -> None:
    with environment(provider=SyntheticProvider()) as (app, ids, emails, engine):
        with TestClient(app, base_url=ORIGIN) as author:
            csrf = login(author, emails["teacher"], ids["north"])
            _item = author.post(
                library_path(ids["north"]),
                json=content(ids["math"]),
                headers=headers(csrf),
            ).json()
        for role in ("admin", "director", "supervisor"):
            with TestClient(app, base_url=ORIGIN) as viewer:
                login(viewer, emails[role], ids["north"])
                rows = viewer.get(library_path(ids["north"])).json()
                assert rows == [] or all("answer_key" not in row for row in rows), role
        with TestClient(app, base_url=ORIGIN) as curator:
            login(curator, emails["curator"], ids["north"])
            rows = curator.get(library_path(ids["north"])).json()
            assert len(rows) == 1 and "answer_key" in rows[0]
        with TestClient(app, base_url=ORIGIN) as author:
            login(author, emails["teacher"], ids["north"])
            rows = author.get(library_path(ids["north"])).json()
            assert "answer_key" in rows[0]


def test_import_requires_approved_and_attributes_source() -> None:
    with environment(provider=SyntheticProvider()) as (app, ids, emails, engine):
        with TestClient(app, base_url=ORIGIN) as author:
            csrf = login(author, emails["teacher"], ids["north"])
            created = author.post(
                library_path(ids["north"]),
                json=content(ids["math"]),
                headers=headers(csrf),
            ).json()
            item_id = created["id"]
            early = author.post(
                f"{library_path(ids['north'])}/{item_id}/import-into-bank",
                headers=headers(csrf),
            )
            assert early.status_code == 409, early.text
            author.post(
                f"{library_path(ids['north'])}/{item_id}/submit", headers=headers(csrf)
            )
        with TestClient(app, base_url=ORIGIN) as curator:
            curator_csrf = login(curator, emails["curator"], ids["north"])
            curator.post(
                f"{library_path(ids['north'])}/{item_id}/approve",
                json={},
                headers=headers(curator_csrf),
            )
        with TestClient(app, base_url=ORIGIN) as author:
            csrf = login(author, emails["teacher"], ids["north"])
            imported = author.post(
                f"{library_path(ids['north'])}/{item_id}/import-into-bank",
                headers=headers(csrf),
            )
            assert imported.status_code == 201, imported.text
            body = imported.json()
            assert body["version"] == 1 and str(body["subject_id"]) == str(ids["math"])
            assert (
                "sintetica" in " ".join(body["tags"]).lower()
                or "biblioteca" in " ".join(body["tags"]).lower()
            ), body["tags"]
            with engine.connect() as conn:
                owner = conn.execute(
                    text("SELECT owner_user_id FROM questions WHERE id = :id"),
                    {"id": body["id"]},
                ).scalar_one()
                assert owner == ids["teacher"]
                metadata = conn.execute(
                    text(
                        "SELECT metadata FROM audit_events WHERE action = 'library.import' AND target_id = :id"
                    ),
                    {"id": item_id},
                ).scalar_one()
                assert metadata["license"] == "CC-BY-4.0"
                assert metadata["source"] == "Curaduría sintética"
                assert metadata["question_id"] == body["id"]
        with TestClient(app, base_url=ORIGIN) as curator:
            curator_csrf = login(curator, emails["curator"], ids["north"])
            imported_again = curator.post(
                f"{library_path(ids['north'])}/{item_id}/import-into-bank",
                headers=headers(curator_csrf),
            )
            assert imported_again.status_code == 403, imported_again.text


def test_cross_tenant_library_access_is_404() -> None:
    with environment(provider=SyntheticProvider()) as (app, ids, emails, engine):
        with TestClient(app, base_url=ORIGIN) as author:
            csrf = login(author, emails["teacher"], ids["north"])
            created = author.post(
                library_path(ids["north"]),
                json=content(ids["math"]),
                headers=headers(csrf),
            ).json()
            item_id = created["id"]
            author.post(
                f"{library_path(ids['north'])}/{item_id}/submit", headers=headers(csrf)
            )
        with TestClient(app, base_url=ORIGIN) as south:
            south_csrf = login(south, emails["south_teacher"], ids["south"])
            assert (
                south.post(
                    f"{library_path(ids['south'])}/{item_id}/approve",
                    json={},
                    headers=headers(south_csrf),
                ).status_code
                == 403
            )
            assert (
                south.patch(
                    f"{library_path(ids['south'])}/{item_id}",
                    json={"stem": "x"},
                    headers=headers(south_csrf),
                ).status_code
                == 404
            )
            assert (
                south.post(
                    f"{library_path(ids['south'])}/{item_id}/import-into-bank",
                    headers=headers(south_csrf),
                ).status_code
                == 404
            )
            assert south.get(f"{library_path(ids['south'])}").json() == []
