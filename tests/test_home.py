import re

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_home():
    response = client.get("/")
    assert response.status_code == 200
    assert "Upskill to AI" in response.text


def test_stylesheet_address_carries_the_deployed_version(monkeypatch):
    # A new version gives the stylesheet a new address, so caches that hold
    # the old file fetch the new one instead of serving the stale copy.
    from app.config import settings

    monkeypatch.setattr(settings, "app_version", "abc1234")
    response = client.get("/")
    assert 'href="/static/css/site.css?v=abc1234"' in response.text
    # The static file server ignores the query, so the versioned address works.
    css = client.get("/static/css/site.css?v=abc1234")
    assert css.status_code == 200
    assert "text/css" in css.headers["content-type"]


def test_home_starts_phase_one_and_shows_the_whole_roadmap():
    response = client.get("/")
    curriculum = app.state.curriculum
    first = curriculum.phases[0]
    # The main action opens the first phase's page, taken from the data.
    start = re.search(
        rf'<a href="/curriculum/{first.slug}"[^>]*>Start Phase {first.order}<',
        response.text,
    )
    assert start, "no 'Start Phase' link to the first phase"
    assert "btn--primary" in start.group()  # it's the page's one primary action
    # Every written phase links to its page; every planned one is named, not linked.
    for phase in curriculum.phases:
        assert f'href="/curriculum/{phase.slug}"' in response.text
    for planned in curriculum.planned_phases:
        assert planned.name in response.text
    assert response.text.count("Coming soon") == len(curriculum.planned_phases)


def test_locally_the_stylesheet_address_changes_when_the_file_is_saved(monkeypatch):
    # No commit to version by in development, so the file's last-saved time
    # is used: an edit gives a new address, and the browser fetches it.
    import os

    from app.config import settings
    from app.templates import STATIC, static_url

    monkeypatch.setattr(settings, "app_version", "dev")
    css = STATIC / "css" / "site.css"
    saved = css.stat()
    try:
        os.utime(css, (saved.st_atime, 1_000_000_000))
        before = static_url("css/site.css")
        os.utime(css, (saved.st_atime, 1_000_000_060))
        after = static_url("css/site.css")
    finally:
        os.utime(css, (saved.st_atime, saved.st_mtime))
    assert before == "/static/css/site.css?v=1000000000"
    assert after != before
