from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response, status

from books.api.deps import ClientDep, Limit, Offset, conflict, not_found, unprocessable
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

router = APIRouter(prefix="/clients/{client_id}/bills", tags=["bills"])

# Statuses an accountant may set by hand; paid and partially paid follow from payments.
SETTABLE_STATUSES = {BillStatus.NEEDS_REVIEW, BillStatus.UNPAID, BillStatus.CANCELLED}


@router.get("")
async def list_bills(
    ctx: ClientDep,
    status_: Annotated[BillStatus | None, Query(alias="status")] = None,
    supplier_id: str | None = None,
    bill_date_from: date | None = None,
    bill_date_to: date | None = None,
    overdue: Annotated[
        bool, Query(description="Only unpaid or partly paid bills past their due date.")
    ] = False,
    as_of: Annotated[
        date | None, Query(description="The day `overdue` is judged on. Defaults to today.")
    ] = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> list[Bill]:
    query: dict[str, Any] = {}
    if status_ is not None:
        query["status"] = status_
    if supplier_id is not None:
        query["supplier_id"] = supplier_id
    if bill_date_from is not None or bill_date_to is not None:
        query["bill_date"] = {
            op: day
            for op, day in (("$gte", bill_date_from), ("$lte", bill_date_to))
            if day is not None
        }
    if overdue:
        if status_ is not None and status_ not in OPEN_BILL_STATUSES:
            return []
        query.setdefault("status", {"$in": list(OPEN_BILL_STATUSES)})
        query["due_date"] = {"$lt": as_of or today_in_india()}
    docs = await ctx.books.bills.find(
        query, sort=[("bill_date", -1), ("_id", 1)], skip=offset, limit=limit
    )
    return [Bill.model_validate(doc) for doc in docs]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_bill(data: BillIn, ctx: ClientDep) -> Bill:
    books = ctx.books
    supplier_doc = await books.suppliers.get(data.supplier_id)
    if supplier_doc is None:
        unprocessable(f"supplier {data.supplier_id} not found in {ctx.client.id}'s books")
    if data.purchase_order_id is not None:
        if not ctx.client.uses_purchase_orders:
            unprocessable(f"client {ctx.client.id} does not use purchase orders")
        order = await books.purchase_orders.get(data.purchase_order_id)
        if order is None:
            unprocessable(f"purchase order {data.purchase_order_id} not found")
        if order["supplier_id"] != data.supplier_id:
            unprocessable("purchase order is for a different supplier")
    codes = {line.ledger_head_code for line in data.lines}
    known = {doc["code"] for doc in await books.ledger_heads.find({"code": {"$in": sorted(codes)}})}
    if unknown := codes - known:
        unprocessable(f"unknown ledger heads: {', '.join(sorted(unknown))}")

    bill = build_bill(
        data,
        bill_id=new_id(BILLS),
        client=ctx.client,
        supplier=Supplier.model_validate(supplier_doc),
        created_at=utc_now(),
    )
    await books.bills.insert(bill.model_dump())
    return bill


@router.get("/{bill_id}")
async def get_bill(bill_id: str, ctx: ClientDep) -> Bill:
    doc = await ctx.books.bills.get(bill_id)
    if doc is None:
        not_found("bill", bill_id)
    return Bill.model_validate(doc)


@router.patch("/{bill_id}")
async def update_bill(bill_id: str, data: BillUpdate, ctx: ClientDep) -> Bill:
    current_doc = await ctx.books.bills.get(bill_id)
    if current_doc is None:
        not_found("bill", bill_id)
    current = Bill.model_validate(current_doc)
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        return current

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
    doc = await ctx.books.bills.update(bill_id, {"$set": changes}, query=guard)
    if doc is None:
        conflict(f"bill {bill_id} has payments or changed meanwhile; reload and retry")
    return Bill.model_validate(doc)


@router.delete("/{bill_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_bill(bill_id: str, ctx: ClientDep) -> Response:
    if await ctx.books.bills.get(bill_id) is None:
        not_found("bill", bill_id)
    if not await ctx.books.bills.delete(bill_id, query={"amount_paid": ZERO}):
        conflict(f"bill {bill_id} has payments; cancel or reverse them first")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
