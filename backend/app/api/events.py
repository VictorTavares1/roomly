from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.api.deps import CurrentUser, DbSession
from app.core.security import create_stream_ticket, decode_stream_ticket
from app.models.user import User
from app.services.events import event_stream

router = APIRouter(prefix="/api/events", tags=["events"])


@router.post("/ticket")
def stream_ticket(user: CurrentUser) -> dict[str, str]:
    """Bilhete de curta duração, pedido com a sessão normal."""
    return {"ticket": create_stream_ticket(user.id)}


@router.get("")
def stream(request: Request, db: DbSession, ticket: Annotated[str, Query(max_length=1000)]):
    user_id = decode_stream_ticket(ticket)
    user = db.get(User, user_id) if user_id is not None else None
    if user is None or not user.is_active:
        raise HTTPException(401, "Bilhete inválido ou expirado.")
    db.close()  # a ligação pode durar minutos e não precisa de ocupar a base de dados
    return StreamingResponse(
        event_stream(request.app.state.broker),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
