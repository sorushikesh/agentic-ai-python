"""What every view shares: the client a request works on, request parsing and errors.

Every per-client blueprint is nested under `client_bp` (`/clients/<client_id>`), whose URL
value preprocessor calls `load_client` before any view runs. It checks the ID's shape
(422), looks the client up (404 if it does not exist) and puts a `ClientBooks` already
scoped to that client on `g`. Views read it with `current_client()` and never see
`client_id` or build a query on a raw collection, so they cannot reach another client's
data even when given another client's IDs.

Request bodies are read with `request.get_json()`, so a body that is not JSON is a 415 or
400 from Flask itself. Bodies and query strings are then validated with Pydantic models;
a failure becomes a 422 (see `books.app`). Errors are returned as `{"detail": ...}`.
"""

import re
from dataclasses import dataclass
from typing import Any, NoReturn, cast

from flask import abort, g, request
from pydantic import BaseModel, Field, TypeAdapter

from books.extensions import get_db
from books.models import Client
from books.repository import ClientBooks, Clients

CLIENT_ID = re.compile(r"^C-[0-9]{3}$")


@dataclass(frozen=True, slots=True)
class ClientContext:
    client: Client
    books: ClientBooks


def load_client(client_id: str) -> None:
    """Load the client for this request onto `g`, or abort with 422 or 404."""
    if not CLIENT_ID.match(client_id):
        unprocessable(f"client_id {client_id!r} must look like C-014")
    db = get_db()
    doc = Clients(db).get(client_id)
    if doc is None:
        not_found("client", client_id)
    g.client_context = ClientContext(
        client=Client.model_validate(doc), books=ClientBooks(db, client_id)
    )


def current_client() -> ClientContext:
    return cast(ClientContext, g.client_context)


class Page(BaseModel):
    """Paging query parameters shared by the list routes. Unknown parameters are ignored."""

    limit: int = Field(100, ge=1, le=500)
    offset: int = Field(0, ge=0)


def parse_query[M: BaseModel](model: type[M]) -> M:
    return model.model_validate(request.args.to_dict())


def parse_body[M: BaseModel](model: type[M]) -> M:
    return model.model_validate(request.get_json())


def parse_body_as[T](adapter: TypeAdapter[T]) -> T:
    return adapter.validate_python(request.get_json())


def dump(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json")


def dump_all(models: list[Any]) -> list[dict[str, Any]]:
    return [dump(model) for model in models]


def not_found(kind: str, entity_id: str) -> NoReturn:
    abort(404, f"{kind} {entity_id} not found")


def conflict(message: str) -> NoReturn:
    abort(409, message)


def unprocessable(message: str) -> NoReturn:
    abort(422, message)
