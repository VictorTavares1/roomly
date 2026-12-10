from pydantic import BaseModel, Field, field_validator

from app.models.user import UserRole
from app.schemas.auth import PasswordText, ProfileFields


class UserCreate(ProfileFields):
    name: str = Field(max_length=100)
    password: PasswordText  # a regra (D5) aplica-se no endpoint, com o motivo da recusa
    role: UserRole = UserRole.professor

    @field_validator("name")
    @classmethod
    def name_at_least_three(cls, value: str) -> str:
        if len(value.strip()) < 3:
            raise ValueError("o nome tem de ter pelo menos 3 caracteres")
        return value


class UserStatusUpdate(BaseModel):
    id: int = Field(gt=0)
    is_active: bool  # o frontend envia 0 ou 1


class UserRoleUpdate(BaseModel):
    id: int = Field(gt=0)
    role: UserRole
