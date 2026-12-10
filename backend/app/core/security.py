"""Hash de passwords e tokens JWT."""

from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

from app.core import config

ALGORITHM = "HS256"

password_hasher = PasswordHash.recommended()  # Argon2

# Usado quando o email não existe, para o login demorar o mesmo nos dois casos
# e não revelar, pelo tempo de resposta, que emails têm conta.
DUMMY_HASH = password_hasher.hash("password-que-ninguem-usa")


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return password_hasher.verify(password, password_hash)


# Cada token serve para uma só coisa ("typ"): um bilhete de SSE não abre a API.
ACCESS = "access"
STREAM = "stream"
STREAM_TICKET_SECONDS = 30


def _create_token(user_id: int, kind: str, lifetime: timedelta) -> str:
    now = datetime.now(UTC)
    payload = {"sub": str(user_id), "typ": kind, "iat": now, "exp": now + lifetime}
    return jwt.encode(payload, config.JWT_SECRET, algorithm=ALGORITHM)


def _decode_token(token: str, kind: str) -> int | None:
    """Devolve o id do utilizador, ou None se o token for inválido, expirado ou de outro tipo."""
    try:
        payload = jwt.decode(
            token,
            config.JWT_SECRET,
            algorithms=[ALGORITHM],
            options={"require": ["sub", "exp", "typ"]},
        )
        return int(payload["sub"]) if payload["typ"] == kind else None
    except (jwt.InvalidTokenError, ValueError):
        return None


def create_access_token(user_id: int) -> str:
    return _create_token(user_id, ACCESS, timedelta(minutes=config.ACCESS_TOKEN_MINUTES))


def decode_access_token(token: str) -> int | None:
    return _decode_token(token, ACCESS)


def create_stream_ticket(user_id: int) -> str:
    """Bilhete de 30 segundos para abrir a ligação SSE (o EventSource não envia cabeçalhos)."""
    return _create_token(user_id, STREAM, timedelta(seconds=STREAM_TICKET_SECONDS))


def decode_stream_ticket(ticket: str) -> int | None:
    return _decode_token(ticket, STREAM)
