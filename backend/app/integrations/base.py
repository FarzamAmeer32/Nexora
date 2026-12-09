"""Connector adapter contract.

An adapter is a read-only client for one external system. It can test the
connection, discover datasets (tables, collections, endpoints) with their
fields, and fetch records. Adapters never write to the source system and
never accept free-form queries: callers can only name a discovered dataset.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal
import time as _time
import uuid
from typing import Any, Protocol

# Field types understood by the schema registry. They map onto JSON Schema types.
FIELD_TYPES = ("string", "integer", "number", "boolean", "datetime", "object", "array", "null")


class ConnectorError(Exception):
    """A failure that is safe to show to users. Never include credentials in the message."""

    def __init__(self, message: str, *, kind: str = "error"):
        super().__init__(message)
        self.message = message
        self.kind = kind  # auth | unreachable | timeout | not_found | invalid_config | source_error


@dataclass
class FieldInfo:
    name: str
    type: str
    required: bool = False
    nullable: bool = True
    observed_types: list[str] = field(default_factory=list)
    presence: float | None = None  # share of sampled records that contain the field (document sources)

    def as_dict(self) -> dict:
        return {
            "name": self.name, "type": self.type, "required": self.required, "nullable": self.nullable,
            "observed_types": self.observed_types, "presence": self.presence,
        }


@dataclass
class DatasetInfo:
    name: str
    kind: str  # table | collection | endpoint
    fields: list[FieldInfo]
    key_fields: list[str] = field(default_factory=list)
    record_count: int | None = None


@dataclass
class TestResult:
    ok: bool
    message: str
    latency_ms: int
    details: dict = field(default_factory=dict)


class Adapter(Protocol):
    def test_connection(self) -> TestResult: ...

    def discover(self) -> list[DatasetInfo]: ...

    def fetch_records(self, dataset: str, limit: int) -> list[dict]: ...


class Timer:
    def __enter__(self):
        self._start = _time.perf_counter()
        return self

    def __exit__(self, *exc):
        self.ms = int((_time.perf_counter() - self._start) * 1000)


def to_jsonable(value: Any) -> Any:
    """Convert driver values (Decimal, datetime, ObjectId, bytes...) into JSON-safe values."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() and abs(value) < 2**53 else float(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"<{len(bytes(value))} bytes>"
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_jsonable(v) for v in value]
    return str(value)  # ObjectId, Decimal128 and other driver types


def json_type_of(value: Any) -> str:
    """The registry type of a raw (already JSON-safe) value."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "datetime" if _looks_like_datetime(value) else "string"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        return "array"
    return "string"


def _looks_like_datetime(value: str) -> bool:
    if len(value) < 10 or value[4] != "-" or value[7] != "-":
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def infer_fields(records: Iterable[dict], *, require_threshold: float = 1.0) -> list[FieldInfo]:
    """Infer fields from sample documents (used for MongoDB and REST sources).

    A field is marked required when it is present and non-null in at least
    `require_threshold` of the sampled records. The dominant non-null type wins;
    integer and number together become number.
    """
    rows = list(records)
    total = len(rows)
    seen: dict[str, dict[str, int]] = {}
    present: dict[str, int] = {}
    order: list[str] = []
    for row in rows:
        for key, value in row.items():
            if key not in seen:
                seen[key] = {}
                present[key] = 0
                order.append(key)
            t = json_type_of(value)
            seen[key][t] = seen[key].get(t, 0) + 1
            if value is not None:
                present[key] += 1
    fields: list[FieldInfo] = []
    for key in order:
        counts = seen[key]
        non_null = {t: c for t, c in counts.items() if t != "null"}
        if "integer" in non_null and "number" in non_null:
            # Mixed whole and decimal numbers are one numeric field.
            non_null["number"] += non_null.pop("integer")
        if not non_null:
            ftype = "string"
        else:
            # The dominant type wins; on a tie, prefer the stricter numeric types over text.
            rank = {"number": 3, "integer": 3, "datetime": 2, "boolean": 2, "object": 1, "array": 1, "string": 0}
            ftype = max(non_null.items(), key=lambda kv: (kv[1], rank.get(kv[0], 0)))[0]
        presence = present[key] / total if total else 0.0
        fields.append(FieldInfo(
            name=key, type=ftype, required=total > 0 and presence >= require_threshold,
            nullable="null" in counts, observed_types=sorted(counts), presence=round(presence, 3),
        ))
    return fields
