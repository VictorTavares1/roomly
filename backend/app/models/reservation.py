from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, column, func, text
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ReservationStatus(StrEnum):
    pendente = "pendente"
    confirmada = "confirmada"
    cancelada = "cancelada"


class Reservation(Base):
    __tablename__ = "reservations"
    __table_args__ = (
        CheckConstraint("end_time > start_time", name="reservations_end_after_start"),
        # A base de dados recusa duas reservas ativas sobrepostas na mesma sala,
        # mesmo que dois pedidos cheguem ao mesmo tempo.
        # O intervalo "[)" inclui o início e exclui o fim: 10h-11h e 11h-12h não colidem.
        ExcludeConstraint(
            ("room_id", "="),
            (func.tstzrange(column("start_time"), column("end_time"), text("'[)'")), "&&"),
            where=text("status <> 'cancelada'"),
            using="gist",
            name="reservations_no_overlap",
        ),
        # Só indexa as pendentes (poucas): é o que o expire_pending procura em cada pedido.
        Index(
            "ix_reservations_pending_start",
            "start_time",
            postgresql_where=text("status = 'pendente'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id"), index=True)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    purpose: Mapped[str] = mapped_column(String(200))
    status: Mapped[ReservationStatus] = mapped_column(default=ReservationStatus.pendente)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
