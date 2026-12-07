# books

The mock books of accounts for Bills Copilot (topic 0). A Flask service over MongoDB holding several client businesses, each with its suppliers, purchase orders (if the business uses them), bills, payments, ledger heads and the supplier filings from the GST portal. It stands in for a real accounting system for the rest of the path.

## Run it

```bash
docker compose up -d --build                  # MongoDB, then the API on :8000 (migrations, including the seed data, run on start)
curl "localhost:8000/clients/C-014/bills?status=unpaid"
```

The API is plain Flask, so there are no generated OpenAPI docs: `uv run books routes` lists every URL rule, and the Postman collection in [`postman/`](postman/) has example requests.

Without Docker for the API, with only MongoDB running:

```bash
uv sync
uv run books migrate             # schema, then the synthetic books (BOOKS_SEED_DATA=false to skip them)
uv run books run --debug         # Flask development server on :8000, with reload and the debugger
```

`books` is the Flask CLI bound to this app (a `FlaskGroup`), so `flask --app books run --debug` does the same, and `books shell` and `books routes` work as usual. The development server is for development only: the Docker image serves the app with Gunicorn (`gunicorn "books:create_app()"`).

## Configuration

The app follows the usual Flask layout:

| Piece | Where |
| --- | --- |
| Application factory | `create_app()` in [`app.py`](src/books/app.py), exported by the `books` package so `--app books` finds it |
| Blueprints, one per resource | [`api/`](src/books/api/): `clients`, and `client` (`/clients/<client_id>`) with every per-client blueprint nested under it |
| Defaults | `Config` in [`config.py`](src/books/config.py), loaded with `app.config.from_object` |
| Per-deployment settings | `config.py` in the [instance folder](https://flask.palletsprojects.com/en/stable/config/#instance-folders), optional and never committed |
| Overrides | `BOOKS_*` environment variables, read with `app.config.from_prefixed_env("BOOKS")` |
| Errors | handlers in `app.py`: every error is JSON, `{"detail": ...}` |
| MongoDB client | an extension in [`extensions.py`](src/books/extensions.py): `init_app(app)`, then `get_db()` in views |
| CLI commands | [`cli.py`](src/books/cli.py): `migrate`, registered on `app.cli` |

| Variable | Default | Meaning |
| --- | --- | --- |
| `BOOKS_MONGO_URI` | `mongodb://localhost:27017` | MongoDB connection string |
| `BOOKS_DATABASE` | `books` | database name |
| `BOOKS_SEED_DATA` | `true` | `books migrate` also loads the synthetic books |

The `flask` and `books` commands read `.env` (private, not committed) and `.flaskenv` (public Flask CLI settings such as `FLASK_RUN_PORT`, committed) from the repository root. Gunicorn does not read either: in Docker the settings come from the Compose `environment`.

## Checks

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest                    # integration tests start MongoDB with Testcontainers
```

[`conftest.py`](tests/conftest.py) has the standard Flask fixtures: `app` (`create_app({"TESTING": True}, db=...)`), `client` (`app.test_client()`, so no server runs) and `runner` (`app.test_cli_runner()`, for the `migrate` command). The integration tests need Docker, or `BOOKS_TEST_MONGO_URI` pointing at a MongoDB you run. Without either they are skipped locally. CI sets `BOOKS_REQUIRE_INTEGRATION=1`, so there they fail instead of skipping.

## API

Everything about a client lives under `/clients/{client_id}`:

| Resource | Routes |
| --- | --- |
| `/clients` | list, create, get, update |
| `.../ledger-heads` | list, create, get, update, delete (not while bills use it) |
| `.../suppliers` | list (`gstin`, `msme_category`), create, get, update, delete (not while it has bills) |
| `.../purchase-orders` | list (`status`, `supplier_id`), create (only if the client uses them), get, update status, delete |
| `.../bills` | list (`status`, `supplier_id`, `bill_date_from`/`to`, `overdue`, `as_of`), create, get, update, delete (not once paid) |
| `.../payments` | list (`bill_id`, `supplier_id`, `paid_from`/`to`), create, get, reverse (delete) |
| `.../supplier-filings` | list (`period`, `supplier_gstin`), load a batch, get, delete a period to reload it |

Request bodies are read with `request.get_json()`: a body that is not JSON is a `400`, and one sent without `Content-Type: application/json` a `415`. Bodies and query strings are then validated with Pydantic models. A failure is a `422` whose `detail` lists each error; every other error is JSON too, as `{"detail": "..."}`. A malformed client ID is a `422`, an unknown one a `404`.

Money is sent and returned as strings (`"92925.00"`), so no client reads it as a float. When a bill is created, the books compute its taxable value, CGST, SGST or IGST and total, and its due date from the supplier's terms. A bill's status moves to `partially_paid` or `paid` only through payments.

## Design notes

**One client's data stays with that client.** Every per-client blueprint is nested under the `client` blueprint, `/clients/<client_id>`. Its URL value preprocessor runs before any view below it: it looks up the client ([`api/context.py`](src/books/api/context.py)) and puts on `g` a `ClientBooks`, whose collections add `client_id` to every query and set it on every insert ([`repository.py`](src/books/repository.py)). Views read it with `current_client()`, never see `client_id`, and never query a raw collection. Another client's ID behaves as if it does not exist: 404 when read, 422 when used as a reference. [`test_tenant_isolation.py`](tests/integration/test_tenant_isolation.py) tries this for every resource.

**Money is `Decimal`, stored as `Decimal128`.** GST is computed per line and rounded half-up to the paisa ([`money.py`](src/books/money.py)). PyMongo codecs convert `Decimal` to `Decimal128` and `date` to a BSON date ([`db.py`](src/books/db.py)), and the `$jsonSchema` validators reject a double in any money field. The reference values are in [`test_money.py`](tests/unit/test_money.py).

**The schema lives in versioned migrations.** `migrations/m0001_collections.py` sets a `$jsonSchema` validator on each collection: required fields, no unknown fields, money as `decimal`, and `client_id` on every per-client document. `m0002_indexes.py` adds compound indexes, each starting with `client_id`. `m0003_seed_data.py` loads the synthetic books (see below). `books migrate` applies the pending migrations and records them in `_migrations`. Once a migration is applied it is never edited; a change goes in a new migration. A migration can set `PROFILE`, like Mongock's `@Profile`: it then runs only when that profile is on. The seed data is in the `seed` profile, which `books migrate` turns on unless `BOOKS_SEED_DATA=false`; the tests migrate without it.

**Synchronous, like Flask itself.** Views are plain functions over PyMongo's `MongoClient`, which is thread-safe and pooled: one client per process, created in `create_app`, so each Gunicorn worker has its own pool. Gunicorn runs two workers with four threads each.

**Payments update the bill atomically.** A payment adds to the bill's `amount_paid` and recomputes its status in one conditional `find_one_and_update`. The update applies only if the bill is open and would not be overpaid, so two concurrent payments cannot overpay it. The payment document is written next, and the bill update is undone if that write fails. A multi-document transaction (which needs a replica set) would make the pair fully atomic; topic 13 comes back to that.

## The seed

The seed is a data migration, `m0003_seed_data.py`, applied once by `books migrate` like a Mongock change unit. It writes the books of six synthetic clients (C-011 to C-016, including C-014) with deterministic data, generated with seed 7 as of 2026-12-01: the same config always produces the same documents. Bills cover the four whole months before the as-of date (2026-08 to 2026-11). Clients the seed does not know about are left alone. To load different data, add a new data migration with its own `SeedConfig`; to load these books again, delete version 3 from `_migrations` and migrate.

On top of ordinary books, each client gets these planted cases:

| Case | What it looks like | Used in |
| --- | --- | --- |
| `wrong_gstin` | a supplier's GSTIN mistyped in the supplier record (every bill carries it), and one bill with a mistyped GSTIN; both fail the checksum, while the supplier files under the real one | 3, 7, 11 |
| `missing_from_filing` | bills the supplier never reported, two of them in the latest month | 7, 9 |
| `tax_mismatch` | a bill the supplier reported with a different taxable value | 7 |
| `missing_from_books` | an invoice the supplier reported that nobody entered | 7 |
| `near_duplicate` | the same bill entered twice, with a changed number (`INV-0042` / `INV0042`) and date | 7, 11 |
| `overdue_msme` | unpaid bills to micro and small suppliers, past the 45-day limit | 5, 14 |

Each case is recorded in the `seed_cases` collection: an answer key for tests and evals. The API does not serve it, so agents cannot read the answers. All names, GSTINs, bank details and amounts are synthetic, and email addresses use `example.com`.
