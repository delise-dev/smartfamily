from fastapi import FastAPI

app = FastAPI(title="SmartFamily Budget Service")


@app.get("/health")
async def health_check():
    return {"status": "ok", "service": "budget-service"}
