"""What MongoDB itself enforces: Decimal128 money, $jsonSchema validation, indexes, migrations."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from bson.decimal128 import Decimal128
from pymongo.errors import WriteError

from books.db import Database
from books.migrations import MIGRATIONS, discover, migrate
from books.migrations.m0001_collections import VALIDATORS
from books.migrations.m0002_indexes import INDEXES
from books.repository import TENANT_COLLECTIONS
from books.seed import SeedConfig, generate, load

pytestmark = pytest.mark.integration

NOW = datetime(2026, 11, 20, tzinfo=UTC)


def valid_payment(**changes: object) -> dict[str, object]:
    return {
        "_id": "PAY-1",
        "client_id": "C-014",
        "bill_id": "BILL-1",
        "supplier_id": "SUP-1",
        "paid_on": NOW,
        "amount": Decimal("100.00"),
        "mode": "neft",
        "reference": "N123",
        "created_at": NOW,
    } | changes


async def test_money_is_stored_as_decimal128(db: Database) -> None:
    await load(db, generate(SeedConfig(clients=SeedConfig().clients[:1])))
    # Read without the books codec, to see the raw BSON types.
    raw = db.client.get_database(db.name)
    bill = await raw.bills.find_one()
    assert bill is not None
    for key in ("taxable_value", "cgst", "sgst", "igst", "total", "amount_paid"):
        assert isinstance(bill[key], Decimal128), key
    assert isinstance(bill["lines"][0]["unit_price"], Decimal128)
    # And with the codec, Decimal comes back exactly.
    typed = await db.bills.find_one({"_id": bill["_id"]})
    assert typed is not None
    assert typed["total"] == bill["total"].to_decimal()
    assert isinstance(typed["total"], Decimal)


async def test_valid_document_is_accepted(db: Database) -> None:
    await db.payments.insert_one(valid_payment())


@pytest.mark.parametrize(
    "bad",
    [
        {"amount": 100.0},  # a double: money must be Decimal128
        {"amount": Decimal("0")},  # payments are positive
        {"client_id": None},  # every per-client document names its client
        {"client_id": "acme"},
        {"mode": "bitcoin"},
        {"paid_on": "2026-11-20"},  # dates are BSON dates, not strings
        {"surprise": True},  # no unknown fields
    ],
)
async def test_validator_rejects_bad_documents(db: Database, bad: dict[str, object]) -> None:
    with pytest.raises(WriteError) as info:
        await db.payments.insert_one(valid_payment(**bad))
    assert info.value.code == 121  # DocumentValidationFailure


async def test_validator_rejects_a_bad_gstin_shape(db: Database) -> None:
    with pytest.raises(WriteError):
        await db.clients.insert_one(
            {
                "_id": "C-001",
                "name": "x",
                "gstin": "NOT-A-GSTIN",
                "uses_purchase_orders": False,
                "created_at": NOW,
            }
        )


async def test_every_collection_has_a_validator(db: Database) -> None:
    infos = {c["name"]: c async for c in await db.list_collections()}
    for name in VALIDATORS:
        options = infos[name]["options"]
        assert "$jsonSchema" in options["validator"], name
        assert options["validationLevel"] == "strict"
        if name in TENANT_COLLECTIONS:
            assert "client_id" in options["validator"]["$jsonSchema"]["required"]


async def test_every_index_starts_with_client_id(db: Database) -> None:
    for name in TENANT_COLLECTIONS:
        indexes = [i async for i in await db[name].list_indexes() if i["name"] != "_id_"]
        assert indexes, name
        for index in indexes:
            assert next(iter(index["key"])) == "client_id", (name, index["name"])
    assert set(INDEXES) == set(TENANT_COLLECTIONS)


async def test_migrations_are_recorded_and_not_rerun(db: Database) -> None:
    # The `db` fixture has already migrated, without any profile.
    recorded = [doc["_id"] async for doc in db[MIGRATIONS].find(sort=[("_id", 1)])]
    assert recorded == [m.version for m in discover() if m.profile is None]
    assert await migrate(db) == []


async def test_migrations_upgrade_an_existing_collection(db: Database) -> None:
    # Re-running 0001 on collections that exist must update validators in place (collMod).
    await db[MIGRATIONS].delete_many({})
    applied = await migrate(db)
    assert [m.version for m in applied] == [m.version for m in discover() if m.profile is None]
