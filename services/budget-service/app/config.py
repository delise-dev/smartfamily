from pydantic_settings import BaseSettings
from sqlalchemy import URL


class Settings(BaseSettings):
    """Settings read from environment variables (DB_HOST, DB_PORT, ...)."""

    db_host: str = "localhost"
    db_port: int = 5432
    db_user: str
    db_password: str
    db_name: str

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
