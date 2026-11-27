from fastapi import FastAPI

from app.api import health

app = FastAPI(title="Roomly API", version="0.1.0")
app.include_router(health.router)
