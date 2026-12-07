"""Default configuration, loaded with `app.config.from_object`.

Every key can be overridden by an environment variable with the `BOOKS_` prefix (read by
`app.config.from_prefixed_env("BOOKS")`): `BOOKS_MONGO_URI`, `BOOKS_DATABASE`,
`BOOKS_SEED_DATA`. Values are parsed as JSON where they can be, so `BOOKS_SEED_DATA=false`
is the boolean `False`. The `flask` and `books` commands also read `.env` and `.flaskenv`.
"""


class Config:
    MONGO_URI = "mongodb://localhost:27017"
    DATABASE = "books"
    # Run the `seed` profile's migrations (the synthetic books) on `books migrate`.
    SEED_DATA = True
