"""Semantic normalization: source record + approved mappings -> canonical entity.

The output keeps the source identity (connector, dataset, source key) and which
source field fed each property, so every canonical value can be traced back.
Values are converted to the property type with strict rules; anything that does
not convert cleanly is reported as an issue rather than guessed.
"""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
import re

_NUMBER = re.compile(r"^-?\d{1,3}(,\d{3})+(\.\d+)?$|^-?\d+(\.\d+)?$")


class ConversionError(ValueError):
    pass


def convert(value, ptype: str):
    if value is None:
        return None
    if ptype == "identifier":
        if isinstance(value, (dict, list, bool)):
            raise ConversionError("is not an identifier")
        text = str(value).strip()
        if not text:
            return None
        # Identifiers compare case-insensitively across systems: 'c-1008 ' and 'C-1008' are the same id.
        return text.upper()
    if ptype == "string":
        if isinstance(value, (dict, list)):
            raise ConversionError("is not text")
        return str(value).strip()
    if ptype in ("number", "integer"):
        if isinstance(value, bool):
            raise ConversionError("is a boolean, not a number")
        if isinstance(value, (int, float)):
            num = Decimal(str(value))
        elif isinstance(value, str) and _NUMBER.match(value.strip()):
            num = Decimal(value.strip().replace(",", ""))
        else:
            raise ConversionError(f"'{value}' is not a number")
        if ptype == "integer":
            if num != num.to_integral_value():
                raise ConversionError(f"'{value}' is not a whole number")
            return int(num)
        try:
            return int(num) if num == num.to_integral_value() else float(num)
        except (InvalidOperation, OverflowError):
            raise ConversionError(f"'{value}' is not a number") from None
    if ptype == "boolean":
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in {"true", "yes", "1"}:
            return True
        if isinstance(value, str) and value.strip().lower() in {"false", "no", "0"}:
            return False
        raise ConversionError(f"'{value}' is not true or false")
    if ptype == "datetime":
        if not isinstance(value, str):
            raise ConversionError("is not a date")
        try:
            dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            raise ConversionError(f"'{value}' is not an ISO date") from None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC).isoformat()
    return value


def normalize(payload: dict, *, concept: dict, mappings: list[dict], source: dict) -> tuple[dict, list[dict], bool]:
    """Return (normalized entity, issues, complete).

    concept:  {"name": ..., "properties": [{"name", "type", "required"}]}
    mappings: approved mappings [{"source_field", "property_name"}] for this dataset
    source:   {"connector_id", "connector_name", "connector_type", "dataset", "source_key"}
    """
    props_by_name = {p["name"]: p for p in concept["properties"]}
    values: dict = {}
    lineage: dict = {}
    issues: list[dict] = []
    for m in mappings:
        prop = props_by_name.get(m["property_name"])
        if prop is None:
            issues.append({"property": m["property_name"], "message": "Mapped property no longer exists on the concept."})
            continue
        raw = payload.get(m["source_field"])
        try:
            values[prop["name"]] = convert(raw, prop["type"])
        except ConversionError as exc:
            values[prop["name"]] = None
            issues.append({"property": prop["name"], "source_field": m["source_field"],
                           "message": f"Value of '{m['source_field']}' {exc}."})
        lineage[prop["name"]] = m["source_field"]
    for prop in concept["properties"]:
        if prop.get("required") and values.get(prop["name"]) is None:
            if not any(i.get("property") == prop["name"] for i in issues):
                why = "is not mapped" if prop["name"] not in lineage else f"is empty in '{lineage[prop['name']]}'"
                issues.append({"property": prop["name"], "message": f"Required property '{prop['name']}' {why}."})
    entity = {"concept": concept["name"], "properties": values, "lineage": lineage, "source": source}
    return entity, issues, not issues
