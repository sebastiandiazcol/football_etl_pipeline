"""Sección 10, fase 1: cambia lo que el dossier imprime; no cambia ninguna probabilidad, filtro ni columna.

`tests/fixtures/dossier_scope_golden.json` se escribió con el código publicado, sin los cambios de esta rama (commit ce890dd;
con el de 480b2b1 daba lo mismo salvo el último decimal de 99 números de NHL, 2,2e-16 como mucho):
las selecciones de fútbol y los `datos_completos.json` de NBA y NHL de los datos de prueba. Todo lo que hay ahí debe seguir
igual; solo pueden aparecer campos nuevos. Para reescribirlo a propósito: DOSSIER_SCOPE_WRITE=1 (y explicar por qué cambió).

Cambio a propósito (rama `validacion-conexion`): en las 62 filas que fallaban el filtro de familia, el texto del filtro pasó
de «familia sin error ≤ mercado en 200+ selecciones» a «familia sin prueba superada frente al mercado» (la regla nueva de
`core.validation.gate`). Solo se cambió ese texto en el archivo, a mano; ningún número ni columna se movió.

Cambiado a propósito el 23/12/2026 (rama nba-equipos-conexion), solo en la parte de NBA y solo en lo que ese cambio mueve:
las 16 filas de 1.ª mitad y 1.er cuarto de `markets` (hándicap, total y total de cada equipo) dejan de ser «sin modelo»
(`sports/basketball/team_markets.py`), entran en `selections` como 16 filas que solo informan (`info_only`, sin columna) y
aparece el bloque `period_markets`. Fútbol, NHL y, en NBA, todas las filas del partido entero siguen siendo las de ce890dd.

Reescrito entero el 23/12/2026 al unir las ramas del día (DOSSIER_SCOPE_WRITE=1), comparado antes hoja por hoja con el
anterior: fútbol, 0 valores cambian; NBA, solo el texto del filtro de familia en las 16 filas de mitad y cuarto; NHL,
solo las cuatro filas de hándicap de cada dossier (corrección de márgenes de `sports/hockey/team_margins.py`: p. ej.
local -1.5 con porteros 45,1 % → 49,8 %) y su puesto en la lista ordenada por valor; ninguna fila cambia de columna.
Desde ahora fija también los campos que añadió la plantilla 7 (cálculo, hora de la cuota, familia, cuota mínima).

Cambiado a mano el 23/12/2026 (rama nhl-simulacion): en los dos dossiers de NHL, `period_markets` pasa de vacío al estado de
la simulación del partido («sin_datos»: estos datos de prueba no traen goles por periodo). Ningún otro valor cambia.
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Optional

import numpy as np
import pandas as pd

from tests.test_sports_dossier import NOW, _odds, _players, _view
from tools import dossier_compare as dc

GOLDEN = Path(__file__).resolve().parent / "fixtures" / "dossier_scope_golden.json"
KICKOFF = datetime(2026, 12, 6, 15, 0, tzinfo=timezone.utc)
FETCHED = datetime(2026, 12, 6, 14, 30, tzinfo=timezone.utc)
# Entre un PC y otro los últimos decimales pueden bailar; un cambio de verdad es miles de veces mayor.
TOLERANCE = 1e-9


def _plain(x):
    """Como queda al guardarlo en JSON (tuplas → listas, números de numpy → números, NaN → null)."""
    def default(o):
        if isinstance(o, (np.floating, np.integer)):
            return o.item()
        if isinstance(o, np.bool_):
            return bool(o)
        return str(o)

    return json.loads(json.dumps(x, default=default, allow_nan=True).replace("NaN", "null"))


# ----------------------------------------------------------------------------- fútbol

def football_value() -> pd.DataFrame:
    """Tabla de valor de un partido inventado con una fila de cada clase: goles, mitades, conteos, tarjetas, jugadores."""
    base = dict(family="resultado", period="FT", tier="Media", house="Rushbet", obs_rate=0.6, obs_venue_rate=0.6, obs_home_n=10,
                obs_away_n=10, obs_venue_n=10, w=0.5, w_n=260, w_matches=40, w_estimated=True, family_ok=True, opta=None,
                approx=False, fair_estimated=False)
    rows = [
        dict(market_key="ft.ou.2.5.over", label="Más de 2.5 goles", family="goles", prob=0.60, p05=0.56, p95=0.64,
             fair_market=0.53, odd=1.86, opinion="Más goles"),                                          # CON VALOR
        dict(market_key="ft.btts.yes", label="Ambos marcan: sí", family="goles", prob=0.58, p05=0.54, p95=0.62,
             fair_market=0.53, odd=1.95, opinion="Ambos marcan"),                                       # mercado imposible
        dict(market_key="ft.1x2.2", label="Gana Sur", prob=0.40, p05=0.37, p95=0.45, fair_market=0.355, odd=2.80,
             opinion="A favor de Sur", house="BetPlay"),                                                # CON VALOR por encima de 2.35
        dict(market_key="ft.1x2.1", label="Gana Norte", prob=0.38, p05=0.30, p95=0.44, fair_market=0.37, odd=2.50,
             opinion="A favor de Norte"),                                                               # falla un filtro: rango
        dict(market_key="ft.dc.1X", label="Norte o empate", prob=0.66, p05=0.58, p95=0.72, fair_market=0.645, odd=1.45,
             opinion="A favor de Norte", w=0.15, w_n=0, w_matches=0, w_estimated=False, family_ok=False),  # candidata 1.30–1.60
        dict(market_key="ht.ou.0.5.over", label="1T: Más de 0.5 goles", family="mitades", period="1T", prob=0.70, p05=0.62,
             p95=0.77, fair_market=0.66, odd=1.42, opinion="Más goles 1T", w=0.15, family_ok=False),
        dict(market_key="2h.away_totals.0.5.under", label="2T: Sur menos de 0.5 goles", family="mitades", period="2T",
             prob=0.52, p05=0.41, p95=0.63, fair_market=0.47, odd=2.00, opinion="Menos goles de Sur 2T", w=0.15,
             family_ok=False),
        dict(market_key="count.corners_total.9.5.over", label="Córners totales más de 9.5", family="córners", prob=0.57,
             p05=0.49, p95=0.65, fair_market=0.52, odd=1.80, opinion="Más córners", w=0.15, family_ok=False, opta=True),
        dict(market_key="count.corners_home.4.5.under", label="Córners de Norte menos de 4.5", family="córners", prob=0.48,
             p05=0.37, p95=0.59, fair_market=0.44, odd=2.10, opinion="Menos córners de Norte", w=0.15, family_ok=False,
             opta=True),
        dict(market_key="count.shots_away.10.5.over", label="Remates de Sur más de 10.5", family="tiros", prob=0.61,
             p05=0.50, p95=0.71, fair_market=0.50, odd=1.75, opinion="Más remates de Sur", w=0.15, family_ok=False,
             opta=False),                                                                               # falla un filtro: costo
        dict(market_key="count.cards_total.3.5.over", label="Tarjetas totales más de 3.5", family="tarjetas", prob=0.60,
             p05=0.52, p95=0.68, fair_market=0.55, odd=1.70, opinion="Más tarjetas", w=0.15, family_ok=False, approx=True),
        dict(market_key="count.fouls_total.24.5.under", label="Faltas totales menos de 24.5", family="faltas", prob=0.85,
             p05=0.70, p95=0.93, fair_market=0.52, odd=1.80, opinion="Menos faltas", w=0.15, family_ok=False),  # diferencia
        dict(market_key="ft.ah.-1.home", label="Norte hándicap -1", family="hándicap", prob=0.21, p05=None, p95=None,
             fair_market=0.20, odd=4.60, opinion="A favor de Norte", w=0.15, family_ok=False),          # sin intervalo
        dict(market_key="player.sot.nueve.1", label="Nueve: 1+ tiros a puerta", family="jugadores", prob=0.62, p05=0.53,
             p95=0.71, fair_market=0.52, odd=1.85, opinion="Nueve: tiros a puerta"),
        dict(market_key="player.shots.diez.2", label="Diez: 2+ remates", family="jugadores", prob=0.45, p05=0.33, p95=0.57,
             fair_market=0.40, odd=2.25, opinion="Diez: remates", fair_estimated=True, w=0.15, family_ok=False),
    ]
    return pd.DataFrame([{**base, **r} for r in rows])


def football_result() -> SimpleNamespace:
    """Lo que `selection_rows` lee de un análisis de fútbol, sin correr el análisis."""
    from analysis.count_engine import CountEngine

    block = lambda name, tid: SimpleNamespace(name=name, team_id=tid, sample=pd.DataFrame({"competition_tier": [1] * 20}))  # noqa: E731
    keys = football_value()["market_key"]
    simple = dict(zip(keys, (0.56, 0.56, 0.39, 0.36, 0.65, 0.69, 0.50, 0.55, 0.47, 0.58, 0.58, 0.80, 0.20, 0.60, 0.44)))
    players = pd.DataFrame([dict(player_name="Nueve", team_name="Norte", probable_starter=True, expected_minutes=82.0, apps=18,
                                 available=True, minutes_basis="titular (alineación oficial)"),
                            dict(player_name="Diez", team_name="Sur", probable_starter=False, expected_minutes=24.0, apps=11,
                                 available=True, minutes_basis="suplente (alineación oficial)")])
    obs = {"player.sot.nueve.1": dict(obs_total=0.7, n_total=10, obs_venue=0.75, n_venue=4, p_simple=0.6),
           "player.shots.diez.2": dict(obs_total=0.4, n_total=10, obs_venue=0.5, n_venue=6, p_simple=0.44)}
    counts = {"ft": {"corners": {"source": "regresión"}, "shots": {"source": "promedio"}, "cards": {"source": "promedio"},
                     "fouls": {"source": "promedio"}}, "ht": {}, "2h": {}}
    engine = CountEngine(log_means={"corners": np.log([5.5, 4.5])},
                         skipped={"shots": "menos de 8 partidos con el dato", "sot": "menos de 8 partidos con el dato"})
    lambdas = {"ft": {"goles": {}, "xg": {}, "mezcla": {}}, "ht": {"goles": {}, "mezcla": {}}, "2h": {"goles": {}, "mezcla": {}}}
    odds = SimpleNamespace(status="ok", fetched_at=FETCHED, saved=False, names={}, missing={})
    info = {"has_lineups": True, "home": {"name": "Norte", "starting": ["a"] * 11, "is_probable": False, "missing": [],
                                          "doubtful": [{"name": "Siete", "position": "Delantero", "reason": "golpe"}]},
            "away": {"name": "Sur", "starting": ["b"] * 11, "is_probable": False, "missing": [], "doubtful": []}}
    return SimpleNamespace(value=football_value(), players=players, home=block("Norte", 1), away=block("Sur", 2), odds=odds,
                           aux={"simple_prob": simple, "player_obs": obs, "counts": counts, "count_engine": engine,
                                "lambdas": lambdas}, match_info=info, reference=None, warnings=[])


def football_selections(result=None) -> list:
    """Selecciones clasificadas y revisadas por el control de calidad, como las deja el análisis."""
    from analysis.selection_football import selection_rows
    from core import quality

    result = result or football_result()
    checks = quality.Checks(start_utc=KICKOFF, has_odds=True, odds_fetched_at=FETCHED, lineup="oficial", providers=2)
    return quality.review(checks, selection_rows(result), FETCHED)[1]


# ----------------------------------------------------------------------------- NBA y NHL

def _goalie_rows(tg: pd.DataFrame) -> pd.DataFrame:
    """Dos porteros en el local (10) y uno en el visitante (1), con paradas y tiros recibidos."""
    rows = []
    for team, ids in ((10, (1007, 1008)), (1, (107,))):
        games = tg[tg.team_id == team].sort_values("start_utc")
        for i, r in enumerate(games.itertuples(index=False)):
            pid = ids[i % 3 == 0] if len(ids) > 1 else ids[0]
            rows.append(dict(game_id=r.game_id, team_id=team, player_id=pid, name=f"Portero {pid}", start_utc=r.start_utc,
                             in_model=1, started=1, is_goalie=1, toi_s=3600.0, shots_against=30.0,
                             saves=28.0 if pid != 1008 else 25.0))
    return pd.DataFrame(rows)


def sport_dossier(sport_json, sport: str, goalies: bool = False, confirmed: Optional[tuple] = (1007, 107)) -> dict:
    """Dossier de NBA o NHL con los datos de prueba; `goalies`: NHL con historial de porteros y, de titulares confirmados,
    `confirmed` (local, visitante); con `confirmed=None` hay historial pero nadie confirmado."""
    from sports.config import load_sport
    from sports.dossier import build_dossier
    from tests.test_sports_compare import nhl_synthetic
    from tests.test_sports_model_nba import synthetic as nba_synthetic

    if sport == "nba":
        tg = nba_synthetic(days=60).assign(season_num=87)
        stats, minutes = ["pts", "reb", "ast", "fg3m"], "seconds"
    else:
        tg = nhl_synthetic(days=70)
        stats, minutes = ["goals", "assists", "points", "sog"], "toi_s"
    tg = tg.assign(start_utc=pd.to_datetime(tg.start_utc) + pd.Timedelta(days=30))
    pg, view = _players(tg, stats, minutes, 60), _view(10, 1)
    if goalies:
        pg = pd.concat([pg, _goalie_rows(tg)], ignore_index=True)
        if confirmed:
            view["goalies"] = {"home": {"player_id": confirmed[0], "status": "confirmado"},
                               "away": {"player_id": confirmed[1], "status": "confirmado"}}
    return build_dossier(load_sport(sport), view, tg, pg, _odds(sport_json, sport), now=NOW)


def _payload(d: dict) -> dict:
    """El JSON del dossier sin la copia de las cuotas de la casa (entrada, no cálculo; ocupa 200 KB)."""
    return {k: v for k, v in d["json"].items() if k != "odds_by_house"}


def current(sport_json) -> dict:
    return _plain({"futbol": {"selections": football_selections()},
                   "nba": _payload(sport_dossier(sport_json, "nba")),
                   "nhl_sin_portero": _payload(sport_dossier(sport_json, "nhl")),
                   "nhl_porteros": _payload(sport_dossier(sport_json, "nhl", goalies=True))})


def test_numbers_and_classification_are_the_published_ones(sport_json):
    now = current(sport_json)
    if os.environ.get("DOSSIER_SCOPE_WRITE"):
        with open(GOLDEN, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(now, fh, ensure_ascii=False, indent=0, sort_keys=True)
    with open(GOLDEN, encoding="utf-8") as fh:
        golden = json.load(fh)
    assert set(golden) == set(now)
    for name, before in golden.items():
        r = dc.compare(before, now[name], ignore=("meta.template_version",), tolerance=TOLERANCE)
        assert r.ok, "\n".join(dc.report_lines(name, before, now[name], r))
        assert r.leaves == r.same > 100
        assert dc.selection_summary(before["selections"]) == dc.selection_summary(now[name]["selections"])


def test_the_golden_file_covers_every_kind_of_row():
    """Si el archivo de referencia no tuviera candidatas, filas con valor o filas bloqueadas, no probaría nada."""
    with open(GOLDEN, encoding="utf-8") as fh:
        golden = json.load(fh)
    foot = dc.selection_summary(golden["futbol"]["selections"])
    assert foot["CON VALOR"] >= 2 and foot["CANDIDATA"] >= 3 and foot["ninguna"] >= 4
    assert {"costo > 8 %", "cuota fuera de rango", "margen de la casa supuesto (un solo lado)"} <= set(foot["filtros"])
    assert dc.selection_summary(golden["nba"]["selections"])["CANDIDATA"] >= 1
    blocked = golden["nhl_sin_portero"]["selections"]
    assert blocked and all("portero sin confirmar" in s["failed_fun"] for s in blocked)
    free = dc.selection_summary(golden["nhl_porteros"]["selections"])
    assert free["CANDIDATA"] >= 1 and "portero sin confirmar" not in free["filtros"]
