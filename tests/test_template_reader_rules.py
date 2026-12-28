"""Sección 10: las reglas de la IA lectora. Las cinco frases de la especificación están en el prompt de cada deporte y
ninguna se contradice: noticias de 48 horas con fuente y hora; un hecho cambia de escenario o descarta; una opinión solo
baja la confianza; no inventa probabilidades; compara la cuota actual con la mínima; si no hay valor, «no apostar»."""
import tomllib
from pathlib import Path

import pytest

from core import template
from core.quality import Quality

SPORTS = ("football", "nba", "nhl")
CONFIG = Path(__file__).resolve().parents[1] / "config" / "sports"


def _flat(text: str) -> str:
    """El prompt en una sola línea, para buscar frases sin depender de dónde corta el renglón."""
    return " ".join(text.split())


def test_version_and_football_prompt_stay_the_default():
    assert template.VERSION == "plantilla-9"
    assert template.PROMPT == template.prompt("football") == template.prompt()
    assert len({template.prompt(s) for s in SPORTS}) == 3


@pytest.mark.parametrize("sport", SPORTS)
def test_the_five_sentences_of_the_spec_are_in_every_prompt(sport):
    p = _flat(template.prompt(sport))
    assert "noticias de las últimas 48 horas" in p and "cada una con su fuente y su hora" in p
    assert "Hecho confirmado" in p and "si va contra una selección o cambia lo que supone" in p
    assert "la pasa al escenario que el archivo dé para ese hecho" in p and "si no lo trae, la descarta" in p
    assert "Si la favorece, no cambia nada" in p
    assert "Opinión o declaración" in p and "solo baja la confianza" in p
    assert "Usa solo las probabilidades del archivo" in p and "nunca suben una probabilidad" in p
    assert "No inventes datos ni probabilidades" in p
    assert 'compara la cuota de ahora de cada fila con su "Cuota mínima"' in p
    assert '"Hoy no hay apuesta con valor: no apostar"' in p


@pytest.mark.parametrize("sport", SPORTS)
def test_no_sentence_of_the_spec_is_contradicted(sport):
    p = _flat(template.prompt(sport))
    assert "puede descartar" not in p                                       # un hecho descarta o cambia de escenario, no «puede»
    assert "con fuente y fecha" not in p
    assert "(1 ÷ mezcla)" not in p.split("VALE LA PENA")[1].split("NO APOSTAR")[0]    # la mínima de CON VALOR ya no es 1 ÷ mezcla
    verdicts = p.split("VALE LA PENA =")[1]
    assert "al menos su cuota mínima" in verdicts.split("NO APOSTAR =")[0]
    no_bet = verdicts.split("NO APOSTAR =")[1].split("SOLO DIVERSIÓN =")[0]
    assert "paga menos que su cuota mínima" in no_bet and "hecho confirmado en contra" in no_bet
    fun = verdicts.split("SOLO DIVERSIÓN =")[1]
    assert "sin valor" in fun and "entretenimiento" in fun and "menos pierde" in fun


@pytest.mark.parametrize("sport", SPORTS)
def test_candidates_per_range_come_from_the_sport_config(sport):
    with open(CONFIG / f"{sport}.toml", "rb") as fh:
        n = tomllib.load(fh)["selection"]["diversion"]["max_per_range"]
    p = _flat(template.prompt(sport))
    assert f"Máximo {n} por tramo" in p and (n == 2 or "Máximo 2 por tramo" not in p)


@pytest.mark.parametrize("sport", SPORTS)
def test_structure_of_the_template_is_kept(sport):
    p = template.prompt(sport)
    assert p.startswith("Actúa como analista de apuestas escéptico. Analiza solo este partido.")
    assert p.index("CONTEXTO") < p.index("PASOS") and all(f"\n{i}. " in p for i in range(1, 10))
    for text in ("el archivo pone la estadística", "El archivo NO sabe", "datos_completos.json", "Posibles errores del archivo",
                 "NO APOSTAR", "VALE LA PENA", "SOLO DIVERSIÓN", "CANDIDATA", "CON VALOR", "REGISTRO", "sección 2"):
        assert text in p, text


@pytest.mark.parametrize("sport", SPORTS)
def test_reader_is_told_what_each_row_says_and_what_to_confirm(sport):
    p = _flat(template.prompt(sport))
    assert '"Cálculo"' in p and '"Muestra"' in p and '"Familia: w (muestra)"' in p
    assert '"por defecto"' in p and '"sin prueba"' in p and "menos probado" in p and '"mercado mejor"' not in p
    assert '"Qué confirmar"' in p and "V = CON VALOR, C = candidata, F = sección 6" in p
    assert "La sección 6 no es para elegir" in p


def test_football_only_context_is_not_in_the_other_sports():
    football = template.prompt("football")
    for text in ("salen de una regresión", "qué cálculo se usó", "las goleadas se marcan pero cuentan completas", "árbitro",
                 "estado del césped", "lluvia y viento", "córners"):
        assert text in football, text
        assert text not in template.prompt("nba") and text not in template.prompt("nhl"), text
    assert "En NHL confirma los porteros" not in football and "portero" not in template.prompt("nba")
    nhl = _flat(template.prompt("nhl"))
    assert "Confirma los porteros titulares" in nhl and "sin portero titular confirmado no hay selecciones" in nhl
    assert "EN PRUEBA" in template.prompt("nba") and "EN PRUEBA" in nhl and "EN PRUEBA" not in football


def test_header_prints_the_prompt_of_its_sport():
    q = Quality()
    assert template.PROMPT in template.header(q, True, "A vs B", "v1")
    for sport in ("nba", "nhl"):
        lines = template.header(q, True, "A vs B", "v1", sport=sport)
        assert template.prompt(sport) in lines and template.PROMPT not in lines
        assert any("plantilla-9" in line for line in lines)


@pytest.mark.parametrize("sport", SPORTS)
def test_reader_is_told_that_a_family_without_proof_gets_no_value_label(sport):
    """La regla de `core.validation.gate`, con las palabras del archivo: sin prueba frente al mercado no hay valor."""
    p = _flat(template.prompt(sport))
    assert "Solo sale en familias de mercado que han pasado la prueba frente al mercado" in p
    assert '"sin prueba" = no la ha pasado: ninguna de sus filas puede ser CON VALOR, pague lo que pague' in p
    assert '"sin prueba" en esa celda = ninguna cuota le da valor' in p
    assert "que sea menor no basta" in p
    step = p.split("6. Si CON VALOR está vacía")[1].split("VALE LA PENA =")[0]
    assert "ninguna familia ha pasado la prueba frente al mercado" in step
    assert '"Hoy no hay apuesta con valor: no apostar"' in step


def test_reader_is_told_which_scenarios_the_file_brings():
    """Segunda parte: un hecho cambia de escenario solo si el archivo lo trae; cada deporte dice cuáles trae."""
    for sport in ("football", "nba", "nhl"):
        assert "la pasa al escenario que el archivo dé" in template.prompt(sport)
    nhl = template.prompt("nhl")
    assert '"Escenarios por portero" (sección 5)' in nhl and "falta un compañero" in nhl
    nba = template.prompt("nba")
    assert '"Escenarios: falta un compañero"' in nba and "no le subas la confianza" in nba and "Escenarios por" not in nba
    # Fútbol: la tabla de jugadores se explica sola y al resumen (tope de tamaño) no le cabe una línea más
    assert "Escenarios por" not in template.prompt("football")
