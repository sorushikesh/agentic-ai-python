"""Write generated books into MongoDB, replacing whatever the seeded clients had before.

Running the seed twice leaves the database exactly as running it once: each seeded client
is wiped (its client record and every per-client collection) and written again from the
same deterministic data. Clients the seed does not know about are left alone.
"""

from dataclasses import dataclass

from books.db import Database
from books.repository import ClientBooks, Clients
from books.seed.generate import ClientBooksSeed, SeedConfig, generate


@dataclass(frozen=True, slots=True)
class SeedSummary:
    client_id: str
    suppliers: int
    purchase_orders: int
    bills: int
    payments: int
    filings: int
    cases: int


async def load(db: Database, seeds: list[ClientBooksSeed]) -> list[SeedSummary]:
    clients = Clients(db)
    summaries: list[SeedSummary] = []
    for seed in seeds:
        books = ClientBooks(db, seed.client.id)
        for collection in books.all():
            await collection.delete_many()
        await clients.delete(seed.client.id)

        await clients.insert(seed.client.model_dump())
        await books.ledger_heads.insert_many([m.model_dump() for m in seed.ledger_heads])
        await books.suppliers.insert_many([m.model_dump() for m in seed.suppliers])
        await books.purchase_orders.insert_many([m.model_dump() for m in seed.purchase_orders])
        await books.bills.insert_many([m.model_dump() for m in seed.bills])
        await books.payments.insert_many([m.model_dump() for m in seed.payments])
        await books.supplier_filings.insert_many([m.model_dump() for m in seed.filings])
        await books.seed_cases.insert_many([m.model_dump() for m in seed.cases])
        summaries.append(
            SeedSummary(
                client_id=seed.client.id,
                suppliers=len(seed.suppliers),
                purchase_orders=len(seed.purchase_orders),
                bills=len(seed.bills),
                payments=len(seed.payments),
                filings=len(seed.filings),
                cases=len(seed.cases),
            )
        )
    return summaries


async def seed_database(db: Database, config: SeedConfig | None = None) -> list[SeedSummary]:
    return await load(db, generate(config))
