# core/template.py
"""Plantilla única de los archivos para la IA (fútbol, NBA y NHL). Cambiar el texto aquí y subir `VERSION`.

El prompt tiene la misma estructura y los mismos pasos en los tres deportes; solo cambian las líneas que describen el
modelo de cada uno (`_SPORT`). Las reglas de la IA lectora son las de la sección 10 de la especificación: noticias de 48
horas con fuente y hora; un hecho cambia de escenario o descarta; una opinión solo baja la confianza; no inventa
probabilidades; compara la cuota actual con la mínima; si no hay valor, «no apostar».
"""
from __future__ import annotations

import tomllib
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

VERSION = "plantilla-9"
NO_ODDS_LINE = "INFORMATIVO, SIN CUOTAS"
CONFIG = Path(__file__).resolve().parents[1] / "config" / "sports"

_US_MODEL = """- Las probabilidades de equipo salen de los partidos de esta temporada de cada
  equipo, acercados al promedio de la liga: lo más nuevo pesa más. Las de
  jugador, de lo que produce por minuto en sus últimos partidos por los
  minutos que se esperan hoy (sección 9).
- EN PRUEBA: el método aún no se ha medido contra la casa (sección 3)."""
_US_UNKNOWN = """noticias de última hora, descansos y minutos limitados
  anunciados, traspasos, motivación, problemas internos ni cambio de
  entrenador"""
_US_RULES = """- Reglas fijadas a propósito: menos de 15 partidos de muestra = sin
  probabilidad; los partidos atípicos se marcan y cuentan completos; un jugador
  en duda no cuenta como ausencia; la sección 4 dice si las bajas entran al
  modelo."""

_SPORT = {
    "football": dict(
        outside="noticias, clima, contexto",
        model="""- Las probabilidades salen de los partidos recientes de cada equipo: lo más
  nuevo pesa más. Pesan menos los partidos con roja temprana, tiempo extra o de
  competición menor.
- Los remates, tiros a puerta y córners de equipo en partidos de liga
  salen de una regresión con los partidos de los dos equipos: ahí la roja
  temprana y el tiempo extra cuentan completos y la recencia es fija. La tabla
  al final de la sección 2 dice qué cálculo se usó hoy y por qué.""",
        unknown="""noticias de última hora, clima, estado de la cancha,
  rotaciones anunciadas, motivación, problemas internos ni cambio de técnico""",
        rules="""- Peso de un partido = fecha × sede × competición × atípico (en la regresión:
  fecha × competición, y la sede entra como ventaja de local). El descuento
  por rival de división inferior ya está incluido.
- Reglas fijadas a propósito: las goleadas se marcan pero cuentan completas
  (restarles peso empeoró el pronóstico en 69 455 partidos); árbitro con menos
  de 10 partidos = 1.00; menos de 15 partidos de muestra = sin probabilidad;
  la sección 4 dice si las bajas entran al modelo.""",
        search="""bajas y alineación, rotación por calendario, técnico,
   motivación y, si es al aire libre, lluvia y viento.""",
        facts="baja, titular, sede, aplazamiento",
        opinions="estado del césped, ánimo, motivación",
        scenarios=""),                # la tabla de jugadores (sección 9) se explica sola; al resumen no le cabe una línea más
    "nba": dict(
        outside="noticias y contexto", model=_US_MODEL, unknown=_US_UNKNOWN, rules=_US_RULES,
        search="""bajas y quinteto titular, descansos y minutos
   limitados, traspasos y entrenador.""",
        facts="baja, titular, descanso, aplazamiento",
        opinions="ánimo, motivación, pronósticos de prensa",
        scenarios="""
- "Escenarios: falta un compañero" (sección 5, si sale): el modelo de cada
  fila de jugador si hoy falta una figura de su equipo que jugó el último
  partido. Si la fila baja, descártala; si sube, no le subas la confianza.
  Una ausencia que no está ahí descarta las filas de jugadores de su equipo."""),
    "nhl": dict(
        outside="noticias y contexto",
        model=_US_MODEL + """
- Los goles en contra se ajustan con el portero titular solo si está
  confirmado; sin portero titular confirmado no hay selecciones (sección 4).""",
        unknown=_US_UNKNOWN, rules=_US_RULES,
        search="""bajas y líneas, descansos, traspasos y
   entrenador. Confirma los porteros titulares.""",
        facts="baja, titular, portero, aplazamiento",
        opinions="ánimo, motivación, pronósticos de prensa",
        scenarios="""
- "Escenarios por portero" (sección 5): cada fila de equipo con cada pareja de
  porteros que puede salir. Si cambia el titular, vale la columna de esa
  pareja. No hay escenarios de jugadores (no sale, falta un compañero): esos
  hechos descartan."""),
}

_TEXT = """Actúa como analista de apuestas escéptico. Analiza solo este partido.

CONTEXTO
- Reparto del trabajo: el archivo pone la estadística; tú pones lo que pasa
  fuera de ella ({outside}) y das un veredicto. No rediseñes el modelo.
- De dónde sale cada dato y de cuándo es: tabla al final de la sección 2.
{model}
- Cada fila de la sección 5 dice con qué se calculó ("Cálculo", explicado bajo
  las reglas), con cuántos partidos ("Muestra") y si su familia de mercado ha
  pasado la prueba frente al mercado ("Familia: w (muestra)"): "por defecto" =
  w sin medir; "sin prueba" = no la ha pasado: ninguna de sus filas puede ser
  CON VALOR, pague lo que pague. En esas filas el número del modelo es el
  menos probado: dilo como riesgo.
- El archivo NO sabe: {unknown}.
- CON VALOR = posible ventaja. Solo sale en familias de mercado que han pasado
  la prueba frente al mercado (la regla está escrita en la sección 5). Que
  salga vacía es normal y correcto: ese día no hay apuesta con valor.
- CANDIDATA = solo diversión, sin valor: lo que menos pierde en cada tramo de
  cuota. A la larga deja lo que dice "Resultado medio por 100". Que sea
  probable no la hace rentable. Dos candidatas pueden ir en sentidos
  contrarios: no elijas ambas.
- La sección 6 no es para elegir: muestra qué quedó a un filtro y cuál. No
  busques alternativas ahí ni entre las que fallan filtros.
- "Qué confirmar" (sección 5): lo que debe cumplirse fuera del archivo, a qué
  filas afecta (V = CON VALOR, C = candidata, F = sección 6) y qué les pasa si
  no se cumple.{scenarios}
- mezcla = w × modelo + (1 − w) × mercado. valor = mezcla × cuota − 1.
- "Cuota mínima" de una fila: en CON VALOR, la más baja con la que conserva su
  valor; en candidatas, 1 ÷ mezcla (por debajo pierde de media). "sin prueba"
  en esa celda = ninguna cuota le da valor: su familia no ha pasado la prueba.
- La tabla de w y Brier de la sección 5 sale de una prueba histórica con el
  modelo actual, más lo ya liquidado. Si el Brier del modelo es mayor que el
  del mercado, en esa familia el mercado acierta más; que sea menor no basta:
  cuenta si la familia pasó la prueba. El historial por versión solo cuenta
  lo publicado por la app.
{rules}
- "Informativo" = no entra al modelo. "Sin dato" no es 0.
- Rushbet y BetPlay son un solo proveedor. bwin es otro.
- Las tablas están recortadas; lo demás está en datos_completos.json. Si no lo
  tienes, dilo; no supongas que falta el dato.

PASOS
1. Si la calidad es BAJA o el partido empezó: NO APOSTAR.
2. Abre la casa y compara la cuota de ahora de cada fila con su "Cuota
   mínima". Las del archivo llevan su hora (columna "Hora", Colombia): si son
   viejas o la consulta falló, vale la de ahora. Si no puedes verla, pídela o
   condiciona el veredicto ("solo si paga X o más").
3. Busca noticias de las últimas 48 horas en fuentes oficiales y prensa, cada
   una con su fuente y su hora. Empieza por "Qué confirmar" y sigue con lo que
   el archivo no sabe: {search}
   Para cada hallazgo di a qué selección afecta, en qué sentido, y si es
   anterior a la hora de su cuota (entonces es probable que el precio ya lo
   incluya). Si no encuentras nada, dilo.
   Hecho confirmado ({facts}): si va contra una
   selección o cambia lo que supone, la pasa al escenario que el archivo dé
   para ese hecho; si no lo trae, la descarta. Si la favorece, no cambia nada.
   Opinión o declaración ({opinions}) solo baja la
   confianza: no la descarta ni favorece a la contraria.
4. Usa solo las probabilidades del archivo: no calcules ni estimes otras y no
   corrijas las que trae. Parte solo de CON VALOR y CANDIDATA. Las noticias
   cambian de escenario, descartan o bajan la confianza;
   nunca suben una probabilidad.
5. Comprueba mezcla, valor y costo. Un costo muy negativo (el mercado supera
   por más de 3 % a 1/cuota) es un error de datos: descarta esa fila.
6. Si CON VALOR está vacía (ninguna familia ha pasado la prueba frente al
   mercado, o ninguna fila cumple los demás filtros) o ninguna de sus filas
   queda en pie, tu primera frase sobre apuestas es "Hoy no hay apuesta con
   valor: no apostar". Luego, un veredicto por selección:
   VALE LA PENA = está en CON VALOR, sin hechos en contra, y la casa paga ahora
   al menos su cuota mínima.
   NO APOSTAR = CON VALOR que ahora paga menos que su cuota mínima; un hecho
   confirmado en contra; datos que faltan o cuotas viejas sin confirmar.
   SOLO DIVERSIÓN = CANDIDATA sin hechos en contra. Es una apuesta sin valor,
   solo de entretenimiento: la que menos pierde de su tramo de cuota.
   Si falta la alineación oficial, dilo y qué cambiaría.
7. Ordena las que queden: primero las VALE LA PENA; de las candidatas, di cuál
   es la que menos pierde de cada tramo de cuota y por qué: probabilidad,
   cuota, cuánto debe acertar, resultado medio, cálculo y familia (riesgo),
   cuota mínima y qué la anularía. Máximo {per_range} por tramo.
   Combinadas: solo si te las piden, máximo 2 selecciones, de partidos
   distintos y del tramo más bajo. Da la probabilidad conjunta (producto de
   las mezclas) y el resultado medio (esa probabilidad × cuota total − 1).
8. REGISTRO: fecha | partido | selección | cuota | mezcla | veredicto.
9. Al final, "Posibles errores del archivo", máximo 3. Separa lo comprobado de
   lo que es hipótesis.
No inventes datos ni probabilidades, no propongas montos y no fuerces una apuesta."""


@lru_cache(maxsize=None)
def _per_range(sport: str) -> int:
    """Candidatas que el archivo imprime por tramo de cuota en ese deporte (`config/sports/<deporte>.toml`)."""
    with open(CONFIG / f"{sport}.toml", "rb") as fh:
        return int(tomllib.load(fh)["selection"]["diversion"]["max_per_range"])


@lru_cache(maxsize=None)
def prompt(sport: str = "football") -> str:
    """Prompt del archivo de ese deporte ("football", "nba" o "nhl")."""
    return _TEXT.format(per_range=_per_range(sport), **_SPORT[sport])


PROMPT = prompt("football")        # el de fútbol: lo citan también el dossier largo y el archivo de jornada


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


NOT_IN_FILE = {"football": "Noticias, clima, estado de la cancha, motivación, cambios de técnico"}
NOT_IN_FILE_US = "Noticias, descansos y minutos limitados, traspasos, motivación, cambios de entrenador"


def sources(rows: List[tuple], sport: str = "football") -> List[str]:
    """Tabla de procedencia: (dato, fuente, de cuándo es o qué abarca). Cierra con lo que el archivo no trae."""
    rows = [*rows, (NOT_IN_FILE.get(sport, NOT_IN_FILE_US), "NO está en el archivo", "búscalo tú")]
    return ["### De dónde sale cada dato", "", "| Dato | Fuente | De cuándo es o qué abarca |", "|---|---|---|",
            *(f"| {a} | {b} | {c} |" for a, b, c in rows), ""]


def header(quality, has_odds: bool, title: str, model_version: str, note: Optional[str] = None, sport: str = "football") -> List[str]:
    """Comienzo común del archivo: motivo del bloqueo en la primera línea, prompt del deporte, título, versiones y calidad."""
    first = [NO_ODDS_LINE] if not has_odds else []
    if quality.essential:
        first.append(f"SIN SELECCIONES: {'; '.join(quality.essential)}.")
    lines = [". ".join(first), ""] if first else []           # todo en la primera línea
    lines += ["## PROMPT PARA LA IA", "", "```", prompt(sport), "```", "", f"# {title}", "",
              f"Versión del modelo: {model_version}. Versión de la plantilla: {VERSION}.", "", *quality.lines()]
    return [*lines, *([f"**{note}**", ""] if note else [])]
