"""The `books` command: the Flask CLI for this app, plus `migrate`.

- `uv run books migrate`: the schema, then the synthetic books (`BOOKS_SEED_DATA=false`
  applies only the schema)
- `uv run books run --debug`: the development server, with reload and the debugger
- `uv run books routes`: every URL rule

`books` is a `FlaskGroup` bound to `create_app`, so it is the same as
`flask --app books <command>`, and it reads `.env` and `.flaskenv` the same way.
"""

import click
from flask import Flask, current_app
from flask.cli import FlaskGroup, with_appcontext

from books.extensions import get_db
from books.migrations import migrate


@click.command("migrate")
@with_appcontext
def migrate_command() -> None:
    """Apply pending migrations, including the seed data unless BOOKS_SEED_DATA=false."""
    profiles = frozenset({"seed"}) if current_app.config["SEED_DATA"] else frozenset()
    applied = migrate(get_db(), profiles)
    if not applied:
        click.echo("migrations: up to date")
    for migration in applied:
        click.echo(f"migrations: applied {migration.version:04d} {migration.description}")


def _create_app() -> Flask:
    from books import create_app  # imported here: books.app imports this module

    return create_app()


main = FlaskGroup(create_app=_create_app, help="Mock books of accounts for Bills Copilot.")
