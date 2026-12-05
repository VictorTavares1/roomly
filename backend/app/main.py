import asyncio
import signal
from contextlib import asynccontextmanager

import anyio.to_thread
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import (
    assistant,
    auth,
    dashboard,
    events,
    health,
    reports,
    reservations,
    rooms,
    users,
)
from app.api.errors import register_error_handlers
from app.core import config
from app.core.concurrency import THREADPOOL_SIZE, LimitInFlight
from app.services import uploads
from app.services.events import Broker

broker = Broker()


def close_streams_on_shutdown_signal() -> None:
    """O Uvicorn espera que as ligações abertas fechem antes de desligar.

    Como o SSE nunca fecha sozinho, avisamos as ligações assim que chega o sinal
    (sem substituir o comportamento normal do Uvicorn).
    """
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        previous = signal.getsignal(signum)

        def handler(received, frame, previous=previous):
            loop.call_soon_threadsafe(broker.close_streams)
            if callable(previous):
                previous(received, frame)

        try:
            signal.signal(signum, handler)
        except ValueError:  # só é possível na thread principal (por exemplo, não nos testes)
            return


@asynccontextmanager
async def lifespan(app: FastAPI):
    anyio.to_thread.current_default_thread_limiter().total_tokens = THREADPOOL_SIZE
    broker.start()
    close_streams_on_shutdown_signal()
    yield
    await broker.stop()


app = FastAPI(title="Roomly API", version="0.1.0", lifespan=lifespan)
app.state.broker = broker
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
# Fica à frente do CORS e dos endpoints: os pedidos a mais esperam aqui, antes de entrarem.
app.add_middleware(LimitInFlight, exclude_prefixes=("/api/events",))
register_error_handlers(app)
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(rooms.router)
app.include_router(reservations.router)
app.include_router(dashboard.router)
app.include_router(users.router)
app.include_router(reports.router)
app.include_router(events.router)
app.include_router(assistant.router)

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
