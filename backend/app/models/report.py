from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ReportStatus(StrEnum):
    pendente = "pendente"
    resolvido = "resolvido"


class Report(Base):
    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id"), index=True)
    description: Mapped[str] = mapped_column(Text)
    image_path: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[ReportStatus] = mapped_column(default=ReportStatus.pendente)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
