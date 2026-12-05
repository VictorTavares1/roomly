from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.room import RoomType
from app.schemas.auth import Message


class RoomData(BaseModel):
    name: str = Field(max_length=100)
    capacity: int = Field(gt=0, le=10_000)
    has_projector: bool = False
    type: RoomType = RoomType.AULA

    @field_validator("name")
    @classmethod
    def name_long_enough(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("o nome tem de ter pelo menos 2 caracteres")
        return value


class RoomUpdate(RoomData):
    id: int = Field(gt=0)


class RoomRef(BaseModel):
    """Só o id da sala: para desativar e reativar."""

    id: int = Field(gt=0)


class RoomOut(BaseModel):
    """Sem o qr_token: quem o tiver pode fazer check-in sem estar na sala."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    capacity: int
    has_projector: bool
    is_active: bool
    type: RoomType


class RoomWithStatus(RoomOut):
    status: Literal["disponivel", "em_curso"]


class RoomQRCode(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    type: RoomType
    capacity: int
    qr_token: str


class QRCodesResponse(Message):
    rooms: list[RoomQRCode]
