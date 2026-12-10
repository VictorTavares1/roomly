import logging
import threading
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials

from app.ai.actor import Actor
from app.ai.agent import run_assistant
from app.ai.limits import SlidingWindowLimiter
from app.ai.llm import ChatModel, GroqChatModel, LLMBusy, LLMUnavailable
from app.api.deps import authenticate, bearer
from app.core import config
from app.core.db import SessionFactory, get_session_factory
from app.schemas.assistant import ChatRequest
from app.services.reservations import now_utc

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/assistant", tags=["assistant"])

# Protege a quota do Groq: 20 mensagens por utilizador em 10 minutos.
limiter = SlidingWindowLimiter(max_events=20, window_seconds=600)

# Conversas em curso ao mesmo tempo. Cada uma ocupa uma thread enquanto espera pelo modelo; sem
# limite, conversas lentas podiam ocupar as threads de que o resto da API precisa.
slots = threading.BoundedSemaphore(config.ASSISTANT_MAX_CONCURRENT)

SessionFactoryDep = Annotated[SessionFactory, Depends(get_session_factory)]


@lru_cache
def _groq_model() -> GroqChatModel:
    return GroqChatModel(config.GROQ_API_KEY, config.GROQ_MODEL)


def get_chat_model() -> ChatModel | None:
    return _groq_model() if config.GROQ_API_KEY else None


def get_actor(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    open_session: SessionFactoryDep,
) -> Actor:
    """Autentica numa sessão curta e guarda só o id e o nome.

    Ao contrário das outras rotas, o assistente não usa a sessão do pedido: essa ficaria aberta
    (com uma ligação à base de dados) durante toda a conversa, incluindo a espera pelo modelo.
    """
    with open_session() as db:
        user = authenticate(db, credentials)
        return Actor(user.id, user.name)


def failure(status_code: int, text: str) -> JSONResponse:
    # Leva "message" porque é o campo que o chat do frontend mostra.
    body = {"type": "message", "message": text, "status": "erro", "mensagem": text}
    return JSONResponse(body, status_code=status_code)


@router.post("/chat")
def chat(
    data: ChatRequest,
    actor: Annotated[Actor, Depends(get_actor)],
    open_session: SessionFactoryDep,
    model: ChatModel | None = Depends(get_chat_model),  # noqa: B008
):
    if model is None:
        return failure(503, "O assistente não está configurado.")
    # Primeiro o lugar e só depois a quota: uma conversa recusada por falta de lugar não chega
    # ao modelo, por isso não pode gastar as mensagens do utilizador.
    if not slots.acquire(blocking=False):
        return failure(
            503, "O assistente tem muitas conversas em curso. Tenta novamente daqui a uns segundos."
        )
    try:
        if not limiter.allow(actor.id):
            return failure(
                429, "Fizeste muitos pedidos seguidos. Tenta novamente daqui a uns minutos."
            )
        reply = run_assistant(
            open_session,
            actor,
            data.message,
            data.history,
            model,
            now_utc(),
            config.ASSISTANT_DEADLINE_SECONDS,
        )
    except LLMBusy:
        return failure(
            503, "O assistente está com muitos pedidos. Tenta novamente daqui a uns segundos."
        )
    except LLMUnavailable:
        return failure(503, "O assistente está indisponível. Tenta novamente daqui a pouco.")
    finally:
        slots.release()
    body = {"type": "message", "message": reply.text}
    if reply.proposal:  # o chat mostra-a num cartão; Confirmar chama o POST /api/reservations
        body["proposal"] = reply.proposal
    return body
