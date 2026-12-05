"""Quem está a falar com o assistente."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Actor:
    """Só valores simples, nunca um objeto da base de dados.

    Um objeto do SQLAlchemy está ligado a uma sessão (e a uma ligação). O assistente espera
    segundos pelo modelo entre passos, por isso cada passo abre a sua sessão curta e só estes
    valores passam de um passo para o outro.
    """

    id: int
    name: str
