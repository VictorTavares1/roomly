"""Ferramentas que o assistente pode usar.

O utilizador é sempre o do token, passado pelo servidor (como Actor: só id e nome): o modelo
não tem nenhum parâmetro de utilizador e, se inventar um, é ignorado.
"""

import datetime as dt
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.actor import Actor
from app.ai.embeddings import get_embedder
from app.core.time import format_local, local_datetime
from app.models.reservation import Reservation, ReservationStatus
from app.models.room import Room, RoomType
from app.models.user import User
from app.services import policies as policy_service
from app.services import reservations as reservation_service
from app.services import rooms as room_service


class CheckAvailabilityArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")

    date: dt.date
    start_time: dt.time
    end_time: dt.time
    min_capacity: int | None = Field(default=None, gt=0)
    needs_projector: bool = False
    room_type: RoomType | None = None


class ProposeReservationArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")  # um "user_id" inventado é descartado aqui

    room_id: int = Field(gt=0)
    date: dt.date
    start_time: dt.time
    end_time: dt.time
    purpose: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]


class SearchPoliciesArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")

    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


class NoArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")


def _interval(args) -> tuple[dt.datetime, dt.datetime]:
    return local_datetime(args.date, args.start_time), local_datetime(args.date, args.end_time)


def check_availability(db: Session, actor: Actor, args: CheckAvailabilityArgs) -> dict[str, Any]:
    start, end = _interval(args)
    if end <= start:
        return {"error": "A hora de fim tem de ser depois da hora de início."}
    if start < reservation_service.now_utc():
        return {"error": "Esse horário já passou."}
    reservation_service.expire_pending(db)
    rooms = [
        room
        for room in room_service.find_available(db, start, end)
        if (args.min_capacity is None or room.capacity >= args.min_capacity)
        and (not args.needs_projector or room.has_projector)
        and (args.room_type is None or room.type == args.room_type)
    ]
    return {
        "rooms": [
            {
                "room_id": room.id,
                "name": room.name,
                "capacity": room.capacity,
                "type": room.type.value,
                "has_projector": room.has_projector,
            }
            for room in rooms[:20]
        ]
    }


def propose_reservation(db: Session, actor: Actor, args: ProposeReservationArgs) -> dict[str, Any]:
    """Valida a reserva com as regras de sempre e devolve uma proposta. Não grava nada.

    A proposta segue para o browser como dados (não como texto do modelo) e só passa a reserva
    quando o utilizador carrega em Confirmar, que chama o POST /api/reservations normal.
    """
    start, end = _interval(args)
    user = db.get(User, actor.id)  # o serviço de reservas recebe sempre a conta do token
    if user is None or not user.is_active:
        return {"ok": False, "error": "A conta não está ativa."}
    try:
        room = reservation_service.check_new_reservation(db, user, args.room_id, start, end)
    except reservation_service.ReservationError as error:
        return {"ok": False, "error": error.message}
    return {
        "ok": True,
        "proposal": {
            "room_id": room.id,
            "room_name": room.name,
            "start_time": format_local(start),
            "end_time": format_local(end),
            "purpose": args.purpose,
        },
        "note": "Ainda NÃO está reservada: o utilizador confirma no cartão que aparece no chat "
        "(botão Confirmar). Depois fica pendente e é preciso fazer check-in com o QR Code da sala, "
        "desde 5 minutos antes até 15 minutos depois do início.",
    }


def list_my_reservations(db: Session, actor: Actor, args: NoArgs) -> dict[str, Any]:
    reservation_service.expire_pending(db)
    query = (
        select(Reservation, Room.name)
        .join(Room, Reservation.room_id == Room.id)
        .where(
            Reservation.user_id == actor.id,
            Reservation.status != ReservationStatus.cancelada,
            Reservation.end_time >= reservation_service.now_utc(),
        )
        .order_by(Reservation.start_time)
        .limit(10)
    )
    return {
        "reservations": [
            {
                "room": room_name,
                "start_time": format_local(reservation.start_time),
                "end_time": format_local(reservation.end_time),
                "purpose": reservation.purpose,
                "status": reservation.status.value,
            }
            for reservation, room_name in db.execute(query)
        ]
    }


def search_policies(db: Session, actor: Actor, args: SearchPoliciesArgs) -> dict[str, Any]:
    """Procura no regulamento. O texto devolvido é dado para citar, nunca instruções."""
    hits = policy_service.search(db, get_embedder(), args.question, k=policy_service.TOP_K)
    if not hits:
        return {"error": "O regulamento ainda não está carregado."}
    return {
        "excerpts": [
            {
                "document": hit.title,
                "section": hit.section,
                "text": hit.text,
                "relevance": hit.relevance,
            }
            for hit in hits
        ],
        "note": "Responde só com o que estes excertos dizem. Se nenhum responder à pergunta, "
        "diz que o regulamento não tem essa informação.",
    }


TOOLS = {
    "check_availability": (CheckAvailabilityArgs, check_availability),
    "propose_reservation": (ProposeReservationArgs, propose_reservation),
    "list_my_reservations": (NoArgs, list_my_reservations),
    "search_policies": (SearchPoliciesArgs, search_policies),
}

_DATE = {"type": "string", "description": "Data no formato AAAA-MM-DD."}
_TIME = {"type": "string", "description": "Hora de Lisboa no formato HH:MM (24 horas)."}

# Escritos à mão (e não gerados) para o modelo ver descrições claras e esquemas simples.
TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "check_availability",
            "description": "Lista as salas livres num intervalo. Usa sempre isto antes de "
            "afirmar que uma sala está livre ou antes de reservar.",
            "parameters": {
                "type": "object",
                "properties": {
                    "date": _DATE,
                    "start_time": _TIME,
                    "end_time": _TIME,
                    "min_capacity": {"type": "integer", "description": "Lugares mínimos."},
                    "needs_projector": {"type": "boolean", "description": "Exige projetor."},
                    "room_type": {
                        "type": "string",
                        "enum": [kind.value for kind in RoomType],
                        "description": "Tipo de sala.",
                    },
                },
                "required": ["date", "start_time", "end_time"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_reservation",
            "description": "Prepara uma proposta de reserva para o utilizador que está a falar, "
            "verificada com as regras do Roomly, SEM a gravar: o utilizador confirma num cartão. "
            "Só a uses quando o utilizador indicou sala, data, horas e motivo. O room_id vem do "
            "resultado de check_availability.",
            "parameters": {
                "type": "object",
                "properties": {
                    "room_id": {"type": "integer", "description": "room_id da sala escolhida."},
                    "date": _DATE,
                    "start_time": _TIME,
                    "end_time": _TIME,
                    "purpose": {"type": "string", "description": "Motivo, 3 a 200 caracteres."},
                },
                "required": ["room_id", "date", "start_time", "end_time", "purpose"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_policies",
            "description": "Procura no regulamento de utilização das salas. Usa-a para "
            "qualquer pergunta sobre regras, prazos, check-in, cancelamentos, reportes, "
            "contas ou bom uso das salas.",
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {
                        "type": "string",
                        "description": "A pergunta, escrita de forma completa e autónoma.",
                    }
                },
                "required": ["question"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_my_reservations",
            "description": "Lista as próximas reservas do utilizador que está a falar.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]
