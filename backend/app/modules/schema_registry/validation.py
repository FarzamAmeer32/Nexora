"""Turns registered field lists into JSON Schema and validates records against them."""
from __future__ import annotations

from datetime import datetime
import hashlib
import json

from jsonschema import Draft202012Validator, FormatChecker

_JSON_TYPES = {
    "string": {"type": "string"},
    "integer": {"type": "integer"},
    "number": {"type": "number"},
    "boolean": {"type": "boolean"},
    "datetime": {"type": "string", "format": "date-time"},
    "object": {"type": "object"},
    "array": {"type": "array"},
}

_format_checker = FormatChecker(formats=())


@_format_checker.checks("date-time", raises=ValueError)
def _is_datetime(value: object) -> bool:
    if not isinstance(value, str):
        return True
    datetime.fromisoformat(value.replace("Z", "+00:00"))  # accepts dates and date-times
    return True


def build_json_schema(dataset: str, fields: list[dict]) -> dict:
    props: dict[str, dict] = {}
    required: list[str] = []
    for f in fields:
        base = dict(_JSON_TYPES.get(f["type"], {"type": "string"}))
        if f.get("required"):
            required.append(f["name"])
        else:
            base["type"] = [base["type"], "null"]
        props[f["name"]] = base
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": dataset,
        "type": "object",
        "properties": props,
        "required": required,
        "additionalProperties": True,
    }


def fingerprint(fields: list[dict], key_fields: list[str]) -> str:
    canon = sorted((f["name"], f["type"], bool(f.get("required"))) for f in fields)
    return hashlib.sha256(json.dumps([canon, key_fields]).encode()).hexdigest()


def make_validator(json_schema: dict) -> Draft202012Validator:
    return Draft202012Validator(json_schema, format_checker=_format_checker)


def _short(value: object) -> str:
    text = json.dumps(value, default=str)
    return text if len(text) <= 40 else text[:37] + "..."


def validate(validator: Draft202012Validator, payload: dict) -> list[dict]:
    """Return a list of {field, kind, message} problems. Empty means valid."""
    problems: list[dict] = []
    required = set(validator.schema.get("required", []))
    for err in sorted(validator.iter_errors(payload), key=lambda e: list(e.path)):
        field = err.path[0] if err.path else None
        if err.validator == "required":
            missing = err.message.split("'")[1] if "'" in err.message else None
            problems.append({"field": missing, "kind": "missing_required",
                             "message": f"Required field '{missing}' is missing."})
        elif err.validator == "type" and err.instance is None and field in required:
            problems.append({"field": field, "kind": "missing_required",
                             "message": f"Required field '{field}' is empty."})
        elif err.validator == "type":
            expected = err.validator_value if isinstance(err.validator_value, str) else err.validator_value[0]
            problems.append({"field": field, "kind": "wrong_type",
                             "message": f"Field '{field}' should be {expected} but is {_short(err.instance)}."})
        elif err.validator == "format":
            problems.append({"field": field, "kind": "wrong_type",
                             "message": f"Field '{field}' is not a valid date or date-time: {_short(err.instance)}."})
        else:
            problems.append({"field": field, "kind": "invalid", "message": err.message})
    return problems
