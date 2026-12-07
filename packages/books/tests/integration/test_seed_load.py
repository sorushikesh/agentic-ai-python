"""The seed script against a real database: repeatable, and queryable the way later topics will."""

from typing import Any

import httpx
import pytest

from books.db import Database
from books.migrations import MIGRATIONS, migrate
from books.repository import CLIENTS, TENANT_COLLECTIONS
from books.seed import CaseKind, SeedConfig, generate, load, seed_database

pytestmark = pytest.mark.integration


async def snapshot(db: Database) -> dict[str, list[dict[str, Any]]]:
    return {
        name: [doc async for doc in db[name].find(sort=[("_id", 1)])]
        for name in (CLIENTS, *TENANT_COLLECTIONS)
    }


async def test_seeding_twice_gives_the_same_database(db: Database) -> None:
    first = await seed_database(db)
    once = await snapshot(db)
    second = await seed_database(db)
    assert first == second
    assert await snapshot(db) == once
    assert len(once[CLIENTS]) == len(SeedConfig().clients)


async def test_seed_change_unit_runs_once_under_the_seed_profile(db: Database) -> None:
    # The `db` fixture migrated without profiles: the schema is there, the books are not.
    assert await db[CLIENTS].count_documents({}) == 0
    applied = await migrate(db, {"seed"})
    assert [m.profile for m in applied] == ["seed"]
    seeded = await snapshot(db)
    assert len(seeded[CLIENTS]) == len(SeedConfig().clients)
    assert await db[MIGRATIONS].count_documents({"_id": applied[0].version}) == 1
    assert await migrate(db, {"seed"}) == []
    assert await snapshot(db) == seeded


async def test_seed_leaves_other_clients_alone(db: Database, api: httpx.AsyncClient) -> None:
    response = await api.post(
        "/clients",
        json={"id": "C-001", "name": "Not seeded", "gstin": "27AAPFU0939F1ZV"},
    )
    assert response.status_code == 201
    await seed_database(db)
    assert (await api.get("/clients/C-001")).status_code == 200


async def test_unpaid_bills_for_c014(db: Database, api: httpx.AsyncClient) -> None:
    await seed_database(db)
    response = await api.get("/clients/C-014/bills", params={"status": "unpaid"})
    assert response.status_code == 200
    bills = response.json()
    assert bills
    assert {b["status"] for b in bills} == {"unpaid"}
    assert {b["client_id"] for b in bills} == {"C-014"}


async def test_overdue_msme_cases_show_up_as_overdue(db: Database, api: httpx.AsyncClient) -> None:
    seeds = generate()
    await load(db, seeds)
    as_of = SeedConfig().as_of.isoformat()
    for seed in seeds:
        response = await api.get(
            f"/clients/{seed.client.id}/bills",
            params={"overdue": "true", "as_of": as_of, "limit": 500},
        )
        overdue = {b["id"] for b in response.json()}
        planted = {c.bill_id for c in seed.cases if c.kind == CaseKind.OVERDUE_MSME}
        assert planted <= overdue


async def test_answer_key_is_stored_but_not_served(db: Database, api: httpx.AsyncClient) -> None:
    await seed_database(db)
    assert await db.seed_cases.count_documents({"client_id": "C-014"}) >= len(CaseKind)
    spec = (await api.get("/openapi.json")).json()
    assert not any("seed" in path or "case" in path for path in spec["paths"])
