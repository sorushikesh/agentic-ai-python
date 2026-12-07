from fastapi import APIRouter, status

from books.api.deps import ClientDep, DbDep, conflict
from books.models import Client, ClientIn, ClientUpdate, utc_now
from books.repository import Clients

router = APIRouter(prefix="/clients", tags=["clients"])


"""
List, create, retrieve, and update clients.
"""
@router.get("")
async def list_clients(db: DbDep) -> list[Client]:
    return [Client.model_validate(doc) for doc in await Clients(db).list()]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_client(data: ClientIn, db: DbDep) -> Client:
    clients = Clients(db)
    if await clients.get(data.id) is not None:
        conflict(f"client {data.id} already exists")
    client = Client(**data.model_dump(), created_at=utc_now())
    await clients.insert(client.model_dump())
    return client


@router.get("/{client_id}")
async def get_client(ctx: ClientDep) -> Client:
    return ctx.client


@router.patch("/{client_id}")
async def update_client(data: ClientUpdate, ctx: ClientDep, db: DbDep) -> Client:
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        return ctx.client
    doc = await Clients(db).update(ctx.client.id, changes)
    return Client.model_validate(doc)
