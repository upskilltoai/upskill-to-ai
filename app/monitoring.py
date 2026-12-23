"""Error reporting to Sentry (docs/tech-stack.md, "Error tracking").

When a request crashes, the Sentry SDK sends a report to Sentry, which groups
repeats into one issue and emails Ranbir about new ones. Cross-cutting, so it
sits under `app/` like `logging.py`.

**Off unless a DSN is configured.** Local runs and the tests send nothing.

**Personal data off, every category.** Since SDK 3.x, `data_collection`
decides what leaves the app, and its defaults are generous: user details and
IP address, cookies, request headers, query values and the values of local
variables at the moment of a crash. Each is switched off below, because:
- the privacy page says sign-in stores a GitHub id, username and avatar,
  nothing else, and an error report is still data stored somewhere;
- the session cookie and the sign-in callback's `?code=` are secrets;
- request headers carry `X-Forwarded-For`, the visitor's IP address;
- local variables can hold a token or a session value mid-request.
What remains is what a bug report needs: the exception, the stack trace
(file, line, function), the route, the environment and the release.
`tests/test_monitoring.py` proves it by capturing a report offline.
"""

from __future__ import annotations

from typing import Any

import sentry_sdk
from sentry_sdk.types import DataCollectionUserOptions

from app.config import settings

# Sentry's option names, from its "Data collected" docs (SDK 3.x), typed with
# the SDK's own shape so a misspelt key or a wrong value fails the type check.
DATA_COLLECTION: DataCollectionUserOptions = {
    "user_info": False,  # no user details, and no IP address
    "cookies": {"mode": "off"},
    "http_headers": {"request": {"mode": "off"}},  # incl. X-Forwarded-For
    "http_bodies": [],  # no request bodies
    "url_query_params": {"mode": "off"},  # e.g. the sign-in ?code=
    "stack_frame_variables": False,  # no local variable values
    "database_query_data": False,
    "queues": False,
    "gen_ai": {"inputs": False, "outputs": False},
    # Not used by this app; off anyway, since the defaults are permissive.
    "graphql": {"document": False, "variables": False},
    "mcp": {"inputs": False, "outputs": False},
}


def configure_sentry(dsn: str | None = None, **overrides: Any) -> bool:
    """Start the Sentry SDK if a DSN is set. Returns whether it started.

    Called once at startup, before the FastAPI app is created: the SDK hooks
    FastAPI's classes when it starts. `dsn` and `overrides` exist for the
    tests (a fake DSN, a transport that captures instead of sending).
    """
    dsn = dsn if dsn is not None else settings.sentry_dsn
    if not dsn:
        return False
    sentry_sdk.init(
        dsn=dsn,
        # Which deploy a report came from: "production", and the commit.
        environment=settings.environment,
        release=settings.app_version,
        data_collection=DATA_COLLECTION,
        # Errors only. Tracing (per-request timing) stays off: nothing is
        # slow, and it would spend the free plan's quota.
        traces_sample_rate=None,
        **overrides,
    )
    return True
