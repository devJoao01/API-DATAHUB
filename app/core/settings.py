"""Runtime settings loaded from the process environment."""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class RuntimeSettings(BaseSettings):
    """Application settings whose values are supplied by the runtime."""

    model_config = SettingsConfigDict(
        env_file=None,
        case_sensitive=True,
        extra="ignore",
    )

    db_host: str = Field(default="", validation_alias="DB_HOST")
    db_port: str = Field(default="", validation_alias="DB_PORT")
    db_name: str = Field(default="", validation_alias="DB_NAME")
    db_user: str = Field(default="", validation_alias="DB_USER")
    db_password: str = Field(default="", validation_alias="DB_PASSWORD")
    api_access_token: str = Field(default="", validation_alias="API_ACCESS_TOKEN")


def get_settings() -> RuntimeSettings:
    """Read current process settings without caching values across requests."""
    return RuntimeSettings()
