"""An unexpected error: a page for the visitor, the details only for us."""

import pytest
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.auth.current_user import get_current_user
from app.auth.router import add_sign_in
from app.config import Settings
from app.db import get_session
from app.main import app as site
from app.main import crashed, home
from app.middleware import SecurityHeadersMiddleware

SECRET = "the-inside-story"  # noqa: S105


def make_client() -> TestClient:
    """The site's crash page and header, where the database can't be reached."""
    app = FastAPI(dependencies=[Depends(get_current_user)])
    app.state.curriculum = site.state.curriculum
    add_sign_in(
        app,
        Settings.model_construct(
            environment="development",
            github_client_id="an-id",
            github_client_secret=SecretStr("a-secret"),
            session_secret=SecretStr("k" * 48),
        ),
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_exception_handler(Exception, crashed)
    app.get("/")(home)

    # Port 1: nothing listens there, so connecting is refused at once.
    nowhere = create_async_engine("postgresql+psycopg://u:p@127.0.0.1:1/none")
    app.dependency_overrides[get_session] = lambda: AsyncSession(nowhere)

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError(SECRET)

    @app.get("/pretend-sign-in")
    def pretend_sign_in(request: Request) -> None:
        request.session.update(
            user_id="6f1c9d2e-0000-4000-8000-000000000000", csrf_token="t" * 43
        )

    # False: get the response, as a browser would, instead of the error.
    return TestClient(app, raise_server_exceptions=False)


def test_the_site_uses_the_page():
    assert site.exception_handlers[Exception] is crashed


def test_a_crash_shows_a_page_and_nothing_about_the_error():
    response = make_client().get("/boom")
    assert response.status_code == 500
    assert "Something went wrong on our side" in response.text
    assert SECRET not in response.text
    assert "RuntimeError" not in response.text


def test_the_page_carries_every_security_header():
    client = make_client()
    normal, crash = client.get("/").headers, client.get("/boom").headers
    # `vary` comes from the sessions, and isn't about security.
    others = {"content-length", "content-type", "vary"}
    assert set(normal) - others == set(crash) - others
    assert crash["content-security-policy"] == normal["content-security-policy"]


def test_a_signed_in_learner_gets_the_page_when_the_database_is_down():
    client = make_client()
    client.get("/pretend-sign-in")
    response = client.get("/")
    assert response.status_code == 500
    assert "Something went wrong on our side" in response.text
    assert "Sign out" in response.text  # still signed in, as far as we know
    assert response.headers["cache-control"] == "private, no-cache"


def test_the_error_still_reaches_the_server():
    # Without `raise_server_exceptions=False`: raises what the app lets through.
    client = TestClient(make_client().app)
    with pytest.raises(RuntimeError, match=SECRET):
        client.get("/boom")
