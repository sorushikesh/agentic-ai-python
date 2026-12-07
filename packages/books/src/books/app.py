"""The Flask application factory.

Development: `flask --app books run --debug`, or `uv run books run --debug`.
Production: `gunicorn "books:create_app()"` (see the Dockerfile).
"""

import json
from collections.abc import Mapping
from typing import Any

from flask import Flask
from flask.json.provider import DefaultJSONProvider
from pydantic import ValidationError
from pymongo.errors import BulkWriteError, DuplicateKeyError
from werkzeug.exceptions import HTTPException

from books import extensions
from books.api import register_blueprints
from books.cli import migrate_command
from books.db import Database

DUPLICATE_KEY = 11000

type JsonError = tuple[dict[str, Any], int]


class JSONProvider(DefaultJSONProvider):
    # Keep the field order of the Pydantic models in responses.
    sort_keys = False


class BooksFlask(Flask):
    json_provider_class = JSONProvider


def create_app(
    test_config: Mapping[str, Any] | None = None, *, db: Database | None = None
) -> Flask:
    """Build the app.

    Configuration is layered: the defaults in `books.config.Config`, then the instance
    folder's `config.py` if there is one, then `BOOKS_*` environment variables. A test
    passes `test_config` instead of the last two. Given `db`, the app uses that database
    and leaves its lifecycle to the caller (the tests do this).
    """
    # A JSON API: no static files or templates.
    app = BooksFlask("books", instance_relative_config=True, static_folder=None)
    app.config.from_object("books.config.Config")
    if test_config is None:
        app.config.from_pyfile("config.py", silent=True)
        app.config.from_prefixed_env("BOOKS")
    else:
        app.config.from_mapping(test_config)

    extensions.init_app(app, db)
    register_blueprints(app)
    register_error_handlers(app)
    app.cli.add_command(migrate_command)

    @app.get("/health")
    def health() -> dict[str, str]:
        """Health check: pings the database and returns a simple status message."""
        extensions.get_db().command("ping")
        return {"status": "ok"}

    return app


def _duplicate(details: Mapping[str, Any] | None) -> JsonError:
    keys = ", ".join(sorted((details or {}).get("keyValue", {})))
    return {"detail": f"duplicate: another record has the same {keys or 'key'}"}, 409


def register_error_handlers(app: Flask) -> None:
    """Every error leaves as JSON: `{"detail": ...}` with the matching status code."""

    @app.errorhandler(HTTPException)
    def http_error(exc: HTTPException) -> JsonError:
        return {"detail": exc.description}, exc.code or 500

    @app.errorhandler(ValidationError)
    def invalid_request(exc: ValidationError) -> JsonError:
        # Through JSON, so values such as Decimal inputs serialize cleanly.
        return {"detail": json.loads(exc.json(include_url=False))}, 422

    @app.errorhandler(DuplicateKeyError)
    def duplicate_key(exc: DuplicateKeyError) -> JsonError:
        return _duplicate(exc.details)

    @app.errorhandler(BulkWriteError)
    def bulk_write(exc: BulkWriteError) -> JsonError:
        errors = exc.details.get("writeErrors", [])
        if errors and all(e.get("code") == DUPLICATE_KEY for e in errors):
            return _duplicate(errors[0])
        raise exc
