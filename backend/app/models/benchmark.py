from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from .brands import Brand


class BrandSelection(BaseModel):
    brand_id: int
    branch_entity_ids: list[int]


class BenchmarkThresholds(BaseModel):
    minimum_reviews: int
    minimum_aspect_observations: int
    delta_threshold: float


class BenchmarkBrand(BaseModel):
    brand_id: int
    brand_name: str
    branch_entity_ids: list[int]
    review_count: int
    observation_count: int
    positive_count: int
    negative_count: int
    neutral_count: int
    net_aspect_sentiment: float | None
    review_share: float
    avg_confidence: float | None
    eligible: bool
    warning: str | None = None


class BenchmarkAspectCell(BaseModel):
    owner_id: int
    aspect: str
    observation_count: int
    positive_count: int
    negative_count: int
    neutral_count: int
    net_aspect_sentiment: float | None
    avg_confidence: float | None
    eligible: bool


class BenchmarkInsight(BaseModel):
    kind: Literal["advantage", "vulnerability"]
    aspect: str
    leader_id: int
    laggard_id: int
    delta: float


class BranchAspectCell(BaseModel):
    entity_id: int
    aspect: str
    observation_count: int
    positive_count: int
    negative_count: int
    neutral_count: int
    net_aspect_sentiment: float | None
    avg_confidence: float | None
    eligible: bool


class BranchInsight(BaseModel):
    kind: Literal["advantage", "vulnerability"]
    aspect: str
    leader_entity_id: int
    laggard_entity_id: int
    delta: float


class BrandBenchmarkMeta(BaseModel):
    selections: list[BrandSelection]
    days: int
    thresholds: BenchmarkThresholds
    eligible_count: int
    assumptions: list[str]


class BrandBenchmarkResponse(BaseModel):
    brands: list[BenchmarkBrand]
    aspects: list[BenchmarkAspectCell]
    insights: list[BenchmarkInsight]
    meta: BrandBenchmarkMeta


class BenchmarkBranch(BaseModel):
    entity_id: int
    entity_name: str
    review_count: int
    observation_count: int
    positive_count: int
    negative_count: int
    neutral_count: int
    net_aspect_sentiment: float | None
    review_share: float
    avg_confidence: float | None
    eligible: bool
    rank: int | None
    warning: str | None = None


class BranchBenchmarkMeta(BaseModel):
    brand: Brand
    selected_branch_ids: list[int]
    days: int
    thresholds: BenchmarkThresholds
    eligible_count: int
    low_sample_count: int
    assumptions: list[str]


class BranchBenchmarkResponse(BaseModel):
    branches: list[BenchmarkBranch]
    aspects: list[BranchAspectCell]
    insights: list[BranchInsight]
    meta: BranchBenchmarkMeta


class BranchPerformanceItem(BaseModel):
    entity_id: int
    entity_name: str
    brand_id: int
    brand_name: str
    review_count: int
    observation_count: int
    net_aspect_sentiment: float | None
    avg_confidence: float | None


class BranchPerformanceResponse(BaseModel):
    leaders: list[BranchPerformanceItem]
    laggards: list[BranchPerformanceItem]
    low_sample_count: int
    minimum_reviews: int
    days: int
    scoped_brand_id: int | None
