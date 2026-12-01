"""Fuso horário da aplicação.

A base de dados guarda instantes com fuso. O frontend envia e mostra horas de Lisboa.
"""

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

LOCAL_TZ = ZoneInfo("Europe/Lisbon")


def local_datetime(day: date, moment: time) -> datetime:
    return datetime.combine(day, moment.replace(tzinfo=None), tzinfo=LOCAL_TZ)
