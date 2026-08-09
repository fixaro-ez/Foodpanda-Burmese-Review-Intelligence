from __future__ import annotations

import json

from ..database import get_pool
from ..models.entities import Entity


async def get_all_entities() -> list[Entity]:
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT e.entity_id, e.entity_name, e.platform, e.platform_entity_key, "
            "e.platform_metadata, b.brand_id, b.brand_name "
            "FROM dim_entities e "
            "LEFT JOIN bridge_brand_branches bridge ON bridge.entity_id = e.entity_id "
            "LEFT JOIN dim_brands b ON b.brand_id = bridge.brand_id "
            "WHERE e.platform = 'foodpanda' "
            "ORDER BY e.entity_name"
        )
    return [
        Entity(
            entity_id=r["entity_id"],
            entity_name=r["entity_name"],
            platform=r["platform"],
            platform_entity_key=r["platform_entity_key"],
            platform_metadata=json.loads(r["platform_metadata"]) if r["platform_metadata"] else None,
            brand_id=r["brand_id"],
            brand_name=r["brand_name"],
        )
        for r in rows
    ]


async def get_entity_by_id(entity_id: int) -> Entity | None:
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT e.entity_id, e.entity_name, e.platform, e.platform_entity_key, "
            "e.platform_metadata, b.brand_id, b.brand_name "
            "FROM dim_entities e "
            "LEFT JOIN bridge_brand_branches bridge ON bridge.entity_id = e.entity_id "
            "LEFT JOIN dim_brands b ON b.brand_id = bridge.brand_id "
            "WHERE e.entity_id = $1 AND e.platform = 'foodpanda'",
            entity_id,
        )
    if row is None:
        return None
    return Entity(
        entity_id=row["entity_id"],
        entity_name=row["entity_name"],
        platform=row["platform"],
        platform_entity_key=row["platform_entity_key"],
        platform_metadata=json.loads(row["platform_metadata"]) if row["platform_metadata"] else None,
        brand_id=row["brand_id"],
        brand_name=row["brand_name"],
    )
