"""NBA/NHL: una familia cuyo cálculo cambió sin cambiar la versión del modelo empieza su registro de cero.

El hándicap de NHL pasó a usar los márgenes corregidos y la versión del deporte no se movió (sigue contando los 200
partidos de ganador y total). Lo que la app registró del hándicap con el cálculo anterior deja de contar para su peso w
y para su filtro de familia; ganador y total conservan todo.
"""
import dataclasses
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

CUT = "2026-12-24T12:00:00+00:00"
BEFORE = datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc)
AFTER = datetime(2026, 12, 27, 15, 0, tzinfo=timezone.utc)


def _cfg(evidence_from, sport="nhl"):
    from sports.config import load_sport

    cfg = load_sport(sport)
    dossier = {k: v for k, v in cfg.raw["dossier"].items() if k != "evidence_from"}
    if evidence_from is not None:
        dossier["evidence_from"] = evidence_from
    return dataclasses.replace(cfg, raw={**cfg.raw, "dossier": dossier})


def _rows(model_spread=0.30):
    row = dict(fair=0.5, mix=0.5, best_odds=1.9, best_house="Rushbet", n=30)
    return [dict(row, family="moneyline", scope="game", side="home", line=None, model=0.60),
            dict(row, family="total", scope="regulation", side="over", line=5.5, model=0.55),
            dict(row, family="spread", scope="game", side="home", line=-1.5, model=model_spread),
            dict(row, family="spread", scope="game", side="away", line=1.5, model=1 - model_spread)]


def _export(cfg, game_id, made, start=None, **kw):
    from sports.prediction_log import log_predictions

    start = start or made + timedelta(hours=6)
    assert log_predictions(cfg, game_id, start, _rows(**kw), "última cuota guardada", made, now=made) == 4
    return start


def _results(sport_dbs, starts: dict, home_goals=4, away_goals=3):
    """Todos acaban 4-3 en 60 minutos: gana el local por uno (su −1,5 pierde) y el total supera 5,5."""
    rows = [dict(game_id=g, team_id=1, opp_id=2, is_home=1, in_model=1, goals_final=home_goals, opp_goals_final=away_goals,
                 goals_reg=home_goals, opp_goals_reg=away_goals, start_utc=pd.Timestamp(s).tz_convert(None), season_num=118)
            for g, s in starts.items()]
    pd.DataFrame(rows).to_sql("team_game", sport_dbs("nhl").gold, index=False, if_exists="replace")


def _families(cfg):
    from sports.prediction_log import evidence_rows

    rows = evidence_rows(cfg)
    return {f: sorted(int(g) for g in d["match_id"]) for f, d in rows.groupby("family")}


def test_earlier_handicap_rows_stop_counting_and_winner_and_total_keep_theirs(sport_dbs):
    cfg, plain = _cfg({"hándicap": CUT}), _cfg(None)
    starts = {1: _export(cfg, 1, BEFORE), 2: _export(cfg, 2, AFTER)}
    starts[3] = _export(cfg, 3, BEFORE, start=AFTER + timedelta(hours=8))            # exportado antes y otra vez después:
    _export(cfg, 3, AFTER, start=starts[3])                                          # cuenta la exportación nueva
    _results(sport_dbs, starts)
    assert _families(plain) == {"ganador": [1, 2, 3], "hándicap": [1, 2, 3], "total": [1, 2, 3]}
    assert _families(cfg) == {"ganador": [1, 2, 3], "hándicap": [2, 3], "total": [1, 2, 3]}


def test_the_cut_is_the_moment_of_the_export_in_utc(sport_dbs):
    """Cuenta lo exportado desde ese instante, justo incluido; una fecha sin zona se lee como UTC."""
    edge = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    starts = {}
    for game, made in ((1, edge - timedelta(seconds=1)), (2, edge), (3, edge + timedelta(seconds=1))):
        starts[game] = _export(_cfg(None), game, made)
    _results(sport_dbs, starts)
    for written in (CUT, "2026-12-24 12:00:00", "2026-12-24T07:00:00-05:00"):
        assert _families(_cfg({"hándicap": written}))["hándicap"] == [2, 3]
    assert _families(_cfg({"total": CUT})) == {"ganador": [1, 2, 3], "hándicap": [1, 2, 3], "total": [2, 3]}


def test_the_weight_and_the_family_gate_of_the_handicap_forget_the_old_calculation(sport_dbs):
    """Prueba histórica: la mezcla supera al mercado en el hándicap (300 selecciones, 100 partidos). Registro
    viejo: 15 partidos donde el cálculo anterior falló mucho. Si contara, la familia dejaría de superar al mercado."""
    from core import mixing
    from sports.prediction_log import evidence_rows

    cfg, plain = _cfg({"hándicap": CUT}), _cfg(None)
    starts = {g: _export(cfg, g, BEFORE + timedelta(minutes=g), model_spread=0.99) for g in range(100, 115)}
    _results(sport_dbs, starts)                                                      # el −1,5 del local pierde en todos
    # 100 partidos en 50 días, una fila por partido: `core.validation.gate` compara partidos, no sumas de un solo día
    history = pd.DataFrame([dict(sport="nhl", family=f, day=f"2026-{10 + i // 50}-{1 + i // 2 % 25:02d}", source="prueba histórica bwin",
                                 match_id=9000 + i, n=3, matches=1, sxy=0.015 + 0.002 * (i % 3 - 1), sxx=0.03, se_model=0.58, se_market=0.60)
                            for f in ("hándicap", "ganador", "total") for i in range(100)])
    day = "2027-01-15"
    alone = mixing.weights("nhl", day, live=None, history=history)
    old, new = (mixing.weights("nhl", day, live=evidence_rows(c), history=history) for c in (plain, cfg))
    assert alone["hándicap"].beats_market and alone["hándicap"].estimated
    # sin el corte, las 15 filas viejas cuentan: la familia pierde el filtro y su peso cae
    assert old["hándicap"].n == 315 and not old["hándicap"].beats_market and old["hándicap"].w < alone["hándicap"].w
    # con el corte, el hándicap queda como si la app no hubiera registrado nada todavía
    assert new["hándicap"] == alone["hándicap"] and new["hándicap"].n == 300 and new["hándicap"].beats_market
    # ganador y total cuentan sus 15 partidos del registro con corte y sin él
    for family in ("ganador", "total"):
        assert new[family] == old[family] and new[family].n == 315 and new[family].matches == 115
        assert new[family] != alone[family]


def test_a_sport_without_the_key_counts_everything(sport_dbs):
    from sports.prediction_log import evidence_rows

    nba = _cfg(None, "nba")
    assert "evidence_from" not in nba.raw["dossier"]
    start = _export(nba, 5, BEFORE)
    pd.DataFrame([dict(game_id=5, team_id=1, opp_id=2, is_home=1, in_model=1, pts=110, opp_pts=100, pts_reg=110, opp_pts_reg=100,
                       start_utc=pd.Timestamp(start).tz_convert(None), season_num=87)]
                 ).to_sql("team_game", sport_dbs("nba").gold, index=False, if_exists="replace")
    assert sorted(evidence_rows(nba)["family"]) == ["ganador", "hándicap", "total"]


def test_a_date_that_cannot_be_read_stops_instead_of_counting_old_rows(sport_dbs):
    from sports.prediction_log import evidence_rows

    cfg = _cfg({"hándicap": "cuando se publique"})
    _results(sport_dbs, {1: _export(cfg, 1, BEFORE)})
    with pytest.raises(ValueError):
        evidence_rows(cfg)


def test_the_nhl_config_restarts_only_the_handicap_and_keeps_its_version():
    from sports.config import load_sport

    d = load_sport("nhl").raw["dossier"]
    assert set(d["evidence_from"]) == {"hándicap"}
    at = pd.Timestamp(d["evidence_from"]["hándicap"])
    assert at.tzinfo is not None and at >= pd.Timestamp("2026-12-23", tz="UTC")
    assert "handicap_margins" in d                                # el motivo del corte: el hándicap con márgenes corregidos
    assert "evidence_from" not in load_sport("nba").raw["dossier"]
