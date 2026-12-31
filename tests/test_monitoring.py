"""Error reporting: off without a DSN, and no personal data in a report.

The report is captured in memory by a transport that keeps envelopes instead
of sending them, so nothing reaches the network.
"""

import uuid
from collections.abc import Iterator

import pytest
import sentry_sdk
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sentry_sdk.envelope import Envelope
from sentry_sdk.transport import Transport

from app.config import settings
from app.main import crashed
from app.monitoring import configure_sentry

FAKE_DSN = "https://public@o0.ingest.us.sentry.io/0"


class Capture(Transport):
    """A transport that keeps every envelope instead of sending it."""

    def __init__(self) -> None:
        super().__init__()
        self.envelopes: list[Envelope] = []

    def capture_envelope(self, envelope: Envelope) -> None:
        self.envelopes.append(envelope)

    def sent(self) -> str:
        return b"".join(e.serialize() for e in self.envelopes).decode()


@pytest.fixture
def captured() -> Iterator[Capture]:
    transport = Capture()
    assert configure_sentry(dsn=FAKE_DSN, transport=transport)
    try:
        yield transport
    finally:
        # No client at all, as before, so no later test depends on the order.
        sentry_sdk.get_global_scope().set_client(None)


def test_without_a_dsn_nothing_starts(monkeypatch):
    monkeypatch.setattr(settings, "sentry_dsn", None)
    assert configure_sentry() is False
    assert not sentry_sdk.get_client().is_active()


def test_a_crash_report_carries_the_error_but_no_personal_data(captured):
    # Every secret carries a random part made now, so none of them can appear
    # in source code. That matters: a report includes a few lines of source
    # around each frame (fine, the repo is public), and the stack runs back
    # into this test, so a secret written here as a literal would show up as
    # code and look like a leak. With random values, a match is a real leak.
    tag = uuid.uuid4().hex
    secrets = {
        "local variable": f"LOCAL-{tag}",
        "query value (the sign-in ?code=)": f"QUERY-{tag}",
        "cookie (the session, from Stage D)": f"COOKIE-{tag}",
        "request header": f"HEADER-{tag}",
        "visitor IP, in X-Forwarded-For": f"203.0.113.{int(tag[:2], 16) % 200 + 1}",
    }

    # A fresh app, created after the SDK started, as in app/main.py.
    app = FastAPI()

    @app.get("/boom")
    def boom():
        session_token = secrets["local variable"]
        assert session_token
        raise RuntimeError("boom for the test")

    client = TestClient(app, raise_server_exceptions=False)
    client.cookies.set("session", secrets["cookie (the session, from Stage D)"])
    response = client.get(
        "/boom",
        params={"code": secrets["query value (the sign-in ?code=)"]},
        headers={
            "X-Forwarded-For": secrets["visitor IP, in X-Forwarded-For"],
            "Authorization": "Bearer " + secrets["request header"],
        },
    )
    assert response.status_code == 500
    sentry_sdk.flush()

    sent = captured.sent()
    # Control: a report went out, with what a bug report needs.
    assert "boom for the test" in sent
    assert "RuntimeError" in sent
    # No frame carries local variables at all (they'd be under "vars").
    assert '"vars"' not in sent
    # And nothing personal or secret came with it.
    for what, value in secrets.items():
        assert value not in sent, f"the {what} reached the report"


def test_a_crash_is_reported_once_although_the_visitor_gets_a_page(captured):
    app = FastAPI()
    app.add_exception_handler(Exception, crashed)

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("boom behind the page")

    response = TestClient(app, raise_server_exceptions=False).get("/boom")
    sentry_sdk.flush()
    assert "Something went wrong on our side" in response.text
    # Errors only: Sentry also sends a count of good and failed requests.
    errors = [e for e in captured.envelopes if e.get_event()]
    assert len(errors) == 1
    assert "boom behind the page" in captured.sent()
