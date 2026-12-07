"""List, create, retrieve and update clients: the businesses whose books these are.

`bp` holds the collection routes. `client_bp` is one client, `/clients/<client_id>`: the
parent of every per-client blueprint, so the client is loaded once, here, for all of them.
"""

from typing import Any

from flask import Blueprint

from books.api.context import conflict, current_client, dump, dump_all, load_client, parse_body
from books.extensions import get_db
from books.models import Client, ClientIn, ClientUpdate, utc_now
from books.repository import Clients

bp = Blueprint("clients", __name__, url_prefix="/clients")
client_bp = Blueprint("client", __name__, url_prefix="/clients/<client_id>")


@client_bp.url_value_preprocessor
def pull_client(_endpoint: str | None, values: dict[str, Any] | None) -> None:
    """Runs before every view of `client_bp` and its children: views never see `client_id`."""
    if values is not None and "client_id" in values:
        load_client(values.pop("client_id"))


@bp.get("")
def list_clients() -> list[dict[str, Any]]:
    return dump_all([Client.model_validate(doc) for doc in Clients(get_db()).list()])


@bp.post("")
def create_client() -> tuple[dict[str, Any], int]:
    data = parse_body(ClientIn)
    clients = Clients(get_db())
    if clients.get(data.id) is not None:
        conflict(f"client {data.id} already exists")
    client = Client(**data.model_dump(), created_at=utc_now())
    clients.insert(client.model_dump())
    return dump(client), 201


@client_bp.get("")
def get_client() -> dict[str, Any]:
    return dump(current_client().client)


@client_bp.patch("")
def update_client() -> dict[str, Any]:
    client = current_client().client
    changes = parse_body(ClientUpdate).model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        return dump(client)
    doc = Clients(get_db()).update(client.id, changes)
    return dump(Client.model_validate(doc))
