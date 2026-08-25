from __future__ import annotations

import json
from pathlib import Path

from pydantic_settings import BaseSettings


_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


class Settings(BaseSettings):
    SUPABASE_URL: str
    SUPABASE_ANON_KEY: str
    SUPABASE_SERVICE_ROLE_KEY: str = ""

    PG_HOST: str
    PG_PORT: int = 6543
    PG_USER: str
    PG_PASSWORD: str
    PG_DBNAME: str = "postgres"

    GOOGLE_API_KEY: str = ""
    GOOGLE_MODEL: str = "gemini-3.5-flash-lite"
    GOOGLE_FALLBACK_MODELS: str = "gemini-3.1-flash-lite"
    GOOGLE_PROXY_URL: str = ""
    # Complex SQL plans regularly take longer than ten seconds. This remains a
    # failure ceiling; successful responses return immediately.
    GOOGLE_TIMEOUT_SECONDS: float = 30.0
    GOOGLE_RETRY_ATTEMPTS: int = 2
    GOOGLE_MAX_OUTPUT_TOKENS: int = 1024
    CHAT_QUERY_CACHE_SECONDS: float = 15.0
    CHAT_PLAN_CACHE_SECONDS: float = 300.0
    CHAT_TEMPLATE_FALLBACK: bool = False

    MONGO_URI: str = "mongodb://localhost:27017"

    CORS_ORIGINS: str = (
        '["http://localhost:3000","http://127.0.0.1:3000",'
        '"http://localhost:3001","http://127.0.0.1:3001"]'
    )

    @property
    def cors_origins_list(self) -> list[str]:
        return json.loads(self.CORS_ORIGINS)

    @property
    def pg_dsn(self) -> str:
        return (
            f"postgresql://{self.PG_USER}:{self.PG_PASSWORD}"
            f"@{self.PG_HOST}:{self.PG_PORT}/{self.PG_DBNAME}"
        )

    @property
    def google_models(self) -> list[str]:
        """Primary planner model followed by unique fallback model IDs."""
        values = [self.GOOGLE_MODEL, *self.GOOGLE_FALLBACK_MODELS.split(",")]
        models: list[str] = []
        for value in values:
            model = value.strip()
            if model and model not in models:
                models.append(model)
        return models or ["gemini-3.5-flash-lite"]

    model_config = {"env_file": str(_ENV_FILE), "extra": "ignore"}


settings = Settings()
