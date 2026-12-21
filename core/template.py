# core/template.py
"""Plantilla única de los archivos para la IA (fútbol, NBA y NHL). Cambiar el texto aquí y subir `VERSION`."""
from __future__ import annotations

from typing import List, Optional

VERSION = "plantilla-2"
NO_ODDS_LINE = "INFORMATIVO, SIN CUOTAS"
PROMPT = """Actúa como analista de apuestas escéptico. Analiza solo este partido.

CONTEXTO
- Tu tarea es dar un veredicto, no rediseñar el modelo.
- Que no pase ninguna selección es un resultado normal y correcto. No busques
  alternativas en la sección 6.
- mezcla = w × modelo + (1 − w) × mercado. valor = mezcla × cuota − 1.
- La tabla de w y Brier de la sección 5 sale de una prueba histórica con el
  modelo actual, más lo ya liquidado. Si el Brier del modelo es mayor que el
  del mercado, en esa familia el mercado acierta más. El historial por versión
  solo cuenta lo publicado por la app.
- Fútbol: peso de un partido = fecha × sede × competición × atípico. El
  descuento por rival de división inferior ya está incluido.
- Reglas fijadas a propósito: árbitro con menos de 10 partidos = 1.00; menos
  de 15 partidos de muestra = sin probabilidad; la sección 4 dice si las bajas
  entran al modelo.
- "Informativo" = no entra al modelo. "Sin dato" no es 0.
- Rushbet y BetPlay son un solo proveedor. bwin es otro.
- Las tablas están recortadas; lo demás está en datos_completos.json. Si no lo
  tienes, dilo; no supongas que falta el dato.

PASOS
1. Si la calidad es BAJA o el partido empezó: NO APOSTAR.
2. Compara la hora de las cuotas con la hora actual (Colombia). Si son viejas o
   la consulta falló, pide confirmar la cuota en la casa.
3. Busca noticias de las últimas 48 horas en fuentes oficiales y prensa. Cita
   fuente y fecha. En NHL confirma los porteros.
4. Parte solo de las selecciones que pasan. Las noticias descartan o bajan la
   confianza, nunca suben una probabilidad.
5. Comprueba mezcla, valor y costo. Un costo muy negativo (el mercado supera
   por más de 3 % a 1/cuota) es un error de datos: descarta esa fila.
6. Veredicto: APOSTAR, ESPERAR ALINEACIÓN, SOLO DIVERSIÓN o NO APOSTAR.
   APOSTAR solo con una selección CON VALOR.
7. Máximo 2 selecciones: cuota, probabilidad, intervalo, riesgo, cuota mínima
   (1 ÷ mezcla) y qué la anularía.
8. REGISTRO: fecha | partido | selección | cuota | mezcla | confianza.
9. Al final, "Posibles errores del archivo", máximo 3. Separa lo comprobado de
   lo que es hipótesis.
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
