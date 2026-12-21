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
    from app.templates import templates

    monkeypatch.setitem(templates.env.globals, "asset_version", "abc1234")
    response = client.get("/")
    assert 'href="/static/css/site.css?v=abc1234"' in response.text
    # The static file server ignores the query, so the versioned address works.
    css = client.get("/static/css/site.css?v=abc1234")
    assert css.status_code == 200
    assert "text/css" in css.headers["content-type"]
