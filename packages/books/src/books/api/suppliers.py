from typing import Annotated, Any

from fastapi import APIRouter, Query, Response, status

from books.api.deps import ClientDep, Limit, Offset, conflict, not_found
from books.models import Gstin, MsmeCategory, Supplier, SupplierIn, SupplierUpdate, utc_now
from books.repository import SUPPLIERS, new_id

router = APIRouter(prefix="/clients/{client_id}/suppliers", tags=["suppliers"])


@router.get("")
async def list_suppliers(
    ctx: ClientDep,
    gstin: Annotated[Gstin | None, Query()] = None,
    msme_category: MsmeCategory | None = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> list[Supplier]:
    query: dict[str, Any] = {}
    if gstin is not None:
        query["gstin"] = gstin
    if msme_category is not None:
        query["msme.category"] = msme_category
    docs = await ctx.books.suppliers.find(query, sort=[("name", 1)], skip=offset, limit=limit)
    return [Supplier.model_validate(doc) for doc in docs]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_supplier(data: SupplierIn, ctx: ClientDep) -> Supplier:
    supplier = Supplier(
        **data.model_dump(), id=new_id(SUPPLIERS), client_id=ctx.client.id, created_at=utc_now()
    )
    await ctx.books.suppliers.insert(supplier.model_dump())
    return supplier


@router.get("/{supplier_id}")
async def get_supplier(supplier_id: str, ctx: ClientDep) -> Supplier:
    doc = await ctx.books.suppliers.get(supplier_id)
    if doc is None:
        not_found("supplier", supplier_id)
    return Supplier.model_validate(doc)


@router.patch("/{supplier_id}")
async def update_supplier(supplier_id: str, data: SupplierUpdate, ctx: ClientDep) -> Supplier:
    changes = data.model_dump(exclude_unset=True)
    doc = (
        await ctx.books.suppliers.update(supplier_id, {"$set": changes})
        if changes
        else await ctx.books.suppliers.get(supplier_id)
    )
    if doc is None:
        not_found("supplier", supplier_id)
    return Supplier.model_validate(doc)


@router.delete("/{supplier_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_supplier(supplier_id: str, ctx: ClientDep) -> Response:
    if await ctx.books.suppliers.get(supplier_id) is None:
        not_found("supplier", supplier_id)
    in_use = await ctx.books.bills.count({"supplier_id": supplier_id}) + (
        await ctx.books.purchase_orders.count({"supplier_id": supplier_id})
    )
    if in_use:
        conflict(f"supplier {supplier_id} has bills or purchase orders and cannot be deleted")
    await ctx.books.suppliers.delete(supplier_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
