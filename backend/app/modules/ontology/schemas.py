from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

PropertyType = Literal["identifier", "string", "number", "integer", "boolean", "datetime"]
Cardinality = Literal["one_to_one", "one_to_many", "many_to_many"]

_NAME = r"^[A-Za-z][A-Za-z0-9 _-]*$"
_PROP = r"^[a-z][a-z0-9_]*$"


class ConceptProperty(BaseModel):
    name: str = Field(min_length=1, max_length=120, pattern=_PROP)
    type: PropertyType = "string"
    description: str = Field(default="", max_length=500)
    required: bool = False
    is_key: bool = False


def _clean_aliases(v: list[str]) -> list[str]:
    seen: dict[str, str] = {}
    for a in v:
        a = " ".join(a.split())
        if a and a.lower() not in seen:
            seen[a.lower()] = a
    return list(seen.values())


class ConceptBase(BaseModel):
    description: str = Field(default="", max_length=2000)
    aliases: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("aliases")
    @classmethod
    def _aliases(cls, v: list[str]) -> list[str]:
        for a in v:
            if len(a.strip()) > 120:
                raise ValueError("Aliases can be at most 120 characters.")
        return _clean_aliases(v)


class ConceptCreate(ConceptBase):
    name: str = Field(min_length=1, max_length=120, pattern=_NAME)
    properties: list[ConceptProperty] = Field(default_factory=list, max_length=100)
    position_x: float = 0
    position_y: float = 0


class ConceptUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120, pattern=_NAME)
    description: str | None = Field(default=None, max_length=2000)
    aliases: list[str] | None = Field(default=None, max_length=50)
    properties: list[ConceptProperty] | None = Field(default=None, max_length=100)

    @field_validator("aliases")
    @classmethod
    def _aliases(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else _clean_aliases(v)


class MappedField(BaseModel):
    mapping_id: uuid.UUID
    connector_id: uuid.UUID
    connector_name: str
    connector_type: str
    dataset: str
    source_field: str
    property_name: str
    status: str


class ConceptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str
    aliases: list[str]
    properties: list[ConceptProperty]
    position_x: float
    position_y: float
    updated_at: datetime
    mapped_fields: list[MappedField] = []


class RelationshipBase(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    cardinality: Cardinality = "one_to_many"
    description: str = Field(default="", max_length=1000)
    source_property: str | None = Field(default=None, max_length=120)
    target_property: str | None = Field(default=None, max_length=120)


class RelationshipCreate(RelationshipBase):
    source_concept_id: uuid.UUID
    target_concept_id: uuid.UUID


class RelationshipUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    cardinality: Cardinality | None = None
    description: str | None = Field(default=None, max_length=1000)
    source_property: str | None = None
    target_property: str | None = None


class RelationshipOut(RelationshipBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_concept_id: uuid.UUID
    target_concept_id: uuid.UUID


class OntologyOut(BaseModel):
    concepts: list[ConceptOut]
    relationships: list[RelationshipOut]


class NodePosition(BaseModel):
    id: uuid.UUID
    x: float
    y: float


class LayoutUpdate(BaseModel):
    positions: list[NodePosition] = Field(max_length=500)
