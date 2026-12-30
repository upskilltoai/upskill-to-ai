from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Signs session cookies in local development, so a fresh clone needs no setup.
# Public, so anyone could forge a cookie with it: refused outside development.
DEVELOPMENT_SESSION_SECRET = "development-only-session-secret-not-for-production"  # noqa: S105


class Settings(BaseSettings):
    # hide_input_in_errors: when a check below fails, Pydantic's error normally
    # prints the values it was given, which would put the database password or
    # the GitHub secret in the startup log.
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    environment: str = "development"

    # Which commit this build is. The deploy pipeline passes the commit SHA into
    # the image (APP_VERSION); anywhere else it's "dev". /health reports it, so
    # anyone can see exactly what's running — not secret, the repo is public.
    app_version: str = "dev"

    # Defaults to the Postgres that docker-compose.yml runs, with the same
    # deliberately-trivial local credentials, so a fresh clone works with no
    # setup. Nothing secret is embedded here that compose doesn't already
    # publish. Outside development the default is refused (see below).
    # `+psycopg` selects psycopg 3. Dropping it would silently fall back to
    # psycopg2, which has no async support at all.
    database_url: str = "postgresql+psycopg://upskill:upskill@localhost:5432/upskill"

    # The site's public address, the start of every absolute URL the app writes
    # (link-preview tags, the canonical link, the sign-in callback). Not taken
    # from the request: the app is always called at its Cloud Run address, and
    # the X-Forwarded-Host the Cloudflare Worker adds is missing when that
    # address is called directly, and can be set to anything by whoever calls
    # it. A setting is the same on every request. Production sets it on the
    # Cloud Run service (PUBLIC_BASE_URL), like ENVIRONMENT; it isn't a secret.
    public_base_url: str = "http://localhost:8000"

    # Where error reports go (app/monitoring.py). Unset, nothing is sent: local
    # runs and the tests stay offline. Production sets SENTRY_DSN on the Cloud
    # Run service as a plain setting, not a secret: Sentry's docs say a DSN is
    # safe to be public (it can only submit events, never read them). It's
    # still kept out of the public repo, so strangers can't send junk events.
    sentry_dsn: str | None = None

    # Sign in with GitHub: the OAuth app's id and secret. Two apps, one for
    # local development and one for production, so a laptop never holds the
    # production secret. The id is public (it's in the sign-in link). The secret
    # is a SecretStr: printing or logging it shows "**********", and only
    # .get_secret_value() returns it. Real values live in the gitignored .env
    # locally, and in Secret Manager in production.
    github_client_id: str | None = None
    github_client_secret: SecretStr | None = None

    # Signs the session cookie (app/auth/session.py). Whoever has it can be
    # signed in as any learner. Production's lives in Secret Manager.
    session_secret: SecretStr = SecretStr(DEVELOPMENT_SESSION_SECRET)

    @property
    def sign_in_enabled(self) -> bool:
        # Sign-in is off where the GitHub app isn't configured.
        return bool(self.github_client_id and self.github_client_secret)

    @field_validator("public_base_url")
    @classmethod
    def _without_trailing_slash(cls, value: str) -> str:
        # Paths are appended as "/curriculum", so "https://x.ca/" and
        # "https://x.ca" must end up the same.
        return value.rstrip("/")

    @model_validator(mode="after")
    def _github_id_and_secret_come_together(self) -> Settings:
        # One without the other is always a mistake, and would otherwise show
        # up only when someone tries to sign in. An empty value counts as unset.
        if bool(self.github_client_id) != bool(self.github_client_secret):
            raise ValueError(
                "GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET must be set together: "
                "only one of them has a value."
            )
        return self

    @model_validator(mode="after")
    def _session_secret_is_safe_where_sign_in_is_on(self) -> Settings:
        # Only where sign-in is on: without it no session exists to protect.
        if not self.sign_in_enabled:
            return self
        secret = self.session_secret.get_secret_value()
        # A short key can be guessed by trying keys against one cookie, offline.
        if len(secret) < 32:
            raise ValueError("SESSION_SECRET must be at least 32 characters.")
        # Compares the value, so copying the development key is refused too.
        if self.environment != "development" and secret == DEVELOPMENT_SESSION_SECRET:
            raise ValueError(
                f"SESSION_SECRET must be set to its own key when ENVIRONMENT={self.environment!r} "
                "and GitHub sign-in is configured."
            )
        return self

    @model_validator(mode="after")
    def _database_url_is_explicit_outside_development(self) -> Settings:
        # The engine connects lazily, so a deployment that forgot DATABASE_URL
        # would start fine on the local default and fail only at the first
        # query (sign-in). Refuse to start instead. `model_fields_set` holds
        # the fields actually provided (environment variables, .env) rather
        # than left at their default.
        if (
            self.environment != "development"
            and "database_url" not in self.model_fields_set
        ):
            raise ValueError(
                f"DATABASE_URL must be set explicitly when ENVIRONMENT={self.environment!r}. "
                "Refusing to start on the local development default."
            )
        return self

    @model_validator(mode="after")
    def _public_base_url_is_explicit_https_outside_development(self) -> Settings:
        # Forgetting it would put localhost links in every shared preview, and
        # an http:// address would make browsers drop to an insecure link.
        if self.environment == "development":
            return self
        if "public_base_url" not in self.model_fields_set:
            raise ValueError(
                f"PUBLIC_BASE_URL must be set explicitly when ENVIRONMENT={self.environment!r} "
                "(the site's public address, e.g. https://upskilltoai.ca)."
            )
        if not self.public_base_url.startswith("https://"):
            raise ValueError(
                f"PUBLIC_BASE_URL must start with https:// when ENVIRONMENT={self.environment!r}; "
                f"got {self.public_base_url!r}."
            )
        return self


settings = Settings()
