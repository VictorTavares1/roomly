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


def create_access_token(user_id: int) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(minutes=config.ACCESS_TOKEN_MINUTES),
    }
    return jwt.encode(payload, config.JWT_SECRET, algorithm=ALGORITHM)


def decode_access_token(token: str) -> int | None:
    """Devolve o id do utilizador, ou None se o token for inválido ou tiver expirado."""
    try:
        payload = jwt.decode(
            token,
            config.JWT_SECRET,
            algorithms=[ALGORITHM],
            options={"require": ["sub", "exp"]},
        )
        return int(payload["sub"])
    except (jwt.InvalidTokenError, ValueError):
        return None
