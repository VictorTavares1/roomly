from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, DbSession
from app.core.rate_limit import clear_attempts, register_attempt
from app.core.security import (
    DUMMY_HASH,
    create_access_token,
    hash_password,
    verify_password,
)
from app.models.user import User
from app.schemas.auth import (
    LoginRequest,
    LoginResponse,
    Message,
    PasswordUpdate,
    ProfileResponse,
    ProfileUpdate,
    UserOut,
)
from app.services import passwords

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login")
def login(data: LoginRequest, db: DbSession) -> LoginResponse:
    email = data.email.strip().lower()
    if not register_attempt(db, email):
        raise HTTPException(429, "Demasiadas tentativas. Tenta novamente em 15 minutos.")
    user = db.scalar(select(User).where(User.email == email))
    password_ok = verify_password(data.password, user.password_hash if user else DUMMY_HASH)
    if user is None or not password_ok:
        raise HTTPException(401, "Email ou palavra-passe incorretos.")
    clear_attempts(db, email)
    # Só depois de validar a password, para não revelar que contas existem.
    if not user.is_active:
        raise HTTPException(403, "Conta desativada. Contacte a administração.")
    return LoginResponse(
        mensagem="Login realizado com sucesso!",
        user=UserOut.model_validate(user),
        token=create_access_token(user.id),
    )


WRONG_CURRENT_PASSWORD = "Palavra-passe atual incorreta."


@router.put("/password")
def update_password(data: PasswordUpdate, user: CurrentUser, db: DbSession) -> Message:
    if not verify_password(data.current_password, user.password_hash):
        # 400 e não 401: o frontend trata qualquer 401 como sessão expirada.
        raise HTTPException(400, WRONG_CURRENT_PASSWORD)
    passwords.check_new_password(data.new_password)
    user.password_hash = hash_password(data.new_password)
    db.commit()
    return Message(mensagem="Palavra-passe atualizada com sucesso!")


@router.put("/profile")
def update_profile(data: ProfileUpdate, user: CurrentUser, db: DbSession) -> ProfileResponse:
    email = data.email.lower()
    # O email serve para entrar na conta: mudá-lo pede a palavra-passe atual, como mudar a
    # palavra-passe. Assim, uma sessão esquecida aberta não chega para ficar com a conta.
    if email != user.email:
        if not data.current_password:
            raise HTTPException(400, "Para mudar o email, indica a tua palavra-passe atual.")
        if not verify_password(data.current_password, user.password_hash):
            raise HTTPException(400, WRONG_CURRENT_PASSWORD)
    user.name = data.name
    user.email = email
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Este email já está em uso por outra conta.") from None
    return ProfileResponse(
        mensagem="Perfil atualizado com sucesso!", user=UserOut.model_validate(user)
    )
