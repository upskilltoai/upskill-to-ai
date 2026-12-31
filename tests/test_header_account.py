"""The header's sign-in button and account menu, on the site's own pages."""

import re
from collections.abc import Iterator

import pytest
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.auth.current_user import get_current_user
from app.auth.models import User
from app.auth.router import add_sign_in
from app.config import Settings
from app.main import app as site
from app.main import home, not_found
from app.middleware import SecurityHeadersMiddleware

AVATAR = "https://avatars.githubusercontent.com/u/1?v=4"


@pytest.fixture
def client() -> Iterator[TestClient]:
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
    app.add_exception_handler(404, not_found)  # type: ignore[arg-type]
    app.get("/")(home)

    # The lookup itself is tested against Postgres in test_current_user.py.
    async def ada(request: Request) -> None:
        signed_in = "user_id" in request.session
        request.state.user = User(login="ada", avatar_url=AVATAR) if signed_in else None

    app.dependency_overrides[get_current_user] = ada

    @app.get("/pretend-sign-in")
    def pretend_sign_in(request: Request) -> dict[str, str]:
        request.session.update(user_id="1", csrf_token="t")  # noqa: S106
        return {}

    with TestClient(app) as client:
        yield client


def header(html: str) -> str:
    match = re.search(r'<header class="site-header">.*?</header>', html, re.DOTALL)
    assert match
    return match[0]


def test_the_site_looks_the_learner_up_before_every_route():
    assert Depends(get_current_user) in site.router.dependencies


def test_a_visitor_can_sign_in(client):
    response = client.get("/")
    assert 'href="/auth/login"' in header(response.text)
    assert "account-menu" not in response.text
    assert "cache-control" not in response.headers


def test_a_learner_sees_their_avatar_and_name(client):
    client.get("/pretend-sign-in")
    html = header(client.get("/").text)
    assert f'src="{AVATAR}"' in html
    assert ">ada</p>" in html
    assert "Sign out" in html
    assert "/auth/login" not in html


def test_an_unknown_address_still_offers_sign_out(client):
    # No route matches, so nobody was looked up.
    client.get("/pretend-sign-in")
    response = client.get("/nope")
    assert response.status_code == 404
    assert "Sign out" in header(response.text)
    assert "/auth/login" not in header(response.text)


@pytest.mark.parametrize("path", ["/", "/nope.css"])
def test_a_learners_page_is_never_kept_by_a_shared_cache(client, path):
    # Cloudflare goes by the address: it would store the page at /nope.css.
    client.get("/pretend-sign-in")
    assert client.get(path).headers["cache-control"] == "private, no-cache"


def test_only_pages_are_kept_out_of_the_cache(client):
    client.get("/pretend-sign-in")
    assert "cache-control" not in client.get("/pretend-sign-in").headers


def test_no_sign_in_button_where_sign_in_is_off():
    app = FastAPI()
    app.state.curriculum = site.state.curriculum
    app.get("/")(home)
    assert "/auth/login" not in TestClient(app).get("/").text


def test_the_policy_allows_github_avatars_and_no_other_outside_image():
    policy = TestClient(site).get("/").headers["content-security-policy"]
    images = next(p for p in policy.split("; ") if p.startswith("img-src"))
    assert images == "img-src 'self' data: https://avatars.githubusercontent.com"
