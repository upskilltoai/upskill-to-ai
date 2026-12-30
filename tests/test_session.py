"""The session cookie: its flags, its expiry, and that a forged one is ignored."""

import time

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.auth.session import SESSION_MAX_AGE_SECONDS, add_sessions
from app.config import Settings


def make_client(
    environment: str = "production", key: str = "k" * 48, *, sign_in: bool = True
) -> TestClient:
    # Its own small app: the site has no route that writes a session yet.
    # model_construct skips .env and environment variables, so a developer's
    # real settings never reach the test.
    settings = Settings.model_construct(
        environment=environment,
        github_client_id="an-id" if sign_in else None,
        github_client_secret=SecretStr("a-secret") if sign_in else None,
        session_secret=SecretStr(key),
    )
    app = FastAPI()
    add_sessions(app, settings)

    @app.get("/write")
    def write(request: Request) -> None:
        request.session["user"] = "ada"

    @app.get("/read")
    def read(request: Request) -> dict[str, str]:
        return request.session

    @app.get("/has-session")
    def has_session(request: Request) -> bool:
        return "session" in request.scope

    scheme = "http" if environment == "development" else "https"
    return TestClient(app, base_url=f"{scheme}://testserver")


def test_the_session_survives_to_the_next_request():
    client = make_client()
    client.get("/write")
    assert client.get("/read").json() == {"user": "ada"}


def test_production_cookie_flags():
    cookie = make_client().get("/write").headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "secure" in cookie
    assert "samesite=lax" in cookie
    assert f"max-age={14 * 24 * 60 * 60}" in cookie


def test_the_cookie_works_over_http_in_development():
    client = make_client("development")
    assert "secure" not in client.get("/write").headers["set-cookie"].lower()
    assert client.get("/read").json() == {"user": "ada"}


def test_a_visitor_without_a_session_gets_no_cookie():
    assert "set-cookie" not in make_client().get("/read").headers


def test_a_cookie_signed_with_another_key_is_ignored():
    other = make_client(key="x" * 48)
    other.get("/write")
    forged = other.cookies["session"]
    response = make_client().get("/read", headers={"Cookie": f"session={forged}"})
    assert response.json() == {}


def test_an_altered_cookie_is_ignored():
    client = make_client()
    client.get("/write")
    payload, rest = client.cookies["session"].split(".", 1)
    altered = ("A" if payload[0] != "A" else "B") + payload[1:] + "." + rest
    response = make_client().get("/read", headers={"Cookie": f"session={altered}"})
    assert response.json() == {}


def test_an_expired_cookie_is_refused_by_the_server(monkeypatch: pytest.MonkeyPatch):
    # The browser drops it too, but a stolen copy wouldn't obey the browser.
    client = make_client()
    client.get("/write")
    header = {"Cookie": f"session={client.cookies['session']}"}
    assert make_client().get("/read", headers=header).json() == {"user": "ada"}
    later = time.time() + SESSION_MAX_AGE_SECONDS + 60
    monkeypatch.setattr("itsdangerous.timed.time.time", lambda: later)
    assert make_client().get("/read", headers=header).json() == {}


def test_no_sessions_where_sign_in_is_off():
    assert make_client(sign_in=False).get("/has-session").json() is False
    assert make_client(sign_in=True).get("/has-session").json() is True
