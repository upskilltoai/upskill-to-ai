"""Link-preview (Open Graph) and description tags, and where their addresses come from."""

import re
import struct

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from tests.test_curriculum_pages import TEST_CURRICULUM

client = TestClient(app)

PAGES = ["/", "/curriculum", "/curriculum/phase1", "/curriculum/phase1/test-topic"]


@pytest.fixture
def test_curriculum():
    real = app.state.curriculum
    app.state.curriculum = TEST_CURRICULUM
    try:
        yield
    finally:
        app.state.curriculum = real


def head(path: str, **headers: str) -> str:
    return client.get(path, headers=headers).text.split("</head>")[0]


def tag(html: str, attribute: str, name: str) -> str:
    match = re.search(rf'<meta {attribute}="{name}" content="([^"]*)"', html)
    assert match, f"no {name} tag"
    return match.group(1)


@pytest.mark.parametrize("path", PAGES)
def test_every_page_has_its_preview_tags(test_curriculum, path):
    html = head(path)
    for name in (
        "og:title",
        "og:description",
        "og:url",
        "og:type",
        "og:site_name",
        "og:image",
    ):
        assert tag(html, "property", name)
    assert tag(html, "name", "description")
    assert f'<link rel="canonical" href="{settings.public_base_url}{path}"' in html


def test_phase_and_topic_pages_describe_themselves_from_the_data(test_curriculum):
    phase = TEST_CURRICULUM.phases[0]
    topic = phase.topics[0]
    assert tag(head("/curriculum/phase1"), "property", "og:description") == (
        phase.short_description
    )
    assert tag(head("/curriculum/phase1/test-topic"), "name", "description") == (
        topic.description
    )


def test_addresses_never_follow_the_request_headers(test_curriculum):
    # Whoever calls the Cloud Run address directly can send any Host or
    # X-Forwarded-Host. None of it may reach the page's addresses.
    html = head(
        "/curriculum/phase1",
        host="evil.example",
        **{"x-forwarded-host": "evil.example"},
    )
    assert "evil.example" not in html
    assert tag(html, "property", "og:url") == (
        f"{settings.public_base_url}/curriculum/phase1"
    )


def test_a_missing_page_claims_no_official_address():
    html = head("/no-such-page")
    assert "og:url" not in html
    assert 'rel="canonical"' not in html


def test_the_preview_image_is_absolute_and_fits_linkedins_rules():
    html = head("/")
    image = tag(html, "property", "og:image")
    assert image.startswith(f"{settings.public_base_url}/static/img/og-card.png?v=")

    response = client.get(image.removeprefix(settings.public_base_url))
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    png = response.content
    width, height = struct.unpack(">II", png[16:24])  # the PNG header's size
    # LinkedIn: at least 1200 x 627, a 1.91:1 ratio, under 5 MB.
    assert width >= 1200 and height >= 627
    assert abs(width / height - 1.91) < 0.01
    assert len(png) < 5 * 1024 * 1024
    # The declared size matches the file.
    assert tag(html, "property", "og:image:width") == str(width)
    assert tag(html, "property", "og:image:height") == str(height)
