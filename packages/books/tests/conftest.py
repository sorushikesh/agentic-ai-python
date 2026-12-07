"""Shared fixtures.

Integration tests need a real MongoDB. By default one is started in Docker with
Testcontainers, once per test session. Set BOOKS_TEST_MONGO_URI to use a MongoDB you
already run instead. Without Docker the integration tests are skipped, unless
BOOKS_REQUIRE_INTEGRATION=1 (set in CI), which turns the skip into a failure.
"""

import os
from collections.abc import Iterator
from uuid import uuid4

import pytest
from flask import Flask
from flask.testing import FlaskClient, FlaskCliRunner

from books import create_app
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
def db(mongo_uri: str) -> Iterator[Database]:
    """A fresh, migrated database for one test, dropped afterwards."""
    client = connect(mongo_uri)
    name = f"books_test_{uuid4().hex[:12]}"
    database = books_database(client, name)
    migrate(database)
    try:
        yield database
    finally:
        client.drop_database(name)
        client.close()


@pytest.fixture
def app(db: Database) -> Flask:
    """The app in testing mode, backed by `db`."""
    return create_app({"TESTING": True, "SEED_DATA": False}, db=db)


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    """Flask's test client: requests go to the app in-process, without a server."""
    return app.test_client()


@pytest.fixture
def runner(app: Flask) -> FlaskCliRunner:
    """Flask's CLI runner: invokes the app's commands, such as `migrate`, in-process."""
    return app.test_cli_runner()
