import os
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_DEFAULT_SECRET = "dev-only-insecure-secret-key-do-not-use-in-prod"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    ENV: str = "development"
    APP_NAME: str = "SVANA · Rural Artisan Cluster ERP"
    # SQLite by default so it runs with zero setup; switch to Postgres by setting
    # DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/shiv_erp
    DATABASE_URL: str = "sqlite:///./shiv_erp.db"
    SECRET_KEY: str = _DEV_DEFAULT_SECRET
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    ALGORITHM: str = "HS256"
    CURRENCY: str = "INR"
    ALLOWED_ORIGINS: str = "http://localhost:5173,http://localhost:5188,http://127.0.0.1:5188"
    RATE_LIMIT_ENABLED: bool = True

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]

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
