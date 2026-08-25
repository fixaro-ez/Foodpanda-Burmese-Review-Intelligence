from __future__ import annotations

from pydantic import BaseModel


class SentimentOverview(BaseModel):
    total_reviews: int
    positive_count: int
    negative_count: int
    neutral_count: int
    positive_ratio: float
    negative_ratio: float
    avg_confidence: float | None = None


class AspectBreakdown(BaseModel):
    aspect: str
    sentiment: str
    count: int
    avg_confidence: float


class SentimentTrendPoint(BaseModel):
    date: str
    entity_id: int | None = None
    entity_name: str | None = None
    total_reviews: int
    positive_count: int
    negative_count: int
    neutral_count: int
    positive_ratio: float


class EntitySentimentOverview(BaseModel):
    entity_id: int
    entity_name: str
    platform: str
    total_reviews: int
    positive_count: int
    negative_count: int
    neutral_count: int
    positive_ratio: float | None = None
    negative_ratio: float | None = None
    avg_confidence: float | None = None


# ---------- Wrapper models for list endpoints ----------
# Frontend hooks expect { "key": [...] } not bare arrays.

class EntitySentimentListResponse(BaseModel):
    entities: list[EntitySentimentOverview]
    total: int


class AspectBreakdownListResponse(BaseModel):
    aspects: list[AspectBreakdown]


class SentimentTrendListResponse(BaseModel):
    trends: list[SentimentTrendPoint]


# ---------- Dashboard KPI strip ----------


class DailyVolume(BaseModel):
    date: str
    count: int


class KpiResponse(BaseModel):
    total_reviews: int
    prev_total_reviews: int
    volume_delta_pct: float | None = None
    daily_volumes: list[DailyVolume]
    sentiment_health: float | None = None  # 0-100
    sentiment_health_delta: float | None = None  # percentage points vs prev window
    hangry_index: float | None = None  # 0-1
    hangry_delta: float | None = None  # delta vs prev window


# ---------- Top drivers & flagged reviews ----------


class DriverItem(BaseModel):
    aspect: str
    negative_count: int
    total_count: int
    negative_share: float
    avg_confidence: float | None = None


class DriverListResponse(BaseModel):
    drivers: list[DriverItem]


class FlaggedReview(BaseModel):
    feedback_id: str
    entity_id: int
    review_text: str | None = None
    sentiment_label: str | None = None
    confidence_score: float | None = None
    aspect_category: str | None = None
    entity_name: str | None = None
    created_at: str | None = None


class FlaggedReviewListResponse(BaseModel):
    reviews: list[FlaggedReview]


class EntityAspectItem(BaseModel):
    aspect_category: str
    sentiment_label: str
    count: int


class EntityReview(BaseModel):
    feedback_id: str
    review_text: str | None = None
    sentiment_label: str | None = None
    confidence_score: float | None = None
    aspect_category: str | None = None
    created_at: str | None = None


class EntityReviewPageResponse(BaseModel):
    reviews: list[EntityReview]
    total: int
    next_cursor: str | None = None
    focus_review: EntityReview | None = None


class EntityDetailResponse(BaseModel):
    entity_id: int
    entity_name: str
    platform: str
    total_reviews: int
    positive_count: int
    negative_count: int
    neutral_count: int
    positive_ratio: float | None = None
    negative_ratio: float | None = None
    avg_confidence: float | None = None
    aspects: list[EntityAspectItem]
