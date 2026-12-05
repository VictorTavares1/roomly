from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession, get_current_user, require_roles
from app.models.report import Report
from app.models.room import Room
from app.models.user import User, UserRole
from app.schemas.auth import Message
from app.schemas.reports import ReportOut, ReportStatusUpdate
from app.services import access, uploads
from app.services.activity import log_activity

router = APIRouter(
    prefix="/api/reports", tags=["reports"], dependencies=[Depends(get_current_user)]
)

StaffUser = Annotated[User, Depends(require_roles(UserRole.admin, UserRole.funcionario))]


IMAGE_TYPES = {"jpg": "image/jpeg", "png": "image/png", "gif": "image/gif", "webp": "image/webp"}


@router.get("")
def list_reports(db: DbSession, user: CurrentUser) -> list[ReportOut]:
    query = (
        select(
            *Report.__table__.columns,
            User.name.label("user_name"),
            Room.name.label("room_name"),
        )
        .join(User, Report.user_id == User.id)
        .join(Room, Report.room_id == Room.id)
        .where(*access.report_conditions(user))
        .order_by(Report.id.desc())
    )
    return [
        ReportOut(**row, has_image=row["image_path"] is not None)
        for row in db.execute(query).mappings()
    ]


@router.get("/{report_id}/image")
def report_image(
    report_id: Annotated[int, Path(gt=0)], db: DbSession, user: CurrentUser
) -> FileResponse:
    """A fotografia de um reporte, com a mesma regra de quem pode ver o reporte."""
    image_path = db.scalar(
        select(Report.image_path).where(Report.id == report_id, *access.report_conditions(user))
    )
    db.close()  # a ligação à base de dados não fica ocupada enquanto o ficheiro é enviado
    # 404 tanto para "não existe" como para "não é teu": não se revela que o reporte existe.
    file = uploads.stored_image(image_path) if image_path else None
    if file is None or not file.is_file():
        raise HTTPException(404, "Imagem não encontrada.")
    return FileResponse(
        file,
        media_type=IMAGE_TYPES.get(file.suffix.lstrip("."), "application/octet-stream"),
        headers={"Cache-Control": "private, max-age=300"},
    )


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
