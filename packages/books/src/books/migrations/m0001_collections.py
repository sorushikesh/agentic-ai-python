"""Create every collection with a $jsonSchema validator.

A migration is a frozen snapshot: once applied anywhere, it is never edited. A later
schema change is a new migration that runs `collMod` with the new validator.

Money fields must be BSON `decimal` (Decimal128): a double is rejected, so a float can
never slip into the books. Every per-client collection requires `client_id`.
"""

from typing import Any

from books.db import Database

DESCRIPTION = "collections with $jsonSchema validators"

type Schema = dict[str, Any]

STRING: Schema = {"bsonType": "string"}
OPT_STRING: Schema = {"bsonType": ["string", "null"]}
DECIMAL: Schema = {"bsonType": "decimal"}
MONEY: Schema = {"bsonType": "decimal", "minimum": 0}
DATE: Schema = {"bsonType": "date"}
BOOL: Schema = {"bsonType": "bool"}
INT: Schema = {"bsonType": "int"}
GSTIN: Schema = {
    "bsonType": "string",
    "pattern": "^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$",
}
CLIENT_ID: Schema = {"bsonType": "string", "pattern": "^C-[0-9]{3}$"}
PERIOD: Schema = {"bsonType": "string", "pattern": "^[0-9]{4}-(0[1-9]|1[0-2])$"}


def enum(*values: str) -> Schema:
    return {"bsonType": "string", "enum": list(values)}


def obj(properties: dict[str, Schema], *, nullable: bool = False) -> Schema:
    return {
        "bsonType": ["object", "null"] if nullable else "object",
        "required": list(properties),
        "additionalProperties": False,
        "properties": properties,
    }


def array_of(item: Schema, *, min_items: int = 0) -> Schema:
    return {"bsonType": "array", "minItems": min_items, "items": item}


def document(properties: dict[str, Schema], *, optional: tuple[str, ...] = ()) -> Schema:
    """A top-level document: `_id` is a string, every listed field is required."""
    all_properties = {"_id": STRING, **properties}
    return {
        "$jsonSchema": {
            "bsonType": "object",
            "required": [name for name in all_properties if name not in optional],
            "additionalProperties": False,
            "properties": all_properties,
        }
    }


ORDER_LINE: Schema = obj(
    {
        "description": STRING,
        "hsn_sac": {"bsonType": "string", "pattern": "^[0-9]{4,8}$"},
        "quantity": DECIMAL,
        "unit_price": MONEY,
        "gst_rate": DECIMAL,
    }
)

BILL_LINE: Schema = obj(
    {
        **ORDER_LINE["properties"],
        "ledger_head_code": STRING,
        "taxable_value": MONEY,
        "cgst": MONEY,
        "sgst": MONEY,
        "igst": MONEY,
    }
)

VALIDATORS: dict[str, Schema] = {
    "clients": document(
        {
            "_id": CLIENT_ID,
            "name": STRING,
            "gstin": GSTIN,
            "uses_purchase_orders": BOOL,
            "created_at": DATE,
        }
    ),
    "ledger_heads": document(
        {
            "client_id": CLIENT_ID,
            "code": STRING,
            "name": STRING,
            "group": enum("direct_expense", "indirect_expense", "fixed_asset"),
        }
    ),
    "suppliers": document(
        {
            "client_id": CLIENT_ID,
            "name": STRING,
            "gstin": GSTIN,
            "email": OPT_STRING,
            "phone": OPT_STRING,
            "msme": obj(
                {"category": enum("micro", "small", "medium"), "udyam_number": STRING},
                nullable=True,
            ),
            "payment_terms_days": INT,
            "bank": obj(
                {"holder_name": STRING, "account_number": STRING, "ifsc": STRING},
                nullable=True,
            ),
            "created_at": DATE,
        }
    ),
    "purchase_orders": document(
        {
            "client_id": CLIENT_ID,
            "po_number": STRING,
            "supplier_id": STRING,
            "order_date": DATE,
            "lines": array_of(ORDER_LINE, min_items=1),
            "status": enum("open", "closed", "cancelled"),
            "taxable_value": MONEY,
            "created_at": DATE,
        }
    ),
    "bills": document(
        {
            "client_id": CLIENT_ID,
            "supplier_id": STRING,
            "supplier_gstin": GSTIN,
            "bill_number": STRING,
            "bill_date": DATE,
            "due_date": DATE,
            "place_of_supply": {"bsonType": "string", "pattern": "^[0-9]{2}$"},
            "purchase_order_id": OPT_STRING,
            "lines": array_of(BILL_LINE, min_items=1),
            "taxable_value": MONEY,
            "cgst": MONEY,
            "sgst": MONEY,
            "igst": MONEY,
            "total": MONEY,
            "amount_paid": MONEY,
            "status": enum("needs_review", "unpaid", "partially_paid", "paid", "cancelled"),
            "notes": OPT_STRING,
            "created_at": DATE,
        }
    ),
    "payments": document(
        {
            "client_id": CLIENT_ID,
            "bill_id": STRING,
            "supplier_id": STRING,
            "paid_on": DATE,
            "amount": {"bsonType": "decimal", "exclusiveMinimum": True, "minimum": 0},
            "mode": enum("neft", "rtgs", "upi", "cheque"),
            "reference": STRING,
            "created_at": DATE,
        }
    ),
    "supplier_filings": document(
        {
            "client_id": CLIENT_ID,
            "period": PERIOD,
            "supplier_gstin": GSTIN,
            "supplier_name": STRING,
            "invoice_number": STRING,
            "invoice_date": DATE,
            "taxable_value": MONEY,
            "cgst": MONEY,
            "sgst": MONEY,
            "igst": MONEY,
            "loaded_at": DATE,
        }
    ),
    # The seed script's answer key: which awkward cases it planted, for tests and evals.
    # Not exposed through the API, so agents cannot read the answers.
    "seed_cases": document(
        {
            "client_id": CLIENT_ID,
            "kind": STRING,
            "bill_id": OPT_STRING,
            "related_bill_id": OPT_STRING,
            "supplier_id": OPT_STRING,
            "detail": STRING,
        }
    ),
}


async def up(db: Database) -> None:
    existing = set(await db.list_collection_names())
    for name, validator in VALIDATORS.items():
        if name in existing:
            await db.command("collMod", name, validator=validator, validationLevel="strict")
        else:
            await db.create_collection(
                name, validator=validator, validationLevel="strict", validationAction="error"
            )
