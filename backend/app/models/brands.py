from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class BranchSummary(BaseModel):
    entity_id: int
    entity_name: str
    platform: str = "foodpanda"
    platform_entity_key: str


class Brand(BaseModel):
    brand_id: int
    brand_name: str
    branches: list[BranchSummary]


class BrandListResponse(BaseModel):
    brands: list[Brand]
    total: int


class BrandWrite(BaseModel):
    brand_name: str = Field(min_length=1, max_length=255)
    branch_entity_ids: list[int] = Field(min_length=1)

    @field_validator("brand_name")
    @classmethod
    def normalize_brand_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Brand name is required.")
        return value

    @field_validator("branch_entity_ids")
    @classmethod
    def unique_branch_entities(cls, value: list[int]) -> list[int]:
        if any(entity_id <= 0 for entity_id in value):
            raise ValueError("Branch entity IDs must be positive integers.")
        if len(value) != len(set(value)):
            raise ValueError("Duplicate branch entity IDs are not allowed.")
        return value


class BrandCreate(BrandWrite):
    pass


class BrandUpdate(BrandWrite):
    pass
