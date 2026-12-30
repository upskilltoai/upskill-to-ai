"""Talking to GitHub: who is the person signing in?

Authlib runs the OAuth exchange (state, PKCE, swapping the code for a token).
This file holds the settings it needs and the one question asked afterwards.
"""

from __future__ import annotations

from typing import Any

import httpx2
from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import Request
from pydantic import BaseModel, ConfigDict, ValidationError

from app.config import Settings

# The visitor's link is at fault, not GitHub or our settings. The second is
# GitHub's answer to a used, expired or made-up code. Anyone can cause either,
# so neither may count as an outage and send an error report.
STALE_LINK = frozenset({"mismatching_state", "bad_verification_code"})


class GitHubProfile(BaseModel):
    """The only fields kept from GitHub's answer, which has dozens."""

    # An error report must not carry someone's profile (app/monitoring.py).
    model_config = ConfigDict(hide_input_in_errors=True)

    id: int
    login: str
    avatar_url: str


class GitHubUnavailable(Exception):
    """GitHub failed, refused our app, or answered something unreadable."""


def create_github_client(
    settings: Settings, transport: httpx2.AsyncBaseTransport | None = None
) -> Any:
    """Authlib's client for our GitHub app. Tests pass a fake `transport`."""
    client_kwargs: dict[str, Any] = {
        # PKCE: a stolen code can't be used without a value kept in the
        # cookie of the browser that started the sign-in.
        "code_challenge_method": "S256",
        # GitHub answers the token request as a form unless asked for JSON.
        "headers": {"Accept": "application/json"},
        "timeout": 10,
        # No "scope": public profile only, no access to anyone's code.
    }
    if transport is not None:
        client_kwargs["transport"] = transport
    secret = settings.github_client_secret
    return OAuth().register(
        name="github",
        client_id=settings.github_client_id,
        client_secret=secret.get_secret_value() if secret else None,
        authorize_url="https://github.com/login/oauth/authorize",
        access_token_url="https://github.com/login/oauth/access_token",  # noqa: S106
        api_base_url="https://api.github.com/",
        client_kwargs=client_kwargs,
    )


async def fetch_profile(github: Any, request: Request) -> GitHubProfile:
    """Finish a sign-in: check the state, swap the code, ask who this is.

    Raises `OAuthError` if the link is stale or wasn't started by this browser,
    `GitHubUnavailable` if GitHub can't complete it. The token is used for one
    request and never stored.
    """
    try:
        token = await github.authorize_access_token(request)
        response = await github.get("user", token=token)
        response.raise_for_status()
        return GitHubProfile.model_validate(response.json())
    except OAuthError as error:
        if error.error in STALE_LINK:
            raise
        raise GitHubUnavailable(error.error) from error
    # ValueError: the answer wasn't JSON.
    except (httpx2.HTTPError, ValidationError, ValueError) as error:
        raise GitHubUnavailable(type(error).__name__) from error
