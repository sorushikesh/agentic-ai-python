"""Supplier filings: what suppliers reported to the GST portal for this client.

The seed script fills these for now; from topic 8 the portal agent loads them from the
mock GST portal. Reloading a month is `DELETE ?period=...` followed by `POST`.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Body, Query, status

from books.api.deps import ClientDep, Offset, not_found
from books.models import Gstin, Period, SupplierFiling, SupplierFilingIn, utc_now
from books.repository import SUPPLIER_FILINGS, new_id

router = APIRouter(prefix="/clients/{client_id}/supplier-filings", tags=["supplier filings"])


@router.get("")
async def list_filings(
    ctx: ClientDep,
    period: Annotated[Period | None, Query()] = None,
    supplier_gstin: Annotated[Gstin | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=5000)] = 1000,
    offset: Offset = 0,
) -> list[SupplierFiling]:
    query: dict[str, Any] = {}
    if period is not None:
        query["period"] = period
    if supplier_gstin is not None:
        query["supplier_gstin"] = supplier_gstin
    docs = await ctx.books.supplier_filings.find(
        query,
        sort=[("period", 1), ("supplier_gstin", 1), ("invoice_number", 1)],
        skip=offset,
        limit=limit,
    )
    return [SupplierFiling.model_validate(doc) for doc in docs]


@router.post("", status_code=status.HTTP_201_CREATED)
async def load_filings(
    rows: Annotated[list[SupplierFilingIn], Body(min_length=1, max_length=5000)],
    ctx: ClientDep,
) -> list[SupplierFiling]:
    loaded_at = utc_now()
    filings = [
        SupplierFiling(
            **row.model_dump(),
            id=new_id(SUPPLIER_FILINGS),
            client_id=ctx.client.id,
            loaded_at=loaded_at,
        )
        for row in rows
    ]
    await ctx.books.supplier_filings.insert_many([f.model_dump() for f in filings])
    return filings


@router.get("/{filing_id}")
async def get_filing(filing_id: str, ctx: ClientDep) -> SupplierFiling:
    doc = await ctx.books.supplier_filings.get(filing_id)
    if doc is None:
        not_found("supplier filing", filing_id)
    return SupplierFiling.model_validate(doc)


@router.delete("")
async def delete_period(ctx: ClientDep, period: Annotated[Period, Query()]) -> dict[str, int]:
    """Remove one month's filings, to reload it."""
    return {"deleted": await ctx.books.supplier_filings.delete_many({"period": period})}
