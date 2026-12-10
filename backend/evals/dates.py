"""Datas relativas nos dados dos evals, para os casos funcionarem em qualquer dia.

{d+1}        -> data de amanhã em ISO (2026-12-03)
{wd:d+3}     -> nome do dia da semana dessa data (sexta-feira)
{dm:d+8}     -> dia e mês por extenso (11 de dezembro)
"""

import re
from datetime import date, timedelta

WEEKDAYS = [
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
]
MONTHS = [
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
]
PLACEHOLDER = re.compile(r"\{(?:(wd|dm):)?d\+(\d+)\}")


def resolve(value, today: date):
    """Substitui os marcadores em textos, listas e dicionários (recursivamente)."""
    if isinstance(value, str):

        def replace(match: re.Match) -> str:
            kind, offset = match.group(1), int(match.group(2))
            day = today + timedelta(days=offset)
            if kind == "wd":
                return WEEKDAYS[day.weekday()]
            if kind == "dm":
                return f"{day.day} de {MONTHS[day.month - 1]}"
            return day.isoformat()

        return PLACEHOLDER.sub(replace, value)
    if isinstance(value, list):
        return [resolve(item, today) for item in value]
    if isinstance(value, dict):
        return {key: resolve(item, today) for key, item in value.items()}
    return value
