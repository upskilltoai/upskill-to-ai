# Base image pinned by digest, not just the `python:3.14-slim` tag: a tag moves,
# so two builds months apart could otherwise silently sit on different base
# layers. Update deliberately, by replacing the digest.
#
# One stage. There used to be a build stage that ran Tailwind to generate the
# CSS; the stylesheet is now hand-written and served as it is
# (app/static/css/site.css), so nothing needs building before the app is copied.
FROM python:3.14-slim@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e

COPY --from=ghcr.io/astral-sh/uv:0.12.3 /uv /uvx /bin/

WORKDIR /app
COPY pyproject.toml uv.lock ./
# Compile dependencies to bytecode now, at build time. The app user can't
# write under /app (see the end of this file), so Python couldn't cache
# compiled files at runtime — without this, every container start would
# recompile all of FastAPI, Pydantic and SQLAlchemy in memory.
ENV UV_COMPILE_BYTECODE=1
RUN uv sync --frozen --no-dev

# app/ includes app/static/: the stylesheet and the self-hosted fonts.
COPY app ./app

# `content_model.py` sits at the repo root, not inside app/, because the
# content pipeline scripts share it. That makes it easy to forget that the
# app imports it too — `app/curriculum/` parses curriculum.json through
# these models, so without this the image starts and immediately dies on
# ModuleNotFoundError.
COPY content_model.py ./content_model.py

# Only the compiled artifact, never content/ as a whole. The app never reads
# YAML (that's the whole point of compiling), so the sources would be dead
# weight.
COPY content/curriculum.json ./content/curriculum.json

# Migrations ship with the image so a deployment can run
# `alembic upgrade head` as a one-off job using this exact image, rather than
# needing a separate checkout with matching dependencies. The web process
# never runs them — see the Stage C rule that migrations are always an
# explicit command, never automatic at startup.
COPY alembic.ini ./alembic.ini
COPY migrations ./migrations

# Run as an unprivileged user. Containers default to root, which means any
# code-execution bug in the app would run as root inside the container —
# a much larger blast radius for no benefit, since nothing here needs root.
# Everything under /app stays owned by root, so appuser can read and run the
# code but not change it: a code-execution bug can't rewrite the app, its
# dependencies, or the migrations shipped alongside it. Nothing the app does
# at runtime writes to disk — logs go to stdout.
RUN useradd --create-home --uid 1000 appuser
USER appuser

ENV PATH="/app/.venv/bin:$PATH"

# The commit this image was built from, reported by /health. Set by the deploy
# pipeline (--build-arg APP_VERSION=<sha>); "dev" for local builds. Last, so a
# new value only changes this final layer.
ARG APP_VERSION=dev
ENV APP_VERSION=$APP_VERSION

# Cloud Run's front end takes the visitor's HTTPS request and passes it on as
# plain HTTP, noting the original scheme in X-Forwarded-Proto. Uvicorn only
# believes that note from addresses it trusts (127.0.0.1 by default), so
# without this the app thinks every request is http:// and writes its
# redirects that way. "*" is safe for the scheme because every request reaches
# the container through Google's front end. It also makes uvicorn believe
# X-Forwarded-For, the visitor's address, which a visitor can fake: nothing
# reads it today, and anything that does later (rate limiting) must use the
# address Cloudflare reports in CF-Connecting-IP instead.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--forwarded-allow-ips", "*"]
