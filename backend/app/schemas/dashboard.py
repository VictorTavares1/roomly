from pydantic import BaseModel

from app.schemas.reservations import LocalOutput


class Activity(BaseModel):
    user: str
    action: str
    action_label: str
    target: str
    time: LocalOutput
    type: str


class RoomPopularity(BaseModel):
    name: str
    reservas: int


class Dashboard(BaseModel):
    rooms: int
    reservations_today: int
    total_reservations: int
    users: int | None  # só os admins recebem este número
    reported_problems: int
    recent_activities: list[Activity]
    chart_data: list[RoomPopularity]
