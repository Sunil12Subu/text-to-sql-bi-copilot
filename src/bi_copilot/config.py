"""Settings for the whole project, read from environment variables or the .env file.

Every other module calls get_settings() instead of reading os.environ directly.
"""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # env_ignore_empty: API_KEY= (blank) means "not set", not "the key is an empty string"
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore",
                                      env_ignore_empty=True)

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

    # Claude
    anthropic_api_key: SecretStr | None = None
    llm_model: str = "claude-sonnet-5-5"   # cheaper for experiments: claude-haiku-5-5
    max_attempts: int = 3                  # SQL tries per question (1 + 2 self-corrections)
    max_rows: int = 500                    # rows returned to the user and the model

    # API: if set, every /ask call must send it in the X-API-Key header
    api_key: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
