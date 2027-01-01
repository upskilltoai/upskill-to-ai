"""Deleting an account, against the real test database."""

import re
import uuid
from collections.abc import AsyncIterator

import httpx2
import pytest
from fastapi import Depends, FastAPI, Request
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.current_user import get_current_user
from app.auth.github import GitHubProfile
from app.auth.models import User
from app.auth.router import add_sign_in
from app.auth.service import delete_user, save_user
from app.config import Settings
from app.csrf import CsrfRefused, check_csrf, new_csrf_token
from app.db import Base, get_session
from app.main import csrf_refused
from app.progress.models import StepCompletion

pytestmark = pytest.mark.anyio
PAGE = "/auth/delete-account"


def make_browser(session: AsyncSession | None) -> httpx2.AsyncClient:
    app = FastAPI(dependencies=[Depends(check_csrf), Depends(get_current_user)])
    app.add_exception_handler(CsrfRefused, csrf_refused)  # type: ignore[arg-type]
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
        request.session.update(user_id=user_id, csrf_token=new_csrf_token())

    transport = httpx2.ASGITransport(app=app)
    return httpx2.AsyncClient(transport=transport, base_url="http://t")


async def add_learner(session: AsyncSession, number: int, login: str) -> uuid.UUID:
    profile = GitHubProfile(
        id=number, login=login, avatar_url="https://a.example/1?v=4"
    )
    user = await save_user(session, profile)
    session.add(StepCompletion(user_id=user.id, step_uuid=uuid.uuid4()))
    await session.commit()
    return user.id


async def owners(session: AsyncSession) -> tuple[set[uuid.UUID], set[uuid.UUID]]:
    users = await session.scalars(select(User.id))
    steps = await session.scalars(select(StepCompletion.user_id))
    return set(users), set(steps)


def token_on(page: httpx2.Response) -> str:
    form = page.text.split(f'action="{PAGE}"', 1)[1]
    match = re.search(r'name="csrf_token" value="([^"]+)"', form)
    assert match
    return match[1]


@pytest.fixture
async def ada(db_session: AsyncSession) -> AsyncIterator[uuid.UUID]:
    yield await add_learner(db_session, 1, "ada")


@pytest.mark.db
async def test_deleting_removes_the_learner_and_their_progress_only(db_session, ada):
    grace = await add_learner(db_session, 2, "grace")
    async with make_browser(db_session) as laptop, make_browser(db_session) as phone:
        await laptop.get(f"/pretend-sign-in/{ada}")
        await phone.get(f"/pretend-sign-in/{ada}")

        page = await laptop.get(PAGE)
        assert '<p class="account__name">ada</p>' in page.text
        assert "backups are deleted within 30 days" in page.text
        assert await owners(db_session) == ({ada, grace}, {ada, grace})  # only asked

        done = await laptop.post(PAGE, data={"csrf_token": token_on(page)})
        assert done.status_code == 303
        assert "session" not in laptop.cookies
        assert await owners(db_session) == ({grace}, {grace})

        last = await laptop.get(done.headers["location"].split("8000")[-1])
        assert "Your account is deleted" in last.text

        # The other device finds out on its next page.
        assert (await phone.get(PAGE)).status_code == 303
        assert "session" not in phone.cookies


@pytest.mark.db
@pytest.mark.parametrize("token", [None, "wrong"])
async def test_a_forged_delete_changes_nothing(db_session, ada, token):
    async with make_browser(db_session) as browser:
        await browser.get(f"/pretend-sign-in/{ada}")
        refused = await browser.post(PAGE, data={"csrf_token": token} if token else {})
        assert refused.status_code == 403
        assert await owners(db_session) == ({ada}, {ada})


@pytest.mark.db
async def test_deleting_twice_is_not_an_error(db_session, ada):
    await delete_user(db_session, ada)
    await delete_user(db_session, ada)
    assert await db_session.scalar(select(func.count()).select_from(User)) == 0


@pytest.mark.db
async def test_a_signed_in_learner_is_not_told_they_are_deleted(db_session, ada):
    async with make_browser(db_session) as browser:
        await browser.get(f"/pretend-sign-in/{ada}")
        assert (await browser.get("/auth/account-deleted")).status_code == 303


async def test_a_visitor_has_nothing_to_delete():
    async with make_browser(None) as browser:
        assert (await browser.get(PAGE)).status_code == 303
        assert (await browser.post(PAGE)).status_code == 403


def test_every_table_about_a_learner_goes_with_them():
    # The privacy page promises it, so a new table can't forget the cascade.
    for table in Base.metadata.tables.values():
        for key in table.foreign_keys:
            if key.column.table is User.__table__:
                assert key.ondelete == "CASCADE", table.name
