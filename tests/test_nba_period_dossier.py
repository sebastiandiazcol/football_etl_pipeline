"""NBA: la 1.ª mitad y el 1.er cuarto en el dossier (paso 1, `sports/basketball/team_markets.py`), solo como información.

Lo que se cuida: el partido entero no cambia ni un decimal, las listas CON VALOR y CANDIDATA son las de hoy, cada fila de
mitad o de cuarto dice su modelo y por qué solo informa, y esas filas no llegan al registro de predicciones."""
import dataclasses

import pandas as pd
import pytest

from core.selection import CANDIDATE
from sports.basketball import team_engine as TE
from sports.basketball import team_markets as TM
from sports.config import load_sport
from tests.test_sports_dossier import NOW, START, _odds, _players, _view
from tests.test_sports_model_nba import synthetic

STEP_MODEL = f"nba-simple-v3+{TE.MODEL}"
PERIODS = ("h1", "q1")
KEY = lambda r: (r["family"], r["scope"], r["side"], r["line"])  # noqa: E731


def _league(days: int = 60) -> pd.DataFrame:
    """Liga sintética con los puntos de cada cuarto (25, 25, 26 y 24 % de los de cada equipo, redondeados)."""
    tg = synthetic(days=days).assign(season_num=87)
    tg = tg.assign(start_utc=pd.to_datetime(tg.start_utc) + pd.Timedelta(days=30))
    for own, rival in (("pts_reg", ""), ("opp_pts_reg", "opp_")):
        first, second, third = (tg[own] * 0.25).round(), (tg[own] * 0.25).round(), (tg[own] * 0.26).round()
        tg[f"{rival}q1"], tg[f"{rival}q2"], tg[f"{rival}q3"] = first, second, third
        tg[f"{rival}q4"] = tg[own] - first - second - third
    return tg


def _parts(sport_json, days: int = 60):
    """Lo mismo que arma `build_dossier` antes de las filas: configuración, tabla, proyección publicada, cuotas y paso 1."""
    from sports.dossier import _b2b, calibration
    from sports.simple_model import project

    cfg, tg = load_sport("nba"), _league(days)
    d = cfg.raw["dossier"]
    hl, k = float(d["half_life_games"]), float(d["k"])
    proj = project(cfg, tg, 10, 1, START, hl, k, walk=calibration(cfg, tg, hl, k).get("walk"), min_games=int(d["min_games_publish"]),
                   b2b_h=_b2b(cfg, tg, 10, START), b2b_a=_b2b(cfg, tg, 1, START))
    return cfg, tg, proj, _odds(sport_json, "nba"), TM.period_markets(proj, tg, 10, 1, START, str(d["model_version"]))


def _dossier(sport_json, cfg=None, days: int = 60, **kw) -> dict:
    from sports.dossier import build_dossier

    tg = _league(days)
    return build_dossier(cfg or load_sport("nba"), _view(10, 1), tg, _players(tg, ["pts", "reb", "ast", "fg3m"], "seconds", 60),
                         _odds(sport_json, "nba"), now=NOW, **kw)


def _open(cfg):
    """La misma configuración con el interruptor encendido: las filas de periodo pasan por los filtros como las demás."""
    return dataclasses.replace(cfg, raw={**cfg.raw, "selection": {**cfg.raw["selection"], "period_selection_enabled": True}})


# ----------------------------------------------------------------------------- filas de mercado

def test_with_and_without_step_one_every_row_of_the_whole_game_is_identical(sport_json):
    from sports.dossier import market_rows

    cfg, _, proj, odds, step = _parts(sport_json)
    before = market_rows(cfg, proj, odds, "Local FC", "Visita FC")
    after = market_rows(cfg, proj, odds, "Local FC", "Visita FC", step=step)
    assert [KEY(r) for r in before] == [KEY(r) for r in after]                      # las mismas filas, en el mismo orden
    game = lambda rows: [r for r in rows if r["scope"] == "game"]  # noqa: E731
    assert {r["family"] for r in game(before)} == {"moneyline", "spread", "total", "team_total_home", "team_total_away"}
    assert all(r["model"] is not None for r in game(before))
    assert game(before) == game(after)                                              # ni una clave ni un decimal distintos
    assert all("model_name" not in r and "source" not in r for r in game(after))


def test_a_first_half_row_stops_being_sin_modelo_and_says_which_model_and_why(sport_json):
    from sports.dossier import market_rows

    cfg, _, proj, odds, step = _parts(sport_json)
    before = {KEY(r): r for r in market_rows(cfg, proj, odds, "Local FC", "Visita FC")}
    after = [r for r in market_rows(cfg, proj, odds, "Local FC", "Visita FC", step=step) if r["scope"] in PERIODS]
    assert {(r["scope"], r["family"]) for r in after} == {(s, f) for s in PERIODS for f in TM.SHOWN_FAMILIES}
    for r in after:
        old = before[KEY(r)]
        assert old["model"] is None and old["ci90"] is None and old["mix"] is None           # hoy: «sin modelo»
        assert r["model"] == TM.market_prob(step.projection, r["family"], r["scope"], r["side"], r["line"])
        assert 0.0 < r["ci90"][0] <= r["model"] <= r["ci90"][1] < 1.0
        assert r["model_name"] == STEP_MODEL and "modelo publicado (nba-simple-v3)" in r["source"]
        house = ("market", "scope_text", "side_text", "fair", "best_odds", "best_house", "n", "w")
        assert {k: r[k] for k in house} == {k: old[k] for k in house}                        # lo de la casa no se toca
        assert r["mix"] == pytest.approx(r["w"] * r["model"] + (1 - r["w"]) * r["fair"])
    half = {(r["family"], r["side"]): r for r in after if r["scope"] == "h1"}
    assert half[("total", "over")]["model"] + half[("total", "under")]["model"] == pytest.approx(1.0)
    assert "promedio de la liga" in half[("total", "over")]["note"] and "empates" in half[("spread", "home")]["note"]
    assert half[("team_total_home", "over")]["note"] is None


def test_the_period_numbers_hang_from_the_same_projection_as_the_game(sport_json):
    """Una sola fuente de medias: lo esperado de la 1.ª mitad es la parte de la liga × las medias que publica el dossier."""
    j = _dossier(sport_json)["json"]
    block, proj = j["period_markets"], j["projection"]
    assert block["status"] == "ok" and block["model"] == STEP_MODEL and list(block["scopes"]) == list(PERIODS)
    share = block["scopes"]["h1"]["share"]
    assert 0.45 < share < 0.55 and block["scopes"]["h1"]["total"]["mean"] == pytest.approx(share * (proj["mu_h"] + proj["mu_a"]))
    assert block["scopes"]["q1"]["margin"]["mean"] == pytest.approx(block["scopes"]["q1"]["share"] * (proj["mu_h"] - proj["mu_a"]))
    rows = [r for r in j["markets"] if r["scope"] in PERIODS]
    assert len(rows) == 16 and all(r["model"] is not None and r["model_name"] == STEP_MODEL for r in rows)
    assert j["meta"]["model_version"] == "nba-simple-v3"                             # la versión del dossier no cambia


# ----------------------------------------------------------------------------- solo información

def test_period_rows_are_information_only_with_one_plain_reason(sport_json):
    from sports.dossier import PERIOD_REASON

    assert PERIOD_REASON == "mercado por periodo en prueba: sin ventaja medida"
    assert load_sport("nba").raw["selection"]["period_selection_enabled"] is False
    sels = _dossier(sport_json)["json"]["selections"]
    periods = [s for s in sels if s["scope"] in PERIODS]
    assert len(periods) == 16
    for s in periods:
        assert s["column"] is None and s["info_only"] is True
        assert s["failed_value"][0] == PERIOD_REASON and s["failed_fun"][0] == PERIOD_REASON
        assert s["model"] is not None and s["ci90"] is not None and s["model_name"] == STEP_MODEL and s["source"]
    assert not any("info_only" in s or "model_name" in s for s in sels if s["scope"] == "game" or s["kind"] == "player")


def test_candidate_and_value_lists_are_the_ones_of_today(sport_json):
    """Con el paso 1, las filas del partido y de jugadores salen de `selections` iguales y en el mismo orden. Con el
    interruptor encendido una fila de periodo sí entraría de candidata: es el interruptor el que la deja fuera."""
    from sports.dossier import market_rows, match_names, player_props, players, selections

    cfg, tg, proj, odds, step = _parts(sport_json)
    pg = _players(tg, ["pts", "reb", "ast", "fg3m"], "seconds", 60)
    plist = [{**p, "is_home": True} for p in players(cfg, pg, tg, 10, "Local FC")] + \
            [{**p, "is_home": False} for p in players(cfg, pg, tg, 1, "Visita FC")]
    props = player_props(cfg, odds, plist, pg, tg, match_names(cfg, _view(10, 1), odds, pg))
    today = selections(cfg, tg, proj, market_rows(cfg, proj, odds, "Local FC", "Visita FC"), props, 10, 1)
    wired = selections(cfg, tg, proj, market_rows(cfg, proj, odds, "Local FC", "Visita FC", step=step), props, 10, 1)
    assert today and [s for s in wired if not s.get("info_only")] == today
    assert sum(bool(s.get("info_only")) for s in wired) == 16
    opened = selections(_open(cfg), tg, proj, market_rows(cfg, proj, odds, "Local FC", "Visita FC", step=step), props, 10, 1)
    candidates = [s for s in opened if s["scope"] in PERIODS and s["column"] == CANDIDATE]
    assert candidates and not any(s.get("info_only") for s in opened)
    assert all(s["model_name"] == STEP_MODEL for s in opened if s["scope"] in PERIODS)


def test_the_switch_only_rules_the_rows_of_the_step():
    """Una fila de periodo que no viene del paso (por ejemplo un período de hockey con su propio cálculo) sale como entró:
    quien la calcule decide qué hacer con ella."""
    from sports.dossier import period_info

    own = dict(kind="team", family="total", scope="p1", side="over", line=1.5, column=CANDIDATE, failed_value=["x"], failed_fun=[])
    step = dict(kind="team", family="total", scope="h1", side="over", line=110.5, column=CANDIDATE, failed_value=["x"], failed_fun=[])
    mkts = [dict(family="total", scope="h1", side="over", line=110.5, model_name=STEP_MODEL, source="s", note=None),
            dict(family="total", scope="p1", side="over", line=1.5)]
    for sport in ("nhl", "nba"):
        first, second = period_info(load_sport(sport), [own, step], mkts)
        assert first is own
        assert second["column"] is None and second["info_only"] and second["calc"] == "periodo" and STEP_MODEL in second["calc_name"]
        assert second["failed_fun"] == ["mercado por periodo en prueba: sin ventaja medida"]


def test_observed_of_a_period_row_is_counted_on_that_period(sport_json):
    sels = _dossier(sport_json)["json"]["selections"]
    half = next(s for s in sels if s["scope"] == "h1" and s["family"] == "total" and s["side"] == "over")
    whole = next(s for s in sels if s["scope"] == "game" and s["family"] == "total" and s["side"] == "over")
    assert half["n_total"] == whole["n_total"] > 30 and 0.0 < half["obs_total"] < 1.0          # no el 100 % de contar 48 minutos
    assert half["p_simple"] is None and half["w"] == 0.15                                     # sin promedio simple; peso de su grupo


# ----------------------------------------------------------------------------- el texto

def test_markdown_shows_the_periods_apart_with_expected_value_spread_source_and_notes(sport_json):
    from sports.dossier import PERIOD_REASON

    d = _dossier(sport_json)
    md, block = d["md"], d["json"]["period_markets"]
    head = "### Mitad y cuarto · EN PRUEBA, solo información"
    assert md.count(head) == 1 and md.index("## 7. Comparación de equipos") < md.index(head) < md.index("## 8. Últimos 10 partidos")
    part = md[md.index(head):md.index("## 8. Últimos 10 partidos")]
    half = next(line for line in part.splitlines() if line.startswith("- 1.ª mitad:"))
    t = block["scopes"]["h1"]["total"]
    assert f"total esperado {t['mean']:.1f} ± {t['sd']:.1f}" in half and "Local FC" in half and "Visita FC menos" not in half
    assert sum(line.startswith(("- 1.ª mitad:", "- 1.er cuarto:")) for line in part.splitlines()) == 2
    assert "De dónde sale: media del modelo publicado (nba-simple-v3)" in part and STEP_MODEL in part
    assert PERIOD_REASON in part and "no pueden ser CON VALOR ni CANDIDATA" in part
    assert "promedio de la liga" in part and "+0.027" in part and "1.5 puntos" in part
    rows = [line for line in part.splitlines() if line.startswith("| ") and "1.ª mitad" in line or line.startswith("| ") and "1.er cuarto" in line]
    assert len(rows) == 16 and all(STEP_MODEL in line for line in rows)
    one = next(s for s in d["json"]["selections"] if s["scope"] == "q1" and s["family"] == "spread" and s["side"] == "home")
    line = next(r for r in rows if r.startswith(f"| {one['label']} |"))
    assert f"{one['model'] * 100:.1f} %" in line and f"{one['odds']:.2f}" in line and "empates" in line
    # fuera de las listas de selecciones: ni pasan, ni «fallan un solo filtro»
    lists = md[md.index("## 5. Selecciones que PASAN"):md.index("## 7. Comparación de equipos")]
    assert "1.ª mitad" not in lists and "1.er cuarto" not in lists and PERIOD_REASON not in lists


def test_the_selection_lists_of_the_markdown_are_the_ones_of_today(sport_json, monkeypatch):
    """El mismo dossier sin el paso 1: las secciones 5 y 6 salen letra por letra iguales."""
    from sports import dossier

    wired = _dossier(sport_json)["md"]
    monkeypatch.setattr(dossier, "period_step", lambda *a, **k: None)
    plain = _dossier(sport_json)["md"]
    cut = lambda md: md[md.index("## 5. Selecciones que PASAN"):md.index("## 7. Comparación de equipos")]  # noqa: E731
    assert cut(wired) == cut(plain) and "Mercados revisados:" in cut(wired)
    assert "### Mitad y cuarto" not in plain and "### Mitad y cuarto" in wired
    assert wired.replace(wired[wired.index("### Mitad y cuarto"):wired.index("## 8. Últimos 10 partidos")], "") == plain


def test_without_enough_games_the_periods_say_why_and_have_no_probability(sport_json):
    d = _dossier(sport_json, days=4)                     # 4 partidos por equipo: el modelo publicado no publica
    rows = [r for r in d["json"]["markets"] if r["scope"] in PERIODS]
    assert rows and all(r["model"] is None and "model_name" not in r for r in rows)
    assert d["json"]["period_markets"]["status"] == "muestra_insuficiente" and d["json"]["period_markets"]["scopes"] == {}
    assert "Mitad y cuarto: sin probabilidad" in d["md"] and "el modelo publicado no da medias" in d["md"]
    assert not any(s["scope"] in PERIODS for s in d["json"]["selections"])


def test_hockey_does_not_use_the_nba_step(sport_json):
    from tests.test_sports_dossier import _nhl

    _, d = _nhl(sport_json)
    assert "Mitad y cuarto" not in d["md"] and d["json"]["period_markets"]["status"] == "sin_datos"      # la simulación de NHL, sin periodos
    assert all("model_name" not in r for r in d["json"]["markets"])


def test_a_failure_of_the_step_never_stops_the_dossier(sport_json, monkeypatch):
    """El bloque de mitad y cuarto solo informa: si su cálculo revienta, el dossier sale igual, sin esas probabilidades y
    diciendo que falló."""
    def broken(*a, **k):
        raise RuntimeError("columna que no está")

    monkeypatch.setattr(TM, "around", broken)
    d = _dossier(sport_json)
    block = d["json"]["period_markets"]
    assert block["status"] == "sin_modelo" and "RuntimeError" in block["reason"] and block["scopes"] == {}
    assert all(r["model"] is None for r in d["json"]["markets"] if r["scope"] in PERIODS)
    assert any(r["model"] is not None for r in d["json"]["markets"] if r["scope"] == "game")
    assert "Mitad y cuarto: sin probabilidad: el cálculo falló (RuntimeError" in d["md"]


# ----------------------------------------------------------------------------- el registro

def test_period_rows_do_not_reach_the_prediction_log(sport_dbs, sport_json, monkeypatch):
    """El registro pone una sola versión a todas las filas y no sabe liquidar un periodo: hasta que sepa, no las recibe."""
    from sports import odds, service
    from sports.prediction_log import read_log

    cfg, tg = load_sport("nba"), _league()
    tg.to_sql("team_game", sport_dbs("nba").gold, index=False, if_exists="replace")
    _players(tg, ["pts", "reb", "ast", "fg3m"], "seconds", 60).to_sql("player_game", sport_dbs("nba").gold, index=False,
                                                                       if_exists="replace")
    monkeypatch.setattr(odds, "get_sport_odds", lambda *a, **k: _odds(sport_json, "nba"))
    view = {**_view(10, 1), "status_group": 2, "injuries": []}
    out = service.export_dossier(cfg, view, client=object(), check_data=False, now=NOW)
    assert out["status"] == "ok"
    markets = out["dossier"]["json"]["markets"]
    assert sum(r["scope"] in PERIODS and r["model"] is not None for r in markets) == 16        # en el archivo sí están
    game = [r for r in markets if r["scope"] == "game" and r["model"] is not None]
    log = read_log(cfg)
    assert out["saved_predictions"] == len(game) == len(log) and set(log["scope"]) == {"game"}
    assert set(log["model_version"]) == {"nba-simple-v3"}
