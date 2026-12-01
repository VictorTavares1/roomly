"""Erros no formato que o frontend espera: {"status": "erro", "mensagem": "..."}."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.services.reservations import ReservationError


def error_response(status_code: int, message: str, headers=None) -> JSONResponse:
    return JSONResponse(
        {"status": "erro", "mensagem": message}, status_code=status_code, headers=headers
    )


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        return error_response(exc.status_code, str(exc.detail), exc.headers)

    @app.exception_handler(ReservationError)
    async def reservation_error(request: Request, exc: ReservationError) -> JSONResponse:
        return error_response(exc.status_code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Indica só os nomes dos campos, nunca os valores (podem ser passwords).
        fields = sorted({str(error["loc"][-1]) for error in exc.errors()})
        return error_response(400, f"Dados inválidos: {', '.join(fields)}.")
