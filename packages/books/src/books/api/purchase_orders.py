"""A client's purchase orders, for the clients that use them."""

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
from books.models import (
    PurchaseOrder,
    PurchaseOrderIn,
    PurchaseOrderStatus,
    PurchaseOrderUpdate,
    utc_now,
)
from books.money import ZERO, line_taxable_value
from books.repository import PURCHASE_ORDERS, new_id

bp = Blueprint("purchase_orders", __name__, url_prefix="/purchase-orders")


class PurchaseOrderQuery(Page):
    status: PurchaseOrderStatus | None = None
    supplier_id: str | None = None


@bp.get("")
def list_purchase_orders() -> list[dict[str, Any]]:
    params = parse_query(PurchaseOrderQuery)
    query: dict[str, Any] = {}
    if params.status is not None:
        query["status"] = params.status
    if params.supplier_id is not None:
        query["supplier_id"] = params.supplier_id
    docs = current_client().books.purchase_orders.find(
        query, sort=[("order_date", -1), ("_id", 1)], skip=params.offset, limit=params.limit
    )
    return dump_all([PurchaseOrder.model_validate(doc) for doc in docs])


@bp.post("")
def create_purchase_order() -> tuple[dict[str, Any], int]:
    ctx = current_client()
    data = parse_body(PurchaseOrderIn)
    if not ctx.client.uses_purchase_orders:
        conflict(f"client {ctx.client.id} does not use purchase orders")
    if ctx.books.suppliers.get(data.supplier_id) is None:
        unprocessable(f"supplier {data.supplier_id} not found in {ctx.client.id}'s books")
    order = PurchaseOrder(
        **data.model_dump(),
        id=new_id(PURCHASE_ORDERS),
        client_id=ctx.client.id,
        status=PurchaseOrderStatus.OPEN,
        taxable_value=sum(
            (line_taxable_value(line.quantity, line.unit_price) for line in data.lines),
            start=ZERO,
        ),
        created_at=utc_now(),
    )
    ctx.books.purchase_orders.insert(order.model_dump())
    return dump(order), 201


@bp.get("/<purchase_order_id>")
def get_purchase_order(purchase_order_id: str) -> dict[str, Any]:
    doc = current_client().books.purchase_orders.get(purchase_order_id)
    if doc is None:
        not_found("purchase order", purchase_order_id)
    return dump(PurchaseOrder.model_validate(doc))


@bp.patch("/<purchase_order_id>")
def update_purchase_order(purchase_order_id: str) -> dict[str, Any]:
    orders = current_client().books.purchase_orders
    changes = parse_body(PurchaseOrderUpdate).model_dump(exclude_unset=True, exclude_none=True)
    doc = (
        orders.update(purchase_order_id, {"$set": changes})
        if changes
        else orders.get(purchase_order_id)
    )
    if doc is None:
        not_found("purchase order", purchase_order_id)
    return dump(PurchaseOrder.model_validate(doc))


@bp.delete("/<purchase_order_id>")
def delete_purchase_order(purchase_order_id: str) -> tuple[str, int]:
    books = current_client().books
    if books.purchase_orders.get(purchase_order_id) is None:
        not_found("purchase order", purchase_order_id)
    if books.bills.count({"purchase_order_id": purchase_order_id}):
        conflict(f"purchase order {purchase_order_id} has bills and cannot be deleted")
    books.purchase_orders.delete(purchase_order_id)
    return "", 204
