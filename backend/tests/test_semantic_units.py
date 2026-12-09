"""Unit tests: field inference, JSON Schema validation, normalization and mapping suggestions."""
from app.integrations.base import infer_fields, to_jsonable
from app.modules.ontology.service import DEFAULT_ONTOLOGY
from app.modules.schema_registry.validation import build_json_schema, fingerprint, make_validator, validate
from app.modules.semantic.normalizer import ConversionError, convert, normalize
from app.modules.semantic.suggester import ConceptView, suggest_for_dataset
from decimal import Decimal
import datetime as dt
import pytest


def test_infer_fields_presence_and_types():
    rows = [{"a": 1, "b": "x", "c": "2026-01-01"}, {"a": 2.5, "b": None, "c": "2026-02-01"}, {"a": 3}]
    f = {x.name: x for x in infer_fields(rows, require_threshold=0.9)}
    assert f["a"].type == "number" and f["a"].required
    assert f["b"].type == "string" and not f["b"].required and f["b"].nullable
    assert f["c"].type == "datetime" and f["c"].presence == pytest.approx(0.667, 0.01)


def test_to_jsonable():
    out = to_jsonable({"d": Decimal("10.00"), "f": Decimal("1.5"), "t": dt.datetime(2026, 1, 1), "b": b"xx"})
    assert out == {"d": 10, "f": 1.5, "t": "2026-01-01T00:00:00", "b": "<2 bytes>"}


def test_validation_kinds():
    fields = [{"name": "id", "type": "string", "required": True}, {"name": "amount", "type": "number", "required": True},
              {"name": "when", "type": "datetime", "required": False}]
    v = make_validator(build_json_schema("t", fields))
    assert validate(v, {"id": "1", "amount": 5, "when": None}) == []
    kinds = {(p["field"], p["kind"]) for p in validate(v, {"amount": "x", "when": "soon"})}
    assert kinds == {("id", "missing_required"), ("amount", "wrong_type"), ("when", "wrong_type")}
    assert validate(v, {"id": "1", "amount": None})[0]["kind"] == "missing_required"


def test_fingerprint_ignores_field_order():
    a = [{"name": "x", "type": "string"}, {"name": "y", "type": "integer"}]
    assert fingerprint(a, ["x"]) == fingerprint(list(reversed(a)), ["x"])
    assert fingerprint(a, ["x"]) != fingerprint([{**a[0], "required": True}, a[1]], ["x"])


@pytest.mark.parametrize("value,ptype,expected", [
    (" c-1008 ", "identifier", "C-1008"), (1001, "identifier", "1001"), ("1,200.50", "number", 1200.5),
    (60000, "number", 60000), ("42", "integer", 42), ("yes", "boolean", True),
    ("2026-01-10", "datetime", "2026-01-10T00:00:00+00:00"), (None, "number", None),
])
def test_convert(value, ptype, expected):
    assert convert(value, ptype) == expected


@pytest.mark.parametrize("value,ptype", [("pending", "number"), ("Rs. 100", "number"), (True, "number"),
                                         ("1.5", "integer"), ("someday", "datetime"), ({"a": 1}, "identifier")])
def test_convert_rejects(value, ptype):
    with pytest.raises(ConversionError):
        convert(value, ptype)


def test_normalize_keeps_lineage_and_reports_issues():
    concept = {"name": "Order", "properties": [{"name": "order_id", "type": "identifier", "required": True},
                                               {"name": "amount", "type": "number", "required": True}]}
    entity, issues, ok = normalize({"no": "po-1", "total": "abc"}, concept=concept,
                                   mappings=[{"source_field": "no", "property_name": "order_id"},
                                             {"source_field": "total", "property_name": "amount"}],
                                   source={"dataset": "purchases"})
    assert not ok and entity["properties"]["order_id"] == "PO-1" and entity["properties"]["amount"] is None
    assert entity["lineage"] == {"order_id": "no", "amount": "total"}
    assert "abc" in issues[0]["message"]


def _views():
    return [ConceptView(id=c["name"], name=c["name"], aliases=c["aliases"], properties=c["properties"])
            for c in DEFAULT_ONTOLOGY["concepts"]]


def test_suggestions_for_demo_sources():
    views = _views()
    target, why, s = suggest_for_dataset("purchases", [{"name": n} for n in
                                         ["_id", "order_no", "client_ref", "total_amount", "order_date"]], ["_id"], views)
    assert target.name == "Order" and "Purchase" in why
    assert {x.source_field: x.property_name for x in s} == {
        "order_no": "order_id", "client_ref": "customer_id", "total_amount": "amount", "order_date": "ordered_at"}
    target, _, s = suggest_for_dataset("invoices", [{"name": "accountHolderId"}, {"name": "dueDate"}], [], views)
    assert target.name == "Invoice"
    assert {x.source_field: x.property_name for x in s} == {"accountHolderId": "customer_id", "dueDate": "due_date"}


def test_no_suggestion_for_unknown_dataset():
    assert suggest_for_dataset("shipments", [{"name": "id"}], [], _views()) == (None, None, [])
