from pydantic_settings import BaseSettings
from sqlalchemy import URL


class Settings(BaseSettings):
    """Settings read from environment variables (DB_HOST, DB_PORT, ...)."""

    db_host: str = "localhost"
    db_port: int = 5432
    db_user: str
    db_password: str
    db_name: str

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
