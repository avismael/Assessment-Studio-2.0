"""Boundary probes: every synthetic type validates; invalid requests are 422."""

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.ai.providers import SyntheticProvider
from f4_verify_support import environment, generation, headers, jobs_path, login

ORIGIN = "https://demo.example.test"
ALL_TYPES = [
    "single_choice",
    "multiple_choice",
    "true_false",
    "short_answer",
    "numeric",
    "fill_blank",
    "matching",
    "ordering",
]


def test_every_synthetic_type_is_schema_valid() -> None:
    with environment(provider=SyntheticProvider()) as (app, ids, emails, engine):
        with TestClient(app, base_url=ORIGIN) as client:
            csrf = login(client, emails["teacher"], ids["north"])
            created = client.post(
                jobs_path(ids["north"]),
                json=generation(8, subject_id=str(ids["math"]), types=ALL_TYPES),
                headers=headers(csrf),
            )
            assert created.status_code == 202, created.text
            job_id = created.json()["id"]
            detail = client.get(f"{jobs_path(ids['north'])}/{job_id}").json()
            assert detail["status"] == "succeeded", detail
            rows = client.get(f"{jobs_path(ids['north'])}/{job_id}/candidates").json()
            assert sorted(row["payload"]["type"] for row in rows) == sorted(ALL_TYPES)
            with engine.connect() as conn:
                assert (
                    conn.execute(
                        text("SELECT count(*) FROM ai_candidates")
                    ).scalar_one()
                    == 8
                )


def test_request_boundaries_are_422_and_write_nothing() -> None:
    with environment(provider=SyntheticProvider()) as (app, ids, emails, engine):
        with TestClient(app, base_url=ORIGIN) as client:
            csrf = login(client, emails["teacher"], ids["north"])
            cases = [
                generation(0, subject_id=str(ids["math"])),
                generation(11, subject_id=str(ids["math"])),
                generation(1, subject_id=str(ids["math"]), points="0"),
                generation(1, subject_id=str(ids["math"]), points="1.234"),
                generation(1, subject_id=str(ids["math"]), bloom="memorize"),
                generation(1, subject_id=str(ids["math"]), types=[]),
                generation(
                    1,
                    subject_id=str(ids["math"]),
                    types=["single_choice", "single_choice"],
                ),
                generation(1, subject_id=str(ids["math"]), extra="nope"),
                {"kind": "bogus", "request": {"topic": "x"}},
                {"kind": "generate_items", "request": {}},
                {
                    "kind": "suggest_grade",
                    "request": {
                        "stem": "s",
                        "criteria": [
                            {
                                "criterion_id": "c1",
                                "description": "d",
                                "max_points": "1.00",
                            },
                            {
                                "criterion_id": "c1",
                                "description": "d2",
                                "max_points": "1.00",
                            },
                        ],
                        "answer": "",
                    },
                },
            ]
            for payload in cases:
                response = client.post(
                    jobs_path(ids["north"]), json=payload, headers=headers(csrf)
                )
                assert response.status_code == 422, (
                    payload,
                    response.status_code,
                    response.text,
                )
                assert response.json()["code"] == "invalid_request", response.text
            with engine.connect() as conn:
                assert (
                    conn.execute(text("SELECT count(*) FROM ai_jobs")).scalar_one() == 0
                )
                assert (
                    conn.execute(
                        text("SELECT count(*) FROM ai_quota_usage")
                    ).scalar_one()
                    == 0
                )
