"""Settings refuse to start in production without explicit DATABASE_URL and PUBLIC_BASE_URL."""

import pytest
from pydantic import ValidationError

from app.config import DEVELOPMENT_SESSION_SECRET, Settings


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    # Start every test from nothing: no real environment variables leaking in,
    # and run from an empty temporary folder, so the developer's .env (looked
    # up in the current folder) isn't found either.
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("GITHUB_CLIENT_ID", raising=False)
    monkeypatch.delenv("GITHUB_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("SESSION_SECRET", raising=False)
    monkeypatch.chdir(tmp_path)


PRODUCTION_DB = "postgresql+psycopg://app:secret@db.example:5432/app"


def test_development_uses_the_local_default(monkeypatch):
    settings = Settings()
    assert settings.environment == "development"
    assert "localhost:5432" in settings.database_url


def test_production_without_database_url_refuses_to_start(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://upskilltoai.ca")
    with pytest.raises(ValidationError, match="DATABASE_URL must be set explicitly"):
        Settings()


def test_production_with_both_settings_starts(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", PRODUCTION_DB)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://upskilltoai.ca")
    settings = Settings()
    assert settings.database_url.endswith("db.example:5432/app")
    assert settings.public_base_url == "https://upskilltoai.ca"


def test_explicitly_setting_the_local_default_also_counts(monkeypatch):
    # The check is "was it provided", not "is it different from the default".
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://upskilltoai.ca")
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql+psycopg://upskill:upskill@localhost:5432/upskill"
    )
    assert Settings().database_url.startswith("postgresql+psycopg://")


def test_development_defaults_to_localhost():
    assert Settings().public_base_url == "http://localhost:8000"


def test_production_without_public_base_url_refuses_to_start(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", PRODUCTION_DB)
    with pytest.raises(ValidationError, match="PUBLIC_BASE_URL must be set explicitly"):
        Settings()


def test_production_refuses_an_http_public_base_url(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", PRODUCTION_DB)
    monkeypatch.setenv("PUBLIC_BASE_URL", "http://upskilltoai.ca")
    with pytest.raises(ValidationError, match="must start with https://"):
        Settings()


def test_a_trailing_slash_is_removed(monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://upskilltoai.ca/")
    assert Settings().public_base_url == "https://upskilltoai.ca"


def test_github_sign_in_is_optional():
    # A fresh clone, and the tests, run without a GitHub app.
    settings = Settings()
    assert settings.github_client_id is None
    assert settings.github_client_secret is None


def test_the_github_secret_is_readable_only_on_purpose(monkeypatch):
    monkeypatch.setenv("GITHUB_CLIENT_ID", "an-id")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "hunter2")
    settings = Settings()
    assert "hunter2" not in f"{settings!r} {settings} {settings.model_dump_json()}"
    assert settings.github_client_secret is not None
    assert settings.github_client_secret.get_secret_value() == "hunter2"


@pytest.mark.parametrize(
    "given",
    [
        {"GITHUB_CLIENT_ID": "an-id"},
        {"GITHUB_CLIENT_SECRET": "hunter2"},
        {"GITHUB_CLIENT_ID": "an-id", "GITHUB_CLIENT_SECRET": ""},
    ],
)
def test_half_a_github_app_refuses_to_start(monkeypatch, given):
    for name, value in given.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError, match="must be set together"):
        Settings()


def test_a_settings_error_never_prints_the_values(monkeypatch):
    # Pydantic's default error includes its input. PUBLIC_BASE_URL is missing
    # here, so this fails to start with the other settings already read.
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://app:hunter2@h/db")
    with pytest.raises(ValidationError) as error:
        Settings()
    assert "hunter2" not in str(error.value)


def _production(monkeypatch, *, sign_in: bool) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", PRODUCTION_DB)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://upskilltoai.ca")
    if sign_in:
        monkeypatch.setenv("GITHUB_CLIENT_ID", "an-id")
        monkeypatch.setenv("GITHUB_CLIENT_SECRET", "hunter2")


def test_production_without_sign_in_needs_no_session_secret(monkeypatch):
    _production(monkeypatch, sign_in=False)
    assert not Settings().sign_in_enabled


@pytest.mark.parametrize("secret", [None, DEVELOPMENT_SESSION_SECRET])
def test_production_sign_in_refuses_the_public_development_key(monkeypatch, secret):
    _production(monkeypatch, sign_in=True)
    if secret is not None:
        monkeypatch.setenv("SESSION_SECRET", secret)
    with pytest.raises(ValidationError, match="SESSION_SECRET must be set"):
        Settings()


@pytest.mark.parametrize("secret", ["", "too-short"])
def test_a_short_session_secret_is_refused(monkeypatch, secret):
    _production(monkeypatch, sign_in=True)
    monkeypatch.setenv("SESSION_SECRET", secret)
    with pytest.raises(ValidationError, match="at least 32 characters"):
        Settings()


def test_production_sign_in_starts_with_its_own_key(monkeypatch):
    _production(monkeypatch, sign_in=True)
    monkeypatch.setenv("SESSION_SECRET", "k" * 48)
    settings = Settings()
    assert settings.sign_in_enabled
    assert "k" * 48 not in f"{settings!r}"
