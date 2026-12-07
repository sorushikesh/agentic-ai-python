"""Supplier filings: what suppliers reported to the GST portal for this client.

The seed script fills these for now; from topic 8 the portal agent loads them from the
mock GST portal. Reloading a month is `DELETE ?period=...` followed by `POST`.
"""

from typing import Annotated, Any

from flask import Blueprint
from pydantic import BaseModel, Field, TypeAdapter

from books.api.context import (
    current_client,
    dump,
    dump_all,
    not_found,
    parse_body_as,
    parse_query,
)
from books.models import Gstin, Period, SupplierFiling, SupplierFilingIn, utc_now
from books.repository import SUPPLIER_FILINGS, new_id

bp = Blueprint("supplier_filings", __name__, url_prefix="/supplier-filings")

FILING_BATCH = TypeAdapter(Annotated[list[SupplierFilingIn], Field(min_length=1, max_length=5000)])


class FilingQuery(BaseModel):
    period: Period | None = None
    supplier_gstin: Gstin | None = None
    limit: int = Field(1000, ge=1, le=5000)
    offset: int = Field(0, ge=0)


class PeriodQuery(BaseModel):
    period: Period


@bp.get("")
def list_filings() -> list[dict[str, Any]]:
    params = parse_query(FilingQuery)
    query: dict[str, Any] = {}
    if params.period is not None:
        query["period"] = params.period
    if params.supplier_gstin is not None:
        query["supplier_gstin"] = params.supplier_gstin
    docs = current_client().books.supplier_filings.find(
        query,
        sort=[("period", 1), ("supplier_gstin", 1), ("invoice_number", 1)],
        skip=params.offset,
        limit=params.limit,
    )
    return dump_all([SupplierFiling.model_validate(doc) for doc in docs])


@bp.post("")
def load_filings() -> tuple[list[dict[str, Any]], int]:
    ctx = current_client()
    rows = parse_body_as(FILING_BATCH)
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
    ctx.books.supplier_filings.insert_many([f.model_dump() for f in filings])
    return dump_all(filings), 201


@bp.get("/<filing_id>")
def get_filing(filing_id: str) -> dict[str, Any]:
    doc = current_client().books.supplier_filings.get(filing_id)
    if doc is None:
        not_found("supplier filing", filing_id)
    return dump(SupplierFiling.model_validate(doc))


@bp.delete("")
def delete_period() -> dict[str, int]:
    """Remove one month's filings, to reload it."""
    period = parse_query(PeriodQuery).period
    return {"deleted": current_client().books.supplier_filings.delete_many({"period": period})}
