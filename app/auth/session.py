"""The session cookie: how the site remembers who signed in.

The browser holds the session itself, in a cookie signed with SESSION_SECRET,
so there is no sessions table. Signed, not encrypted: a learner can read their
own cookie but can't change it, so nothing secret goes in it.
"""

from __future__ import annotations

from fastapi import FastAPI
from starlette.middleware.sessions import SessionMiddleware

from app.config import Settings

# Counted from the last change to the session, in practice the sign-in:
# visiting pages doesn't extend it. One stolen cookie can't be cancelled on
# its own (there is no table to delete it from), so this is also the longest
# a stolen one keeps working.
SESSION_MAX_AGE_SECONDS = 14 * 24 * 60 * 60


def add_sessions(app: FastAPI, settings: Settings) -> None:
    """Give every request a `request.session`, if sign-in is configured.

    Without sign-in nothing uses a session, so none is added, and a server
    running without its own signing key never reads a session cookie.
    """
    if not settings.sign_in_enabled:
        return
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret.get_secret_value(),
        max_age=SESSION_MAX_AGE_SECONDS,
        # Not sent when another site posts a form here. Not "strict": that
        # would also hold it back when GitHub returns the learner to the
        # callback, which needs it.
        same_site="lax",
        # Adds `Secure`: only ever sent over HTTPS. Local development is http.
        https_only=settings.environment != "development",
        # `HttpOnly` (page scripts can't read it) is always on in Starlette.
    )
