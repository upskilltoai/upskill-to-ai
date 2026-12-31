"""Routes that ask who is signed in, against the real test database."""

import uuid
from collections.abc import AsyncIterator

import httpx2
import pytest
from fastapi import FastAPI, Request
from pydantic import SecretStr

from app.auth.current_user import CurrentUser, RequiredUser
from app.auth.github import GitHubProfile
from app.auth.router import add_sign_in
from app.auth.service import save_user
from app.config import Settings
from app.db import get_session
from app.templates import public_url

pytestmark = pytest.mark.anyio


def make_browser(session: object, *, sign_in: bool = True) -> httpx2.AsyncClient:
    app = FastAPI()
    if sign_in:
        add_sign_in(
            app,
            Settings.model_construct(
                environment="development",
                github_client_id="an-id",
                github_client_secret=SecretStr("a-secret"),
                session_secret=SecretStr("k" * 48),
            ),
        )
    app.dependency_overrides[get_session] = lambda: session

    @app.get("/pretend-sign-in/{user_id}")
    def pretend_sign_in(request: Request, user_id: str) -> None:
        request.session["user_id"] = user_id

    @app.get("/anyone")
    def anyone(user: CurrentUser) -> str | None:
        return user.login if user else None

    @app.get("/learners-only")
    def learners_only(user: RequiredUser) -> str:
        return user.login

    transport = httpx2.ASGITransport(app=app)
    return httpx2.AsyncClient(transport=transport, base_url="http://t")


# No database: `None` as the session fails the test if anything queries it.
@pytest.fixture(params=[True, False], ids=["sign-in on", "sign-in off"])
async def visitor(request: pytest.FixtureRequest) -> AsyncIterator[httpx2.AsyncClient]:
    async with make_browser(None, sign_in=request.param) as browser:
        yield browser


async def test_a_visitor_is_nobody(visitor):
    response = await visitor.get("/anyone")
    assert response.status_code == 200
    assert response.json() is None


async def test_a_visitor_is_sent_home_from_a_learners_page(visitor):
    response = await visitor.get("/learners-only")
    assert response.status_code == 303
    assert response.headers["location"] == public_url("/")


@pytest.mark.db
async def test_a_learner_is_recognised_as_themselves(db_session):
    for number, login in enumerate(["ada", "grace"], start=1):
        user = await save_user(
            db_session, GitHubProfile(id=number, login=login, avatar_url="https://a")
        )
        async with make_browser(db_session) as browser:
            await browser.get(f"/pretend-sign-in/{user.id}")
            assert (await browser.get("/anyone")).json() == login
            assert (await browser.get("/learners-only")).json() == login


@pytest.mark.db
@pytest.mark.parametrize("path", ["/anyone", "/learners-only"])
async def test_a_deleted_learner_is_signed_out(db_session, path):
    async with make_browser(db_session) as browser:
        await browser.get(f"/pretend-sign-in/{uuid.uuid4()}")
        assert "session" in browser.cookies
        response = await browser.get(path)
        assert response.status_code == (200 if path == "/anyone" else 303)
        assert "session" not in browser.cookies
