"""The privacy page says what the code does. If one of these fails, the page
and the code disagree: fix the page (and its date) or the code."""

from fastapi.testclient import TestClient

from app.auth.models import User
from app.auth.session import SESSION_MAX_AGE_SECONDS
from app.main import app

client = TestClient(app)


def test_the_page_is_linked_from_every_footer():
    footer = client.get("/").text.split('class="site-footer"', 1)[1]
    assert 'href="/privacy"' in footer
    page = client.get("/privacy")
    assert page.status_code == 200
    assert "mailto:privacy@upskilltoai.ca" in page.text


def test_the_cookie_lasts_as_long_as_the_page_says():
    days = SESSION_MAX_AGE_SECONDS // (24 * 60 * 60)
    assert f"signed in for {days} days" in client.get("/privacy").text


def test_nothing_is_stored_about_a_learner_beyond_what_the_page_lists():
    # `id` is our own random number. A new column belongs on the page too.
    assert set(User.__table__.columns.keys()) == {
        "id",
        "github_id",
        "login",
        "avatar_url",
        "created_at",
        "updated_at",
    }
