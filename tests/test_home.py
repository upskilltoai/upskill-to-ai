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


def test_home_answers_a_visitors_questions_in_order():
    # docs/design.md §4: what it is, is it for me, how it works, the path,
    # cost, who builds it, what's new.
    html = client.get("/").text
    markers = [
        "From Software Engineer to AI Engineer.",
        "Built for engineers who already code.",
        "Learn it, build it, prove it.",
        "Ten phases, one application.",
        "Free, all of it.",
        "13 years of experience",
        "Built in the open.",
    ]
    positions = [html.index(marker) for marker in markers]
    assert positions == sorted(positions)


def test_after_phase_one_lists_the_phases_own_outcomes():
    html = client.get("/").text
    first = app.state.curriculum.phases[0]
    card = html.split(f"After Phase {first.order}, you can", 1)[1].split("</ul>", 1)[0]
    for outcome in first.outcomes:
        assert outcome.replace("'", "&#39;") in card


def test_the_home_page_has_one_primary_action():
    # "Start Phase 1"; Phase 1's "Open" in the path is a ghost button here.
    assert client.get("/").text.count("btn--primary") == 1


def test_whats_new_shows_the_three_newest_updates():
    from app.templates import templates

    module = templates.env.get_template("components/updates.html").module
    # Jinja sets a template's top-level variables at runtime, so they're read
    # from the module's namespace rather than as a typed attribute.
    newest = vars(module)["updates"][:3]
    html = client.get("/").text
    log = html.split('<ul class="log">', 1)[1].split("</ul>", 1)[0]
    assert log.count("<li>") == 3
    positions = [log.index(date) for date, _ in newest]
    assert positions == sorted(positions)
