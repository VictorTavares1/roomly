import pytest
from sqlalchemy import select

from app.core import config
from app.models.report import Report, ReportStatus
from app.models.room import Room
from app.models.user import UserRole
from app.services import uploads

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
TEXT = "O projetor não liga desde manhã."


@pytest.fixture(autouse=True)
def upload_dir(tmp_path, monkeypatch):
    """Cada teste guarda as imagens numa pasta temporária."""
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path)
    return tmp_path / "reports"


@pytest.fixture
def room(session):
    room = Room(name="Sala 101", capacity=20)
    session.add(room)
    session.commit()
    return room


def create(client, headers, room_id, description=TEXT, image=None):
    return client.post(
        "/api/reports",
        data={"room_id": str(room_id), "description": description, "title": ""},
        files={"image": image} if image else None,
        headers=headers,
    )


def saved_files(upload_dir) -> list[str]:
    return [p.name for p in upload_dir.iterdir()] if upload_dir.exists() else []


def test_create_and_list_a_report_without_image(client, headers_for, room):
    headers = headers_for()

    assert create(client, headers, room.id).status_code == 201

    report = client.get("/api/reports", headers=headers).json()[0]
    assert (report["status"], report["has_image"]) == ("pendente", False)
    assert (report["room_name"], report["user_name"]) == ("Sala 101", "professor")
    assert len(report["created_at"]) == len("2030-07-08 12:00:00")


def test_the_server_chooses_the_file_name_and_extension(
    client, session, headers_for, room, upload_dir
):
    # Conteúdo de imagem com um nome perigoso: o nome do cliente é ignorado.
    image = ("../../ataque.php", PNG, "application/x-php")

    assert create(client, headers_for(), room.id, image=image).status_code == 201

    path = session.scalars(select(Report.image_path)).one()
    assert path.startswith("uploads/reports/") and path.endswith(".png")
    assert "ataque" not in path
    assert saved_files(upload_dir) == [path.rsplit("/", 1)[1]]


@pytest.mark.parametrize(
    "content",
    [b"<?php echo 1; ?>", b"<svg onload=alert(1)>", b"MZ executavel", b""],
)
def test_files_that_are_not_images_are_rejected(
    client, session, headers_for, room, upload_dir, content
):
    image = ("foto.png", content, "image/png")  # o tipo declarado não conta

    response = create(client, headers_for(), room.id, image=image)

    assert response.status_code == 400
    assert saved_files(upload_dir) == []
    assert session.scalars(select(Report)).all() == []


def test_images_over_5_mb_are_rejected(client, headers_for, room, upload_dir):
    image = ("grande.png", PNG + b"0" * uploads.MAX_IMAGE_BYTES, "image/png")

    assert create(client, headers_for(), room.id, image=image).status_code == 400
    assert saved_files(upload_dir) == []


@pytest.mark.parametrize(
    ("content", "extension"),
    [
        (b"\xff\xd8\xff\xe0", "jpg"),
        (PNG, "png"),
        (b"GIF89a....", "gif"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "webp"),
        (b"RIFF\x00\x00\x00\x00WAVEfmt ", None),
    ],
)
def test_image_format_detection(content, extension):
    assert uploads.detect_extension(content) == extension


@pytest.mark.parametrize("description", ["curta", "   curta       ", "x" * 1001])
def test_description_length_is_checked(client, headers_for, room, description):
    assert create(client, headers_for(), room.id, description).status_code == 400


def test_report_for_unknown_room_is_rejected(client, headers_for):
    assert create(client, headers_for(), 999999).status_code == 404


def test_a_pending_report_does_not_block_the_room(client, headers_for, room):
    # Decisão de produto: um reporte não impede reservas.
    headers = headers_for()
    create(client, headers, room.id)
    params = {"date": "2030-07-08", "start_time": "10:00", "end_time": "11:00"}

    available = client.get("/api/rooms/available", params=params, headers=headers).json()

    assert [r["id"] for r in available] == [room.id]


@pytest.mark.parametrize(
    ("role", "expected"),
    [(UserRole.professor, 403), (UserRole.funcionario, 200), (UserRole.admin, 200)],
)
def test_only_staff_change_report_status(client, session, headers_for, room, role, expected):
    headers = headers_for(role)
    create(client, headers, room.id)
    report = session.scalars(select(Report)).one()
    body = {"id": report.id, "status": "resolvido"}

    response = client.put("/api/reports/status", json=body, headers=headers)

    assert response.status_code == expected
    session.refresh(report)
    assert report.status == (ReportStatus.resolvido if expected == 200 else ReportStatus.pendente)


def test_reports_require_a_session(client, room):
    assert client.get("/api/reports").status_code == 401
    assert create(client, {}, room.id).status_code == 401


# --- quem vê o quê (D2) ---


@pytest.fixture
def people(session):
    """Dois professores, um funcionário e um admin, com os respetivos cabeçalhos."""
    from app.core.security import create_access_token
    from app.models.user import User

    def person(name, role):
        user = User(name=name, email=f"{name}@example.com", password_hash="x", role=role)
        session.add(user)
        session.commit()
        return {"Authorization": f"Bearer {create_access_token(user.id)}"}

    return {
        "ana": person("ana", UserRole.professor),
        "rui": person("rui", UserRole.professor),
        "funcionário": person("func", UserRole.funcionario),
        "admin": person("chefe", UserRole.admin),
    }


def test_professors_only_see_their_own_reports(client, room, people):
    create(client, people["ana"], room.id, description="Avaria reportada pela Ana.")
    create(client, people["rui"], room.id, description="Avaria reportada pelo Rui.")

    body = client.get("/api/reports", headers=people["ana"]).json()

    assert [r["description"] for r in body] == ["Avaria reportada pela Ana."]


@pytest.mark.parametrize("viewer", ["funcionário", "admin"])
def test_staff_see_every_report(client, room, people, viewer):
    create(client, people["ana"], room.id)
    create(client, people["rui"], room.id)

    assert len(client.get("/api/reports", headers=people[viewer]).json()) == 2


@pytest.mark.parametrize(
    ("viewer", "expected"),
    [("ana", 200), ("funcionário", 200), ("admin", 200), ("rui", 404), (None, 401)],
)
def test_a_report_photo_is_only_shown_to_its_author_and_staff(
    client, session, room, people, viewer, expected
):
    create(client, people["ana"], room.id, image=("foto.png", PNG, "image/png"))
    report_id = session.scalars(select(Report.id)).one()

    response = client.get(f"/api/reports/{report_id}/image", headers=people.get(viewer, {}))

    assert response.status_code == expected
    if expected == 200:
        assert response.content == PNG
        assert response.headers["content-type"] == "image/png"


def test_report_photos_are_not_served_as_public_files():
    # Uma pasta montada como ficheiros estáticos abre sem sessão para quem souber o endereço.
    from starlette.staticfiles import StaticFiles

    from app.main import app

    assert [r.path for r in app.routes if isinstance(getattr(r, "app", None), StaticFiles)] == []
