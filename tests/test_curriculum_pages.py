"""Curriculum pages, rendered against a small test curriculum the tests own.

The tests swap in their own made-up curriculum instead of reading the real
`curriculum.json`, so changing real content (fixing a typo in a step title,
say) can never break an application test — curriculum edits are data PRs,
and contributors shouldn't have to touch Python. One smoke test still walks
the *real* curriculum, checking only that every page renders, never wording.
"""

import re
import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.main import app
from content_model import Curriculum

client = TestClient(app)


def _id() -> str:
    return str(uuid.uuid4())


def _step(order: int, **fields) -> dict:
    return {"uuid": _id(), "order": order, "description": "A test step.", **fields}


TEST_CURRICULUM = Curriculum.model_validate(
    {
        "version": 1,
        "phases": [
            {
                "uuid": _id(),
                "slug": "phase1",
                "name": "Test Phase",
                "short_description": "A phase that exists only in the tests.",
                "description": "A phase that exists only in the tests.",
                "outcomes": ["Use the first test outcome", "Use the second"],
                "order": 1,
                "estimated_minutes": 30,
                "topics": [
                    {
                        "uuid": _id(),
                        "slug": "test-topic",
                        "name": "Test Topic",
                        "description": "A topic that exists only in the tests.",
                        "estimated_minutes": 20,
                        "objectives": [
                            {"uuid": _id(), "order": 1, "text": "Test objective text"}
                        ],
                        "steps": [
                            # One resource: the step title itself is the link.
                            _step(
                                1,
                                action="watch",
                                title="Watch the test video",
                                resources=[{"url": "https://example.com/video"}],
                            ),
                            # Several resources: plain title, each resource listed.
                            _step(
                                2,
                                action="read",
                                title="Read the test pages",
                                optional=True,
                                resources=[
                                    {
                                        "label": "Page one",
                                        "url": "https://example.com/one",
                                    },
                                    {
                                        "label": "Page two",
                                        "url": "https://example.com/two",
                                    },
                                ],
                            ),
                            # Variants: one tab per provider, each with its own text.
                            _step(
                                3,
                                action="practice",
                                title="Try the test provider",
                                optional=True,
                                variant_dimension="provider",
                                variants=[
                                    {
                                        "key": "alpha",
                                        "label": "Alpha",
                                        "description": "Alpha's own explanation of this step",
                                        "resources": [
                                            {
                                                "label": "Open the Alpha guide",
                                                "url": "https://example.com/alpha",
                                            }
                                        ],
                                    },
                                    {
                                        "key": "beta",
                                        "label": "Beta",
                                        "description": "Beta's own explanation of this step",
                                        "resources": [
                                            {
                                                "label": "Open the Beta guide",
                                                "url": "https://example.com/beta",
                                            }
                                        ],
                                    },
                                ],
                            ),
                        ],
                    },
                    {
                        "uuid": _id(),
                        "slug": "second-topic",
                        "name": "Second Test Topic",
                        "description": "Another test topic.",
                        "estimated_minutes": 10,
                        "is_capstone": True,
                        "objectives": [
                            {"uuid": _id(), "order": 1, "text": "Another objective"}
                        ],
                        "steps": [
                            _step(1, action="explore", title="Explore something")
                        ],
                    },
                ],
            }
        ],
        "planned_phases": [{"order": 2, "name": "Planned Test Phase"}],
    }
)


@pytest.fixture
def test_curriculum() -> Iterator[Curriculum]:
    """Swap the test curriculum in for one test, then put the real one back.

    Done by hand rather than with `monkeypatch.setattr`: Starlette's `State`
    keeps its values in an internal dict, and pytest 9.2's monkeypatch reads
    that as "the attribute never existed" and deletes it on undo — every later
    test then finds no curriculum at all.
    """
    real = app.state.curriculum
    app.state.curriculum = TEST_CURRICULUM
    try:
        yield TEST_CURRICULUM
    finally:
        app.state.curriculum = real


def test_curriculum_index_lists_phases(test_curriculum):
    response = client.get("/curriculum")
    assert response.status_code == 200
    assert "Test Phase" in response.text


def test_curriculum_index_lists_planned_phases_as_coming_soon(test_curriculum):
    response = client.get("/curriculum")
    assert "Planned Test Phase" in response.text
    assert "Coming soon" in response.text
    # Nothing is behind a planned phase yet, so it isn't a link.
    assert 'href="/curriculum/phase2"' not in response.text


def test_phase_page_lists_its_topics(test_curriculum):
    response = client.get("/curriculum/phase1")
    assert response.status_code == 200
    assert "Test Topic" in response.text
    assert "Second Test Topic" in response.text


def test_phase_page_starts_at_its_first_topic(test_curriculum):
    response = client.get("/curriculum/phase1")
    aside = response.text.split('aria-label="About this phase"', 1)[1].split(
        "</aside>", 1
    )[0]
    assert "Test Topic" in aside
    assert 'href="/curriculum/phase1/test-topic"' in aside


def test_phase_page_lists_its_outcomes_in_the_side_column(test_curriculum):
    response = client.get("/curriculum/phase1")
    aside = response.text.split('aria-label="About this phase"', 1)[1].split(
        "</aside>", 1
    )[0]
    assert "By the end you can" in aside
    assert "Use the first test outcome" in aside
    assert "Use the second" in aside


def test_the_capstone_is_marked_as_the_phase_milestone(test_curriculum):
    response = client.get("/curriculum/phase1")
    stops = response.text.split('<li class="stop')[1:]
    capstone = [s for s in stops if "Second Test Topic" in s][0]
    ordinary = [s for s in stops if "Second Test Topic" not in s][0]
    assert "Capstone" in capstone and "Checked automatically" in capstone
    assert "Capstone" not in ordinary


@pytest.mark.parametrize("path", ["/curriculum", "/curriculum/phase1"])
def test_each_page_has_exactly_one_primary_action(test_curriculum, path):
    # docs/design.md §3: at most one primary button per screen, and these
    # pages each have one place to go next.
    assert client.get(path).text.count("btn--primary") == 1


def test_topic_page_lists_objectives_and_steps(test_curriculum):
    response = client.get("/curriculum/phase1/test-topic")
    assert response.status_code == 200
    assert "Test objective text" in response.text
    assert "Read the test pages" in response.text


def _steps(html: str) -> list[str]:
    """Each step's markup on a topic page, in order."""
    return html.split('<li class="step')[1:]


def test_a_steps_resource_is_a_button_and_its_title_plain_text(test_curriculum):
    response = client.get("/curriculum/phase1/test-topic")
    first = _steps(response.text)[0]
    # The title is plain text now: the resource is a separate button.
    assert '<span class="step__title">Watch the test video</span>' in first
    opening = (
        '<a class="resource" href="https://example.com/video" target="_blank" '
        'rel="noopener noreferrer">'
    )
    assert opening in first
    # The test resource has no label of its own, so the button says the
    # step's title rather than a bare URL.
    button = first.split(opening, 1)[1].split("</a>", 1)[0]
    assert re.sub(r"<[^>]+>", "", button).strip().startswith("Watch the test video")


def test_each_of_several_resources_gets_its_own_button(test_curriculum):
    response = client.get("/curriculum/phase1/test-topic")
    second = _steps(response.text)[1]
    assert second.count('class="resource"') == 2
    assert 'href="https://example.com/one"' in second
    assert 'href="https://example.com/two"' in second


def test_the_first_step_is_up_next_and_open_and_the_rest_start_closed(test_curriculum):
    steps = _steps(client.get("/curriculum/phase1/test-topic").text)
    assert "step--next" in steps[0] and "<details open>" in steps[0]
    assert "Up next" in steps[0]
    for later in steps[1:]:
        assert "<details>" in later and "Up next" not in later


def test_topic_position_and_pager_come_from_the_phase(test_curriculum):
    first = client.get("/curriculum/phase1/test-topic").text
    last = client.get("/curriculum/phase1/second-topic").text
    assert "Topic 1 of 2" in first and "Topic 2 of 2" in last
    first_pager = first.split('aria-label="Topics"', 1)[1].split("</nav>", 1)[0]
    last_pager = last.split('aria-label="Topics"', 1)[1].split("</nav>", 1)[0]
    # The first topic only goes forward; the last only back.
    assert "Previous" not in first_pager
    assert 'href="/curriculum/phase1/second-topic"' in first_pager
    assert "Next" not in last_pager
    assert 'href="/curriculum/phase1/test-topic"' in last_pager


def test_the_objectives_sit_in_the_side_column(test_curriculum):
    response = client.get("/curriculum/phase1/test-topic")
    aside = response.text.split('aria-label="About this topic"', 1)[1]
    aside = aside.split("</aside>", 1)[0]
    assert "You'll be able to" in aside
    assert "Test objective text" in aside


def test_variant_tabs_show_their_own_description_and_phrased_link(test_curriculum):
    response = client.get("/curriculum/phase1/test-topic")
    assert "Alpha" in response.text
    assert "Beta" in response.text
    # Each variant explains its own resource rather than sharing the step's...
    assert "Alpha&#39;s own explanation of this step" in response.text
    assert "Beta&#39;s own explanation of this step" in response.text
    # ...and the link text is a full phrase, not a bare page title.
    assert "Open the Alpha guide" in re.sub(r"<[^>]+>", "", response.text)
    assert 'href="https://example.com/beta"' in response.text


def test_outside_links_open_in_a_new_tab_and_say_so(test_curriculum):
    response = client.get("/curriculum/phase1/test-topic")
    new_tab_links = response.text.count('target="_blank"')
    # Five outside links in the test topic: the video, two pages, two guides.
    assert new_tab_links == 5
    # Every one of them tells screen-reader users it opens a new tab.
    assert response.text.count("(opens in a new tab)") == new_tab_links


def test_topic_page_breadcrumb_leads_back_to_its_phase(test_curriculum):
    response = client.get("/curriculum/phase1/test-topic")
    crumbs = response.text.split('aria-label="Breadcrumb"', 1)[1].split("</nav>", 1)[0]
    # Back up the hierarchy: the path, then this topic's phase by its number.
    assert '<a href="/curriculum">The path</a>' in crumbs
    assert '<a href="/curriculum/phase1">Phase 1</a>' in crumbs


def test_optional_steps_are_tagged_and_others_are_not(test_curriculum):
    response = client.get("/curriculum/phase1/test-topic")
    # Two of the three test steps are optional; it's part of each one's
    # type line ("read · ~10 min · Optional", the words in capitals by CSS).
    optional = [s for s in _steps(response.text) if '"step__type">Optional<' in s]
    assert len(optional) == 2


def test_unknown_phase_and_topic_404(test_curriculum):
    assert client.get("/curriculum/phase99").status_code == 404
    assert client.get("/curriculum/phase1/no-such-topic").status_code == 404


def test_404s_render_the_styled_page_not_json(test_curriculum):
    for path in ("/curriculum/phase99", "/curriculum/phase1/nope", "/no-such-route"):
        response = client.get(path)
        assert response.status_code == 404, path
        assert "text/html" in response.headers["content-type"], path
        assert "Not found" in response.text, path
        # The internal detail message never reaches the page.
        assert "phase99" not in response.text, path


def test_every_real_phase_and_topic_page_renders():
    """Smoke test on the real curriculum: every page loads. Wording is never checked."""
    real = app.state.curriculum
    assert real is not TEST_CURRICULUM
    assert client.get("/curriculum").status_code == 200
    for phase in real.phases:
        assert client.get(f"/curriculum/{phase.slug}").status_code == 200, phase.slug
        for topic in phase.topics:
            path = f"/curriculum/{phase.slug}/{topic.slug}"
            assert client.get(path).status_code == 200, path
