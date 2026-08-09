from __future__ import annotations

import re
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, model_validator

FOODPANDA_RESTAURANT_PATH_RE = re.compile(
    r"^/(?:[a-z]{2}/)?restaurant/[a-z0-9]{4}/[^/]+(?:/reviews)?/?$",
    re.IGNORECASE,
)


def _validate_foodpanda_url(url: str) -> None:
    parsed = urlparse(url)
    hostname = (parsed.hostname or "").casefold()
    if parsed.scheme != "https" or not hostname:
        raise ValueError("URL must be a complete https:// address")
    if not (hostname == "foodpanda.com.mm" or hostname.endswith(".foodpanda.com.mm")):
        raise ValueError("Foodpanda scraping requires a foodpanda.com.mm URL")
    if not FOODPANDA_RESTAURANT_PATH_RE.fullmatch(parsed.path):
        raise ValueError(
            "Foodpanda URL must be a restaurant page such as "
            "https://www.foodpanda.com.mm/restaurant/abcd/shop-name"
        )


class ScrapeRequest(BaseModel):
    source: Literal["foodpanda"] = "foodpanda"
    url: str = Field(min_length=1, max_length=2048)
    entity_name: str = Field(min_length=1, max_length=200)
    max_reviews: int = Field(default=100, ge=1, le=500)
    headless: bool = True
    run_full_pipeline: bool = True

    @model_validator(mode="after")
    def normalize_and_validate(self) -> "ScrapeRequest":
        self.url = self.url.strip()
        self.entity_name = " ".join(self.entity_name.split())
        _validate_foodpanda_url(self.url)
        return self


class ScrapeRunResponse(BaseModel):
    run_id: str
    status: str
    message: str


class ScrapeRunStatus(BaseModel):
    run_id: str
    source: str
    entity_name: str
    url: str
    status: str
    started_at: str
    completed_at: str | None = None
    duration_seconds: float | None = None
    stats: dict | None = None
    error: str | None = None
    etl_run_id: str | None = None
    phase: str | None = None
    progress_percent: int | None = None
    cancellation_requested: bool = False


class ScrapeRunHistory(BaseModel):
    run_id: str
    run_type: str
    status: str
    started_at: str
    completed_at: str | None = None
    duration_seconds: float | None = None
    stats: dict | None = None
    error: str | None = None
    removable: bool = False


class ScrapeReadiness(BaseModel):
    source: Literal["foodpanda"] = "foodpanda"
    ready: bool
    mongodb_ready: bool
    pipeline_ready: bool | None = None
    postgres_ready: bool | None = None
    models_ready: bool | None = None
    pipeline_message: str | None = None
    message: str


class ScrapeDetectResponse(BaseModel):
    source: Literal["foodpanda"] | None
    entity_name: str | None
    supported: bool
    message: str


class ScrapeCancelResponse(BaseModel):
    run_id: str
    status: str
    message: str
