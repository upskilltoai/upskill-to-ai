from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.auth.current_user import get_current_user
from app.auth.router import add_sign_in
from app.config import settings
from app.csrf import CsrfRefused, check_csrf
from app.curriculum.loader import load_curriculum
from app.curriculum.router import router as curriculum_router
from app.logging import configure_logging
from app.middleware import SecurityHeadersMiddleware, add_security_headers
from app.monitoring import configure_sentry
from app.templates import templates

configure_logging()
# Before the app is created: the Sentry SDK hooks FastAPI's classes as it
# starts. Does nothing without SENTRY_DSN (local runs, tests).
configure_sentry()

_is_dev = settings.environment == "development"

# FastAPI's interactive docs are on by default. They're useful locally, but
# outside development they publish a machine-readable map of every endpoint to
# anyone who asks — so they're switched off there.
app = FastAPI(
    docs_url="/docs" if _is_dev else None,
    redoc_url="/redoc" if _is_dev else None,
    openapi_url="/openapi.json" if _is_dev else None,
    # Run before every route, so none can forget them. CSRF first: it may have
    # to wait for a slow form, and must not hold a database connection meanwhile.
    dependencies=[Depends(check_csrf), Depends(get_current_user)],
)

# On `app.state`, not a bare module-level variable: route handlers reach it
# via `request.app.state.curriculum` (see `app/curriculum/router.py`)
# without importing this module and risking a circular import. Still runs
# at plain import time, before uvicorn ever starts accepting requests, so a
# missing/malformed curriculum.json still fails loudly at startup.
app.state.curriculum = load_curriculum()

add_sign_in(app, settings)
app.add_middleware(SecurityHeadersMiddleware)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
app.include_router(curriculum_router)


# Registered by status code rather than by exception class, so this covers
# both kinds of 404 with one handler: the ones the curriculum routes raise
# for an unknown slug, and the one Starlette raises for a URL that matches
# no route at all. Lives here rather than in a feature folder because any
# feature's routes can 404.
#
# `exc.detail` is deliberately not shown. It exists for logs, and echoing it
# would reflect whatever slug the visitor typed back onto the page — Jinja
# escapes it, so it isn't an injection risk, but a learner following a stale
# link is better served by one clear sentence than by the internal message.
@app.exception_handler(404)
def not_found(request: Request, exc: StarletteHTTPException) -> Response:
    return templates.TemplateResponse(request, "404.html", status_code=404)


@app.exception_handler(CsrfRefused)
def csrf_refused(request: Request, exc: CsrfRefused) -> Response:
    return templates.TemplateResponse(request, "csrf_refused.html", status_code=403)


# Any error nothing else handled. The learner sees a page; the error itself still
# goes on to the server log and Sentry, because Starlette raises it again after
# sending this. `exc` stays off the page: it can hold details of our insides.
@app.exception_handler(Exception)
def crashed(request: Request, exc: Exception) -> Response:
    response = templates.TemplateResponse(request, "crashed.html", status_code=500)
    # Answered outside every middleware, so nothing else adds these.
    add_security_headers(request, response)
    return response


# Browsers ask for /favicon.ico on their own, whatever the page links, so it's
# answered here rather than only from /static/. Hidden from the API docs.
@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse("app/static/img/favicon.ico", media_type="image/x-icon")


@app.get("/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "environment": settings.environment,
        "version": settings.app_version,
    }


@app.get("/")
def home(request: Request):
    # The roadmap and the "Start Phase 1" link come from the curriculum data,
    # never typed into the template.
    curriculum = request.app.state.curriculum
    return templates.TemplateResponse(
        request,
        "home.html",
        {"phases": curriculum.phases, "planned_phases": curriculum.planned_phases},
    )


# Site pages with fixed copy (approved by Ranbir); the numbers they quote
# (Phase 1's hours, topics) come from the curriculum data.
@app.get("/start")
def before_you_start(request: Request):
    first = request.app.state.curriculum.phases[0]
    return templates.TemplateResponse(request, "start.html", {"first_phase": first})


# Must stay true: change it, and its date, together with what the site stores.
@app.get("/privacy")
def privacy(request: Request):
    return templates.TemplateResponse(request, "privacy.html")


@app.get("/how-it-works")
def how_it_works(request: Request):
    first = request.app.state.curriculum.phases[0]
    return templates.TemplateResponse(
        request, "how_it_works.html", {"first_phase": first}
    )
