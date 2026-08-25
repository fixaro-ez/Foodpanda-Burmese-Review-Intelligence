from __future__ import annotations

from pydantic import BaseModel, Field


class Entity(BaseModel):
    entity_id: int
    entity_name: str
    platform: str
    platform_entity_key: str
    platform_metadata: dict | None = None
    brand_id: int | None = None
    brand_name: str | None = None


class CreateEntity(BaseModel):
    entity_name: str
    platform: str
    platform_entity_key: str
    platform_metadata: dict | None = None


class EntityListResponse(BaseModel):
    entities: list[Entity]
    total: int


class DeleteEntityRequest(BaseModel):
    confirmation: str = Field(min_length=1, max_length=255)


class DeleteEntityResponse(BaseModel):
    entity_id: int
    entity_name: str
    platform_entity_key: str
    deleted_fact_rows: int
    deleted_source_documents: int
    deleted_documents_by_collection: dict[str, int]
    brand_mapping_removed: bool
    history_preserved: bool = True
