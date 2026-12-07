# Changelog

One entry per topic tag.

## Unreleased: topic 0, Python for Java developers

### Added
- uv workspace with shared Ruff, `mypy --strict` and pytest settings, and a GitHub Actions workflow running them on every push.
- `packages/books`: mock books of accounts as a FastAPI and MongoDB service, with suppliers, purchase orders, bills, payments, ledger heads and supplier filings for many clients.
- `$jsonSchema` validators and client-scoped indexes, applied by versioned migrations (`books migrate`).
- Seed data as a migration in a `seed` profile (like a Mongock change unit, applied by `books migrate`) that generates six synthetic clients and plants wrong GSTINs, bills missing from suppliers' filings, tax mismatches, near-duplicate bills and overdue payments to micro and small suppliers, with an answer key.
- Docker Compose with MongoDB and the books service.
