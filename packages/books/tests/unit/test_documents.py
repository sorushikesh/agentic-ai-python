"""Documents as they go to MongoDB, checked without a server.

Each seeded record is encoded to BSON with the books' codecs, decoded again, and compared
with the original. It is also checked against its collection's $jsonSchema validator
from migration 0001, with a small checker for the keywords those validators use. This
catches drift between the Pydantic models and the validators before any integration test
runs. The real validator is exercised in tests/integration/test_storage.py.
"""

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import bson
import pytest
from bson.decimal128 import Decimal128
from pydantic import BaseModel

from books.db import CODEC_OPTIONS
from books.migrations.m0001_collections import VALIDATORS
from books.models import (
    Bill,
    Client,
    LedgerHead,
    Payment,
    PurchaseOrder,
    Supplier,
    SupplierFiling,
)
from books.repository import from_document, to_document
from books.seed import ClientBooksSeed, SeedCase, generate

BSON_TYPES: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "decimal": (Decimal128,),
    "date": (datetime,),
    "bool": (bool,),
    "int": (int,),
    "object": (dict,),
    "array": (list,),
    "null": (type(None),),
}


def schema_errors(value: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    """Check `value` (raw BSON-decoded) against the $jsonSchema subset the validators use."""
    errors: list[str] = []
    if "bsonType" in schema:
        allowed = (
            schema["bsonType"] if isinstance(schema["bsonType"], list) else [schema["bsonType"]]
        )
        types = tuple(t for name in allowed for t in BSON_TYPES[name])
        is_bool_as_int = isinstance(value, bool) and bool not in types
        if not isinstance(value, types) or is_bool_as_int:
            return [f"{path}: {type(value).__name__} is not {allowed}"]
    if value is None:
        return errors
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} not in enum")
    if "pattern" in schema and not re.search(schema["pattern"], value):
        errors.append(f"{path}: {value!r} does not match {schema['pattern']}")
    if "minimum" in schema:
        number = value.to_decimal() if isinstance(value, Decimal128) else value
        if number < schema["minimum"] or (schema.get("exclusiveMinimum") and number == 0):
            errors.append(f"{path}: {number} below minimum")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        errors += [f"{path}: missing {k}" for k in schema.get("required", []) if k not in value]
        if schema.get("additionalProperties") is False:
            errors += [f"{path}: unexpected {k}" for k in value if k not in props]
        for key, sub in props.items():
            if key in value:
                errors += schema_errors(value[key], sub, f"{path}.{key}")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errors.append(f"{path}: fewer than {schema['minItems']} items")
        for index, item in enumerate(value):
            errors += schema_errors(item, schema.get("items", {}), f"{path}[{index}]")
    return errors


def round_trip(fields: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Encode as the books do; return the raw decoded document and the codec-decoded one."""
    data = bson.encode(to_document(fields), codec_options=CODEC_OPTIONS)
    return bson.decode(data), bson.decode(data, codec_options=CODEC_OPTIONS)


@pytest.fixture(scope="module")
def seed() -> ClientBooksSeed:
    return generate()[3]


def records(seed: ClientBooksSeed) -> list[tuple[str, BaseModel]]:
    groups: list[tuple[str, list[Any]]] = [
        ("clients", [seed.client]),
        ("ledger_heads", seed.ledger_heads),
        ("suppliers", seed.suppliers),
        ("purchase_orders", seed.purchase_orders),
        ("bills", seed.bills),
        ("payments", seed.payments),
        ("supplier_filings", seed.filings),
        ("seed_cases", seed.cases),
    ]
    return [(name, record) for name, group in groups for record in group]


MODELS: dict[str, type[BaseModel]] = {
    "clients": Client,
    "ledger_heads": LedgerHead,
    "suppliers": Supplier,
    "purchase_orders": PurchaseOrder,
    "bills": Bill,
    "payments": Payment,
    "supplier_filings": SupplierFiling,
    "seed_cases": SeedCase,
}


def test_every_record_round_trips_through_bson(seed: ClientBooksSeed) -> None:
    for collection, record in records(seed):
        _, typed = round_trip(record.model_dump())
        assert MODELS[collection].model_validate(from_document(typed)) == record


def test_every_record_satisfies_its_validator(seed: ClientBooksSeed) -> None:
    for collection, record in records(seed):
        raw, _ = round_trip(record.model_dump())
        schema = VALIDATORS[collection]["$jsonSchema"]
        assert schema_errors(raw, schema) == [], (collection, record)


def test_money_is_decimal128_and_dates_are_bson_dates(seed: ClientBooksSeed) -> None:
    raw, typed = round_trip(seed.bills[0].model_dump())
    assert isinstance(raw["total"], Decimal128)
    assert isinstance(raw["lines"][0]["unit_price"], Decimal128)
    assert isinstance(raw["bill_date"], datetime)
    assert isinstance(typed["total"], Decimal)
    assert typed["total"] == seed.bills[0].total
    assert typed["created_at"].tzinfo is not None


def test_a_float_fails_the_validator() -> None:
    schema = VALIDATORS["payments"]["$jsonSchema"]["properties"]["amount"]
    assert schema_errors(100.0, schema)
    assert not schema_errors(Decimal128("100.00"), schema)


def test_query_values_use_the_codecs_too() -> None:
    raw = bson.decode(
        bson.encode(
            {"due_date": {"$lt": date(2026, 12, 1)}, "amount_paid": Decimal("0.00")},
            codec_options=CODEC_OPTIONS,
        )
    )
    assert raw["due_date"]["$lt"].date() == date(2026, 12, 1)
    assert raw["amount_paid"] == Decimal128("0.00")
