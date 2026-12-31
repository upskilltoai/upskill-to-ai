"""HTTP middleware applied to every response.

Security headers are set here rather than per-route, so every page — including
ones not written yet — inherits them by default rather than by remembering to
opt in.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.config import settings

# Content-Security-Policy: what the browser is allowed to load, and from where.
# Everything comes from this origin except learners' GitHub avatars (the header)
# and one script: Cloudflare Web Analytics
# (visit counts, no cookies), which Cloudflare adds to pages on their way
# through. It's the host, not one file, because the file's path is Cloudflare's
# to change. Its results go to this site's own /cdn-cgi/rum, which 'self'
# covers, so connect-src needs no entry. Revisit when a CDN, embedded video, or Alpine.js arrives —
# Alpine's standard build needs 'unsafe-eval' unless its CSP build is used.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self' https://static.cloudflareinsights.com; "
    "img-src 'self' data: https://avatars.githubusercontent.com; "
    "object-src 'none'; "
    "base-uri 'self'; "
    # Forms submit only to this site. Browsers may apply this to where a form's
    # redirect leads too, so "Sign in", which goes to GitHub, stays a link.
    "form-action 'self'; "
    "frame-ancestors 'none'"
)

# FastAPI's auto-generated docs pages load Swagger UI / ReDoc from a public
# CDN, which `default-src 'self'` blocks — the page would render blank. These
# routes only exist in development (see `app/main.py`), so skipping CSP for
# them costs nothing in production, where they aren't registered at all.
CSP_EXEMPT_PATHS = frozenset({"/docs", "/redoc", "/docs/oauth2-redirect"})


def add_security_headers(request: Request, response: Response) -> None:
    """Put the headers on one response.

    Its own function because the page for a crash (`app/main.py`) needs it too:
    that answer is made outside every middleware, this one included.
    """
    if request.url.path not in CSP_EXEMPT_PATHS:
        response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
    # Don't let the browser second-guess a declared content type.
    response.headers["X-Content-Type-Options"] = "nosniff"
    # Belt-and-braces with frame-ancestors above, for older browsers.
    response.headers["X-Frame-Options"] = "DENY"
    # Browser features the site never uses, off for it and anything in it.
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    # A site that opens ours in a popup gets no handle on our window. Safe
    # for sign-in, which uses full-page redirects and no popup.
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    # Send the full URL as referrer only within this site.
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

    # A signed-in learner's page carries their name and CSRF token, so no
    # shared cache may keep it. Cloudflare decides by the address, not the
    # content: without this it could store a learner's "Not found" page for
    # /anything.css and serve it to others. Pages only, so stylesheets and
    # scripts stay cached.
    if request.scope.get("session") and response.headers.get(
        "Content-Type", ""
    ).startswith("text/html"):
        response.headers["Cache-Control"] = "private, no-cache"

    # Search engines should list the site only at its public domain.
    # Requests through the Cloudflare Worker (edge/worker.js) carry
    # X-Forwarded-Host; one without it reached the service's own run.app
    # address directly, a duplicate copy, so ask search engines to leave
    # it out. (Local development has no Worker either, so it gets the
    # header too, which is harmless.)
    if "x-forwarded-host" not in request.headers:
        response.headers["X-Robots-Tag"] = "noindex"

    # HSTS tells a browser to only ever use HTTPS for this host. Setting it
    # in local development would make the browser force https://localhost,
    # which has no certificate and simply breaks — so production only.
    if settings.environment != "development":
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains"
        )


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        add_security_headers(request, response)
        return response
