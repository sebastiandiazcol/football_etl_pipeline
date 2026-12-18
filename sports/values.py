# sports/values.py
"""Lectura de los valores de estadística de 365scores, que llegan como texto: «39/85 (45.9%)», «1/6», «.926», «30»,
«31:43». Lo que no se puede leer queda en None: un dato faltante nunca se convierte en 0."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

_RATIO = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*(?:\(\s*(-?\d+(?:\.\d+)?)\s*%\s*\))?\s*$")
_CLOCK = re.compile(r"^\s*(\d+):([0-5]\d)\s*$")
_NUM = re.compile(r"^\s*[-+]?(?:\d+(?:\.\d*)?|\.\d+)\s*$")
_PCT = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*%\s*$")


@dataclass(frozen=True)
class ParsedValue:
    num: Optional[float] = None
    made: Optional[float] = None
    attempted: Optional[float] = None
    pct: Optional[float] = None
    seconds: Optional[float] = None


def parse_stat_value(raw) -> ParsedValue:
    if raw is None:
        return ParsedValue()
    text = str(raw).strip()
    if not text:
        return ParsedValue()
    m = _RATIO.match(text)
    if m:
        made, att = float(m.group(1)), float(m.group(2))
        pct = float(m.group(3)) / 100.0 if m.group(3) is not None else None
        return ParsedValue(made=made, attempted=att, pct=pct)
    m = _CLOCK.match(text)
    if m:
        return ParsedValue(seconds=float(int(m.group(1)) * 60 + int(m.group(2))))
    m = _PCT.match(text)
    if m:
        return ParsedValue(pct=float(m.group(1)) / 100.0)
    if _NUM.match(text):
        return ParsedValue(num=float(text))
    return ParsedValue()
