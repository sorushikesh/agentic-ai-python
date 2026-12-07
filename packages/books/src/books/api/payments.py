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

from flask import Blueprint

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
from books.models import OPEN_BILL_STATUSES, Bill, Payment, PaymentIn, utc_now
from books.repository import PAYMENTS, TenantCollection, new_id

bp = Blueprint("payments", __name__, url_prefix="/payments")


class PaymentQuery(Page):
    bill_id: str | None = None
    supplier_id: str | None = None
    paid_from: date | None = None
    paid_to: date | None = None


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


def _adjust_bill(
    bills: TenantCollection, bill_id: str, amount: Decimal, *, guard: dict[str, Any]
) -> dict[str, Any] | None:
    return bills.update(bill_id, _apply_to_bill(amount), query=guard)


@bp.get("")
def list_payments() -> list[dict[str, Any]]:
    params = parse_query(PaymentQuery)
    query: dict[str, Any] = {}
    if params.bill_id is not None:
        query["bill_id"] = params.bill_id
    if params.supplier_id is not None:
        query["supplier_id"] = params.supplier_id
    if params.paid_from is not None or params.paid_to is not None:
        query["paid_on"] = {
            op: day
            for op, day in (("$gte", params.paid_from), ("$lte", params.paid_to))
            if day is not None
        }
    docs = current_client().books.payments.find(
        query, sort=[("paid_on", -1), ("_id", 1)], skip=params.offset, limit=params.limit
    )
    return dump_all([Payment.model_validate(doc) for doc in docs])


@bp.post("")
def create_payment() -> tuple[dict[str, Any], int]:
    ctx = current_client()
    books = ctx.books
    data = parse_body(PaymentIn)
    bill_doc = books.bills.get(data.bill_id)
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
    if _adjust_bill(books.bills, data.bill_id, data.amount, guard=guard) is None:
        conflict(f"payment of {data.amount} is more than the amount outstanding on the bill")

    payment = Payment(
        **data.model_dump(),
        id=new_id(PAYMENTS),
        client_id=ctx.client.id,
        supplier_id=bill.supplier_id,
        created_at=utc_now(),
    )
    try:
        books.payments.insert(payment.model_dump())
    except Exception:
        _adjust_bill(books.bills, data.bill_id, -data.amount, guard={})
        raise
    return dump(payment), 201


@bp.get("/<payment_id>")
def get_payment(payment_id: str) -> dict[str, Any]:
    doc = current_client().books.payments.get(payment_id)
    if doc is None:
        not_found("payment", payment_id)
    return dump(Payment.model_validate(doc))


@bp.delete("/<payment_id>")
def reverse_payment(payment_id: str) -> tuple[str, int]:
    """Reverse a payment entered by mistake: delete it and take it off the bill."""
    books = current_client().books
    doc = books.payments.get(payment_id)
    if doc is None:
        not_found("payment", payment_id)
    if books.payments.delete(payment_id):
        _adjust_bill(books.bills, doc["bill_id"], -doc["amount"], guard={})
    return "", 204
