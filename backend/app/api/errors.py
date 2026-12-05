"""Erros no formato que o frontend espera: {"status": "erro", "mensagem": "..."}."""

import logging
import secrets

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.services.passwords import WeakPassword
from app.services.reservations import ReservationError

logger = logging.getLogger(__name__)


def error_response(status_code: int, message: str, headers=None) -> JSONResponse:
    return JSONResponse(
        {"status": "erro", "mensagem": message}, status_code=status_code, headers=headers
    )


class CatchUnexpectedErrors:
    """Um erro não previsto vira uma resposta 500 no formato do frontend, sem detalhes internos.

    A resposta leva um código; o erro completo (com o traceback) fica só no log, com o mesmo
    código, para se encontrar quando alguém o reportar. Tem de ficar por dentro do CORS: o
    tratamento por defeito do Starlette fica por fora, e o browser bloqueava a resposta.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = False

        async def send_and_track(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, send_and_track)
        except Exception:
            request_id = secrets.token_hex(6)
            logger.exception(
                "Erro inesperado no pedido %s (%s %s)", request_id, scope["method"], scope["path"]
            )
            if started:  # a resposta já começou (ex.: tempo real): só resta fechar a ligação
                raise
            response = error_response(
                500,
                f"Erro interno do servidor. Se voltar a acontecer, indica o código {request_id}.",
                headers={"X-Request-ID": request_id},
            )
            await response(scope, receive, send)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        return error_response(exc.status_code, str(exc.detail), exc.headers)

    @app.exception_handler(ReservationError)
    async def reservation_error(request: Request, exc: ReservationError) -> JSONResponse:
        return error_response(exc.status_code, exc.message)

    @app.exception_handler(WeakPassword)
    async def weak_password(request: Request, exc: WeakPassword) -> JSONResponse:
        # A mensagem explica o motivo e nunca inclui a palavra-passe.
        return error_response(400, str(exc))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Indica só os nomes dos campos, nunca os valores (podem ser passwords).
        fields = sorted({str(error["loc"][-1]) for error in exc.errors()})
        return error_response(400, f"Dados inválidos: {', '.join(fields)}.")
