from typing import Any

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    # Lista de {"role", "text"} vinda do browser; é limpa no servidor.
    history: list[Any] = Field(default_factory=list, max_length=50)
