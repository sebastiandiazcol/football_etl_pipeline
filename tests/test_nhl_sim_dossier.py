"""NHL: los goles por periodo de la simulación en el dossier, solo como información. El partido entero no se mueve."""
import dataclasses

import pandas as pd
import pytest

from sports.config import load_sport
from sports.hockey import sim_markets as SM
from tests.test_sports_compare import nhl_synthetic
from tests.test_sports_dossier import NOW, _odds, _players, _view

PERIODS = ("p1", "p2", "p3")


def _league() -> pd.DataFrame:
    """Liga inventada con los goles de cada periodo (el resto de dividir entre 3 cae en el tercero)."""
    tg = nhl_synthetic(days=70)
    tg = tg.assign(start_utc=pd.to_datetime(tg.start_utc) + pd.Timedelta(days=30))
    for own, rival in (("goals_reg", ""), ("opp_goals_reg", "opp_")):
        tg[f"{rival}p1"] = tg[f"{rival}p2"] = tg[own] // 3
        tg[f"{rival}p3"] = tg[own] - 2 * (tg[own] // 3)
    return tg


def _dossier(sport_json, on=True, league=None) -> dict:
    from sports.dossier import build_dossier

    cfg, tg = load_sport("nhl"), _league() if league is None else league
    cfg = dataclasses.replace(cfg, raw={**cfg.raw, "dossier": {**cfg.raw["dossier"], "joint_simulation": on}})
    return build_dossier(cfg, _view(10, 1), tg, _players(tg, ["goals", "assists", "points", "sog"], "toi_s", 60),
                         _odds(sport_json, "nhl"), now=NOW)


@pytest.fixture()
def pair(sport_json):
    return _dossier(sport_json, on=False), _dossier(sport_json)


def test_the_switch_is_on_and_period_rows_get_a_probability(pair):
    assert load_sport("nhl").raw["dossier"]["joint_simulation"] is True
    off, on = ([r for r in d["json"]["markets"] if r["scope"] in PERIODS] for d in pair)
    assert len(off) == len(on) > 0 and all(r["model"] is None for r in off)
    assert all(0 < r["model"] < 1 and r["ci90"][0] <= r["model"] <= r["ci90"][1] and r["model_name"] == SM.MODEL for r in on)


def test_nothing_of_the_full_game_or_the_players_moves(pair):
    off, on = (d["json"] for d in pair)
    whole = lambda rows: [r for r in rows if r.get("scope") not in PERIODS]  # noqa: E731
    assert whole(on["markets"]) == whole(off["markets"]) and whole(on["selections"]) == whole(off["selections"])
    assert on["projection"] == off["projection"] and on["props"] == off["props"] and on["scenarios"] == off["scenarios"]


def test_period_rows_are_information_only_and_count_their_own_period(pair):
    from sports.dossier import PERIOD_REASON

    rows = [s for s in pair[1]["json"]["selections"] if s["scope"] in PERIODS]
    assert rows and all(s["info_only"] and s["column"] is None and PERIOD_REASON in s["failed_fun"] for s in rows)
    assert all("333 partidos" in s["note"] for s in rows)
    assert all(s["calc"] == "periodo" and "simulaciones" in s["calc_name"] and "puntos" not in s["calc_name"] for s in rows)
    assert all(s["n_total"] > 30 for s in rows)


def test_the_text_adds_one_block_and_changes_nothing_else(pair):
    off, on = (d["md"] for d in pair)
    head, end = "### Goles por periodo (simulación del partido) · EN PRUEBA, solo información", "## 8. Últimos 10 partidos"
    assert on.count(head) == 1 and "Goles por periodo" not in off
    assert on.replace(on[on.index(head):on.index(end)], "") == off


def test_without_period_goals_the_dossier_says_why(sport_json):
    d = _dossier(sport_json, league=_league().drop(columns=[f"{o}{p}" for o in ("", "opp_") for p in PERIODS]))
    assert "Goles por periodo: sin probabilidad: faltan los goles por periodo de la liga" in d["md"]
    assert d["json"]["period_markets"]["status"] == "sin_datos" and d["json"]["period_markets"]["scopes"] == {}


def test_a_failure_of_the_simulation_does_not_stop_the_dossier(sport_json, monkeypatch):
    monkeypatch.setattr(SM.game_sim, "simulate", lambda *a, **k: 1 / 0)
    assert "sin probabilidad: el cálculo falló (ZeroDivisionError)" in _dossier(sport_json)["md"]


def test_the_block_is_short_and_shows_both_sides_of_each_line(pair):
    d = pair[1]
    part = d["md"][d["md"].index("### Goles por periodo"):d["md"].index("## 8. Últimos 10 partidos")]
    assert len(part.encode("utf-8")) < 3400
    row = next(r for r in d["json"]["selections"] if r["scope"] == "p1" and r["family"] == "total" and r["side"] == "over")
    lo, hi = (100 * x for x in row["ci90"])
    assert f"Más {row['line']:g}: {100 * row['model']:.1f} ({lo:.0f}–{hi:.0f}) · {100 * row['fair']:.1f} · {row['odds']:.2f} / Menos" in part
    assert "20.000 simulaciones" in part and "liga, y los goles" in part


def test_if_it_does_not_fit_the_periods_leave_before_any_player(sport_json, pair):
    from sports.dossier import build_dossier

    size = lambda d: len(d["md"].encode("utf-8"))  # noqa: E731
    cfg, tg = load_sport("nhl"), _league()
    limit = size(pair[1]) - 1
    cfg = dataclasses.replace(cfg, raw={**cfg.raw, "dossier": {**cfg.raw["dossier"], "max_bytes": limit}})
    d = build_dossier(cfg, _view(10, 1), tg, _players(tg, ["goals", "assists", "points", "sog"], "toi_s", 60), _odds(sport_json, "nhl"), now=NOW)
    assert size(d) <= limit and "Recortado para no pasar" not in d["md"] and "No cabe en este resumen" in d["md"]
    assert d["json"]["period_markets"] == pair[1]["json"]["period_markets"]
