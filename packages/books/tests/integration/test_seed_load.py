"""The seed script against a real database: repeatable, and queryable the way later topics will."""

from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from books.db import Database
from books.migrations import MIGRATIONS, migrate
from books.repository import CLIENTS, TENANT_COLLECTIONS
from books.seed import CaseKind, SeedConfig, generate, load, seed_database

pytestmark = pytest.mark.integration


def snapshot(db: Database) -> dict[str, list[dict[str, Any]]]:
    return {name: list(db[name].find(sort=[("_id", 1)])) for name in (CLIENTS, *TENANT_COLLECTIONS)}


def test_seeding_twice_gives_the_same_database(db: Database) -> None:
    first = seed_database(db)
    once = snapshot(db)
    second = seed_database(db)
    assert first == second
    assert snapshot(db) == once
    assert len(once[CLIENTS]) == len(SeedConfig().clients)


def test_seed_change_unit_runs_once_under_the_seed_profile(db: Database) -> None:
    # The `db` fixture migrated without profiles: the schema is there, the books are not.
    assert db[CLIENTS].count_documents({}) == 0
    applied = migrate(db, {"seed"})
    assert [m.profile for m in applied] == ["seed"]
    seeded = snapshot(db)
    assert len(seeded[CLIENTS]) == len(SeedConfig().clients)
    assert db[MIGRATIONS].count_documents({"_id": applied[0].version}) == 1
    assert migrate(db, {"seed"}) == []
    assert snapshot(db) == seeded


def test_seed_leaves_other_clients_alone(db: Database, client: FlaskClient) -> None:
    response = client.post(
        "/clients",
        json={"id": "C-001", "name": "Not seeded", "gstin": "27AAPFU0939F1ZV"},
    )
    assert response.status_code == 201
    seed_database(db)
    assert (client.get("/clients/C-001")).status_code == 200


def test_unpaid_bills_for_c014(db: Database, client: FlaskClient) -> None:
    seed_database(db)
    response = client.get("/clients/C-014/bills", query_string={"status": "unpaid"})
    assert response.status_code == 200
    bills = response.get_json()
    assert bills
    assert {b["status"] for b in bills} == {"unpaid"}
    assert {b["client_id"] for b in bills} == {"C-014"}


def test_overdue_msme_cases_show_up_as_overdue(db: Database, client: FlaskClient) -> None:
    seeds = generate()
    load(db, seeds)
    as_of = SeedConfig().as_of.isoformat()
    for seed in seeds:
        response = client.get(
            f"/clients/{seed.client.id}/bills",
            query_string={"overdue": "true", "as_of": as_of, "limit": 500},
        )
        overdue = {b["id"] for b in response.get_json()}
        planted = {c.bill_id for c in seed.cases if c.kind == CaseKind.OVERDUE_MSME}
        assert planted <= overdue


def test_answer_key_is_stored_but_not_served(db: Database, app: Flask) -> None:
    seed_database(db)
    assert db.seed_cases.count_documents({"client_id": "C-014"}) >= len(CaseKind)
    rules = [rule.rule for rule in app.url_map.iter_rules()]
    assert not any("seed" in rule or "case" in rule for rule in rules)
