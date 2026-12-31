"""CSRF protection: a change must come from one of our own pages.

Another website can make a visitor's browser send a request here, and the
browser may attach our cookie. So every request that changes something must
also carry a random token kept in the session. Our pages include it; another
site can't read our pages, so it can't know it.

A new form needs one line inside it (see "Sign out" in `base.html`):

    <input type="hidden" name="csrf_token" value="{{ csrf_token(request) }}" />

A request sent by script puts it in the `X-CSRF-Token` header instead.
"""

from __future__ import annotations

import asyncio
import secrets
from urllib.parse import parse_qs

import structlog
from fastapi import Request

log = structlog.get_logger()

# These only read. Nothing may change data on a GET, or this protects nothing.
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


# Far more than any form here needs (about 60 bytes). Without them, one signed-in
# learner could freeze or crash the site with huge or very slow forms.
MAX_FORM_BYTES = 10_000
MAX_FORM_SECONDS = 5


class CsrfRefused(Exception):
    """The token was missing or wrong. `app/main.py` answers with a page."""


def new_csrf_token() -> str:
    """Made once per sign-in, by the sign-in callback."""
    return secrets.token_urlsafe(32)


def csrf_token(request: Request) -> str | None:
    """This session's token, or None for a visitor who isn't signed in."""
    # No session exists at all where sign-in is off (app/auth/session.py).
    if "session" not in request.scope:
        return None
    return request.session.get("csrf_token")


async def check_csrf(request: Request) -> None:
    """Refuse a change without the right token.

    Attached to the whole app in `app/main.py`, so a new route is protected
    without anyone remembering to ask for it.
    """
    if request.method in SAFE_METHODS:
        return
    expected = csrf_token(request)
    # Decided before reading the body: a stranger's upload is never loaded.
    given = await _given_token(request) if expected else ""
    # compare_digest takes the same time however much of the token is right,
    # so the answer's timing gives nothing away. Bytes, because it rejects
    # text with non-English characters.
    if not expected or not secrets.compare_digest(given.encode(), expected.encode()):
        log.warning("csrf_refused", path=request.url.path)
        raise CsrfRefused


async def _given_token(request: Request) -> str:
    if header := request.headers.get("X-CSRF-Token"):
        return header
    # An ordinary HTML form. Read with the standard library: Starlette's own
    # `request.form()` needs another package, and only file uploads (which
    # nothing here has) need more than this.
    content_type = request.headers.get("Content-Type", "")
    if not content_type.startswith("application/x-www-form-urlencoded"):
        return ""
    fields = parse_qs((await _read_form(request)).decode(errors="replace"))
    return fields.get("csrf_token", [""])[0]


async def _read_form(request: Request) -> bytes:
    """The form's bytes, or nothing if it's too big or too slow.

    Counted while reading, because the size a request announces can be missing.
    A route that needs a form's other fields can't read them again after this:
    keep them on `request.state` here when the first such form arrives.
    """
    body = b""
    try:
        async with asyncio.timeout(MAX_FORM_SECONDS):
            async for chunk in request.stream():
                body += chunk
                if len(body) > MAX_FORM_BYTES:
                    return b""
    except TimeoutError:
        return b""
    return body
