"""Who is asking? For any route that needs to know.

    user: CurrentUser    the learner, or None for a visitor
    user: RequiredUser   always a learner; a visitor is sent to the home page

A route takes one of these as a parameter, and FastAPI fills it in before the
route runs.

`app/main.py` also runs `get_current_user` before every route, for the header's
avatar. That's still one lookup: FastAPI runs a dependency once per request.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.db import get_session
from app.templates import public_url


async def get_current_user(
    request: Request, session: Annotated[AsyncSession, Depends(get_session)]
) -> User | None:
    # No session exists at all where sign-in is off (app/auth/session.py).
    if "session" not in request.scope:
        return None
    user_id = request.session.get("user_id")
    # Visitors stop here: the database is only asked about someone signed in.
    if user_id is None:
        return None
    user = await session.get(User, uuid.UUID(user_id))
    if user is None:
        # The account was deleted, perhaps from another device, but this
        # browser's cookie is still validly signed. Sign it out.
        request.session.clear()
    # For the header in `base.html`, which every page shares.
    request.state.user = user
    return user


CurrentUser = Annotated[User | None, Depends(get_current_user)]


async def require_user(user: CurrentUser) -> User:
    if user is None:
        # An exception, because a dependency can't return a response itself.
        # Home, not straight to GitHub: GitHub approves a returning learner
        # without asking, which would silently recreate a deleted account.
        raise HTTPException(status_code=303, headers={"Location": public_url("/")})
    return user


RequiredUser = Annotated[User, Depends(require_user)]
