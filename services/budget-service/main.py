from fastapi import FastAPI

from app.errors import register_exception_handlers
from app.routers import budgets, categories

app = FastAPI(title="SmartFamily Budget Service")

register_exception_handlers(app)
app.include_router(budgets.router)
app.include_router(categories.router)


@app.get("/health")
async def health_check():
    return {"status": "ok", "service": "budget-service"}
