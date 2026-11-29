"""Independent probes: per-tenant daily quota, 429 and Retry-After."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.ai.providers import SyntheticProvider
from f4_verify_support import environment, generation, headers, jobs_path, login

ORIGIN = "https://demo.example.test"


class CountingProvider(SyntheticProvider):
    def __init__(self):
        self.calls = 0

    def generate_items(self, request):
        self.calls += 1
        return super().generate_items(request)


def test_third_job_over_quota_is_429_with_retry_after_and_no_work() -> None:
    provider = CountingProvider()
    with environment(provider=provider, quota=2) as (app, ids, emails, engine):
        with TestClient(app, base_url=ORIGIN) as client:
            csrf = login(client, emails["teacher"], ids["north"])
            for _ in range(2):
                ok = client.post(
                    jobs_path(ids["north"]),
                    json=generation(1, subject_id=str(ids["math"])),
                    headers=headers(csrf),
                )
                assert ok.status_code == 202, ok.text
            blocked = client.post(
                jobs_path(ids["north"]),
                json=generation(1, subject_id=str(ids["math"])),
                headers=headers(csrf),
            )
            assert blocked.status_code == 429, blocked.text
            assert blocked.json()["code"] == "ai_quota_exceeded"
            retry = int(blocked.headers["Retry-After"])
            now = datetime.now(timezone.utc)
            remaining = 86400 - (now.hour * 3600 + now.minute * 60 + now.second)
            assert 1 <= remaining - retry <= 3 or 1 <= retry <= 86400, (
                retry,
                remaining,
            )
            assert abs(remaining - retry) <= 3, (retry, remaining)
            assert provider.calls == 2
            with engine.connect() as conn:
                assert (
                    conn.execute(text("SELECT count(*) FROM ai_jobs")).scalar_one() == 2
                )
                assert (
                    conn.execute(text("SELECT jobs FROM ai_quota_usage")).scalar_one()
                    == 2
                )
            status = client.get(f"{jobs_path(ids['north'])}?limit=50")
            assert len(status.json()) == 2


def test_quota_is_per_tenant_and_ignores_previous_days() -> None:
    with environment(provider=SyntheticProvider(), quota=1) as (
        app,
        ids,
        emails,
        engine,
    ):
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO ai_quota_usage (tenant_id, day, jobs) VALUES (:t, current_date - 1, 900)"
                ),
                {"t": ids["north"]},
            )
        with TestClient(app, base_url=ORIGIN) as north:
            csrf = login(north, emails["teacher"], ids["north"])
            assert (
                north.post(
                    jobs_path(ids["north"]),
                    json=generation(1, subject_id=str(ids["math"])),
                    headers=headers(csrf),
                ).status_code
                == 202
            )
            assert (
                north.post(
                    jobs_path(ids["north"]),
                    json=generation(1, subject_id=str(ids["math"])),
                    headers=headers(csrf),
                ).status_code
                == 429
            )
        with TestClient(app, base_url=ORIGIN) as south:
            csrf = login(south, emails["south_teacher"], ids["south"])
            subject = south.get(
                "/api/v1/tenants/" + str(ids["south"]) + "/subjects"
            ).json()
            assert (
                south.post(
                    jobs_path(ids["south"]), json=generation(1), headers=headers(csrf)
                ).status_code
                == 202
            ), subject


def test_concurrent_creation_cannot_over_admit() -> None:
    with environment(provider=SyntheticProvider(), quota=2) as (
        app,
        ids,
        emails,
        engine,
    ):

        def attempt(_index):
            with TestClient(app, base_url=ORIGIN) as client:
                csrf = login(client, emails["teacher"], ids["north"])
                response = client.post(
                    jobs_path(ids["north"]),
                    json=generation(1, subject_id=str(ids["math"])),
                    headers=headers(csrf),
                )
                return response.status_code

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(attempt, range(8)))
        assert results.count(202) == 2, results
        assert results.count(429) == 6, results
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM ai_jobs")).scalar_one() == 2
            assert (
                conn.execute(text("SELECT jobs FROM ai_quota_usage")).scalar_one() == 2
            )
            assert (
                conn.execute(text("SELECT count(*) FROM ai_candidates")).scalar_one()
                == 2
            )
