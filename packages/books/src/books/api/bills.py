"""API for bills.

A bill is a document from a supplier that the client has to pay. It may be linked to a
purchase order, but it does not have to be. A bill may be paid in multiple payments, and
the status of the bill is derived from the payments.
"""

from datetime import date
from typing import Any

from flask import Blueprint
from pydantic import Field

from books.api.context import (
    Page,
    conflict,
    current_client,
    dump,
    dump_all,
    not_found,
    parse_body,
    parse_query,
    unprocessable,
)
from books.bills import build_bill
from books.models import (
    OPEN_BILL_STATUSES,
    Bill,
    BillIn,
    BillStatus,
    BillUpdate,
    Supplier,
    today_in_india,
    utc_now,
)
from books.money import ZERO
from books.repository import BILLS, new_id

bp = Blueprint("bills", __name__, url_prefix="/bills")

# Statuses an accountant may set by hand; paid and partially paid follow from payments.
SETTABLE_STATUSES = {BillStatus.NEEDS_REVIEW, BillStatus.UNPAID, BillStatus.CANCELLED}


class BillQuery(Page):
    status: BillStatus | None = None
    supplier_id: str | None = None
    bill_date_from: date | None = None
    bill_date_to: date | None = None
    overdue: bool = Field(False, description="Only unpaid or partly paid bills past due.")
    as_of: date | None = Field(None, description="The day `overdue` is judged on; default today.")


@bp.get("")
def list_bills() -> list[dict[str, Any]]:
    params = parse_query(BillQuery)
    query: dict[str, Any] = {}
    if params.status is not None:
        query["status"] = params.status
    if params.supplier_id is not None:
        query["supplier_id"] = params.supplier_id
    if params.bill_date_from is not None or params.bill_date_to is not None:
        query["bill_date"] = {
            op: day
            for op, day in (("$gte", params.bill_date_from), ("$lte", params.bill_date_to))
            if day is not None
        }
    if params.overdue:
        if params.status is not None and params.status not in OPEN_BILL_STATUSES:
            return []
        query.setdefault("status", {"$in": list(OPEN_BILL_STATUSES)})
        query["due_date"] = {"$lt": params.as_of or today_in_india()}
    docs = current_client().books.bills.find(
        query, sort=[("bill_date", -1), ("_id", 1)], skip=params.offset, limit=params.limit
    )
    return dump_all([Bill.model_validate(doc) for doc in docs])


@bp.post("")
def create_bill() -> tuple[dict[str, Any], int]:
    ctx = current_client()
    books = ctx.books
    data = parse_body(BillIn)
    supplier_doc = books.suppliers.get(data.supplier_id)
    if supplier_doc is None:
        unprocessable(f"supplier {data.supplier_id} not found in {ctx.client.id}'s books")
    if data.purchase_order_id is not None:
        if not ctx.client.uses_purchase_orders:
            unprocessable(f"client {ctx.client.id} does not use purchase orders")
        order = books.purchase_orders.get(data.purchase_order_id)
        if order is None:
            unprocessable(f"purchase order {data.purchase_order_id} not found")
        if order["supplier_id"] != data.supplier_id:
            unprocessable("purchase order is for a different supplier")
    codes = {line.ledger_head_code for line in data.lines}
    known = {doc["code"] for doc in books.ledger_heads.find({"code": {"$in": sorted(codes)}})}
    if unknown := codes - known:
        unprocessable(f"unknown ledger heads: {', '.join(sorted(unknown))}")

    bill = build_bill(
        data,
        bill_id=new_id(BILLS),
        client=ctx.client,
        supplier=Supplier.model_validate(supplier_doc),
        created_at=utc_now(),
    )
    books.bills.insert(bill.model_dump())
    return dump(bill), 201


@bp.get("/<bill_id>")
def get_bill(bill_id: str) -> dict[str, Any]:
    doc = current_client().books.bills.get(bill_id)
    if doc is None:
        not_found("bill", bill_id)
    return dump(Bill.model_validate(doc))


@bp.patch("/<bill_id>")
def update_bill(bill_id: str) -> dict[str, Any]:
    bills = current_client().books.bills
    data = parse_body(BillUpdate)
    current_doc = bills.get(bill_id)
    if current_doc is None:
        not_found("bill", bill_id)
    current = Bill.model_validate(current_doc)
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        return dump(current)

    if data.status is not None and data.status not in SETTABLE_STATUSES:
        unprocessable(f"status {data.status} is set by payments, not by hand")
    if current.status == BillStatus.CANCELLED:
        conflict(f"bill {bill_id} is cancelled")
    bill_date = data.bill_date or current.bill_date
    due_date = data.due_date or current.due_date
    if due_date < bill_date:
        unprocessable("due_date cannot be before bill_date")

    # Only a bill with no payments may change status by hand. The condition is part of the
    # update itself, so a payment arriving in between cannot be overwritten.
    guard: dict[str, Any] = {"status": current.status}
    if data.status is not None:
        guard["amount_paid"] = ZERO
    doc = bills.update(bill_id, {"$set": changes}, query=guard)
    if doc is None:
        conflict(f"bill {bill_id} has payments or changed meanwhile; reload and retry")
    return dump(Bill.model_validate(doc))


@bp.delete("/<bill_id>")
def delete_bill(bill_id: str) -> tuple[str, int]:
    bills = current_client().books.bills
    if bills.get(bill_id) is None:
        not_found("bill", bill_id)
    if not bills.delete(bill_id, query={"amount_paid": ZERO}):
        conflict(f"bill {bill_id} has payments; cancel or reverse them first")
    return "", 204
