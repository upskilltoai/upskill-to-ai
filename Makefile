# Project commands. Run `make` on its own to see what is available.
#
# Every command has a `## description` on its target line, and `##@ Name`
# lines start a group — `make help` builds its listing from those, so a new
# command shows up in the help automatically. Add it under the right group.
#
# Note for editing: recipe lines (the indented ones) must start with a real
# TAB character, not spaces. Make is strict about this and the error message
# it gives is unhelpful.

.DEFAULT_GOAL := help
.PHONY: help dev content uuids compile schemas \
	db db-shell migrate migration migrate-status \
	check check-generated styles test lint format typecheck audit \
	docker-build backup-rehearsal og-card favicon

IMAGE := upskill-to-ai

# Files written by `make content` / `make schemas` (the uuids land inside the
# phase YAML). `check-generated` compares exactly these, so an uncommitted edit
# to anything else under content/ (its README, say) can't trip it.
GENERATED := content/curriculum.json content/schemas/ content/phases/

help:  ## Show available commands
	@awk 'BEGIN {FS = ":.*## "} \
		/^##@/ {printf "\n\033[1m%s\033[0m\n", substr($$0, 5)} \
		/^[a-z-]+:.*## / {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

##@ Run

dev:  ## Run the app locally, reloading on code changes — visit http://localhost:8000
	@uv run uvicorn app.main:app --reload --port 8000

##@ Content

content: uuids compile  ## Build the curriculum artifact (uuids, then compile)

uuids:  ## Add uuids to any new phase, topic, objective, or step
	@uv run python scripts/inject_uuids.py

compile:  ## Validate content and write content/curriculum.json
	@uv run python scripts/compile_curriculum.py

schemas:  ## Regenerate content/schemas/*.json — run after editing content_model.py
	@uv run python scripts/generate_schemas.py

##@ Database

db:  ## Start the local Postgres (needed by migrations and the database tests)
	@docker compose up -d db

db-shell:  ## Open psql on the local development database
	@docker compose exec db psql -U upskill -d upskill

migrate:  ## Apply every pending migration
	@uv run alembic upgrade head

migration:  ## Create a migration from model changes — make migration m="add user table"
	@test -n "$(m)" || (echo 'Usage: make migration m="what changed"' && exit 1)
	@uv run alembic revision --autogenerate -m "$(m)"

migrate-status:  ## Show which migration the database is currently on
	@uv run alembic current

##@ Quality

check: content lint styles typecheck test  ## Run everything before committing — content build, lint, format check, styles, types, tests

# Not part of `check`: on your machine there are usually uncommitted changes,
# which would make this fail for the wrong reason. CI runs it on a clean clone,
# where any difference can only mean the commit itself is stale.
check-generated: content schemas  ## Fail if generated files don't match their sources (CI runs this on a clean clone)
	@git diff --quiet -- $(GENERATED) || { \
		echo "Generated files are out of date with their sources:"; \
		git diff --stat -- $(GENERATED); \
		echo "Run \`make content schemas\` and commit the result."; \
		exit 1; }

styles:  ## Fail if a colour, font size or radius is written outside the stylesheet's tokens (docs/design.md §2)
	@uv run python scripts/check_styles.py

test:  ## Run the test suite (database tests are skipped unless `make db` is running)
	@uv run pytest

lint:  ## Lint (including security rules) and check formatting
	@uv run ruff check .
	@uv run ruff format --check .

format:  ## Auto-format the code, and apply safe lint fixes
	@uv run ruff check . --fix
	@uv run ruff format .

typecheck:  ## Check types
	@uv run pyright

audit:  ## Scan dependencies for known vulnerabilities
	@uv run pip-audit

##@ Assets

# The link-preview picture (og:image). Rendered from its HTML source by
# headless Chrome, so it uses the site's own fonts and tokens. Only needed
# when the card's design changes; commit the PNG it writes.
CHROME ?= /Applications/Google Chrome.app/Contents/MacOS/Google Chrome
og-card:  ## Render the link-preview card (scripts/og-card/card.html) to app/static/img/og-card.png
	@"$(CHROME)" --headless=new --disable-gpu --hide-scrollbars --allow-file-access-from-files \
		--force-device-scale-factor=1 --window-size=1200,627 \
		--screenshot="$(CURDIR)/app/static/img/og-card.png" \
		"file://$(CURDIR)/scripts/og-card/card.html" 2>/dev/null
	@echo "✓ app/static/img/og-card.png"

favicon:  ## Render app/static/img/favicon.svg to icon-256.png and the favicon.ico fallback
	@"$(CHROME)" --headless=new --disable-gpu --hide-scrollbars --default-background-color=00000000 \
		--force-device-scale-factor=0.5 --window-size=512,512 \
		--screenshot="$(CURDIR)/app/static/img/icon-256.png" \
		"file://$(CURDIR)/app/static/img/favicon.svg" 2>/dev/null
	@uv run python scripts/make_favicon_ico.py app/static/img/icon-256.png app/static/img/favicon.ico

##@ Docker

docker-build:  ## Build the production image on its own, to check it builds
	@docker build -t $(IMAGE) .

backup-rehearsal:  ## Dump the local database with the backup image and prove the file restores (needs `make db`)
	@backup/rehearse.sh
