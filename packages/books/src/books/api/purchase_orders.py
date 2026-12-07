from typing import Annotated, Any

from fastapi import APIRouter, Query, Response, status

from books.api.deps import ClientDep, Limit, Offset, conflict, not_found, unprocessable
from books.models import (
    PurchaseOrder,
    PurchaseOrderIn,
    PurchaseOrderStatus,
    PurchaseOrderUpdate,
    utc_now,
)
from books.money import ZERO, line_taxable_value
from books.repository import PURCHASE_ORDERS, new_id

router = APIRouter(prefix="/clients/{client_id}/purchase-orders", tags=["purchase orders"])


@router.get("")
async def list_purchase_orders(
    ctx: ClientDep,
    status_: Annotated[PurchaseOrderStatus | None, Query(alias="status")] = None,
    supplier_id: str | None = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> list[PurchaseOrder]:
    query: dict[str, Any] = {}
    if status_ is not None:
        query["status"] = status_
    if supplier_id is not None:
        query["supplier_id"] = supplier_id
    docs = await ctx.books.purchase_orders.find(
        query, sort=[("order_date", -1), ("_id", 1)], skip=offset, limit=limit
    )
    return [PurchaseOrder.model_validate(doc) for doc in docs]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_purchase_order(data: PurchaseOrderIn, ctx: ClientDep) -> PurchaseOrder:
    if not ctx.client.uses_purchase_orders:
        conflict(f"client {ctx.client.id} does not use purchase orders")
    if await ctx.books.suppliers.get(data.supplier_id) is None:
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
    await ctx.books.purchase_orders.insert(order.model_dump())
    return order


@router.get("/{purchase_order_id}")
async def get_purchase_order(purchase_order_id: str, ctx: ClientDep) -> PurchaseOrder:
    doc = await ctx.books.purchase_orders.get(purchase_order_id)
    if doc is None:
        not_found("purchase order", purchase_order_id)
    return PurchaseOrder.model_validate(doc)


@router.patch("/{purchase_order_id}")
async def update_purchase_order(
    purchase_order_id: str, data: PurchaseOrderUpdate, ctx: ClientDep
) -> PurchaseOrder:
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    doc = (
        await ctx.books.purchase_orders.update(purchase_order_id, {"$set": changes})
        if changes
        else await ctx.books.purchase_orders.get(purchase_order_id)
    )
    if doc is None:
        not_found("purchase order", purchase_order_id)
    return PurchaseOrder.model_validate(doc)


@router.delete("/{purchase_order_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_purchase_order(purchase_order_id: str, ctx: ClientDep) -> Response:
    if await ctx.books.purchase_orders.get(purchase_order_id) is None:
        not_found("purchase order", purchase_order_id)
    if await ctx.books.bills.count({"purchase_order_id": purchase_order_id}):
        conflict(f"purchase order {purchase_order_id} has bills and cannot be deleted")
    await ctx.books.purchase_orders.delete(purchase_order_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
