from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DbSession, require_roles
from app.core.security import hash_password
from app.models.user import User, UserRole
from app.schemas.auth import Message, UserOut
from app.schemas.users import UserCreate, UserRoleUpdate, UserStatusUpdate
from app.services import passwords
from app.services.activity import log_activity

AdminUser = Annotated[User, Depends(require_roles(UserRole.admin))]

# A gestão de utilizadores é toda reservada a administradores.
router = APIRouter(
    prefix="/api/users",
    tags=["users"],
    dependencies=[Depends(require_roles(UserRole.admin))],
)


def get_other_user(db: DbSession, admin: User, user_id: int, self_message: str) -> User:
    """Um admin não se altera a si próprio, para não ficar sem acesso por engano."""
    if user_id == admin.id:
        raise HTTPException(400, self_message)
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "Utilizador não encontrado.")
    return user


@router.get("")
def list_users(db: DbSession) -> list[UserOut]:
    return db.scalars(select(User).order_by(User.is_active.desc(), User.name)).all()


@router.post("", status_code=201)
def create_user(data: UserCreate, db: DbSession, admin: AdminUser) -> Message:
    passwords.check_new_password(data.password)
    db.add(
        User(
            name=data.name,
            email=data.email.lower(),
            password_hash=hash_password(data.password),
            role=data.role,
        )
    )
    log_activity(
        db, admin.id, "novo_utilizador", f'Utilizador "{data.name}" criado ({data.role.value})'
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Esse email já existe!") from None
    return Message(mensagem="Utilizador criado com sucesso!")


@router.put("/status")
def update_status(data: UserStatusUpdate, db: DbSession, admin: AdminUser) -> Message:
    user = get_other_user(db, admin, data.id, "Não podes alterar o estado da tua própria conta.")
    user.is_active = data.is_active
    state = "reativada" if data.is_active else "desativada"
    log_activity(db, admin.id, "alteracao_status", f'Conta de "{user.name}" {state}')
    db.commit()
    return Message(mensagem=f"Conta {state}!")


@router.put("/role")
def update_role(data: UserRoleUpdate, db: DbSession, admin: AdminUser) -> Message:
    user = get_other_user(db, admin, data.id, "Não podes alterar o teu próprio cargo.")
    user.role = data.role
    log_activity(db, admin.id, "alteracao_cargo", f'Cargo de "{user.name}" → {data.role.value}')
    db.commit()
    return Message(mensagem="Cargo atualizado com sucesso!")
