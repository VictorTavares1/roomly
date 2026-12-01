"""Fuso horário da aplicação.

A base de dados guarda instantes com fuso. O frontend envia e mostra horas de Lisboa.
"""

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

LOCAL_TZ = ZoneInfo("Europe/Lisbon")


def local_datetime(day: date, moment: time) -> datetime:
    return datetime.combine(day, moment.replace(tzinfo=None), tzinfo=LOCAL_TZ)


def assume_local(value: datetime) -> datetime:
    """Uma hora sem fuso (como as que o frontend envia) é uma hora de Lisboa."""
    return value.replace(tzinfo=LOCAL_TZ) if value.tzinfo is None else value


def format_local(value: datetime) -> str:
    """Formato que o frontend lê: "AAAA-MM-DD HH:MM:SS" em hora de Lisboa."""
    return value.astimezone(LOCAL_TZ).strftime("%Y-%m-%d %H:%M:%S")
