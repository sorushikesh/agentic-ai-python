"""The one door to client data: every query is scoped to a single client.

This plays the role of a tenant filter in a Spring base repository. Code above this layer
cannot forget the client filter, because there is no method that runs without it, and it
cannot write a document into another client's books, because `insert` sets `client_id`
itself.
"""

import secrets
from collections.abc import Mapping, Sequence
from typing import Any

from pymongo import ReturnDocument

from books.db import Collection, Database, Document

CLIENTS = "clients"
SUPPLIERS = "suppliers"
LEDGER_HEADS = "ledger_heads"
PURCHASE_ORDERS = "purchase_orders"
BILLS = "bills"
PAYMENTS = "payments"
SUPPLIER_FILINGS = "supplier_filings"
SEED_CASES = "seed_cases"

TENANT_COLLECTIONS = (
    SUPPLIERS,
    LEDGER_HEADS,
    PURCHASE_ORDERS,
    BILLS,
    PAYMENTS,
    SUPPLIER_FILINGS,
    SEED_CASES,
)

ID_PREFIXES = {
    SUPPLIERS: "SUP",
    LEDGER_HEADS: "LH",
    PURCHASE_ORDERS: "PO",
    BILLS: "BILL",
    PAYMENTS: "PAY",
    SUPPLIER_FILINGS: "FIL",
    SEED_CASES: "CASE",
}

type Sort = Sequence[tuple[str, int]]


def new_id(collection: str) -> str:
    return f"{ID_PREFIXES[collection]}-{secrets.token_hex(6)}"


def to_document(fields: Mapping[str, Any]) -> Document:
    """Model fields to a MongoDB document: `id` becomes `_id`."""
    doc = dict(fields)
    if "id" in doc:
        doc["_id"] = doc.pop("id")
    return doc


def from_document(doc: Document) -> Document:
    """A MongoDB document to model fields: `_id` becomes `id`."""
    fields = dict(doc)
    fields["id"] = fields.pop("_id")
    return fields


class TenantCollection:
    """One collection, seen through one client's eyes."""

    def __init__(self, db: Database, name: str, client_id: str) -> None:
        if name not in TENANT_COLLECTIONS:
            raise ValueError(f"{name} is not a per-client collection")
        self._collection: Collection = db[name]
        self.client_id = client_id

    def _scoped(self, query: Mapping[str, Any] | None = None) -> Document:
        # client_id is set last, so a caller's query can never override it.
        return {**(query or {}), "client_id": self.client_id}

    async def find(
        self,
        query: Mapping[str, Any] | None = None,
        *,
        sort: Sort = (("_id", 1),),
        skip: int = 0,
        limit: int = 0,
    ) -> list[Document]:
        cursor = self._collection.find(self._scoped(query), sort=list(sort), skip=skip, limit=limit)
        return [from_document(doc) async for doc in cursor]

    async def get(self, entity_id: str) -> Document | None:
        doc = await self._collection.find_one(self._scoped({"_id": entity_id}))
        return None if doc is None else from_document(doc)

    async def count(self, query: Mapping[str, Any] | None = None) -> int:
        return await self._collection.count_documents(self._scoped(query))

    async def insert(self, fields: Mapping[str, Any]) -> None:
        await self._collection.insert_one(self._owned(fields))

    async def insert_many(self, many: Sequence[Mapping[str, Any]]) -> None:
        if many:
            await self._collection.insert_many([self._owned(f) for f in many], ordered=True)

    async def update(
        self,
        entity_id: str,
        update: Mapping[str, Any] | Sequence[Mapping[str, Any]],
        *,
        query: Mapping[str, Any] | None = None,
    ) -> Document | None:
        """Apply an update to one document; returns it as it is afterwards, or None if no match.

        `query` adds conditions (for example "only while unpaid") that must hold for the
        update to apply, which makes check-then-write a single atomic step.
        """
        if isinstance(update, Mapping) and "$set" in update and "client_id" in update["$set"]:
            raise ValueError("client_id cannot be changed")
        doc = await self._collection.find_one_and_update(
            self._scoped({**(query or {}), "_id": entity_id}),
            update if isinstance(update, Mapping) else list(update),
            return_document=ReturnDocument.AFTER,
        )
        return None if doc is None else from_document(doc)

    async def delete(self, entity_id: str, *, query: Mapping[str, Any] | None = None) -> bool:
        result = await self._collection.delete_one(
            self._scoped({**(query or {}), "_id": entity_id})
        )
        return result.deleted_count == 1

    async def delete_many(self, query: Mapping[str, Any] | None = None) -> int:
        """Delete every matching document of this client; with no query, all of them."""
        result = await self._collection.delete_many(self._scoped(query))
        return result.deleted_count

    def _owned(self, fields: Mapping[str, Any]) -> Document:
        owner = fields.get("client_id", self.client_id)
        if owner != self.client_id:
            raise ValueError(f"document belongs to {owner}, not {self.client_id}")
        return to_document({**fields, "client_id": self.client_id})


class Clients:
    """The clients collection itself is not per-client: it is the list of tenants."""

    def __init__(self, db: Database) -> None:
        self._collection: Collection = db[CLIENTS]

    async def list(self) -> list[Document]:
        return [from_document(doc) async for doc in self._collection.find(sort=[("_id", 1)])]

    async def get(self, client_id: str) -> Document | None:
        doc = await self._collection.find_one({"_id": client_id})
        return None if doc is None else from_document(doc)

    async def insert(self, fields: Mapping[str, Any]) -> None:
        await self._collection.insert_one(to_document(fields))

    async def update(self, client_id: str, changes: Mapping[str, Any]) -> Document | None:
        doc = await self._collection.find_one_and_update(
            {"_id": client_id}, {"$set": dict(changes)}, return_document=ReturnDocument.AFTER
        )
        return None if doc is None else from_document(doc)

    async def delete(self, client_id: str) -> bool:
        result = await self._collection.delete_one({"_id": client_id})
        return result.deleted_count == 1


class ClientBooks:
    """One client's books: every per-client collection, already scoped to that client."""

    def __init__(self, db: Database, client_id: str) -> None:
        self.client_id = client_id
        self.suppliers = TenantCollection(db, SUPPLIERS, client_id)
        self.ledger_heads = TenantCollection(db, LEDGER_HEADS, client_id)
        self.purchase_orders = TenantCollection(db, PURCHASE_ORDERS, client_id)
        self.bills = TenantCollection(db, BILLS, client_id)
        self.payments = TenantCollection(db, PAYMENTS, client_id)
        self.supplier_filings = TenantCollection(db, SUPPLIER_FILINGS, client_id)
        self.seed_cases = TenantCollection(db, SEED_CASES, client_id)

    def all(self) -> tuple[TenantCollection, ...]:
        return (
            self.suppliers,
            self.ledger_heads,
            self.purchase_orders,
            self.bills,
            self.payments,
            self.supplier_filings,
            self.seed_cases,
        )
