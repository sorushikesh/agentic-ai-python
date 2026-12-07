"""`books` command: apply migrations (schema, then the synthetic books), serve the API.

uv run books migrate      # BOOKS_SEED_DATA=false to apply only the schema
uv run books serve
"""

import argparse
import asyncio
from collections.abc import Sequence

import uvicorn

from books.db import books_database, connect
from books.migrations import migrate
from books.settings import Settings


async def _migrate(settings: Settings) -> None:
    mongo = connect(settings.mongo_uri)
    try:
        db = books_database(mongo, settings.database)
        applied = await migrate(db, settings.migration_profiles)
    finally:
        await mongo.close()
    if not applied:
        print("migrations: up to date")
    for migration in applied:
        print(f"migrations: applied {migration.version:04d} {migration.description}")


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="books", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="apply pending migrations, including the seed data")
    serve = commands.add_parser("serve", help="run the HTTP API")
    serve.add_argument("--reload", action="store_true")
    args = parser.parse_args(argv)

    settings = Settings()
    match args.command:
        case "migrate":
            asyncio.run(_migrate(settings))
        case "serve":
            uvicorn.run(
                "books.api:create_app",
                factory=True,
                host=settings.host,
                port=settings.port,
                reload=args.reload,
            )
