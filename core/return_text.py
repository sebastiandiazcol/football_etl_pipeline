"""Fecha de regreso de una baja, en español.

365Scores la manda a medio traducir («Early Enero 2027», «About 1-2 weeks») o en formato de Estados Unidos («1/3/2027» es
el 3 de enero). El texto que no se reconoce pasa tal cual: nunca se inventa una fecha. Lo que no es texto no se enseña.
"""
from __future__ import annotations

import re
from datetime import date as _date
from typing import Optional

MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
_ENGLISH = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
_MONTH = {**{m: m for m in MONTHS}, **dict(zip(_ENGLISH, MONTHS)), "setiembre": "septiembre"}
_PART = {"early": "principios", "mid": "mediados", "late": "finales"}
_UNIT = {"day": "día", "days": "días", "week": "semana", "weeks": "semanas", "month": "mes", "months": "meses"}
_FEW = {"days": "unos días", "weeks": "unas semanas", "months": "unos meses"}
_PART_RE = re.compile(r"^(early|mid|late)[\s-]+([a-záéíóú]+)\s+(\d{4})$", re.IGNORECASE)
_ABOUT_RE = re.compile(r"^about\s+(\d+(?:\s*-\s*\d+)?)\s+(days?|weeks?|months?)$", re.IGNORECASE)
_ABOUT_ONE_RE = re.compile(r"^about\s+an?\s+(day|week|month)$", re.IGNORECASE)
_FEW_RE = re.compile(r"^a\s+few\s+(days|weeks|months)$", re.IGNORECASE)
_DATE_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")


def _real_date(year: str, month: str, day: str) -> bool:
    try:
        _date(int(year), int(month), int(day))
    except ValueError:
        return False
    return True


def return_text(raw) -> Optional[str]:
    """«Early Enero 2027» → «principios de enero de 2027»; «12/27/2026» → «27 de diciembre de 2026»; sin texto → None."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    part = _PART_RE.match(text)
    if part and part.group(2).lower() in _MONTH:
        return f"{_PART[part.group(1).lower()]} de {_MONTH[part.group(2).lower()]} de {part.group(3)}"
    about = _ABOUT_RE.match(text)
    if about:
        amount = re.sub(r"\s+", "", about.group(1))
        return f"aprox. {amount} {_UNIT[about.group(2).lower()]}"
    one = _ABOUT_ONE_RE.match(text)
    if one:
        return f"aprox. 1 {_UNIT[one.group(1).lower()]}"
    few = _FEW_RE.match(text)
    if few:
        return _FEW[few.group(1).lower()]
    date = _DATE_RE.match(text)                                      # mes/día/año, como lo escribe la fuente
    if date and _real_date(date.group(3), date.group(1), date.group(2)):   # el 30 de febrero no existe: pasa tal cual
        return f"{int(date.group(2))} de {MONTHS[int(date.group(1)) - 1]} de {date.group(3)}"
    return text
