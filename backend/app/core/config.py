import os
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_DEFAULT_SECRET = "dev-only-insecure-secret-key-do-not-use-in-prod"
_DEFAULT_SQLITE_URL = "sqlite:///./shiv_erp.db"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    ENV: str = "development"
    APP_NAME: str = "SVANA · Rural Artisan Cluster ERP"
    # SQLite by default for local dev; use Postgres (DATABASE_URL) in production / Vercel.
    DATABASE_URL: str = _DEFAULT_SQLITE_URL
    SECRET_KEY: str = _DEV_DEFAULT_SECRET
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    ALGORITHM: str = "HS256"
    CURRENCY: str = "INR"
    ALLOWED_ORIGINS: str = "http://localhost:5173,http://localhost:5188,http://127.0.0.1:5188"
    RATE_LIMIT_ENABLED: bool = True

    @model_validator(mode="after")
    def _adapt_vercel_runtime(self):
        # If Vercel Neon integration provided POSTGRES_URL without DATABASE_URL, pick it up
        if self.DATABASE_URL == _DEFAULT_SQLITE_URL and os.getenv("POSTGRES_URL"):
            self.DATABASE_URL = os.getenv("POSTGRES_URL", _DEFAULT_SQLITE_URL)
        # Normalize Neon/Vercel Postgres URLs to use psycopg v3 driver instead of missing psycopg2
        if self.DATABASE_URL.startswith("postgres://"):
            self.DATABASE_URL = "postgresql+psycopg://" + self.DATABASE_URL[len("postgres://"):]
        elif self.DATABASE_URL.startswith("postgresql://"):
            self.DATABASE_URL = "postgresql+psycopg://" + self.DATABASE_URL[len("postgresql://"):]
        # Vercel serverless /var/task is read-only; relocate default SQLite to /tmp if no external DB is configured
        if os.getenv("VERCEL") and self.DATABASE_URL == _DEFAULT_SQLITE_URL:
            self.DATABASE_URL = "sqlite:////tmp/shiv_erp.db"
        return self

    @property
    def allowed_origins_list(self) -> list[str]:
        origins = [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]
        for var in ("VERCEL_URL", "VERCEL_BRANCH_URL", "VERCEL_PROJECT_PRODUCTION_URL"):
            host = os.getenv(var, "").strip()
            if host:
                origin = host if host.startswith(("http://", "https://")) else f"https://{host}"
                if origin not in origins:
                    origins.append(origin)
        app_url = os.getenv("APP_URL", "").strip()
        if app_url and app_url not in origins:
            origins.append(app_url)
        return origins

    def validate_production_security(self) -> None:
        if self.ENV.lower() == "production":
            weak = (
                not self.SECRET_KEY
                or self.SECRET_KEY == _DEV_DEFAULT_SECRET
                or "change-me" in self.SECRET_KEY.lower()
                or len(self.SECRET_KEY) < 32
            )
            if weak:
                raise RuntimeError(
                    "SECRET_KEY must be set to a strong (>=32 char) random value when ENV=production"
                )


settings = Settings()
settings.validate_production_security()
