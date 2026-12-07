"""The books HTTP API. `create_app()` is the entry point; OpenAPI docs are served at /docs."""

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from pymongo.errors import BulkWriteError, DuplicateKeyError

from books.api import bills, clients, filings, ledger_heads, payments, purchase_orders, suppliers
from books.api.deps import DbDep
from books.db import Database, books_database, connect
from books.settings import Settings

DUPLICATE_KEY = 11000


def _duplicate(details: Mapping[str, Any] | None) -> JSONResponse:
    keys = ", ".join(sorted((details or {}).get("keyValue", {})))
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={"detail": f"duplicate: another record has the same {keys or 'key'}"},
    )


def create_app(settings: Settings | None = None, *, db: Database | None = None) -> FastAPI:
    """Build the app.

    Given `db`, the app uses that database and leaves its lifecycle to the caller (tests do
    this). Otherwise it connects with `settings` on startup and disconnects on shutdown.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if db is not None:
            yield
            return
        config = settings or Settings()
        mongo = connect(config.mongo_uri)
        app.state.db = books_database(mongo, config.database)
        try:
            yield
        finally:
            await mongo.close()

    app = FastAPI(
        title="Books",
        summary="Mock books of accounts for many client businesses.",
        version="0.1.0",
        lifespan=lifespan,
    )
    if db is not None:
        app.state.db = db

    for module in (clients, ledger_heads, suppliers, purchase_orders, bills, payments, filings):
        app.include_router(module.router)

    @app.exception_handler(DuplicateKeyError)
    async def duplicate_key(_: Request, exc: DuplicateKeyError) -> JSONResponse:
        return _duplicate(exc.details)

    @app.exception_handler(BulkWriteError)
    async def bulk_write(_: Request, exc: BulkWriteError) -> JSONResponse:
        errors = exc.details.get("writeErrors", [])
        if errors and all(e.get("code") == DUPLICATE_KEY for e in errors):
            return _duplicate(errors[0])
        raise exc


    """
    Health check endpoint. 
    It pings the database and returns a simple status message.
    """
    @app.get("/health", tags=["health"])
    async def health(db: DbDep) -> dict[str, str]:
        await db.command("ping")
        return {"status": "ok"}

    return app
