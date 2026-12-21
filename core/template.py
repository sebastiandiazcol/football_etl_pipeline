# core/template.py
"""Plantilla única de los archivos para la IA (fútbol, NBA y NHL). Cambiar el texto aquí y subir `VERSION`."""
from __future__ import annotations

from typing import List, Optional

VERSION = "plantilla-1"
NO_ODDS_LINE = "INFORMATIVO, SIN CUOTAS"
PROMPT = """Actúa como analista de apuestas escéptico. Analiza solo este partido.
1. Si la calidad es BAJA o el partido empezó: NO APOSTAR.
2. Busca noticias de las últimas 48 horas en fuentes oficiales y prensa. Cita
   fuente y fecha. En NHL confirma los porteros.
3. Parte solo de las selecciones que pasan. Las noticias descartan o bajan la
   confianza, nunca suben una probabilidad.
4. Comprueba las cuentas y avisa si algo no cuadra.
5. Veredicto: APOSTAR, ESPERAR ALINEACIÓN, SOLO DIVERSIÓN o NO APOSTAR.
   APOSTAR solo con una selección CON VALOR.
6. Máximo 2 selecciones: cuota, probabilidad, intervalo, riesgo, cuota mínima
   y qué la anularía.
7. REGISTRO: fecha | partido | selección | cuota | mezcla | confianza.
No inventes datos, no propongas montos y no fuerces una apuesta."""


def names_lines(matches) -> List[str]:
    """Resumen de los nombres de jugador del partido. Lo que no se resolvió queda fuera; no hay nada que confirmar."""
    matches = list(matches)
    if not matches:
        return []
    out = [m for m in matches if not m.ok]
    text = f"**Nombres de jugador:** {len(matches) - len(out)} de {len(matches)} resueltos contra las plantillas de los dos equipos."
    if out:
        text += " Sin resolver, sus mercados quedan fuera: " + "; ".join(f"{m.house_name} ({m.reason})" for m in out) + "."
    return [text, ""]


def header(quality, has_odds: bool, title: str, model_version: str, note: Optional[str] = None) -> List[str]:
    """Comienzo común del archivo: motivo del bloqueo en la primera línea, prompt, título, versiones y calidad."""
    first = [NO_ODDS_LINE] if not has_odds else []
    if quality.essential:
        first.append(f"SIN SELECCIONES: {'; '.join(quality.essential)}.")
    lines = [". ".join(first), ""] if first else []           # todo en la primera línea
    lines += ["## PROMPT PARA LA IA", "", "```", PROMPT, "```", "", f"# {title}", "",
              f"Versión del modelo: {model_version}. Versión de la plantilla: {VERSION}.", "", *quality.lines()]
    return [*lines, *([f"**{note}**", ""] if note else [])]
