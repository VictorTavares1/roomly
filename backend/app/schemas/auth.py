"""Formato dos pedidos e respostas de autenticação."""

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.user import UserRole

PASSWORD_MIN = 6
PASSWORD_MAX = 128  # evita que alguém envie textos enormes para o Argon2


class LoginRequest(BaseModel):
    email: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=PASSWORD_MAX)


class PasswordUpdate(BaseModel):
    current_password: str = Field(min_length=1, max_length=PASSWORD_MAX)
    new_password: str = Field(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)


class ProfileUpdate(BaseModel):
    # Não há campo "id": o utilizador vem sempre do token.
    name: str = Field(max_length=255)
    email: EmailStr = Field(max_length=255)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("o nome não pode estar vazio")
        return value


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
