"""A production start refuses unsafe configuration (S4).

``APP_ENV=production`` must fail fast instead of serving with an HTTP origin,
without a database, or with the demo camera/evidence flags enabled. Outside
production the behaviour of :func:`app.main.create_app` is unchanged.
"""

import pytest

VALID = {
    "APP_ENV": "production",
    "AUTH_ORIGIN": "https://assessment.example.test",
    "DATABASE_URL": "postgresql+psycopg://synthetic:secret@db:5432/assessment",
    "CAMERA_ENABLED": "false",
    "EVIDENCE_ENABLED": "false",
}


def configured(**overrides):
    return VALID | overrides


def test_a_valid_production_configuration_has_no_problems() -> None:
    from app.main import production_problems

    assert production_problems(configured()) == []


def test_development_configuration_is_never_checked() -> None:
    from app.main import production_problems

    development = {
        "APP_ENV": "development",
        "AUTH_ORIGIN": "http://localhost:8080",
        "CAMERA_ENABLED": "true",
    }
    assert production_problems(development) == []
    assert production_problems({}) == []


@pytest.mark.parametrize("flag", ["CAMERA_ENABLED", "EVIDENCE_ENABLED"])
def test_demo_flags_are_rejected_in_production(flag) -> None:
    from app.main import production_problems

    problems = production_problems(configured(**{flag: "true"}))
    assert problems == [f"{flag} must be false in production"]


@pytest.mark.parametrize("value", ["1", "TRUE", "yes", "on", "anything"])
def test_any_truthy_demo_flag_value_is_rejected(value) -> None:
    from app.main import production_problems

    assert production_problems(configured(CAMERA_ENABLED=value)) == [
        "CAMERA_ENABLED must be false in production"
    ]


def test_an_http_origin_is_rejected_in_production() -> None:
    from app.main import production_problems

    problems = production_problems(configured(AUTH_ORIGIN="http://assessment.test"))
    assert problems == ["AUTH_ORIGIN must use https in production"]


def test_a_missing_origin_is_rejected_in_production() -> None:
    from app.main import production_problems

    configuration = configured()
    del configuration["AUTH_ORIGIN"]
    assert production_problems(configuration) == [
        "AUTH_ORIGIN is required in production"
    ]


def test_a_missing_database_url_is_rejected_in_production() -> None:
    from app.main import production_problems

    configuration = configured()
    del configuration["DATABASE_URL"]
    assert production_problems(configuration) == [
        "DATABASE_URL is required in production"
    ]


def test_every_problem_is_collected_in_one_message() -> None:
    from app.main import production_problems

    problems = production_problems(
        {
            "APP_ENV": "production",
            "AUTH_ORIGIN": "http://assessment.test",
            "CAMERA_ENABLED": "true",
            "EVIDENCE_ENABLED": "true",
        }
    )
    assert problems == [
        "AUTH_ORIGIN must use https in production",
        "DATABASE_URL is required in production",
        "CAMERA_ENABLED must be false in production",
        "EVIDENCE_ENABLED must be false in production",
    ]


def test_prod_is_treated_as_production_like_the_scripts_do() -> None:
    from app.main import production_problems

    assert production_problems(configured(APP_ENV="prod")) == []
    assert production_problems(configured(APP_ENV="prod", CAMERA_ENABLED="true")) == [
        "CAMERA_ENABLED must be false in production"
    ]


@pytest.fixture
def production_environment(monkeypatch):
    def apply(**overrides) -> None:
        for name in (
            "AUTH_ORIGIN",
            "DATABASE_URL",
            "CAMERA_ENABLED",
            "EVIDENCE_ENABLED",
        ):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv("APP_ENV", "production")
        for name, value in overrides.items():
            monkeypatch.setenv(name, value)

    return apply


def test_create_app_refuses_to_start_with_problems(production_environment) -> None:
    from app.main import create_app

    production_environment(AUTH_ORIGIN="http://assessment.test", CAMERA_ENABLED="true")
    with pytest.raises(RuntimeError) as raised:
        create_app()
    message = str(raised.value)
    assert "AUTH_ORIGIN must use https in production" in message
    assert "DATABASE_URL is required in production" in message
    assert "CAMERA_ENABLED must be false in production" in message


def test_create_app_starts_with_a_valid_production_configuration(
    production_environment,
) -> None:
    from app.main import create_app

    production_environment(
        AUTH_ORIGIN=VALID["AUTH_ORIGIN"],
        DATABASE_URL=VALID["DATABASE_URL"],
        CAMERA_ENABLED="false",
        EVIDENCE_ENABLED="false",
    )
    app = create_app()
    assert app.title == "Assessment Studio 2.0"


def test_create_app_is_unaffected_outside_production(monkeypatch) -> None:
    from app.main import create_app

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("AUTH_ORIGIN", "http://localhost:8080")
    monkeypatch.setenv("CAMERA_ENABLED", "true")
    assert create_app().title == "Assessment Studio 2.0"
