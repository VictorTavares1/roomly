"""Formato dos pedidos e respostas de autenticação."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.user import UserRole
from app.services.passwords import MAX_LENGTH

# Os esquemas só limitam o tamanho (para não chegarem textos enormes ao Argon2). A regra das
# palavras-passe novas está em services/passwords.py, com mensagens que explicam o motivo.
PasswordText = Annotated[str, Field(min_length=1, max_length=MAX_LENGTH)]


class LoginRequest(BaseModel):
    email: str = Field(min_length=1, max_length=255)
    password: PasswordText  # sem regra de força: as contas antigas continuam a entrar


class PasswordUpdate(BaseModel):
    current_password: PasswordText
    new_password: PasswordText


class ProfileFields(BaseModel):
    name: str = Field(max_length=255)
    email: EmailStr = Field(max_length=255)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("o nome não pode estar vazio")
        return value


class ProfileUpdate(ProfileFields):
    # Não há campo "id": o utilizador vem sempre do token.
    # Só é pedida para mudar o email (é o que serve para entrar na conta).
    current_password: str | None = Field(default=None, max_length=MAX_LENGTH)


class UserOut(BaseModel):
    """Dados do utilizador que podem sair da API (nunca o hash da password)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    role: UserRole
    is_active: bool


class Message(BaseModel):
    status: str = "sucesso"
    mensagem: str


class LoginResponse(Message):
    user: UserOut
    token: str


class ProfileResponse(Message):
    user: UserOut
