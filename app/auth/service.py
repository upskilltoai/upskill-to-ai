"""Saving the learner GitHub has just confirmed."""

from __future__ import annotations

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.github import GitHubProfile
from app.auth.models import User


async def save_user(session: AsyncSession, profile: GitHubProfile) -> User:
    """Create the learner on their first sign-in, refresh them on later ones.

    One statement, not "look, then insert or update": two sign-ins arriving
    together could both look, find nobody, and both insert. Postgres settles it
    here, using the unique constraint on `github_id`.
    """
    # What GitHub may have changed since last time: people rename themselves.
    refreshed = {"login": profile.login, "avatar_url": profile.avatar_url}
    statement = (
        insert(User)
        .values(github_id=profile.id, **refreshed)
        .on_conflict_do_update(
            index_elements=[User.github_id],
            # The model's `onupdate` doesn't run for this kind of update.
            set_={**refreshed, "updated_at": func.now()},
        )
        .returning(User)
    )
    user = await session.scalar(
        statement, execution_options={"populate_existing": True}
    )
    await session.commit()
    # Both outcomes return the row, so None would be a bug here.
    assert user is not None  # noqa: S101
    return user
