"""Versioned migrations, applied in order and recorded in the `_migrations` collection.

Each migration is a module named `mNNNN_<what>.py` with a `DESCRIPTION` string and an
`async def up(db)` function. `migrate` runs the ones not yet recorded, like Flyway or
Mongock. Migrations are never edited once applied; a change is a new migration.

A module may also set `PROFILE = "<name>"`, like Mongock's `@Profile`: it then runs only
when `migrate` is given that profile, and is left unrecorded (pending) otherwise. Schema
migrations have no profile and always run; data such as the synthetic books is `seed`.
"""

import importlib
import pkgutil
import re
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass

from books.db import Database
from books.models import utc_now

MIGRATIONS = "_migrations"
_MODULE_NAME = re.compile(r"^m(\d{4})_\w+$")


@dataclass(frozen=True, slots=True)
class Migration:
    version: int
    name: str
    description: str
    up: Callable[[Database], Awaitable[None]]
    profile: str | None = None


def discover() -> list[Migration]:
    found: list[Migration] = []
    for module_info in pkgutil.iter_modules(__path__):
        match = _MODULE_NAME.match(module_info.name)
        if match is None:
            continue
        module = importlib.import_module(f"{__name__}.{module_info.name}")
        found.append(
            Migration(
                version=int(match.group(1)),
                name=module_info.name,
                description=module.DESCRIPTION,
                up=module.up,
                profile=getattr(module, "PROFILE", None),
            )
        )
    found.sort(key=lambda m: m.version)
    versions = [m.version for m in found]
    if len(set(versions)) != len(versions):
        raise RuntimeError(f"duplicate migration versions: {versions}")
    return found


async def applied_versions(db: Database) -> set[int]:
    return {int(doc["_id"]) async for doc in db[MIGRATIONS].find({}, {"_id": 1})}


async def migrate(db: Database, profiles: Collection[str] = ()) -> list[Migration]:
    """Apply every pending migration in version order; returns the ones applied.

    A migration with a profile runs only if that profile is in `profiles`.
    """
    done = await applied_versions(db)
    applied: list[Migration] = []
    for migration in discover():
        if migration.version in done:
            continue
        if migration.profile is not None and migration.profile not in profiles:
            continue
        await migration.up(db)
        await db[MIGRATIONS].insert_one(
            {
                "_id": migration.version,
                "name": migration.name,
                "description": migration.description,
                "applied_at": utc_now(),
            }
        )
        applied.append(migration)
    return applied
