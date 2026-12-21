"""The one shared Jinja2Templates instance, used by every feature's routes.

Cross-cutting, so it lives directly under `app/` rather than inside any one
feature folder (`app/curriculum/`, etc.) — the same rule `app/config.py`
and `app/logging.py` already follow.
"""

from __future__ import annotations

from fastapi.templating import Jinja2Templates

templates = Jinja2Templates(directory="app/templates")


def duration(minutes: int) -> str:
    """A rough, readable length for a list row: "~25 h", or "~40 min" under an hour.

    Rough on purpose: the curriculum's minutes are estimates, and "~25 h"
    reads better at a glance than "25 h 10 min".
    """
    if minutes < 60:
        return f"~{minutes} min"
    return f"~{round(minutes / 60)} h"


templates.env.filters["duration"] = duration
