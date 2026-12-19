from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.database import engine
from app.errors import register_exception_handlers
from app.events import publisher
from app.metrics import setup_metrics
from app.routers import auth, families, users


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    publisher.start()  # background thread that sends events to RabbitMQ
    yield
    publisher.stop()  # sends what is left, for a few seconds


app = FastAPI(title="SmartFamily User Service", lifespan=lifespan)

register_exception_handlers(app)
setup_metrics(app)
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(families.router)


def check_database() -> str:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return "ok"
    except Exception:
        return "error"


# Plain def, not async: the database call blocks, so FastAPI runs it in a thread.
# Only our own dependencies are checked, never other microservices.
@app.get("/health", tags=["health"])
def health_check():
    checks = {"database": check_database()}
    ok = all(result == "ok" for result in checks.values())
    return JSONResponse(
        status_code=200 if ok else 503,
        content={"status": "ok" if ok else "error", "service": "user-service", "checks": checks},
    )
