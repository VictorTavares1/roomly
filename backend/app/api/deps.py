"""Dependências partilhadas: sessão de base de dados, utilizador autenticado e permissões."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import decode_access_token
from app.models.user import User, UserRole

bearer = HTTPBearer(auto_error=False)

DbSession = Annotated[Session, Depends(get_db)]


def authenticate(db: Session, credentials: HTTPAuthorizationCredentials | None) -> User:
    """O utilizador do token, se existir e estiver ativo. Usada por todas as rotas com sessão."""
    user_id = decode_access_token(credentials.credentials) if credentials else None
    # O utilizador é lido da base de dados em cada pedido, por isso desativar uma
    # conta ou mudar o papel tem efeito imediato, mesmo com um token ainda válido.
    user = db.get(User, user_id) if user_id is not None else None
    if user is None:
        raise HTTPException(401, "Sessão inválida ou expirada.", {"WWW-Authenticate": "Bearer"})
    if not user.is_active:
        raise HTTPException(403, "Conta desativada.")
    return user


def get_current_user(
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    return authenticate(db, credentials)


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: UserRole) -> Callable[[User], User]:
    def check(user: CurrentUser) -> User:
        if user.role not in roles:
            raise HTTPException(403, "Sem permissão para esta ação.")
        return user

    return check
