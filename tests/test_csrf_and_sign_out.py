"""Changes need the session's token, and signing out is the first of them."""

import asyncio
import re
from collections.abc import Iterator

import pytest
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.auth.current_user import get_current_user
from app.auth.router import add_sign_in
from app.config import Settings
from app.csrf import CsrfRefused, check_csrf, new_csrf_token
from app.main import app as site
from app.main import csrf_refused, home


def make_client() -> TestClient:
    """The site's own header, sign-out and refusal page, with sign-in on."""
    app = FastAPI(dependencies=[Depends(check_csrf)])
    app.add_exception_handler(CsrfRefused, csrf_refused)  # type: ignore[arg-type]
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
    app.get("/")(home)

    @app.get("/pretend-sign-in")
    def pretend_sign_in(request: Request) -> None:
        request.session.update(user_id="ada", csrf_token=new_csrf_token())

    @app.get("/session")
    def read_session(request: Request) -> dict[str, str]:
        return request.session

    # A route added later by someone who never thought about CSRF.
    @app.api_route("/change", methods=["POST", "PUT", "PATCH", "DELETE"])
    def change() -> str:
        return "changed"

    return TestClient(app, follow_redirects=False)


@pytest.fixture
def client() -> TestClient:
    client = make_client()
    client.get("/pretend-sign-in")
    return client


def token_on_page(client: TestClient) -> str:
    match = re.search(r'name="csrf_token" value="([^"]+)"', client.get("/").text)
    assert match
    return match[1]


def test_the_site_checks_every_route():
    assert Depends(check_csrf) in site.router.dependencies


def test_signing_out_with_the_button(client):
    response = client.post("/auth/logout", data={"csrf_token": token_on_page(client)})
    assert response.status_code == 303
    assert "session" not in client.cookies
    assert client.get("/session").json() == {}
    assert "Sign out" not in client.get("/").text


@pytest.mark.parametrize("token", [None, "", "wrong", "é" * 43])
def test_a_missing_or_wrong_token_is_refused(client, token):
    data = {} if token is None else {"csrf_token": token}
    response = client.post("/auth/logout", data=data)
    assert response.status_code == 403
    assert "out of date" in response.text
    assert client.get("/session").json()["user_id"] == "ada"  # still signed in


def test_another_learners_token_is_refused(client):
    other = make_client()
    other.get("/pretend-sign-in")
    stolen = token_on_page(other)
    response = client.post("/auth/logout", data={"csrf_token": stolen})
    assert response.status_code == 403


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_a_forgetful_new_route_is_protected(client, method):
    assert client.request(method, "/change").status_code == 403
    header = {"X-CSRF-Token": token_on_page(client)}
    assert client.request(method, "/change", headers=header).status_code == 200


def test_a_huge_form_is_refused(client):
    token = token_on_page(client)

    # A generator: no size is announced, as an attacker might do.
    def form() -> Iterator[bytes]:
        yield f"csrf_token={token}".encode()
        for _ in range(100):
            yield b"&a=" + b"x" * 1_000

    kind = {"Content-Type": "application/x-www-form-urlencoded"}
    response = client.post("/auth/logout", content=form(), headers=kind)
    assert response.status_code == 403
    small = client.post("/auth/logout", data={"csrf_token": token, "a": "x" * 5_000})
    assert small.status_code == 303


@pytest.mark.anyio
async def test_a_slow_form_is_given_up_on(monkeypatch):
    monkeypatch.setattr("app.csrf.MAX_FORM_SECONDS", 0.05)

    async def never_finishes() -> dict[str, object]:
        await asyncio.sleep(60)
        return {}

    kind = (b"content-type", b"application/x-www-form-urlencoded")
    scope = {"type": "http", "method": "POST", "path": "/", "headers": [kind]}
    scope["session"] = {"csrf_token": "t"}
    with pytest.raises(CsrfRefused):
        await check_csrf(Request(scope, never_finishes))


def test_the_form_is_checked_before_the_database_is_used():
    # The other way round, slow forms hold every database connection.
    order = site.router.dependencies
    assert order.index(Depends(check_csrf)) < order.index(Depends(get_current_user))


def test_a_visitor_without_a_session_is_refused():
    assert make_client().post("/change", data={"csrf_token": ""}).status_code == 403


def test_signing_out_is_never_a_link(client):
    assert client.get("/auth/logout").status_code == 405
    assert client.get("/session").json()["user_id"] == "ada"


def test_visitors_see_no_sign_out_button():
    assert "Sign out" not in make_client().get("/").text
