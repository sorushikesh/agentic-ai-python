"""Payments against bills.

Recording a payment touches two documents: the payment, and the bill's `amount_paid` and
`status`. The bill update is one atomic, conditional `find_one_and_update` (an aggregation
pipeline update), so two payments racing for the same bill cannot overpay it. The payment
insert follows; if it fails, the bill update is reversed. A multi-document transaction
would make the pair atomic too, but needs a replica set; topic 13 revisits that.
"""

from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Response, status

from books.api.deps import ClientDep, Limit, Offset, conflict, not_found, unprocessable
from books.models import OPEN_BILL_STATUSES, Bill, Payment, PaymentIn, utc_now
from books.repository import PAYMENTS, TenantCollection, new_id

router = APIRouter(prefix="/clients/{client_id}/payments", tags=["payments"])


def _apply_to_bill(amount: Decimal) -> list[dict[str, Any]]:
    """Pipeline update: add `amount` (negative to reverse) and recompute the status."""
    return [
        {"$set": {"amount_paid": {"$add": ["$amount_paid", amount]}}},
        {
            "$set": {
                "status": {
                    "$switch": {
                        "branches": [
                            {"case": {"$lte": ["$amount_paid", 0]}, "then": "unpaid"},
                            {"case": {"$lt": ["$amount_paid", "$total"]}, "then": "partially_paid"},
                        ],
                        "default": "paid",
                    }
                }
            }
        },
    ]


async def _adjust_bill(
    bills: TenantCollection, bill_id: str, amount: Decimal, *, guard: dict[str, Any]
) -> dict[str, Any] | None:
    return await bills.update(bill_id, _apply_to_bill(amount), query=guard)


@router.get("")
async def list_payments(
    ctx: ClientDep,
    bill_id: str | None = None,
    supplier_id: str | None = None,
    paid_from: date | None = None,
    paid_to: date | None = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> list[Payment]:
    query: dict[str, Any] = {}
    if bill_id is not None:
        query["bill_id"] = bill_id
    if supplier_id is not None:
        query["supplier_id"] = supplier_id
    if paid_from is not None or paid_to is not None:
        query["paid_on"] = {
            op: day for op, day in (("$gte", paid_from), ("$lte", paid_to)) if day is not None
        }
    docs = await ctx.books.payments.find(
        query, sort=[("paid_on", -1), ("_id", 1)], skip=offset, limit=limit
    )
    return [Payment.model_validate(doc) for doc in docs]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_payment(data: PaymentIn, ctx: ClientDep) -> Payment:
    books = ctx.books
    bill_doc = await books.bills.get(data.bill_id)
    if bill_doc is None:
        unprocessable(f"bill {data.bill_id} not found in {ctx.client.id}'s books")
    bill = Bill.model_validate(bill_doc)
    if bill.status not in OPEN_BILL_STATUSES:
        conflict(f"bill {bill.id} is {bill.status} and cannot take a payment")
    if data.paid_on < bill.bill_date:
        unprocessable("paid_on cannot be before the bill date")

    guard = {
        "status": {"$in": list(OPEN_BILL_STATUSES)},
        "$expr": {"$lte": [{"$add": ["$amount_paid", data.amount]}, "$total"]},
    }
    if await _adjust_bill(books.bills, data.bill_id, data.amount, guard=guard) is None:
        conflict(f"payment of {data.amount} is more than the amount outstanding on the bill")

    payment = Payment(
        **data.model_dump(),
        id=new_id(PAYMENTS),
        client_id=ctx.client.id,
        supplier_id=bill.supplier_id,
        created_at=utc_now(),
    )
    try:
        await books.payments.insert(payment.model_dump())
    except Exception:
        await _adjust_bill(books.bills, data.bill_id, -data.amount, guard={})
        raise
    return payment


@router.get("/{payment_id}")
async def get_payment(payment_id: str, ctx: ClientDep) -> Payment:
    doc = await ctx.books.payments.get(payment_id)
    if doc is None:
        not_found("payment", payment_id)
    return Payment.model_validate(doc)


@router.delete("/{payment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def reverse_payment(payment_id: str, ctx: ClientDep) -> Response:
    """Reverse a payment entered by mistake: delete it and take it off the bill."""
    doc = await ctx.books.payments.get(payment_id)
    if doc is None:
        not_found("payment", payment_id)
    if await ctx.books.payments.delete(payment_id):
        await _adjust_bill(ctx.books.bills, doc["bill_id"], -doc["amount"], guard={})
    return Response(status_code=status.HTTP_204_NO_CONTENT)
