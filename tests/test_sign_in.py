"""Signing in with GitHub: the real Authlib, talking to a fake GitHub."""

import uuid
from collections.abc import Callable
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.auth.github import GitHubProfile, create_github_client
from app.auth.models import User
from app.auth.router import add_sign_in
from app.config import Settings

PROFILE = {"id": 583231, "login": "octocat", "avatar_url": "https://a.example/1"}
TOKEN = {"access_token": "a-token", "token_type": "bearer", "scope": ""}


class FakeGitHub:
    """Answers the two requests our server makes, and records them."""

    def __init__(self) -> None:
        self.requests: list[httpx2.Request] = []
        self.token: Callable[[], httpx2.Response] = lambda: httpx2.Response(
            200, json=TOKEN
        )
        self.user: Callable[[], httpx2.Response] = lambda: httpx2.Response(
            200, json=PROFILE
        )

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if request.url.path == "/login/oauth/access_token":
            return self.token()
        assert str(request.url) == "https://api.github.com/user"
        return self.user()


@pytest.fixture
def github() -> FakeGitHub:
    return FakeGitHub()


@pytest.fixture
def client(github: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    # These tests are about GitHub, and run without a database. Saving the
    # learner is tested for real in test_save_user.py.
    async def save_nothing(session: object, profile: GitHubProfile) -> User:
        return User(id=uuid.uuid4(), github_id=profile.id)

    monkeypatch.setattr("app.auth.router.save_user", save_nothing)
    settings = Settings.model_construct(
        environment="development",
        github_client_id="an-id",
        github_client_secret=SecretStr("a-secret"),
        session_secret=SecretStr("k" * 48),
    )
    app = FastAPI()
    add_sign_in(app, settings)
    app.state.github = create_github_client(settings, httpx2.MockTransport(github))
    return TestClient(app, follow_redirects=False)


@pytest.fixture
def reports(monkeypatch: pytest.MonkeyPatch) -> list[BaseException]:
    """What would have been sent to Sentry."""
    sent: list[BaseException] = []
    monkeypatch.setattr("app.auth.router.sentry_sdk.capture_exception", sent.append)
    return sent


def start(client: TestClient) -> dict[str, str]:
    """Click "Sign in"; returns what was sent along to GitHub."""
    response = client.get("/auth/login")
    assert response.status_code == 302
    address = urlsplit(response.headers["location"])
    assert address.netloc + address.path == "github.com/login/oauth/authorize"
    return {name: values[0] for name, values in parse_qs(address.query).items()}


def test_login_sends_github_what_it_needs(client):
    sent = start(client)
    assert sent["client_id"] == "an-id"
    assert sent["redirect_uri"].endswith("/auth/callback")
    assert sent["code_challenge_method"] == "S256"
    assert len(sent["state"]) >= 20
    assert "scope" not in sent
    assert "a-secret" not in str(sent)


def test_the_callback_address_ignores_the_request_host(client):
    response = client.get(
        "/auth/login", headers={"Host": "evil.example", "X-Forwarded-Host": "evil"}
    )
    assert "evil" not in response.headers["location"]


def test_a_complete_sign_in(client, github):
    sent = start(client)
    response = client.get(f"/auth/callback?code=a-code&state={sent['state']}")
    assert response.status_code == 303
    assert "code" not in response.headers["location"]

    exchange, question = github.requests
    assert exchange.headers["accept"] == "application/json"
    form = parse_qs(exchange.content.decode())
    assert form["code"] == ["a-code"]
    assert form["code_verifier"]
    assert question.headers["authorization"] == "Bearer a-token"


@pytest.mark.parametrize("query", ["code=a-code", "code=a-code&state=forged"])
def test_a_missing_or_altered_state_is_refused(client, github, query):
    start(client)
    response = client.get(f"/auth/callback?{query}")
    assert response.status_code == 400
    assert "expired" in response.text
    assert github.requests == []  # refused before the code was used


@pytest.mark.parametrize("code", ["", "&code="])
def test_a_callback_without_a_code_is_refused_not_a_crash(client, github, code):
    # The state is right, so only the missing code can stop it. TestClient
    # raises any crash, which would also have been a report to Sentry.
    state = start(client)["state"]
    response = client.get(f"/auth/callback?state={state}{code}")
    assert response.status_code == 400
    assert "expired" in response.text
    assert github.requests == []


def test_a_state_from_another_browser_is_refused(client, github):
    # The forged sign-in itself: an attacker's own valid link, opened by a victim.
    state = start(client)["state"]
    victim = TestClient(client.app, follow_redirects=False)
    response = victim.get(f"/auth/callback?code=a-code&state={state}")
    assert response.status_code == 400
    assert github.requests == []


def test_a_callback_works_only_once(client):
    address = f"/auth/callback?code=a-code&state={start(client)['state']}"
    assert client.get(address).status_code == 303
    assert client.get(address).status_code == 400


def test_cancelling_on_github(client, github):
    state = start(client)["state"]
    response = client.get(f"/auth/callback?error=access_denied&state={state}")
    assert response.status_code == 200
    assert "Sign-in cancelled" in response.text
    assert github.requests == []


def test_another_refusal_is_not_shown_to_the_learner(client):
    response = client.get("/auth/callback?error=<b>application_suspended</b>")
    assert response.status_code == 503
    assert "application_suspended" not in response.text


def _unreachable() -> httpx2.Response:
    raise httpx2.ConnectError("down")


@pytest.mark.parametrize(
    ("step", "answer"),
    [
        ("token", _unreachable),
        ("token", lambda: httpx2.Response(500)),
        ("token", lambda: httpx2.Response(200, text="<html>")),
        # GitHub reports a wrong secret with a 200.
        (
            "token",
            lambda: httpx2.Response(
                200, json={"error": "incorrect_client_credentials"}
            ),
        ),
        ("token", lambda: httpx2.Response(200, json={})),
        ("user", _unreachable),
        ("user", lambda: httpx2.Response(401, json={"message": "Bad credentials"})),
        ("user", lambda: httpx2.Response(200, json={"unexpected": True})),
    ],
)
def test_github_failing_shows_a_page_and_is_reported(
    client, github, step, answer, reports
):
    setattr(github, step, answer)
    state = start(client)["state"]
    response = client.get(f"/auth/callback?code=a-code&state={state}")
    assert response.status_code == 503
    assert "GitHub sign-in isn" in response.text
    assert len(reports) == 1


def test_a_made_up_code_is_not_reported_as_an_outage(client, github, reports):
    # Anyone can send one, so a report each time would flood the alerts.
    github.token = lambda: httpx2.Response(200, json={"error": "bad_verification_code"})
    state = start(client)["state"]
    response = client.get(f"/auth/callback?code=made-up&state={state}")
    assert response.status_code == 400
    assert reports == []


def test_abandoned_attempts_do_not_outgrow_the_cookie(client):
    for _ in range(30):
        start(client)
    sent = start(client)
    assert len(client.cookies["session"]) < 1000
    response = client.get(f"/auth/callback?code=a-code&state={sent['state']}")
    assert response.status_code == 303


def test_no_sign_in_pages_where_it_is_not_configured():
    app = FastAPI()
    add_sign_in(app, Settings.model_construct(environment="production"))
    assert TestClient(app).get("/auth/login").status_code == 404
