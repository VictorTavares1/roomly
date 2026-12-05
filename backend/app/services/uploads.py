"""Guarda as imagens dos reportes.

Nada do que o utilizador envia decide o nome ou a extensão do ficheiro: o tipo é
detetado pelo conteúdo e o nome é aleatório.
"""

import secrets
from pathlib import Path

from app.core import config

MAX_IMAGE_BYTES = 5 * 1024 * 1024
# Prefixo do caminho guardado na base de dados. Não é um endereço: as imagens servem-se por
# /api/reports/{id}/image, com a mesma regra de permissão da lista de reportes.
STORED_PREFIX = "uploads/reports"


class InvalidImage(ValueError):
    pass


def detect_extension(content: bytes) -> str | None:
    """Reconhece o formato pelos primeiros bytes do ficheiro."""
    if content.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if content.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "webp"
    return None


def reports_dir() -> Path:
    return config.UPLOAD_DIR / "reports"


def save_report_image(content: bytes) -> str:
    """Guarda a imagem e devolve o caminho a gravar no reporte."""
    if len(content) > MAX_IMAGE_BYTES:
        raise InvalidImage("A imagem não pode ultrapassar 5 MB.")
    extension = detect_extension(content)
    if extension is None:
        raise InvalidImage("Tipo de ficheiro não permitido. Usa JPG, PNG, WebP ou GIF.")
    filename = f"{secrets.token_hex(16)}.{extension}"
    reports_dir().mkdir(parents=True, exist_ok=True)
    (reports_dir() / filename).write_bytes(content)
    return f"{STORED_PREFIX}/{filename}"


def stored_image(image_path: str) -> Path:
    """O ficheiro de um caminho guardado (só o nome conta: nada de "../")."""
    return reports_dir() / Path(image_path).name


def delete_report_image(image_path: str) -> None:
    stored_image(image_path).unlink(missing_ok=True)
