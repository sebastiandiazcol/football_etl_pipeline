# core/template.py
"""Plantilla única de los archivos para la IA (fútbol, NBA y NHL). Cambiar el texto aquí y subir `VERSION`."""
from __future__ import annotations

from typing import List, Optional

VERSION = "plantilla-6"
NO_ODDS_LINE = "INFORMATIVO, SIN CUOTAS"
PROMPT = """Actúa como analista de apuestas escéptico. Analiza solo este partido.

CONTEXTO
- Reparto del trabajo: el archivo pone la estadística; tú pones lo que pasa
  fuera de ella (noticias, clima, contexto) y das un veredicto. No rediseñes
  el modelo.
- De dónde sale cada dato y de cuándo es: tabla al final de la sección 2.
- Las probabilidades salen de los partidos recientes de cada equipo: lo más
  nuevo pesa más. En fútbol pesan menos los partidos con roja temprana, tiempo
  extra o de competición menor.
- En fútbol, los remates, tiros a puerta y córners de equipo en partidos de
  liga salen de una regresión con los partidos de los dos equipos: ahí la roja
  temprana y el tiempo extra cuentan completos y la recencia es fija. La tabla
  al final de la sección 2 dice qué cálculo se usó hoy y por qué.
- El archivo NO sabe: noticias de última hora, clima, estado de la cancha,
  rotaciones anunciadas, motivación, problemas internos ni cambio de técnico.
- CON VALOR = posible ventaja. Que salga vacía es normal y correcto.
- CANDIDATA = solo diversión: lo que menos pierde en cada tramo de cuota. A la
  larga deja lo que dice "Resultado medio por 100". Que sea probable no la
  hace rentable. Dos candidatas pueden ir en sentidos contrarios: no elijas
  ambas.
- No busques alternativas entre las que fallan filtros ni en la sección 6.
- mezcla = w × modelo + (1 − w) × mercado. valor = mezcla × cuota − 1.
- La tabla de w y Brier de la sección 5 sale de una prueba histórica con el
  modelo actual, más lo ya liquidado. Si el Brier del modelo es mayor que el
  del mercado, en esa familia el mercado acierta más. El historial por versión
  solo cuenta lo publicado por la app.
- Fútbol: peso de un partido = fecha × sede × competición × atípico (en la
  regresión: fecha × competición, y la sede entra como ventaja de local). El
  descuento por rival de división inferior ya está incluido.
- Reglas fijadas a propósito: las goleadas se marcan pero cuentan completas
  (restarles peso empeoró el pronóstico en 69 455 partidos); árbitro con menos de 10 partidos = 1.00; menos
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
3. Busca lo que el archivo no sabe, de las últimas 48 horas, en fuentes
   oficiales y prensa, con fuente y fecha: bajas y alineación, rotación por
   calendario, técnico, motivación y, si es al aire libre, lluvia y viento.
   En NHL confirma los porteros. Para cada hallazgo di a qué selección afecta,
   en qué sentido, y si es anterior a la hora de las cuotas (entonces es
   probable que el precio ya lo incluya). Si no encuentras nada, dilo.
   Hecho confirmado (baja, titular, sede, aplazamiento) puede descartar una
   selección. Opinión o declaración (estado del césped, ánimo, motivación) solo
   baja la confianza: no la descarta ni favorece a la contraria.
4. Parte solo de CON VALOR y CANDIDATA. Las noticias descartan o bajan la
   confianza, nunca suben una probabilidad.
5. Comprueba mezcla, valor y costo. Un costo muy negativo (el mercado supera
   por más de 3 % a 1/cuota) es un error de datos: descarta esa fila.
6. Un veredicto por selección:
   VALE LA PENA = está en CON VALOR y la casa paga al menos la cuota mínima
   (1 ÷ mezcla).
   SOLO DIVERSIÓN = CANDIDATA sin hechos en contra; el precio no compensa.
   NO APOSTAR = un hecho confirmado en contra, datos que faltan o cuotas viejas.
   Si falta la alineación oficial, dilo y qué cambiaría.
7. Ordena las que queden y di cuál es la mejor de cada tramo de cuota y por
   qué: probabilidad, cuota, cuánto debe acertar, resultado medio, riesgo,
   cuota mínima y qué la anularía. Máximo 2 por tramo.
   Combinadas: solo si te las piden, máximo 2 selecciones, de partidos
   distintos y del tramo más bajo. Da la probabilidad conjunta (producto de
   las mezclas) y el resultado medio (esa probabilidad × cuota total − 1).
8. REGISTRO: fecha | partido | selección | cuota | mezcla | veredicto.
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


def sources(rows: List[tuple]) -> List[str]:
    """Tabla de procedencia: (dato, fuente, de cuándo es o qué abarca). Cierra con lo que el archivo no trae."""
    rows = [*rows, ("Noticias, clima, estado de la cancha, motivación, cambios de técnico", "NO está en el archivo", "búscalo tú")]
    return ["### De dónde sale cada dato", "", "| Dato | Fuente | De cuándo es o qué abarca |", "|---|---|---|",
            *(f"| {a} | {b} | {c} |" for a, b, c in rows), ""]


def header(quality, has_odds: bool, title: str, model_version: str, note: Optional[str] = None) -> List[str]:
    """Comienzo común del archivo: motivo del bloqueo en la primera línea, prompt, título, versiones y calidad."""
    first = [NO_ODDS_LINE] if not has_odds else []
    if quality.essential:
        first.append(f"SIN SELECCIONES: {'; '.join(quality.essential)}.")
    lines = [". ".join(first), ""] if first else []           # todo en la primera línea
    lines += ["## PROMPT PARA LA IA", "", "```", PROMPT, "```", "", f"# {title}", "",
              f"Versión del modelo: {model_version}. Versión de la plantilla: {VERSION}.", "", *quality.lines()]
    return [*lines, *([f"**{note}**", ""] if note else [])]
