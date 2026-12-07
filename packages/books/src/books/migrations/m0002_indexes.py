"""Indexes, each led by client_id.

Every query the books answer is for one client, so every index starts with `client_id`.
The equality fields come next and the range or sort field last (the ESR rule), the
same way you would order columns in a composite index in a relational database.
"""

from pymongo import ASCENDING, DESCENDING, IndexModel

from books.db import Database

DESCRIPTION = "client-scoped compound indexes"

C = ("client_id", ASCENDING)

INDEXES: dict[str, list[IndexModel]] = {
    "ledger_heads": [
        IndexModel([C, ("code", ASCENDING)], unique=True, name="client_code_unique"),
    ],
    "suppliers": [
        IndexModel([C, ("gstin", ASCENDING)], name="client_gstin"),
        IndexModel([C, ("name", ASCENDING)], name="client_name"),
    ],
    "purchase_orders": [
        IndexModel([C, ("po_number", ASCENDING)], unique=True, name="client_po_number_unique"),
        IndexModel(
            [C, ("supplier_id", ASCENDING), ("order_date", DESCENDING)],
            name="client_supplier_order_date",
        ),
    ],
    "bills": [
        # A supplier never issues the same invoice number twice: an exact duplicate is
        # refused here. Near-duplicates (a changed number or date) get through, as they do
        # in real books, and are left for the reconciliation agent to find.
        IndexModel(
            [C, ("supplier_id", ASCENDING), ("bill_number", ASCENDING)],
            unique=True,
            name="client_supplier_bill_number_unique",
        ),
        IndexModel([C, ("status", ASCENDING), ("due_date", ASCENDING)], name="client_status_due"),
        IndexModel([C, ("bill_date", DESCENDING)], name="client_bill_date"),
        IndexModel(
            [C, ("supplier_gstin", ASCENDING), ("bill_number", ASCENDING)],
            name="client_gstin_bill_number",
        ),
    ],
    "payments": [
        IndexModel([C, ("bill_id", ASCENDING)], name="client_bill"),
        IndexModel([C, ("paid_on", DESCENDING)], name="client_paid_on"),
    ],
    "supplier_filings": [
        IndexModel(
            [
                C,
                ("period", ASCENDING),
                ("supplier_gstin", ASCENDING),
                ("invoice_number", ASCENDING),
            ],
            unique=True,
            name="client_period_gstin_invoice_unique",
        ),
    ],
    "seed_cases": [
        IndexModel([C, ("kind", ASCENDING)], name="client_kind"),
    ],
}


async def up(db: Database) -> None:
    for collection, indexes in INDEXES.items():
        await db[collection].create_indexes(indexes)
