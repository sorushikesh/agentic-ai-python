"""One client can never read or change another client's data through the API.

The books are loaded with every seeded client. Then, for every per-client resource, each
of client A's IDs is tried under client B's URL, for reading, changing and deleting, and
as a reference inside B's new records. Every attempt must fail as if the ID did not exist,
and A's data must be unchanged afterwards.
"""

from typing import Any

import httpx
import pytest

from books.db import Database
from books.repository import ClientBooks, TenantCollection
from books.seed import ClientBooksSeed, generate, load

pytestmark = pytest.mark.integration

RESOURCES = {
    # URL segment: the seed attribute holding that resource's records
    "suppliers": "suppliers",
    "ledger-heads": "ledger_heads",
    "purchase-orders": "purchase_orders",
    "bills": "bills",
    "payments": "payments",
    "supplier-filings": "filings",
}


@pytest.fixture
async def seeds(db: Database) -> list[ClientBooksSeed]:
    seeds = generate()
    await load(db, seeds)
    return seeds


def ids_of(seed: ClientBooksSeed, attribute: str) -> list[str]:
    records: list[Any] = getattr(seed, attribute)
    return [record.id for record in records]


async def list_all(api: httpx.AsyncClient, client_id: str, segment: str) -> list[dict[str, Any]]:
    response = await api.get(f"/clients/{client_id}/{segment}", params={"limit": 500})
    assert response.status_code == 200
    items: list[dict[str, Any]] = response.json()
    return items


async def test_lists_show_only_the_clients_own_records(
    api: httpx.AsyncClient, seeds: list[ClientBooksSeed]
) -> None:
    for seed in seeds:
        for segment, attribute in RESOURCES.items():
            items = await list_all(api, seed.client.id, segment)
            assert {item["client_id"] for item in items} <= {seed.client.id}
            assert sorted(item["id"] for item in items) == sorted(ids_of(seed, attribute))


async def test_another_clients_ids_are_not_found(
    api: httpx.AsyncClient, seeds: list[ClientBooksSeed]
) -> None:
    for owner in seeds:
        for intruder in seeds:
            if intruder is owner:
                continue
            for segment, attribute in RESOURCES.items():
                for entity_id in ids_of(owner, attribute)[:3]:
                    url = f"/clients/{intruder.client.id}/{segment}/{entity_id}"
                    assert (await api.get(url)).status_code == 404, url


async def test_another_clients_records_cannot_be_changed_or_deleted(
    api: httpx.AsyncClient, seeds: list[ClientBooksSeed]
) -> None:
    owner, intruder = seeds[0], seeds[1]
    before = {s: await list_all(api, owner.client.id, s) for s in RESOURCES}
    patches = {
        "suppliers": {
            "bank": {"holder_name": "Mallory", "account_number": "999999999", "ifsc": "HDFC0000001"}
        },
        "ledger-heads": {"name": "hijacked"},
        "purchase-orders": {"status": "cancelled"},
        "bills": {"status": "cancelled"},
    }
    for segment, attribute in RESOURCES.items():
        for entity_id in ids_of(owner, attribute)[:3]:
            url = f"/clients/{intruder.client.id}/{segment}/{entity_id}"
            if segment in patches:
                assert (await api.patch(url, json=patches[segment])).status_code == 404
            if segment != "supplier-filings":
                assert (await api.delete(url)).status_code == 404
    # Deleting a period of filings under the intruder leaves the owner's alone.
    await api.delete(
        f"/clients/{intruder.client.id}/supplier-filings", params={"period": "2026-11"}
    )
    after = {s: await list_all(api, owner.client.id, s) for s in RESOURCES}
    assert after == before


async def test_another_clients_ids_cannot_be_referenced(
    api: httpx.AsyncClient, seeds: list[ClientBooksSeed]
) -> None:
    owner = next(s for s in seeds if s.client.uses_purchase_orders and s.purchase_orders)
    intruder = next(s for s in seeds if s is not owner and s.client.uses_purchase_orders)
    base = f"/clients/{intruder.client.id}"
    line = {
        "description": "x",
        "hsn_sac": "7214",
        "ledger_head_code": intruder.ledger_heads[0].code,
        "quantity": "1",
        "unit_price": "1.00",
        "gst_rate": "18",
    }
    bill = {"bill_number": "X-1", "bill_date": "2026-11-01", "lines": [line]}

    # Owner's supplier on an intruder's bill.
    response = await api.post(f"{base}/bills", json=bill | {"supplier_id": owner.suppliers[0].id})
    assert response.status_code == 422
    # Owner's purchase order on an intruder's bill.
    order = owner.purchase_orders[0]
    response = await api.post(
        f"{base}/bills",
        json=bill | {"supplier_id": intruder.suppliers[0].id, "purchase_order_id": order.id},
    )
    assert response.status_code == 422
    # Owner's supplier on an intruder's purchase order.
    response = await api.post(
        f"{base}/purchase-orders",
        json={
            "po_number": "PO-X",
            "supplier_id": owner.suppliers[0].id,
            "order_date": "2026-11-01",
            "lines": [order.lines[0].model_dump(mode="json")],
        },
    )
    assert response.status_code == 422
    # A payment by the intruder against the owner's bill.
    unpaid = next(b for b in owner.bills if b.status == "unpaid")
    response = await api.post(
        f"{base}/payments",
        json={
            "bill_id": unpaid.id,
            "paid_on": "2026-11-30",
            "amount": "1.00",
            "mode": "upi",
            "reference": "U1",
        },
    )
    assert response.status_code == 422
    owner_bill = await api.get(f"/clients/{owner.client.id}/bills/{unpaid.id}")
    assert owner_bill.json()["amount_paid"] == "0.00"


async def test_filters_cannot_widen_the_scope(
    api: httpx.AsyncClient, seeds: list[ClientBooksSeed]
) -> None:
    owner, intruder = seeds[0], seeds[1]
    supplier = owner.suppliers[0]
    for url in (
        f"/clients/{intruder.client.id}/bills?supplier_id={supplier.id}",
        f"/clients/{intruder.client.id}/suppliers?gstin={supplier.gstin}",
        f"/clients/{intruder.client.id}/payments?supplier_id={supplier.id}",
    ):
        response = await api.get(url)
        assert response.status_code == 200
        assert response.json() == [], url


async def test_repository_always_applies_the_client(
    db: Database, seeds: list[ClientBooksSeed]
) -> None:
    owner, intruder = seeds[0], seeds[1]
    bills = ClientBooks(db, intruder.client.id).bills
    # A query naming another client, directly or inside $or, still sees only the intruder's.
    for query in ({"client_id": owner.client.id}, {"$or": [{"client_id": owner.client.id}]}):
        assert await bills.find(query) == []
    with pytest.raises(ValueError, match="belongs to"):
        await bills.insert({"client_id": owner.client.id, "_id": "BILL-x"})
    with pytest.raises(ValueError, match="client_id cannot be changed"):
        await bills.update(intruder.bills[0].id, {"$set": {"client_id": owner.client.id}})
    with pytest.raises(ValueError, match="not a per-client collection"):
        TenantCollection(db, "clients", owner.client.id)
