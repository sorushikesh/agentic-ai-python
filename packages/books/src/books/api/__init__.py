"""The books HTTP API, as nested Flask blueprints.

    /clients                         clients.bp           list, create
    /clients/<client_id>             clients.client_bp    get, update; loads the client
        /ledger-heads                ledger_heads.bp      nested under client_bp
        /suppliers, /purchase-orders, /bills, /payments, /supplier-filings

`client_bp` loads the client named in the URL before any view below it runs (see
`books.api.context`), so every per-client resource is a child of it and inherits that.
"""

from flask import Flask

from books.api import bills, clients, filings, ledger_heads, payments, purchase_orders, suppliers

for child in (ledger_heads, suppliers, purchase_orders, bills, payments, filings):
    clients.client_bp.register_blueprint(child.bp)


def register_blueprints(app: Flask) -> None:
    app.register_blueprint(clients.bp)
    app.register_blueprint(clients.client_bp)
