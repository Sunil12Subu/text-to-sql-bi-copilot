"""Settings for the whole project, read from environment variables or the .env file.

Every other module calls get_settings() instead of reading os.environ directly.
"""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # SQL Server connection
    mssql_host: str = "localhost"
    mssql_port: int = 1433
    mssql_database: str = "tn_crime"

    # Admin account: ONLY for setup and loading data. Optional, so the copilot itself can run
    # without ever having the admin password (least privilege).
    mssql_sa_password: SecretStr | None = None

    # Read-only account the copilot uses to run its queries
    copilot_db_user: str = "copilot_reader"
    copilot_db_password: SecretStr


@lru_cache
def get_settings() -> Settings:
    return Settings()
