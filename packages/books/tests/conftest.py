"""Shared fixtures.

Integration tests need a real MongoDB. By default one is started in Docker with
Testcontainers, once per test session. Set BOOKS_TEST_MONGO_URI to use a MongoDB you
already run instead. Without Docker the integration tests are skipped, unless
BOOKS_REQUIRE_INTEGRATION=1 (set in CI), which turns the skip into a failure.
"""

import os
from collections.abc import AsyncIterator, Iterator
from uuid import uuid4

import httpx
import pytest

from books.api import create_app
from books.db import Database, books_database, connect
from books.migrations import migrate

MONGO_IMAGE = "mongo:8.0"


@pytest.fixture(scope="session")
def mongo_uri() -> Iterator[str]:
    if uri := os.environ.get("BOOKS_TEST_MONGO_URI"):
        yield uri
        return

    from testcontainers.community.mongodb import MongoDbContainer

    try:
        container = MongoDbContainer(MONGO_IMAGE)
        container.start()
    except Exception as exc:
        if os.environ.get("BOOKS_REQUIRE_INTEGRATION") == "1":
            raise
        pytest.skip(f"no MongoDB for integration tests (Docker unavailable: {exc})")
    try:
        yield container.get_connection_url()
    finally:
        container.stop()


@pytest.fixture
async def db(mongo_uri: str) -> AsyncIterator[Database]:
    """A fresh, migrated database for one test, dropped afterwards."""
    client = connect(mongo_uri)
    name = f"books_test_{uuid4().hex[:12]}"
    database = books_database(client, name)
    await migrate(database)
    try:
        yield database
    finally:
        await client.drop_database(name)
        await client.close()


@pytest.fixture
async def api(db: Database) -> AsyncIterator[httpx.AsyncClient]:
    """An HTTP client talking to the app in-process, backed by `db`."""
    transport = httpx.ASGITransport(app=create_app(db=db))
    async with httpx.AsyncClient(transport=transport, base_url="http://books") as client:
        yield client
