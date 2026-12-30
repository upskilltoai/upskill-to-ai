"""Sign in with GitHub: the two addresses the browser visits.

    /auth/login     sends the browser to GitHub
    /auth/callback  where GitHub sends it back

The questions our server asks GitHub in between are in `app/auth/github.py`.
"""

from __future__ import annotations

import sentry_sdk
import structlog
from authlib.integrations.starlette_client import OAuthError
from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.responses import RedirectResponse

from app.auth.github import GitHubUnavailable, create_github_client, fetch_profile
from app.auth.session import add_sessions
from app.config import Settings
from app.templates import public_url, templates

log = structlog.get_logger()

router = APIRouter(prefix="/auth", include_in_schema=False)


def add_sign_in(app: FastAPI, settings: Settings) -> None:
    """Switch sign-in on, if the GitHub app is configured.

    Otherwise /auth/... doesn't exist, and answers 404.
    """
    if not settings.sign_in_enabled:
        return
    add_sessions(app, settings)
    app.state.github = create_github_client(settings)
    app.include_router(router)


@router.get("/login")
async def login(request: Request) -> Response:
    # Authlib keeps every unfinished attempt in the cookie for an hour. A
    # browser drops a cookie over 4 KB, which would break sign-in after a dozen
    # abandoned tries, so only the newest attempt is kept.
    for key in [k for k in request.session if k.startswith("_state_github_")]:
        del request.session[key]
    # From PUBLIC_BASE_URL, never the request, which arrives at the app's
    # Cloud Run address.
    return await request.app.state.github.authorize_redirect(
        request, public_url("/auth/callback")
    )


@router.get("/callback")
async def callback(request: Request) -> Response:
    # GitHub reports a refusal in the address instead of sending a code.
    if refusal := request.query_params.get("error"):
        if refusal == "access_denied":
            return _failed(request, "cancelled", status_code=200)
        log.error("sign_in_refused_by_github", reason=refusal[:100])
        return _failed(request, "unavailable", status_code=503)

    try:
        await fetch_profile(request.app.state.github, request)
    except OAuthError as error:
        # An old link, a second tab, or a forgery.
        log.warning("sign_in_link_refused", reason=error.error)
        return _failed(request, "expired", status_code=400)
    except GitHubUnavailable as error:
        # Handled, so Sentry wouldn't see it by itself. Reported because a
        # wrong or expired client secret lands here, and the site otherwise
        # looks healthy.
        log.error("sign_in_failed", reason=str(error))
        sentry_sdk.capture_exception(error)
        return _failed(request, "unavailable", status_code=503)

    # The next plan item saves this profile and puts the learner in the
    # session. Until then a successful sign-in is only visible in the log.
    log.info("sign_in_confirmed_by_github")
    # 303: the browser moves to a clean address, leaving ?code= behind.
    return RedirectResponse(public_url("/"), status_code=303)


def _failed(request: Request, reason: str, *, status_code: int) -> Response:
    return templates.TemplateResponse(
        request, "sign_in_failed.html", {"reason": reason}, status_code=status_code
    )
