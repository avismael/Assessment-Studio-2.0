"""Blank-text probes for library and candidate edit paths."""

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.ai.providers import SyntheticProvider
from f4_verify_support import API, environment, generation, headers, jobs_path, login

ORIGIN = "https://demo.example.test"


def test_library_blank_fields_are_422(case=None) -> None:
    from test_f4_verify_library import content, library_path

    with environment(provider=SyntheticProvider()) as (app, ids, emails, engine):
        with TestClient(app, base_url=ORIGIN) as author:
            csrf = login(author, emails["teacher"], ids["north"])
            for field in ("stem", "license", "source"):
                broken = content(ids["math"], **{field: "   "})
                response = author.post(
                    library_path(ids["north"]), json=broken, headers=headers(csrf)
                )
                assert response.status_code == 422, (
                    field,
                    response.status_code,
                    response.text,
                )
            item = author.post(
                library_path(ids["north"]),
                json=content(ids["math"]),
                headers=headers(csrf),
            ).json()
            author.post(
                f"{library_path(ids['north'])}/{item['id']}/submit",
                headers=headers(csrf),
            )
        with TestClient(app, base_url=ORIGIN) as curator:
            curator_csrf = login(curator, emails["curator"], ids["north"])
            blank_note = curator.post(
                f"{library_path(ids['north'])}/{item['id']}/reject",
                json={"note": "   "},
                headers=headers(curator_csrf),
            )
            assert blank_note.status_code == 422, blank_note.text
            blank_approve = curator.post(
                f"{library_path(ids['north'])}/{item['id']}/approve",
                json={"note": "   "},
                headers=headers(curator_csrf),
            )
            assert blank_approve.status_code == 422, blank_approve.text


def test_candidate_patch_blank_stem_is_422() -> None:
    with environment(provider=SyntheticProvider()) as (app, ids, emails, engine):
        with TestClient(app, base_url=ORIGIN) as client:
            csrf = login(client, emails["teacher"], ids["north"])
            created = client.post(
                jobs_path(ids["north"]),
                json=generation(1, subject_id=str(ids["math"])),
                headers=headers(csrf),
            )
            rows = client.get(
                f"{jobs_path(ids['north'])}/{created.json()['id']}/candidates"
            ).json()
            broken = dict(rows[0]["payload"], stem="   ")
            patched = client.patch(
                f"{API}/tenants/{ids['north']}/ai/candidates/{rows[0]['id']}",
                json={"payload": broken},
                headers=headers(csrf),
            )
            assert patched.status_code == 422, patched.text
            with engine.connect() as conn:
                assert (
                    conn.execute(text("SELECT edited FROM ai_candidates")).scalar_one()
                    is False
                )
