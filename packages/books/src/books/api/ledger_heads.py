from fastapi import APIRouter, Response, status

from books.api.deps import ClientDep, conflict, not_found
from books.models import LedgerHead, LedgerHeadIn, LedgerHeadUpdate
from books.repository import LEDGER_HEADS, new_id

router = APIRouter(prefix="/clients/{client_id}/ledger-heads", tags=["ledger heads"])


@router.get("")
async def list_ledger_heads(ctx: ClientDep) -> list[LedgerHead]:
    docs = await ctx.books.ledger_heads.find(sort=[("code", 1)])
    return [LedgerHead.model_validate(doc) for doc in docs]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_ledger_head(data: LedgerHeadIn, ctx: ClientDep) -> LedgerHead:
    head = LedgerHead(**data.model_dump(), id=new_id(LEDGER_HEADS), client_id=ctx.client.id)
    await ctx.books.ledger_heads.insert(head.model_dump())
    return head


@router.get("/{ledger_head_id}")
async def get_ledger_head(ledger_head_id: str, ctx: ClientDep) -> LedgerHead:
    doc = await ctx.books.ledger_heads.get(ledger_head_id)
    if doc is None:
        not_found("ledger head", ledger_head_id)
    return LedgerHead.model_validate(doc)


@router.patch("/{ledger_head_id}")
async def update_ledger_head(
    ledger_head_id: str, data: LedgerHeadUpdate, ctx: ClientDep
) -> LedgerHead:
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    doc = (
        await ctx.books.ledger_heads.update(ledger_head_id, {"$set": changes})
        if changes
        else await ctx.books.ledger_heads.get(ledger_head_id)
    )
    if doc is None:
        not_found("ledger head", ledger_head_id)
    return LedgerHead.model_validate(doc)


@router.delete("/{ledger_head_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_ledger_head(ledger_head_id: str, ctx: ClientDep) -> Response:
    doc = await ctx.books.ledger_heads.get(ledger_head_id)
    if doc is None:
        not_found("ledger head", ledger_head_id)
    if await ctx.books.bills.count({"lines.ledger_head_code": doc["code"]}):
        conflict(f"ledger head {doc['code']} is used by bills and cannot be deleted")
    await ctx.books.ledger_heads.delete(ledger_head_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
