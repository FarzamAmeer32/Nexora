from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel, Field

FieldType = Literal["string", "integer", "number", "boolean", "datetime", "object", "array"]


class SchemaField(BaseModel):
    name: str
    type: str
    required: bool
    nullable: bool = True
    observed_types: list[str] = []
    presence: float | None = None


class FieldMappingRef(BaseModel):
    mapping_id: uuid.UUID
    concept_name: str
    property_name: str
    status: str


class SchemaFieldOut(SchemaField):
    mapping: FieldMappingRef | None = None


class RecordStats(BaseModel):
    total: int = 0
    valid: int = 0
    invalid: int = 0
    normalized: int = 0
    incomplete: int = 0


class SchemaSummary(BaseModel):
    id: uuid.UUID
    connector_id: uuid.UUID
    connector_name: str
    connector_type: str
    dataset: str
    kind: str
    version: int
    origin: str
    field_count: int
    key_fields: list[str]
    created_at: datetime
    created_by: str
    concept_name: str | None
    stats: RecordStats
    mappings: dict[str, int]


class SchemaVersionOut(BaseModel):
    id: uuid.UUID
    version: int
    origin: str
    is_active: bool
    field_count: int
    created_at: datetime
    created_by: str


class SchemaDetail(SchemaSummary):
    fields: list[SchemaFieldOut]
    json_schema: dict
    versions: list[SchemaVersionOut]


class FieldEdit(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    type: FieldType
    required: bool


class SchemaEdit(BaseModel):
    fields: list[FieldEdit] = Field(min_length=1, max_length=500)


class ValidateBody(BaseModel):
    record: dict


class ValidationIssue(BaseModel):
    field: str | None
    kind: str
    message: str


class ValidateOut(BaseModel):
    valid: bool
    errors: list[ValidationIssue]


class RecordOut(BaseModel):
    id: uuid.UUID
    dataset: str
    source_key: str
    schema_version: int | None
    payload: dict
    validation_status: str
    validation_errors: list[ValidationIssue]
    normalization_status: str
    normalized: dict | None
    normalization_issues: list[dict]
    synced_at: datetime


class RecordPage(BaseModel):
    items: list[RecordOut]
    total: int
    limit: int
    offset: int
