"""The MongoDB connection as a Flask extension.

`init_app` follows the usual Flask extension pattern: it stores one pooled `MongoClient`
per app in `app.extensions`, and views reach the database through `get_db()`, which
reads it from `current_app`. A test can hand the app an already-open database instead;
the app then uses it and leaves its lifecycle to the test.
"""

from typing import cast

from flask import Flask, current_app

from books.db import Database, books_database, connect

EXTENSION = "books_db"


def init_app(app: Flask, db: Database | None = None) -> None:
    if db is None:
        # MongoClient connects lazily and is fork-safe to create here: Gunicorn calls the
        # factory in each worker, so every worker process gets its own connection pool.
        db = books_database(connect(app.config["MONGO_URI"]), app.config["DATABASE"])
    app.extensions[EXTENSION] = db


def get_db() -> Database:
    return cast(Database, current_app.extensions[EXTENSION])
