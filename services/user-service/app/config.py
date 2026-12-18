from pydantic_settings import BaseSettings
from sqlalchemy import URL


class Settings(BaseSettings):
    """Settings read from environment variables (DB_HOST, JWT_SECRET, ...)."""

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

    # JWT. user-service SIGNS the tokens; the other services check them with the
    # same secret (HS256, shared JWT_SECRET). The service refuses to start without it.
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    bcrypt_rounds: int = 12  # cost of password hashing; tests lower it
    invite_ttl_hours: int = 72

    # OAuth. A provider without client id/secret answers 501.
    oauth_redirect_base: str = "http://localhost:8001"
    google_client_id: str | None = None
    google_client_secret: str | None = None
    facebook_client_id: str | None = None
    facebook_client_secret: str | None = None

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
