import secrets
from enum import StrEnum

from sqlalchemy import Enum, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class RoomType(StrEnum):
    AULA = "AULA"
    LABORATORIO = "LABORATÓRIO"
    REUNIAO = "REUNIÃO"
    AUDITORIO = "AUDITÓRIO"


def generate_qr_token() -> str:
    return secrets.token_hex(32)


class Room(Base):
    __tablename__ = "rooms"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    capacity: Mapped[int]
    has_projector: Mapped[bool] = mapped_column(default=False)
    is_active: Mapped[bool] = mapped_column(default=True)
    type: Mapped[RoomType] = mapped_column(
        Enum(RoomType, name="roomtype", values_callable=lambda x: [item.value for item in x]),
        default=RoomType.AULA,
    )
    qr_token: Mapped[str] = mapped_column(String(64), unique=True, default=generate_qr_token)
