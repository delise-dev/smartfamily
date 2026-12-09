from fastapi import FastAPI

app = FastAPI(title="SmartFamily Shopping Service")

@app.get("/health")
async def health_check():
    return {"status": "ok", "service": "shopping-service"}