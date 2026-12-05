"""Quem pode ver o quê. As regras de visibilidade vivem só aqui.

Os endpoints e as ferramentas do assistente chamam estas funções em vez de repetirem a regra.
"""

from app.models.report import Report
from app.models.user import User, UserRole

STAFF_ROLES = frozenset({UserRole.admin, UserRole.funcionario})


def is_staff(user: User) -> bool:
    return user.role in STAFF_ROLES


def sees_reservation_details(viewer: User, owner_id: int) -> bool:
    """O dono e a equipa veem tudo; os restantes só sabem que o horário está ocupado."""
    return viewer.id == owner_id or is_staff(viewer)


def report_conditions(viewer: User) -> list:
    """Filtro dos reportes que esta pessoa pode ver: a equipa vê todos; os outros, só os seus."""
    return [] if is_staff(viewer) else [Report.user_id == viewer.id]
