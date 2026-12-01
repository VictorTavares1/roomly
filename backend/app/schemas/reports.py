from pydantic import BaseModel, Field

from app.models.report import ReportStatus
from app.schemas.reservations import LocalOutput


class ReportStatusUpdate(BaseModel):
    id: int = Field(gt=0)
    status: ReportStatus


class ReportOut(BaseModel):
    id: int
    user_id: int
    room_id: int
    description: str
    image_path: str | None
    status: ReportStatus
    created_at: LocalOutput
    user_name: str
    room_name: str
