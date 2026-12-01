from pydantic import BaseModel, Field, field_validator

from app.models.user import UserRole
from app.schemas.auth import PASSWORD_MAX, PASSWORD_MIN, ProfileUpdate


class UserCreate(ProfileUpdate):
    name: str = Field(max_length=100)
    password: str = Field(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)
    role: UserRole = UserRole.professor

    @field_validator("name")
    @classmethod
    def name_at_least_three(cls, value: str) -> str:
        if len(value.strip()) < 3:
            raise ValueError("o nome tem de ter pelo menos 3 caracteres")
        return value

    @field_validator("password")
    @classmethod
    def password_has_letter_and_digit(cls, value: str) -> str:
        if not any(c.isalpha() for c in value) or not any(c.isdigit() for c in value):
            raise ValueError("a palavra-passe precisa de uma letra e um número")
        return value


class UserStatusUpdate(BaseModel):
    id: int = Field(gt=0)
    is_active: bool  # o frontend envia 0 ou 1


class UserRoleUpdate(BaseModel):
    id: int = Field(gt=0)
    role: UserRole
