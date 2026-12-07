"""Load the synthetic books: six clients (C-011 to C-016) with planted awkward cases.

A data change unit in the `seed` profile, so it runs only where that profile is on
(the `books` CLI and Docker by default; set BOOKS_SEED_DATA=false to skip it). Tests
migrate without it and start from an empty database.

The seed and as-of date are pinned here rather than taken from `SeedConfig`'s defaults,
so changing those defaults never changes what this migration meant. Like any applied
migration it runs once: for different data, add a new data migration.

Loading replaces only these six clients' books and leaves every other client alone, so
re-running it after a failure part-way is safe.
"""

from datetime import date

from books.db import Database
from books.seed import SeedConfig, seed_database

DESCRIPTION = "synthetic books for C-011 to C-016"
PROFILE = "seed"

CONFIG = SeedConfig(seed=7, as_of=date(2026, 12, 1))


async def up(db: Database) -> None:
    await seed_database(db, CONFIG)
