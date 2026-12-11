from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.database import engine
from app.errors import register_exception_handlers
from app.routers import audit, budgets, categories, expenses, reports

app = FastAPI(title="SmartFamily Budget Service")

register_exception_handlers(app)
app.include_router(budgets.router)
app.include_router(categories.router)
app.include_router(expenses.router)
app.include_router(reports.router)
app.include_router(audit.router)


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
        content={
            "status": "ok" if ok else "error",
            "service": "budget-service",
            "checks": checks,
        },
    )
