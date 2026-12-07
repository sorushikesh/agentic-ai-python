"""FastAPI dependencies: the database and the client whose books a request works on.

Every per-client route lives under `/clients/{client_id}/...` and takes `ClientDep`, which
looks the client up (404 if it does not exist) and hands the route a `ClientBooks` already
scoped to that client. Routes never build a query on a raw collection, so they cannot
reach another client's data even when given another client's IDs.
"""

from dataclasses import dataclass
from typing import Annotated, NoReturn, cast

from fastapi import Depends, HTTPException, Path, Query, Request, status

from books.db import Database
from books.models import Client
from books.repository import ClientBooks, Clients


def get_db(request: Request) -> Database:
    return cast(Database, request.app.state.db)


DbDep = Annotated[Database, Depends(get_db)]
ClientIdPath = Annotated[str, Path(pattern=r"^C-[0-9]{3}$", examples=["C-014"])]


@dataclass(frozen=True, slots=True)
class ClientContext:
    client: Client
    books: ClientBooks


async def get_client_context(client_id: ClientIdPath, db: DbDep) -> ClientContext:
    doc = await Clients(db).get(client_id)
    if doc is None:
        not_found("client", client_id)
    return ClientContext(client=Client.model_validate(doc), books=ClientBooks(db, client_id))


ClientDep = Annotated[ClientContext, Depends(get_client_context)]
Limit = Annotated[int, Query(ge=1, le=500)]
Offset = Annotated[int, Query(ge=0)]


def not_found(kind: str, entity_id: str) -> NoReturn:
    raise HTTPException(status.HTTP_404_NOT_FOUND, f"{kind} {entity_id} not found")


def conflict(message: str) -> NoReturn:
    raise HTTPException(status.HTTP_409_CONFLICT, message)


def unprocessable(message: str) -> NoReturn:
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)
