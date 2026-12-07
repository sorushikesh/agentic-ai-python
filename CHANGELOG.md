# Changelog

One entry per topic tag.

## Unreleased: topic 0, Python for Java developers

### Added
- uv workspace with shared Ruff, `mypy --strict` and pytest settings, and a GitHub Actions workflow running them on every push.
- `packages/books`: mock books of accounts as a Flask and MongoDB service (application factory, one blueprint per resource, Gunicorn in Docker), with suppliers, purchase orders, bills, payments, ledger heads and supplier filings for many clients.
- `$jsonSchema` validators and client-scoped indexes, applied by versioned migrations (`books migrate`).
- Seed data as a migration in a `seed` profile (like a Mongock change unit, applied by `books migrate`) that generates six synthetic clients and plants wrong GSTINs, bills missing from suppliers' filings, tax mismatches, near-duplicate bills and overdue payments to micro and small suppliers, with an answer key.
- Docker Compose with MongoDB and the books service.

### Changed
- The books service moved from FastAPI and the PyMongo Async API to Flask and synchronous PyMongo. Configuration is `app.config` (`BOOKS_*` variables, `.flaskenv`), the app factory is exported by the `books` package (`flask --app books run`, `gunicorn "books:create_app()"`), per-client blueprints are nested under `/clients/<client_id>`, `books` is the Flask CLI (`books run`, `books migrate`, `books routes`), and the generated OpenAPI docs at `/docs` are gone.
