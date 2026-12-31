"""The one shared Jinja2Templates instance, used by every feature's routes.

Cross-cutting, so it lives directly under `app/` rather than inside any one
feature folder (`app/curriculum/`, etc.) — the same rule `app/config.py`
and `app/logging.py` already follow.
"""

from __future__ import annotations

from pathlib import Path

from fastapi.templating import Jinja2Templates

from app.config import settings
from app.csrf import csrf_token

templates = Jinja2Templates(directory="app/templates")

STATIC = Path("app/static")


def static_url(path: str) -> str:
    """The address of a static file, versioned so caches never serve a stale copy.

    Cloudflare and browsers cache static files and know a file only by its
    address, so a changed file needs a new one. Deployed, the version is the
    commit (APP_VERSION, set by the deploy pipeline): every deploy gets fresh
    addresses. Locally there's no commit ("dev"), so it's the file's
    last-saved time instead; otherwise a browser keeps reusing an old copy
    while you edit, since the dev server sends no caching instructions and
    browsers guess.
    """
    version = settings.app_version
    if version == "dev":
        version = str(int((STATIC / path).stat().st_mtime))
    return f"/static/{path}?v={version}"


templates.env.globals["static_url"] = static_url


def public_url(path: str) -> str:
    """The full public address of a page on this site, e.g. for og:url.

    Built from the PUBLIC_BASE_URL setting, never from the request: the app
    is always called at its Cloud Run address, and the Host or
    X-Forwarded-Host headers can be set to anything by whoever calls it
    (see app/config.py).
    """
    return settings.public_base_url + path


templates.env.globals["public_url"] = public_url
templates.env.globals["csrf_token"] = csrf_token


def duration(minutes: int) -> str:
    """A rough, readable length for a list row: "~25 h", or "~40 min" under an hour.

    Rough on purpose: the curriculum's minutes are estimates, and "~25 h"
    reads better at a glance than "25 h 10 min".
    """
    if minutes < 60:
        return f"~{minutes} min"
    return f"~{round(minutes / 60)} h"


templates.env.filters["duration"] = duration


# The weekly pace the site quotes time against, in hours (docs/design.md §4).
HOURS_PER_WEEK = 5


def weeks(minutes: int) -> str:
    """How many weeks at the site's pace: "about 5 weeks".

    Hours alone ("~25 h") don't tell a learner with a job how long something
    takes them; weeks at a steady pace do. Rounded, never less than one.
    """
    count = max(1, round(minutes / 60 / HOURS_PER_WEEK))
    return f"about {count} {'week' if count == 1 else 'weeks'}"


def pace(minutes: int) -> str:
    """The weeks with the pace they assume: "about 5 weeks at 5 h a week"."""
    return f"{weeks(minutes)} at {HOURS_PER_WEEK} h a week"


templates.env.filters["weeks"] = weeks
templates.env.filters["pace"] = pace
