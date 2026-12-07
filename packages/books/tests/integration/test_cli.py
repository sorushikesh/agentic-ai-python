"""The app factory and the `migrate` command, through Flask's test helpers."""

import pytest
from flask.testing import FlaskCliRunner

from books import create_app
from books.db import Database
from books.migrations import MIGRATIONS

pytestmark = pytest.mark.integration


def test_config(db: Database) -> None:
    assert not create_app(db=db).testing
    assert create_app({"TESTING": True}, db=db).testing


def test_config_from_prefixed_env(db: Database, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOOKS_DATABASE", "elsewhere")
    monkeypatch.setenv("BOOKS_SEED_DATA", "false")
    app = create_app(db=db)
    assert (app.config["DATABASE"], app.config["SEED_DATA"]) == ("elsewhere", False)


def test_migrate_is_up_to_date_without_the_seed(runner: FlaskCliRunner) -> None:
    # The `db` fixture applied the schema; with SEED_DATA off there is nothing left to do.
    result = runner.invoke(args=["migrate"])
    assert result.exit_code == 0, result.output
    assert "migrations: up to date" in result.output


def test_migrate_applies_the_seed(db: Database, runner: FlaskCliRunner) -> None:
    runner.app.config["SEED_DATA"] = True
    result = runner.invoke(args=["migrate"])
    assert result.exit_code == 0, result.output
    assert "applied 0003" in result.output
    assert db[MIGRATIONS].count_documents({"_id": 3}) == 1
