"""Saving the learner GitHub has just confirmed, and deleting them."""

from __future__ import annotations

import uuid

from sqlalchemy import delete, func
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


async def delete_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    """Delete the learner and everything that belongs to them.

    Every table holding a learner's data points at `users` with ON DELETE
    CASCADE, so Postgres removes those rows itself. A new table must do the
    same, or the promise on the privacy page breaks.

    Already gone (the button pressed in two tabs) counts as done.
    """
    await session.execute(delete(User).where(User.id == user_id))
    await session.commit()
