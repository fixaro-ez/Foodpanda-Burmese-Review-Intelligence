from __future__ import annotations

from collections import OrderedDict
from typing import Any

from ..database import get_pool
from ..models.brands import Brand, BrandCreate, BranchSummary, BrandUpdate


def _group_brand_rows(rows: list[Any]) -> list[Brand]:
    grouped: OrderedDict[int, dict[str, Any]] = OrderedDict()
    for row in rows:
        brand_id = int(row["brand_id"])
        item = grouped.setdefault(
            brand_id,
            {"brand_id": brand_id, "brand_name": row["brand_name"], "branches": []},
        )
        if row["entity_id"] is not None:
            item["branches"].append(
                BranchSummary(
                    entity_id=int(row["entity_id"]),
                    entity_name=row["entity_name"],
                    platform=row["platform"],
                    platform_entity_key=row["platform_entity_key"],
                )
            )
    return [Brand(**item) for item in grouped.values()]


async def list_brands() -> list[Brand]:
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT b.brand_id, b.brand_name, e.entity_id, e.entity_name,
                   e.platform, e.platform_entity_key
            FROM dim_brands b
            LEFT JOIN bridge_brand_branches bridge ON bridge.brand_id = b.brand_id
            LEFT JOIN dim_entities e ON e.entity_id = bridge.entity_id
            ORDER BY LOWER(b.brand_name), LOWER(e.entity_name), e.entity_id
            """
        )
    return _group_brand_rows(list(rows))


async def get_brand(brand_id: int) -> Brand | None:
    return next((brand for brand in await list_brands() if brand.brand_id == brand_id), None)


async def _validate_mapping(conn, branch_ids: list[int], *, brand_id: int | None = None) -> None:
    rows = await conn.fetch(
        """
        SELECT e.entity_id, e.platform, bridge.brand_id, b.brand_name
        FROM dim_entities e
        LEFT JOIN bridge_brand_branches bridge ON bridge.entity_id = e.entity_id
        LEFT JOIN dim_brands b ON b.brand_id = bridge.brand_id
        WHERE e.entity_id = ANY($1::int[])
        """,
        branch_ids,
    )
    found = {int(row["entity_id"]): row for row in rows}
    missing = [entity_id for entity_id in branch_ids if entity_id not in found]
    if missing:
        raise ValueError(f"Unknown branch entity IDs: {', '.join(map(str, missing))}.")
    invalid = [entity_id for entity_id in branch_ids if str(found[entity_id]["platform"]).casefold() != "foodpanda"]
    if invalid:
        raise ValueError("Every branch mapping must reference a Foodpanda entity.")
    assigned = [
        found[entity_id] for entity_id in branch_ids
        if found[entity_id]["brand_id"] is not None
        and int(found[entity_id]["brand_id"]) != brand_id
    ]
    if assigned:
        labels = ", ".join(
            f"{row['entity_id']} ({row['brand_name']})" for row in assigned
        )
        raise ValueError(f"Branches already assigned to another brand: {labels}.")


async def create_brand(body: BrandCreate) -> Brand:
    pool = await get_pool()
    try:
        async with pool.acquire() as conn:
            async with conn.transaction():
                await _validate_mapping(conn, body.branch_entity_ids)
                brand_id = await conn.fetchval(
                    "INSERT INTO dim_brands (brand_name) VALUES ($1) RETURNING brand_id",
                    body.brand_name,
                )
                await conn.executemany(
                    "INSERT INTO bridge_brand_branches (brand_id, entity_id) VALUES ($1, $2)",
                    [(brand_id, entity_id) for entity_id in body.branch_entity_ids],
                )
    except Exception as exc:
        if exc.__class__.__name__ == "UniqueViolationError":
            raise ValueError("That brand name or branch is already assigned.") from exc
        raise
    brand = await get_brand(int(brand_id))
    if brand is None:
        raise RuntimeError("Brand was created but could not be reloaded.")
    return brand


async def update_brand(brand_id: int, body: BrandUpdate) -> Brand:
    pool = await get_pool()
    try:
        async with pool.acquire() as conn:
            async with conn.transaction():
                if not await conn.fetchval("SELECT EXISTS(SELECT 1 FROM dim_brands WHERE brand_id = $1)", brand_id):
                    raise LookupError("Brand mapping not found.")
                await _validate_mapping(conn, body.branch_entity_ids, brand_id=brand_id)
                await conn.execute(
                    "UPDATE dim_brands SET brand_name = $2, updated_at = NOW() WHERE brand_id = $1",
                    brand_id, body.brand_name,
                )
                await conn.execute("DELETE FROM bridge_brand_branches WHERE brand_id = $1", brand_id)
                await conn.executemany(
                    "INSERT INTO bridge_brand_branches (brand_id, entity_id) VALUES ($1, $2)",
                    [(brand_id, entity_id) for entity_id in body.branch_entity_ids],
                )
    except Exception as exc:
        if exc.__class__.__name__ == "UniqueViolationError":
            raise ValueError("That brand name or branch is already assigned.") from exc
        raise
    brand = await get_brand(brand_id)
    if brand is None:
        raise RuntimeError("Brand was updated but could not be reloaded.")
    return brand


async def delete_brand(brand_id: int) -> bool:
    pool = await get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute("DELETE FROM dim_brands WHERE brand_id = $1", brand_id)
    return result == "DELETE 1"
