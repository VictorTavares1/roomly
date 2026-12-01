from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import auth, dashboard, health, reports, reservations, rooms, users
from app.api.errors import register_error_handlers
from app.core import config
from app.services import uploads

app = FastAPI(title="Roomly API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
register_error_handlers(app)
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(rooms.router)
app.include_router(reservations.router)
app.include_router(dashboard.router)
app.include_router(users.router)
app.include_router(reports.router)

# As imagens são públicas (um <img> não envia o token); os nomes são impossíveis de adivinhar.
uploads.reports_dir().mkdir(parents=True, exist_ok=True)
app.mount(
    f"/{uploads.PUBLIC_PREFIX}", StaticFiles(directory=uploads.reports_dir()), name="report-images"
)


@app.middleware("http")
async def no_content_sniffing(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
