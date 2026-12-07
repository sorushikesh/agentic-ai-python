"""Mock books of accounts: the stand-in for a real accounting system across the path.

The package exposes the Flask application factory, so `flask --app books run` and
`gunicorn "books:create_app()"` find it the standard way.
"""

from books.app import create_app

__all__ = ["create_app"]
