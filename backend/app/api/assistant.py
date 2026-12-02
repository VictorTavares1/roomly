import logging
from functools import lru_cache

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.ai.agent import run_assistant
from app.ai.limits import SlidingWindowLimiter
from app.ai.llm import ChatModel, GroqChatModel, LLMBusy, LLMUnavailable
from app.api.deps import CurrentUser, DbSession
from app.core import config
from app.schemas.assistant import ChatRequest
from app.services.reservations import now_utc

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/assistant", tags=["assistant"])

# Protege a quota do Groq: 20 mensagens por utilizador em 10 minutos.
limiter = SlidingWindowLimiter(max_events=20, window_seconds=600)


@lru_cache
def _groq_model() -> GroqChatModel:
    return GroqChatModel(config.GROQ_API_KEY, config.GROQ_MODEL)


def get_chat_model() -> ChatModel | None:
    return _groq_model() if config.GROQ_API_KEY else None


def failure(status_code: int, text: str) -> JSONResponse:
    # Leva "message" porque é o campo que o chat do frontend mostra.
    body = {"type": "message", "message": text, "status": "erro", "mensagem": text}
    return JSONResponse(body, status_code=status_code)


@router.post("/chat")
def chat(
    data: ChatRequest,
    db: DbSession,
    user: CurrentUser,
    model: ChatModel | None = Depends(get_chat_model),  # noqa: B008
):
    if model is None:
        return failure(503, "O assistente não está configurado.")
    if not limiter.allow(user.id):
        return failure(429, "Fizeste muitos pedidos seguidos. Tenta novamente daqui a uns minutos.")
    try:
        reply = run_assistant(db, user, data.message, data.history, model, now_utc())
    except LLMBusy:
        return failure(
            503, "O assistente está com muitos pedidos. Tenta novamente daqui a uns segundos."
        )
    except LLMUnavailable:
        return failure(503, "O assistente está indisponível. Tenta novamente daqui a pouco.")
    return {"type": "message", "message": reply}
