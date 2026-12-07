"""A client's ledger heads: the expense and asset accounts that bill lines are booked to."""

from typing import Any

from flask import Blueprint

from books.api.context import (
    conflict,
    current_client,
    dump,
    dump_all,
    not_found,
    parse_body,
)
from books.models import LedgerHead, LedgerHeadIn, LedgerHeadUpdate
from books.repository import LEDGER_HEADS, new_id

bp = Blueprint("ledger_heads", __name__, url_prefix="/ledger-heads")


@bp.get("")
def list_ledger_heads() -> list[dict[str, Any]]:
    docs = current_client().books.ledger_heads.find(sort=[("code", 1)])
    return dump_all([LedgerHead.model_validate(doc) for doc in docs])


@bp.post("")
def create_ledger_head() -> tuple[dict[str, Any], int]:
    ctx = current_client()
    data = parse_body(LedgerHeadIn)
    head = LedgerHead(**data.model_dump(), id=new_id(LEDGER_HEADS), client_id=ctx.client.id)
    ctx.books.ledger_heads.insert(head.model_dump())
    return dump(head), 201


@bp.get("/<ledger_head_id>")
def get_ledger_head(ledger_head_id: str) -> dict[str, Any]:
    doc = current_client().books.ledger_heads.get(ledger_head_id)
    if doc is None:
        not_found("ledger head", ledger_head_id)
    return dump(LedgerHead.model_validate(doc))


@bp.patch("/<ledger_head_id>")
def update_ledger_head(ledger_head_id: str) -> dict[str, Any]:
    heads = current_client().books.ledger_heads
    changes = parse_body(LedgerHeadUpdate).model_dump(exclude_unset=True, exclude_none=True)
    doc = heads.update(ledger_head_id, {"$set": changes}) if changes else heads.get(ledger_head_id)
    if doc is None:
        not_found("ledger head", ledger_head_id)
    return dump(LedgerHead.model_validate(doc))


@bp.delete("/<ledger_head_id>")
def delete_ledger_head(ledger_head_id: str) -> tuple[str, int]:
    books = current_client().books
    doc = books.ledger_heads.get(ledger_head_id)
    if doc is None:
        not_found("ledger head", ledger_head_id)
    if books.bills.count({"lines.ledger_head_code": doc["code"]}):
        conflict(f"ledger head {doc['code']} is used by bills and cannot be deleted")
    books.ledger_heads.delete(ledger_head_id)
    return "", 204
