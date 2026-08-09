from __future__ import annotations

from collections import defaultdict
import unicodedata
from typing import Any

from ..database import get_pool
from ..models.benchmark import (
    BenchmarkAspectCell,
    BenchmarkBrand,
    BenchmarkBranch,
    BenchmarkInsight,
    BenchmarkThresholds,
    BranchBenchmarkMeta,
    BranchBenchmarkResponse,
    BranchAspectCell,
    BranchInsight,
    BranchPerformanceItem,
    BranchPerformanceResponse,
    BrandBenchmarkMeta,
    BrandBenchmarkResponse,
    BrandSelection,
)
from ..models.brands import Brand
from .brands import list_brands


ASSUMPTIONS = [
    "Review count uses distinct feedback IDs; multi-aspect rows do not multiply the sample.",
    "Net aspect sentiment is (positive observations - negative observations) / classified observations; neutral remains in the denominator.",
    "Review share is limited to the selected comparison set; it does not measure market coverage.",
    "Low-volume results remain visible, but ranks and advantage claims are suppressed.",
]


def validate_brand_selection(brand_a_id: int, brand_b_id: int) -> tuple[int, int]:
    if brand_a_id == brand_b_id:
        raise ValueError("Choose two different brands.")
    return brand_a_id, brand_b_id


def _net(row: Any) -> float | None:
    observations = int(row["observation_count"] or 0)
    if observations == 0:
        return None
    return round((int(row["positive_count"] or 0) - int(row["negative_count"] or 0)) / observations, 4)


def _warning(review_count: int, minimum_reviews: int) -> str | None:
    if review_count >= minimum_reviews:
        return None
    return f"Needs {minimum_reviews - review_count} more distinct reviews before ranking or claims."


def _normalized_name(value: str) -> str:
    return unicodedata.normalize("NFKC", value).strip().casefold()


def _select_branches(brand: Brand, requested: list[int] | None) -> list[int]:
    mapped = [branch.entity_id for branch in brand.branches]
    selected = mapped if requested is None else requested
    if len(selected) != len(set(selected)):
        raise ValueError("Duplicate branch IDs are not allowed.")
    if not selected:
        raise ValueError(f"{brand.brand_name} has no selected branches.")
    unknown = [entity_id for entity_id in selected if entity_id not in mapped]
    if unknown:
        raise ValueError(
            f"Branches {', '.join(map(str, unknown))} are not mapped to {brand.brand_name}."
        )
    return selected


def _brand_lookup(brands: list[Brand], ids: tuple[int, ...]) -> list[Brand]:
    by_id = {brand.brand_id: brand for brand in brands}
    missing = [brand_id for brand_id in ids if brand_id not in by_id]
    if missing:
        raise ValueError(f"Unknown brand IDs: {', '.join(map(str, missing))}.")
    return [by_id[brand_id] for brand_id in ids]


def _aspect_insights(
    cells: list[BenchmarkAspectCell],
    owner_ids: list[int],
    eligible_owners: set[int],
    delta_threshold: float,
) -> list[BenchmarkInsight]:
    by_aspect: dict[str, dict[int, BenchmarkAspectCell]] = defaultdict(dict)
    for cell in cells:
        by_aspect[cell.aspect][cell.owner_id] = cell
    insights: list[BenchmarkInsight] = []
    for aspect, owners in sorted(by_aspect.items()):
        candidates = [
            owners[owner_id] for owner_id in owner_ids
            if owner_id in owners
            and owner_id in eligible_owners
            and owners[owner_id].eligible
            and owners[owner_id].net_aspect_sentiment is not None
        ]
        if len(candidates) < 2:
            continue
        leader = max(candidates, key=lambda cell: (cell.net_aspect_sentiment, -cell.owner_id))
        laggard = min(candidates, key=lambda cell: (cell.net_aspect_sentiment, cell.owner_id))
        delta = round(float(leader.net_aspect_sentiment) - float(laggard.net_aspect_sentiment), 4)
        if delta >= delta_threshold:
            insights.append(BenchmarkInsight(
                kind="advantage", aspect=aspect, leader_id=leader.owner_id,
                laggard_id=laggard.owner_id, delta=delta,
            ))
    return insights


async def get_brand_benchmark(
    brand_a_id: int,
    brand_b_id: int,
    *,
    brand_a_branch_ids: list[int] | None = None,
    brand_b_branch_ids: list[int] | None = None,
    days: int = 30,
    minimum_reviews: int = 30,
    minimum_aspect_observations: int = 5,
    delta_threshold: float = 0.10,
) -> BrandBenchmarkResponse:
    selected_ids = validate_brand_selection(brand_a_id, brand_b_id)
    selected_brands = _brand_lookup(await list_brands(), selected_ids)
    selections = [
        _select_branches(selected_brands[0], brand_a_branch_ids),
        _select_branches(selected_brands[1], brand_b_branch_ids),
    ]
    all_branch_ids = [entity_id for subset in selections for entity_id in subset]

    aggregate_sql = """
        SELECT bridge.brand_id,
               COUNT(DISTINCT fra.feedback_id)::int AS review_count,
               COUNT(*) FILTER (WHERE fra.aspect_category != 'no_aspect' AND fra.sentiment_label IS NOT NULL)::int AS observation_count,
               COUNT(*) FILTER (WHERE fra.aspect_category != 'no_aspect' AND fra.sentiment_label = 'Positive')::int AS positive_count,
               COUNT(*) FILTER (WHERE fra.aspect_category != 'no_aspect' AND fra.sentiment_label = 'Negative')::int AS negative_count,
               COUNT(*) FILTER (WHERE fra.aspect_category != 'no_aspect' AND fra.sentiment_label = 'Neutral')::int AS neutral_count,
               AVG(fra.confidence_score) FILTER (WHERE fra.aspect_category != 'no_aspect' AND fra.sentiment_label IS NOT NULL) AS avg_confidence
        FROM bridge_brand_branches bridge
        LEFT JOIN fact_review_absa_results fra ON fra.entity_id = bridge.entity_id
          AND fra.feedback_timestamp >= NOW() - ($3::int * INTERVAL '1 day')
        WHERE bridge.brand_id = ANY($1::int[]) AND bridge.entity_id = ANY($2::int[])
        GROUP BY bridge.brand_id
    """
    aspect_sql = """
        SELECT bridge.brand_id, fra.aspect_category AS aspect,
               COUNT(*)::int AS observation_count,
               COUNT(*) FILTER (WHERE fra.sentiment_label = 'Positive')::int AS positive_count,
               COUNT(*) FILTER (WHERE fra.sentiment_label = 'Negative')::int AS negative_count,
               COUNT(*) FILTER (WHERE fra.sentiment_label = 'Neutral')::int AS neutral_count,
               AVG(fra.confidence_score) AS avg_confidence
        FROM bridge_brand_branches bridge
        JOIN fact_review_absa_results fra ON fra.entity_id = bridge.entity_id
        WHERE bridge.brand_id = ANY($1::int[]) AND bridge.entity_id = ANY($2::int[])
          AND fra.feedback_timestamp >= NOW() - ($3::int * INTERVAL '1 day')
          AND fra.aspect_category != 'no_aspect' AND fra.sentiment_label IS NOT NULL
        GROUP BY bridge.brand_id, fra.aspect_category
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        aggregate_rows = await conn.fetch(aggregate_sql, list(selected_ids), all_branch_ids, days)
        aspect_rows = await conn.fetch(aspect_sql, list(selected_ids), all_branch_ids, days)

    aggregate_by_id = {int(row["brand_id"]): row for row in aggregate_rows}
    total_reviews = sum(int(row["review_count"] or 0) for row in aggregate_rows)
    metrics: list[BenchmarkBrand] = []
    eligible_ids: set[int] = set()
    for brand, branch_ids in zip(selected_brands, selections, strict=True):
        row = aggregate_by_id.get(brand.brand_id, {
            "review_count": 0, "observation_count": 0, "positive_count": 0,
            "negative_count": 0, "neutral_count": 0, "avg_confidence": None,
        })
        reviews = int(row["review_count"] or 0)
        eligible = reviews >= minimum_reviews
        if eligible:
            eligible_ids.add(brand.brand_id)
        metrics.append(BenchmarkBrand(
            brand_id=brand.brand_id,
            brand_name=brand.brand_name,
            branch_entity_ids=branch_ids,
            review_count=reviews,
            observation_count=int(row["observation_count"] or 0),
            positive_count=int(row["positive_count"] or 0),
            negative_count=int(row["negative_count"] or 0),
            neutral_count=int(row["neutral_count"] or 0),
            net_aspect_sentiment=_net(row),
            review_share=round(reviews / total_reviews, 4) if total_reviews else 0.0,
            avg_confidence=round(float(row["avg_confidence"]), 4) if row["avg_confidence"] is not None else None,
            eligible=eligible,
            warning=_warning(reviews, minimum_reviews),
        ))

    aspects = [
        BenchmarkAspectCell(
            owner_id=int(row["brand_id"]), aspect=row["aspect"],
            observation_count=int(row["observation_count"]),
            positive_count=int(row["positive_count"]), negative_count=int(row["negative_count"]),
            neutral_count=int(row["neutral_count"]), net_aspect_sentiment=_net(row),
            avg_confidence=round(float(row["avg_confidence"]), 4) if row["avg_confidence"] is not None else None,
            eligible=int(row["observation_count"]) >= minimum_aspect_observations,
        ) for row in aspect_rows
    ]
    thresholds = BenchmarkThresholds(
        minimum_reviews=minimum_reviews,
        minimum_aspect_observations=minimum_aspect_observations,
        delta_threshold=delta_threshold,
    )
    brand_gaps = _aspect_insights(aspects, list(selected_ids), eligible_ids, delta_threshold)
    brand_insights = [
        BenchmarkInsight(
            kind=kind,
            aspect=gap.aspect,
            leader_id=gap.leader_id,
            laggard_id=gap.laggard_id,
            delta=gap.delta,
        )
        for gap in brand_gaps
        for kind in ("advantage", "vulnerability")
    ]
    return BrandBenchmarkResponse(
        brands=metrics,
        aspects=aspects,
        insights=brand_insights,
        meta=BrandBenchmarkMeta(
            selections=[
                BrandSelection(brand_id=brand.brand_id, branch_entity_ids=branch_ids)
                for brand, branch_ids in zip(selected_brands, selections, strict=True)
            ],
            days=days, thresholds=thresholds, eligible_count=len(eligible_ids),
            assumptions=ASSUMPTIONS,
        ),
    )


async def get_branch_benchmark(
    brand_id: int,
    *,
    branch_ids: list[int] | None = None,
    days: int = 30,
    minimum_reviews: int = 10,
    minimum_aspect_observations: int = 5,
    delta_threshold: float = 0.10,
) -> BranchBenchmarkResponse:
    brand = _brand_lookup(await list_brands(), (brand_id,))[0]
    selected = _select_branches(brand, branch_ids)
    if len(selected) < 2:
        raise ValueError("Select at least two branches for comparison.")
    aggregate_sql = """
        SELECT e.entity_id, e.entity_name,
               COUNT(DISTINCT fra.feedback_id)::int AS review_count,
               COUNT(*) FILTER (WHERE fra.aspect_category != 'no_aspect' AND fra.sentiment_label IS NOT NULL)::int AS observation_count,
               COUNT(*) FILTER (WHERE fra.aspect_category != 'no_aspect' AND fra.sentiment_label = 'Positive')::int AS positive_count,
               COUNT(*) FILTER (WHERE fra.aspect_category != 'no_aspect' AND fra.sentiment_label = 'Negative')::int AS negative_count,
               COUNT(*) FILTER (WHERE fra.aspect_category != 'no_aspect' AND fra.sentiment_label = 'Neutral')::int AS neutral_count,
               AVG(fra.confidence_score) FILTER (WHERE fra.aspect_category != 'no_aspect' AND fra.sentiment_label IS NOT NULL) AS avg_confidence
        FROM dim_entities e
        LEFT JOIN fact_review_absa_results fra ON fra.entity_id = e.entity_id
          AND fra.feedback_timestamp >= NOW() - ($2::int * INTERVAL '1 day')
        WHERE e.entity_id = ANY($1::int[])
        GROUP BY e.entity_id, e.entity_name
    """
    aspect_sql = """
        SELECT fra.entity_id, fra.aspect_category AS aspect, COUNT(*)::int AS observation_count,
               COUNT(*) FILTER (WHERE fra.sentiment_label = 'Positive')::int AS positive_count,
               COUNT(*) FILTER (WHERE fra.sentiment_label = 'Negative')::int AS negative_count,
               COUNT(*) FILTER (WHERE fra.sentiment_label = 'Neutral')::int AS neutral_count,
               AVG(fra.confidence_score) AS avg_confidence
        FROM fact_review_absa_results fra
        WHERE fra.entity_id = ANY($1::int[])
          AND fra.feedback_timestamp >= NOW() - ($2::int * INTERVAL '1 day')
          AND fra.aspect_category != 'no_aspect' AND fra.sentiment_label IS NOT NULL
        GROUP BY fra.entity_id, fra.aspect_category
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(aggregate_sql, selected, days)
        aspect_rows = await conn.fetch(aspect_sql, selected, days)
    total_reviews = sum(int(row["review_count"] or 0) for row in rows)
    branch_rows = []
    for row in rows:
        reviews = int(row["review_count"] or 0)
        branch_rows.append({
            "row": row, "reviews": reviews, "eligible": reviews >= minimum_reviews,
            "net": _net(row),
        })
    branch_rows.sort(key=lambda item: (
        not item["eligible"],
        -(item["net"] if item["net"] is not None else -2.0),
        -item["reviews"],
        _normalized_name(str(item["row"]["entity_name"])),
        int(item["row"]["entity_id"]),
    ))
    rank = 0
    branches: list[BenchmarkBranch] = []
    eligible_ids: set[int] = set()
    for item in branch_rows:
        row = item["row"]
        if item["eligible"]:
            rank += 1
            row_rank = rank
            eligible_ids.add(int(row["entity_id"]))
        else:
            row_rank = None
        branches.append(BenchmarkBranch(
            entity_id=int(row["entity_id"]), entity_name=row["entity_name"],
            review_count=item["reviews"], observation_count=int(row["observation_count"] or 0),
            positive_count=int(row["positive_count"] or 0), negative_count=int(row["negative_count"] or 0),
            neutral_count=int(row["neutral_count"] or 0), net_aspect_sentiment=item["net"],
            review_share=round(item["reviews"] / total_reviews, 4) if total_reviews else 0.0,
            avg_confidence=round(float(row["avg_confidence"]), 4) if row["avg_confidence"] is not None else None,
            eligible=item["eligible"], rank=row_rank,
            warning=_warning(item["reviews"], minimum_reviews),
        ))
    aspects = [BranchAspectCell(
        entity_id=int(row["entity_id"]), aspect=row["aspect"],
        observation_count=int(row["observation_count"]), positive_count=int(row["positive_count"]),
        negative_count=int(row["negative_count"]), neutral_count=int(row["neutral_count"]),
        net_aspect_sentiment=_net(row),
        avg_confidence=round(float(row["avg_confidence"]), 4) if row["avg_confidence"] is not None else None,
        eligible=int(row["observation_count"]) >= minimum_aspect_observations,
    ) for row in aspect_rows]
    thresholds = BenchmarkThresholds(
        minimum_reviews=minimum_reviews,
        minimum_aspect_observations=minimum_aspect_observations,
        delta_threshold=delta_threshold,
    )
    generic_aspects = [BenchmarkAspectCell(
        owner_id=cell.entity_id,
        aspect=cell.aspect,
        observation_count=cell.observation_count,
        positive_count=cell.positive_count,
        negative_count=cell.negative_count,
        neutral_count=cell.neutral_count,
        net_aspect_sentiment=cell.net_aspect_sentiment,
        avg_confidence=cell.avg_confidence,
        eligible=cell.eligible,
    ) for cell in aspects]
    gaps = _aspect_insights(generic_aspects, selected, eligible_ids, delta_threshold)
    branch_insights = [
        BranchInsight(
            kind=kind,
            aspect=gap.aspect,
            leader_entity_id=gap.leader_id,
            laggard_entity_id=gap.laggard_id,
            delta=gap.delta,
        )
        for gap in gaps
        for kind in ("advantage", "vulnerability")
    ]
    return BranchBenchmarkResponse(
        branches=branches, aspects=aspects,
        insights=branch_insights,
        meta=BranchBenchmarkMeta(
            brand=brand, selected_branch_ids=selected, days=days, thresholds=thresholds,
            eligible_count=len(eligible_ids), low_sample_count=len(selected) - len(eligible_ids),
            assumptions=ASSUMPTIONS,
        ),
    )


async def get_branch_performance(
    *, entity_id: int | None = None, days: int = 30, limit: int = 5,
) -> BranchPerformanceResponse:
    pool = await get_pool()
    scoped_brand_id: int | None = None
    async with pool.acquire() as conn:
        if entity_id is not None:
            scoped_brand_id = await conn.fetchval(
                "SELECT brand_id FROM bridge_brand_branches WHERE entity_id = $1", entity_id
            )
        rows = await conn.fetch(
            """
            SELECT e.entity_id, e.entity_name, b.brand_id, b.brand_name,
                   COUNT(DISTINCT fra.feedback_id)::int AS review_count,
                   COUNT(*) FILTER (WHERE fra.aspect_category != 'no_aspect' AND fra.sentiment_label IS NOT NULL)::int AS observation_count,
                   COUNT(*) FILTER (WHERE fra.aspect_category != 'no_aspect' AND fra.sentiment_label = 'Positive')::int AS positive_count,
                   COUNT(*) FILTER (WHERE fra.aspect_category != 'no_aspect' AND fra.sentiment_label = 'Negative')::int AS negative_count,
                   AVG(fra.confidence_score) FILTER (WHERE fra.aspect_category != 'no_aspect' AND fra.sentiment_label IS NOT NULL) AS avg_confidence
            FROM bridge_brand_branches bridge
            JOIN dim_brands b ON b.brand_id = bridge.brand_id
            JOIN dim_entities e ON e.entity_id = bridge.entity_id
            LEFT JOIN fact_review_absa_results fra ON fra.entity_id = e.entity_id
              AND fra.feedback_timestamp >= NOW() - ($2::int * INTERVAL '1 day')
            WHERE ($1::int IS NULL OR bridge.brand_id = $1)
            GROUP BY e.entity_id, e.entity_name, b.brand_id, b.brand_name
            """,
            scoped_brand_id, days,
        )
    eligible = [row for row in rows if int(row["review_count"] or 0) >= 10]
    eligible.sort(key=lambda row: (
        -(_net(row) if _net(row) is not None else -2.0),
        -int(row["review_count"] or 0), _normalized_name(str(row["entity_name"])),
    ))
    def item(row: Any) -> BranchPerformanceItem:
        return BranchPerformanceItem(
            entity_id=int(row["entity_id"]), entity_name=row["entity_name"],
            brand_id=int(row["brand_id"]), brand_name=row["brand_name"],
            review_count=int(row["review_count"] or 0), observation_count=int(row["observation_count"] or 0),
            net_aspect_sentiment=_net(row),
            avg_confidence=round(float(row["avg_confidence"]), 4) if row["avg_confidence"] is not None else None,
        )
    leaders = [item(row) for row in eligible[:limit]]
    laggards = [item(row) for row in reversed(eligible[-limit:])]
    return BranchPerformanceResponse(
        leaders=leaders, laggards=laggards,
        low_sample_count=len(rows) - len(eligible), minimum_reviews=10,
        days=days, scoped_brand_id=int(scoped_brand_id) if scoped_brand_id else None,
    )
