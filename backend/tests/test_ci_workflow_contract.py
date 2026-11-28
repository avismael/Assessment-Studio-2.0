import re
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/ci.yml"


def _text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def test_workflow_keeps_least_privilege_and_no_secrets() -> None:
    text = _text()
    assert "\npermissions:\n  contents: read\n" in text
    assert "write" not in text.split("jobs:")[0]
    assert "secrets." not in text
    assert "pull_request_target" not in text
    assert "continue-on-error" not in text
    assert "|| true" not in text


def test_backend_job_runs_postgres_suite_with_pinned_digest() -> None:
    text = _text()
    assert re.search(r"image: postgres:17-alpine@sha256:[0-9a-f]{64}", text)
    assert (
        "TEST_DATABASE_URL: postgresql+psycopg://postgres:postgres@127.0.0.1:5432/postgres"
        in text
    )
    assert "127.0.0.1:5432:5432" in text
    assert "--health-cmd" in text
    assert "--health-retries" in text
    assert "working-directory: backend" in text
    assert re.search(r"run: uv run --locked pytest\b", text)


def test_frontend_job_steps_are_unchanged() -> None:
    text = _text()
    frontend = text.split("  frontend:")[1]
    steps = re.findall(r"run: (.+)", frontend)
    assert steps == [
        "npm ci --ignore-scripts --no-audit --no-fund",
        "npm run lint",
        "npm run typecheck",
        "npm run build",
        "npm exec --no -- playwright install --with-deps chromium firefox webkit",
        "npm run test:smoke",
    ]
