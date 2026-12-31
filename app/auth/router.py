"""Signing in with GitHub, signing out, and deleting the account.

    /auth/login            sends the browser to GitHub
    /auth/callback         where GitHub sends it back
    /auth/logout           forgets the learner (a POST, from the "Sign out" button)
    /auth/delete-account   asks first (GET), then deletes (POST)
    /auth/account-deleted  says it's done

The questions our server asks GitHub in between are in `app/auth/github.py`; saving
and deleting the learner is in `app/auth/service.py`.
"""

from __future__ import annotations

from typing import Annotated

import sentry_sdk
import structlog
from authlib.integrations.starlette_client import OAuthError
from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.current_user import CurrentUser, RequiredUser
from app.auth.github import GitHubUnavailable, create_github_client, fetch_profile
from app.auth.service import delete_user, save_user
from app.auth.session import add_sessions
from app.config import Settings
from app.csrf import new_csrf_token
from app.db import get_session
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
async def callback(
    request: Request, session: Annotated[AsyncSession, Depends(get_session)]
) -> Response:
    # GitHub reports a refusal in the address instead of sending a code.
    if refusal := request.query_params.get("error"):
        if refusal == "access_denied":
            return _failed(request, "cancelled", status_code=200)
        log.error("sign_in_refused_by_github", reason=refusal[:100])
        return _failed(request, "unavailable", status_code=503)

    # GitHub always sends a code, so this address was typed or altered. Authlib
    # would crash on it, and anyone could fill Sentry with reports that way.
    if not request.query_params.get("code"):
        log.warning("sign_in_link_refused", reason="missing_code")
        return _failed(request, "expired", status_code=400)

    try:
        profile = await fetch_profile(request.app.state.github, request)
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

    user = await save_user(session, profile)
    # Emptied first, so nothing from before the sign-in carries over. Only our
    # own id and the CSRF token go in: the cookie is readable by its owner, and
    # a name kept here would go stale. (`session` is the database, `request.session` the cookie.)
    request.session.clear()
    request.session["user_id"] = str(user.id)
    request.session["csrf_token"] = new_csrf_token()
    log.info("signed_in")
    # 303: the browser moves to a clean address, leaving ?code= behind.
    return RedirectResponse(public_url("/"), status_code=303)


# A POST, never a GET link: an image on another site could load a GET address
# and sign the learner out. `check_csrf` covers it, as it does every POST.
@router.post("/logout")
def logout(request: Request) -> Response:
    # An empty session makes Starlette delete the cookie in this browser.
    request.session.clear()
    log.info("signed_out")
    # 303 makes the browser follow with a GET.
    return RedirectResponse(public_url("/"), status_code=303)


# Opening the page changes nothing. A visitor is sent home (`RequiredUser`).
@router.get("/delete-account")
def confirm_delete_account(request: Request, user: RequiredUser) -> Response:
    return templates.TemplateResponse(request, "delete_account.html", {"user": user})


@router.post("/delete-account")
async def delete_account(
    request: Request,
    user: RequiredUser,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    await delete_user(session, user.id)
    # Only after the delete has worked. The learner's other devices are signed
    # out by `get_current_user`, which no longer finds them.
    request.session.clear()
    log.info("account_deleted")
    # A redirect, so refreshing the last page doesn't send the form again.
    return RedirectResponse(public_url("/auth/account-deleted"), status_code=303)


@router.get("/account-deleted")
def account_deleted(request: Request, user: CurrentUser) -> Response:
    # Anyone can open this address; it would be untrue for a signed-in learner.
    if user is not None:
        return RedirectResponse(public_url("/"), status_code=303)
    return templates.TemplateResponse(request, "account_deleted.html")


def _failed(request: Request, reason: str, *, status_code: int) -> Response:
    return templates.TemplateResponse(
        request, "sign_in_failed.html", {"reason": reason}, status_code=status_code
    )
