"""Saving a learner at sign-in, against the real test database."""

import asyncio

import httpx2
import pytest
from fastapi import FastAPI, Request
from pydantic import SecretStr
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.auth.github import GitHubProfile, create_github_client
from app.auth.models import User
from app.auth.router import add_sign_in
from app.auth.service import save_user
from app.config import Settings
from app.db import engine, get_session

pytestmark = [pytest.mark.db, pytest.mark.anyio]


def profile(github_id: int = 1001, login: str = "ada") -> GitHubProfile:
    return GitHubProfile(
        id=github_id, login=login, avatar_url=f"https://a.example/{login}"
    )


async def count(session: AsyncSession) -> int | None:
    return await session.scalar(select(func.count()).select_from(User))


async def test_a_first_sign_in_creates_the_learner(db_session):
    user = await save_user(db_session, profile())
    assert (user.github_id, user.login) == (1001, "ada")
    assert user.avatar_url == "https://a.example/ada"
    assert await count(db_session) == 1


async def test_signing_in_again_refreshes_the_same_learner(db_session):
    first = await save_user(db_session, profile())
    user_id, created, updated = first.id, first.created_at, first.updated_at

    again = await save_user(db_session, profile(login="ada-renamed"))
    assert again.id == user_id  # their progress hangs off this
    assert again.login == "ada-renamed"
    assert again.avatar_url == "https://a.example/ada-renamed"
    assert again.created_at == created
    assert again.updated_at > updated
    assert await count(db_session) == 1


async def test_someone_else_with_an_old_username_is_a_different_learner(db_session):
    ada = (await save_user(db_session, profile(1001, "ada"))).id
    newcomer = (await save_user(db_session, profile(2002, "ada"))).id
    assert ada != newcomer


async def test_two_sign_ins_at_once_make_one_learner(db_session):
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)

    async def sign_in() -> User:
        async with factory() as session:
            return await save_user(session, profile())

    users = await asyncio.gather(*(sign_in() for _ in range(5)))
    assert len({user.id for user in users}) == 1
    assert await count(db_session) == 1


async def test_the_callback_saves_and_remembers_the_learner(db_session):
    def github(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/login/oauth/access_token":
            return httpx2.Response(
                200, json={"access_token": "t", "token_type": "bearer"}
            )
        return httpx2.Response(200, json=profile().model_dump())

    settings = Settings.model_construct(
        environment="development",
        github_client_id="an-id",
        github_client_secret=SecretStr("a-secret"),
        session_secret=SecretStr("k" * 48),
    )
    app = FastAPI()
    add_sign_in(app, settings)
    app.state.github = create_github_client(settings, httpx2.MockTransport(github))
    app.dependency_overrides[get_session] = lambda: db_session

    @app.get("/session")
    def read_session(request: Request) -> dict[str, str]:
        return request.session

    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://t") as browser:
        login = await browser.get("/auth/login")
        state = httpx2.URL(login.headers["location"]).params["state"]
        done = await browser.get(f"/auth/callback?code=c&state={state}")
        assert done.status_code == 303
        session = (await browser.get("/session")).json()

    user = await db_session.scalar(select(User))
    assert user is not None
    # Nothing else: no GitHub token, no leftovers of the exchange.
    assert set(session) == {"user_id", "csrf_token"}
    assert session["user_id"] == str(user.id)
    assert len(session["csrf_token"]) >= 32


async def test_a_connection_the_database_closed_is_replaced(db_session):
    # Neon closes idle connections; the next learner must not get a crash.
    kept = create_async_engine(
        db_session.bind.url, pool_pre_ping=engine.sync_engine.pool._pre_ping
    )
    async with kept.connect() as connection:
        pid = await connection.scalar(text("SELECT pg_backend_pid()"))
    await db_session.execute(text("SELECT pg_terminate_backend(:p, 5000)"), {"p": pid})
    async with kept.connect() as connection:
        assert await connection.scalar(text("SELECT 1")) == 1
    await kept.dispose()


async def test_a_database_error_never_prints_the_learner(db_session):
    # SQLAlchemy's errors normally list the values sent, which would put a
    # learner's profile in the logs and in Sentry.
    assert engine.sync_engine.hide_parameters
    db_session.bind.sync_engine.hide_parameters = True
    with pytest.raises(DBAPIError) as error:
        await save_user(db_session, profile(login="ada" * 20))
    assert "adaada" not in str(error.value)
