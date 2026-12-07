"""A client's suppliers, with their GSTIN, MSME registration, payment terms and bank details."""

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
)
from books.models import Gstin, MsmeCategory, Supplier, SupplierIn, SupplierUpdate, utc_now
from books.repository import SUPPLIERS, new_id

bp = Blueprint("suppliers", __name__, url_prefix="/suppliers")


class SupplierQuery(Page):
    gstin: Gstin | None = None
    msme_category: MsmeCategory | None = None


@bp.get("")
def list_suppliers() -> list[dict[str, Any]]:
    params = parse_query(SupplierQuery)
    query: dict[str, Any] = {}
    if params.gstin is not None:
        query["gstin"] = params.gstin
    if params.msme_category is not None:
        query["msme.category"] = params.msme_category
    docs = current_client().books.suppliers.find(
        query, sort=[("name", 1)], skip=params.offset, limit=params.limit
    )
    return dump_all([Supplier.model_validate(doc) for doc in docs])


@bp.post("")
def create_supplier() -> tuple[dict[str, Any], int]:
    ctx = current_client()
    data = parse_body(SupplierIn)
    supplier = Supplier(
        **data.model_dump(), id=new_id(SUPPLIERS), client_id=ctx.client.id, created_at=utc_now()
    )
    ctx.books.suppliers.insert(supplier.model_dump())
    return dump(supplier), 201


@bp.get("/<supplier_id>")
def get_supplier(supplier_id: str) -> dict[str, Any]:
    doc = current_client().books.suppliers.get(supplier_id)
    if doc is None:
        not_found("supplier", supplier_id)
    return dump(Supplier.model_validate(doc))


@bp.patch("/<supplier_id>")
def update_supplier(supplier_id: str) -> dict[str, Any]:
    suppliers = current_client().books.suppliers
    changes = parse_body(SupplierUpdate).model_dump(exclude_unset=True)
    doc = (
        suppliers.update(supplier_id, {"$set": changes}) if changes else suppliers.get(supplier_id)
    )
    if doc is None:
        not_found("supplier", supplier_id)
    return dump(Supplier.model_validate(doc))


@bp.delete("/<supplier_id>")
def delete_supplier(supplier_id: str) -> tuple[str, int]:
    books = current_client().books
    if books.suppliers.get(supplier_id) is None:
        not_found("supplier", supplier_id)
    in_use = books.bills.count({"supplier_id": supplier_id}) + books.purchase_orders.count(
        {"supplier_id": supplier_id}
    )
    if in_use:
        conflict(f"supplier {supplier_id} has bills or purchase orders and cannot be deleted")
    books.suppliers.delete(supplier_id)
    return "", 204
