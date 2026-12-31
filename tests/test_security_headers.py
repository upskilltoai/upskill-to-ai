import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_security_headers_present_on_every_response():
    response = client.get("/")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["cross-origin-opener-policy"] == "same-origin"
    assert response.headers["permissions-policy"] == (
        "camera=(), microphone=(), geolocation=()"
    )


def test_security_headers_apply_to_json_routes_too():
    # Not just HTML pages — middleware runs for every response.
    response = client.get("/health")
    assert response.headers["x-content-type-options"] == "nosniff"


def test_csp_skipped_on_docs_so_swagger_ui_can_load():
    # Swagger UI pulls its CSS/JS from a public CDN, which `default-src 'self'`
    # blocks — the page would render blank. These routes are development-only,
    # so exempting them costs nothing in production, where they don't exist.
    response = client.get("/docs")
    assert response.status_code == 200
    assert "content-security-policy" not in response.headers
    # The other headers still apply.
    assert response.headers["x-content-type-options"] == "nosniff"


def test_hsts_absent_in_development():
    # HSTS on localhost would force https:// and break local development,
    # so it is deliberately only sent outside development.
    response = client.get("/")
    assert "strict-transport-security" not in response.headers


def test_noindex_when_reached_directly():
    # No X-Forwarded-Host means the request came straight to the service's
    # run.app address, not through the Cloudflare Worker: a duplicate copy
    # of the site that search engines shouldn't list.
    response = client.get("/")
    assert response.headers["x-robots-tag"] == "noindex"


def test_no_noindex_through_the_public_domain():
    # The Worker sets X-Forwarded-Host, so pages served at upskilltoai.ca
    # stay indexable.
    response = client.get("/", headers={"X-Forwarded-Host": "upskilltoai.ca"})
    assert "x-robots-tag" not in response.headers


def test_the_only_outside_script_allowed_is_cloudflare_web_analytics():
    policy = client.get("/").headers["content-security-policy"]
    directives = dict(part.strip().split(" ", 1) for part in policy.split(";"))
    # Exact, so allowing another host, or 'unsafe-inline', is a deliberate act.
    assert directives["script-src"] == "'self' https://static.cloudflareinsights.com"
    assert directives["default-src"] == "'self'"


def test_forms_submit_only_to_this_site():
    policy = client.get("/").headers["content-security-policy"]
    assert "form-action 'self'" in policy.split("; ")


def test_no_form_leads_to_github():
    # `form-action` could block it: every way to start a sign-in is a link.
    for path in Path("app/templates").rglob("*.html"):
        for form in re.findall(r"<form[^>]*>", path.read_text(encoding="utf-8")):
            assert "/auth/login" not in form, path.name
