from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    """Settings read from environment variables (DB_HOST, DB_PORT, ...)."""

    # If a setting is invalid, don't print its value (e.g. a secret) in the error.
    model_config = SettingsConfigDict(hide_input_in_errors=True)

    db_host: str = "localhost"
    db_port: int = 5432
    db_user: str
    db_password: str
    db_name: str

    # Checks the tokens signed by user-service, so it must be the same value there.
    # Required, at least 32 characters: with an empty or short secret anyone could
    # forge a token, so the service refuses to start.
    jwt_secret: SecretStr = Field(min_length=32)

    # RabbitMQ. Without RABBITMQ_HOST, events are disabled (see app/events.py).
    rabbitmq_host: str | None = None
    rabbitmq_port: int = 5672
    rabbitmq_user: str = "guest"
    rabbitmq_password: str = "guest"
    events_exchange: str = "smartfamily.events"

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.db_user,
            password=self.db_password,
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )


settings = Settings()
