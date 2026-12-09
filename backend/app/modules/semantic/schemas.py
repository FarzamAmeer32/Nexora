from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel, Field


class MappingOut(BaseModel):
    id: uuid.UUID
    connector_id: uuid.UUID
    connector_name: str
    connector_type: str
    dataset: str
    source_field: str
    source_type: str | None
    field_in_current_schema: bool
    concept_id: uuid.UUID
    concept_name: str
    property_name: str
    status: Literal["suggested", "approved", "rejected"]
    confidence: float | None
    rationale: str
    suggested_by: str
    reviewed_by: str | None
    reviewed_at: datetime | None
    review_note: str | None
    sample_values: list = []
    created_at: datetime


class MappingCreate(BaseModel):
    connector_id: uuid.UUID
    dataset: str = Field(min_length=1, max_length=200)
    source_field: str = Field(min_length=1, max_length=200)
    concept_id: uuid.UUID
    property_name: str = Field(min_length=1, max_length=120)


class MappingEdit(BaseModel):
    concept_id: uuid.UUID
    property_name: str = Field(min_length=1, max_length=120)


class ReviewBody(BaseModel):
    note: str | None = Field(default=None, max_length=1000)


class SuggestBody(BaseModel):
    connector_id: uuid.UUID | None = None


class SuggestOut(BaseModel):
    created: int


class EntityOut(BaseModel):
    record_id: uuid.UUID
    concept: str
    properties: dict
    lineage: dict
    source: dict
    status: str
    issues: list[dict]


class EntityPage(BaseModel):
    concept: str
    items: list[EntityOut]
    total: int
    limit: int
    offset: int
