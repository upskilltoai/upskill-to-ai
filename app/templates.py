"""The one shared Jinja2Templates instance, used by every feature's routes.

Cross-cutting, so it lives directly under `app/` rather than inside any one
feature folder (`app/curriculum/`, etc.) — the same rule `app/config.py`
and `app/logging.py` already follow.
"""

from __future__ import annotations

from fastapi.templating import Jinja2Templates

from app.config import settings

templates = Jinja2Templates(directory="app/templates")

# Added to the stylesheet's address as `?v=…` (see base.html). Cloudflare and
# browsers cache static files for hours and know a file only by its address,
# so a new address on every deploy (the commit, set by the deploy pipeline)
# makes them fetch a changed stylesheet at once. "dev" locally, where nothing
# caches for long anyway.
templates.env.globals["asset_version"] = settings.app_version


def duration(minutes: int) -> str:
    """A rough, readable length for a list row: "~25 h", or "~40 min" under an hour.

    Rough on purpose: the curriculum's minutes are estimates, and "~25 h"
    reads better at a glance than "25 h 10 min".
    """
    if minutes < 60:
        return f"~{minutes} min"
    return f"~{round(minutes / 60)} h"


templates.env.filters["duration"] = duration
