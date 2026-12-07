from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration from environment variables prefixed BOOKS_ (or a .env file)."""

    model_config = SettingsConfigDict(env_prefix="BOOKS_", env_file=".env", extra="ignore")

    mongo_uri: str = "mongodb://localhost:27017"
    database: str = "books"
    host: str = "127.0.0.1"
    port: int = 8000
    # Run the `seed` profile's migrations (the synthetic books) on `books migrate`.
    seed_data: bool = True

    @property
    def migration_profiles(self) -> frozenset[str]:
        return frozenset({"seed"}) if self.seed_data else frozenset()
