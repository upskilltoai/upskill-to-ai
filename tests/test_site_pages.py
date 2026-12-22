"""Before you start, How it works, and copy rules that hold across templates."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.templates import weeks

client = TestClient(app)
TEMPLATES = Path(__file__).resolve().parent.parent / "app" / "templates"


@pytest.mark.parametrize(
    ("path", "title"),
    [("/start", "Before you start"), ("/how-it-works", "How it works")],
)
def test_the_site_pages_render_with_one_primary_action(path, title):
    response = client.get(path)
    assert response.status_code == 200
    assert f"<h1>{title}</h1>" in response.text
    # Each ends with "Start Phase 1": the page's one primary action.
    assert response.text.count("btn--primary") == 1
    first = app.state.curriculum.phases[0]
    assert f'href="/curriculum/{first.slug}"' in response.text


def test_before_you_start_quotes_phase_ones_time_from_the_data():
    first = app.state.curriculum.phases[0]
    text = client.get("/start").text
    assert f"about {round(first.estimated_minutes / 60)} hours" in text
    assert weeks(first.estimated_minutes) in text


def test_how_it_works_describes_checking_in_the_future_tense():
    # Verification isn't built: the page must say how it *will* work.
    text = client.get("/how-it-works").text
    assert "will be checked automatically" in text
    assert "are checked automatically" not in text


def test_how_it_works_is_in_the_header_and_footer_and_marked_when_current():
    home = client.get("/").text
    page = client.get("/how-it-works").text
    header = home.split('aria-label="Main"', 1)[1].split("</nav>", 1)[0]
    assert 'href="/how-it-works"' in header
    assert 'href="/how-it-works"' in home.split('class="site-footer"', 1)[1]
    current = page.split('aria-label="Main"', 1)[1].split("</nav>", 1)[0]
    assert re.search(r'href="/how-it-works"[^>]*aria-current="page"', current)


def test_before_you_start_is_linked_from_home_and_phase_one():
    assert 'href="/start"' in client.get("/").text
    first = app.state.curriculum.phases[0]
    assert 'href="/start"' in client.get(f"/curriculum/{first.slug}").text


# "Real" in site copy implies everything else is fake, so templates leave it
# out. One exception, kept by Ranbir's decision (2026-12-22): the 404 joke,
# where "real" means a real page as opposed to a hallucinated one.
ALLOWED_REAL = {"404.html": "somewhere real than hallucinate"}


def test_no_template_says_real_except_the_404_joke():
    offenders = []
    for path in sorted(TEMPLATES.rglob("*.html")):
        text = path.read_text(encoding="utf-8")
        allowed = ALLOWED_REAL.get(path.name)
        if allowed:
            text = text.replace(allowed, "")
        if re.search(r"\breal\b", text, re.IGNORECASE):
            offenders.append(path.name)
    assert offenders == []
