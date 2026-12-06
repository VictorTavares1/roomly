from datetime import datetime
from typing import Annotated

from pydantic import (
    AfterValidator,
    AliasChoices,
    BaseModel,
    Field,
    PlainSerializer,
    StringConstraints,
)

from app.core.time import assume_local, format_local
from app.models.reservation import ReservationStatus
from app.models.room import RoomType
from app.schemas.auth import Message

# Entrada: hora de Lisboa se vier sem fuso. Saída: sempre hora de Lisboa.
LocalInput = Annotated[datetime, AfterValidator(assume_local)]
LocalOutput = Annotated[datetime, PlainSerializer(format_local, return_type=str)]


class ReservationData(BaseModel):
    # O frontend envia "rooms_id". Um "user_id" enviado pelo cliente é ignorado.
    room_id: int = Field(gt=0, validation_alias=AliasChoices("room_id", "rooms_id"))
    start_time: LocalInput
    end_time: LocalInput
    # Os espaços são retirados antes de medir o tamanho.
    purpose: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]


class ReservationUpdate(ReservationData):
    id: int = Field(gt=0)


class ReservationId(BaseModel):
    id: int = Field(gt=0)


class CheckInRequest(BaseModel):
    qr_token: str = Field(min_length=1, max_length=128)


class CheckInResponse(Message):
    reservation_id: int
    room_name: str
    start_time: LocalOutput
    end_time: LocalOutput


class ReservationPeriod(BaseModel):
    id: int
    room_id: int
    start_time: LocalOutput
    end_time: LocalOutput


class ReservationPublic(BaseModel):
    """Uma reserva de outra pessoa: só a sala, o horário e o estado (sem motivo nem quem)."""

    room_id: int
    room_name: str
    start_time: LocalOutput
    end_time: LocalOutput
    status: ReservationStatus


class CalendarEvent(ReservationPeriod):
    room_name: str
    user_name: str


class RoomReservation(ReservationPeriod):
    purpose: str
    status: ReservationStatus
    user_name: str


class ReservationAdminView(ReservationPeriod):
    user_id: int
    purpose: str
    status: ReservationStatus
    user_name: str
    room_name: str


class MyReservation(ReservationPeriod):
    user_id: int
    purpose: str
    status: ReservationStatus
    confirmed_at: LocalOutput | None
    room_name: str
    room_type: RoomType
    is_past: bool
