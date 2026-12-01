from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession, get_current_user, require_roles
from app.models.report import Report
from app.models.room import Room
from app.models.user import User, UserRole
from app.schemas.auth import Message
from app.schemas.reports import ReportOut, ReportStatusUpdate
from app.services import uploads
from app.services.activity import log_activity

router = APIRouter(
    prefix="/api/reports", tags=["reports"], dependencies=[Depends(get_current_user)]
)

StaffUser = Annotated[User, Depends(require_roles(UserRole.admin, UserRole.funcionario))]


@router.get("")
def list_reports(db: DbSession) -> list[ReportOut]:
    query = (
        select(
            *Report.__table__.columns,
            User.name.label("user_name"),
            Room.name.label("room_name"),
        )
        .join(User, Report.user_id == User.id)
        .join(Room, Report.room_id == Room.id)
        .order_by(Report.id.desc())
    )
    return [ReportOut(**row) for row in db.execute(query).mappings()]


@router.post("", status_code=201)
def create_report(
    db: DbSession,
    user: CurrentUser,
    room_id: Annotated[int, Form(gt=0)],
    description: Annotated[str, Form(max_length=2000)],
    image: Annotated[UploadFile | None, File()] = None,
) -> Message:
    description = description.strip()
    if not 10 <= len(description) <= 1000:
        raise HTTPException(400, "A descrição deve ter entre 10 e 1000 caracteres.")
    room = db.get(Room, room_id)
    if room is None or not room.is_active:
        raise HTTPException(404, "Sala não encontrada.")

    image_path = None
    if image is not None and image.filename:
        try:
            # Lê no máximo um byte a mais do que o limite, o suficiente para o detetar.
            image_path = uploads.save_report_image(image.file.read(uploads.MAX_IMAGE_BYTES + 1))
        except uploads.InvalidImage as error:
            raise HTTPException(400, str(error)) from None

    db.add(Report(user_id=user.id, room_id=room.id, description=description, image_path=image_path))
    log_activity(db, user.id, "reporte", f'Avaria reportada em "{room.name}"')
    try:
        db.commit()
    except Exception:
        if image_path:
            uploads.delete_report_image(image_path)  # não deixar ficheiros órfãos
        raise
    return Message(mensagem="Reporte criado com sucesso!")


@router.put("/status")
def update_status(data: ReportStatusUpdate, db: DbSession, staff: StaffUser) -> Message:
    report = db.get(Report, data.id)
    if report is None:
        raise HTTPException(404, "Reporte não encontrado.")
    report.status = data.status
    log_activity(db, staff.id, "alteracao_reporte", f"Reporte #{report.id} → {data.status.value}")
    db.commit()
    return Message(mensagem="Estado do reporte atualizado!")
