"""Registro de las líneas de jugador (NBA y NHL): cada fila se guarda con su jugador, su cuota y el modelo que la hizo;
el resultado se cruza después con Gold; el registro de mercados del partido (`sports/prediction_log.py`) no cambia."""
import inspect as pyinspect
import logging
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import create_engine, inspect

from sports.config import load_sport

pytestmark = pytest.mark.usefixtures("new_writes_on")      # [store_new] encendido: aquí se prueba lo que hace

NHL, NBA = load_sport("nhl"), load_sport("nba")
START = datetime(2026, 12, 19, 0, 0, tzinfo=timezone.utc)
ENGINE, SIMPLE = "nhl-patinadores-v1/conjunto-caja", "nhl-simple-v4"


def line(player_id, family="player_sog", at=1.5, model=0.6, model_name=ENGINE, **more):
    """Una fila de «Líneas de jugador de hoy» tal como la deja el dossier."""
    return {**dict(team="Local", player_id=player_id, name=f"Jugador {player_id}", family=family, line=at, kambi_line=at,
                   proj=2.1, n=24, model=model, ci90=None if model is None else (model - 0.05, model + 0.05), fair=0.52,
                   best_odds=1.85, best_house="Rushbet", model_name=model_name, why="motivo largo: no se guarda"), **more}


def logged(*rows) -> pd.DataFrame:
    """Filas del registro ya leídas: (partido, jugador, familia, línea, lado)."""
    return pd.DataFrame([dict(game_id=g, player_id=p, family=f, line=at, side=side) for g, p, f, at, side in rows])


def nhl_gold():
    """Partido 77, equipo 1 (20 tiros del equipo): el 8 tiró 3 y marcó; al 9, que jugó, la API le calló los tiros (y como
    3 + 17 = 20 se deduce el 0); el 10 no jugó; el 11 tiene fila con 0 minutos y un 0 escrito. Partido 78: al 9 le falta el dato,
    pero la suma (20) no llega al total del equipo (25): queda sin dato."""
    team = lambda g, sog: [dict(game_id=g, team_id=1, opp_id=2, is_home=1, in_model=1, sog=sog, season_num=118,  # noqa: E731
                                start_utc="2026-12-19 00:00:00", goals_final=3, opp_goals_final=2, goals_reg=3, opp_goals_reg=2),
                           dict(game_id=g, team_id=2, opp_id=1, is_home=0, in_model=1, sog=30, season_num=118,
                                start_utc="2026-12-19 00:00:00", goals_final=2, opp_goals_final=3, goals_reg=2, opp_goals_reg=3)]
    skater = lambda g, pid, toi, sog, goals=0, assists=0: dict(  # noqa: E731
        game_id=g, team_id=1, player_id=pid, name=f"Jugador {pid}", start_utc="2026-12-19 00:00:00", toi_s=toi, is_goalie=0,
        sog=sog, goals=goals, assists=assists, points=None)
    pg = [skater(77, 8, 1100, 3, goals=1), skater(77, 9, 900, None), skater(77, 12, 1000, 17), skater(77, 11, 0, 0),
          skater(78, 8, 1100, 3), skater(78, 9, 900, None), skater(78, 12, 1000, 17)]
    return pd.DataFrame(pg), pd.DataFrame(team(77, 20) + team(78, 25))


@pytest.fixture
def store(sport_dbs):
    """Bases de NBA y NHL vacías, también sin el registro de jugadores de una prueba anterior."""
    from db import read_cache
    from sports import player_log
    from sports.odds_store import _local_engine

    for cfg in (NHL, NBA):
        with _local_engine(cfg).begin() as conn:
            conn.exec_driver_sql(f"DROP TABLE IF EXISTS {player_log.TABLE}")
    read_cache.clear()
    return sport_dbs


# ----------------------------------------------------------------------------- guardar

def test_a_row_is_saved_with_its_player_its_line_its_price_and_the_model_that_made_it(store):
    from sports import player_log

    rows = [line(8, model=0.61), line(9, "player_points_1plus", 0.5, 0.42, SIMPLE),
            line(10, model=None, discarded="muestra menor de 15 partidos")]
    now = START - timedelta(hours=3)
    assert player_log.log_rows(NHL, 77, START, rows, "última cuota guardada", now, now=now) == 2   # sin probabilidad: no se guarda
    log = player_log.read_log(NHL).set_index("player_id")
    assert list(log.index) == [8, 9] and list(log.reset_index().columns) == ["player_id"] + [c for c in player_log.COLUMNS if c != "player_id"]
    a = log.loc[8]
    assert (a["game_id"], a["family"], a["side"], a["line"], a["player_name"]) == (77, "player_sog", "over", 1.5, "Jugador 8")
    assert (a["model"], a["ci_low"], a["ci_high"]) == pytest.approx((0.61, 0.56, 0.66))
    assert (a["proj"], a["n"], a["fair"], a["best_odds"], a["best_house"]) == (2.1, 24, 0.52, 1.85, "Rushbet")
    assert a["model_name"] == ENGINE and log.loc[9, "model_name"] == SIMPLE                       # dos modelos en un partido
    assert set(log["model_version"]) == {NHL.raw["dossier"]["model_version"]} == {"nhl-simple-v4"}  # la del deporte no cambia
    assert (a["created_at"], a["start_utc"], a["odds_fetched_at"]) == ("2026-12-18T21:00:00Z", "2026-12-19T00:00:00Z",
                                                                      "2026-12-18T21:00:00Z")
    assert a["price_label"] == "última cuota guardada" and pd.isna(a["excluded"])
    assert "why" not in log.columns


def test_a_row_without_its_model_name_takes_the_sports_simple_model(store):
    from sports import player_log

    row = line(8)
    del row["model_name"]
    assert player_log.log_rows(NHL, 77, START, [row, line(9, model_name="")], "x", None, now=START - timedelta(hours=1)) == 2
    assert set(player_log.read_log(NHL)["model_name"]) == {"nhl-simple-v4"}


def test_nothing_to_save_creates_nothing(store, remote_db):
    from sports import player_log

    assert player_log.log_rows(NHL, 77, START, [line(8, model=None)], "x", None, now=START - timedelta(hours=1)) == 0
    assert player_log.log_rows(NHL, 77, START, [], "x", None) == 0
    assert inspect(remote_db).get_table_names() == [] and player_log.read_log(NHL).empty
    assert list(player_log.read_log(NHL).columns) == player_log.COLUMNS


def test_the_table_has_declared_types_and_the_sports_own_name_in_the_store(store, remote_db):
    from sports import player_log

    row = line(1, "player_points", 22.5, 0.5, "nba-jugadores-v1")
    assert player_log.log_rows(NBA, 5, START, [row], "x", None, now=START - timedelta(hours=1)) == 1
    assert inspect(remote_db).get_table_names() == ["nba_player_prediction_log"]     # el registro del partido ni se crea
    types = {c["name"]: str(c["type"]).upper() for c in inspect(remote_db).get_columns("nba_player_prediction_log")}
    assert list(types) == player_log.COLUMNS
    assert types["game_id"] == types["player_id"] == "BIGINT" and types["n"] == "INTEGER"
    assert (types["model_name"], types["family"], types["created_at"]) == ("VARCHAR(64)", "VARCHAR(40)", "VARCHAR(32)")
    assert all(types[c] in ("REAL", "DOUBLE PRECISION") for c in ("line", "model", "ci_low", "ci_high", "proj", "fair", "best_odds"))
    assert len(player_log.read_log(NBA)) == 1 and player_log.read_log(NHL).empty       # cada deporte, su tabla


# ----------------------------------------------------------------------------- qué exportación cuenta

def test_only_the_last_export_before_the_start_counts(store):
    from sports import player_log

    early, late, after = START - timedelta(hours=5), START - timedelta(hours=1), START + timedelta(minutes=10)
    player_log.log_rows(NHL, 77, START, [line(8, model=0.50), line(9, model=0.40)], "x", early, now=early)
    player_log.log_rows(NHL, 77, START, [line(8, model=0.55, model_name=SIMPLE)], "x", late, now=late)   # otro modelo después
    player_log.log_rows(NHL, 77, START, [line(8, model=0.90)], "x", after, now=after)                    # ya empezó: no cuenta
    player_log.log_rows(NHL, 78, START, [line(8, model=0.30)], "x", early, now=early)
    player_log.log_rows(NHL, 78, START, [line(8, model=0.35, fair=None, best_odds=None, best_house=None)],
                        "sin cuota guardada", None, now=late)                                           # sin cuotas: no reemplaza
    player_log.log_rows(NHL, 79, START, [line(8, model=0.20)], "x", early, now=early, excluded="datos desactualizados")
    s = player_log.scored(player_log.read_log(NHL))
    assert sorted(zip(s["game_id"], s["player_id"], s["model"], s["model_name"])) == [(77, 8, 0.55, SIMPLE), (78, 8, 0.30, ENGINE)]
    assert player_log.scored(player_log.read_log(NBA)).empty


# ----------------------------------------------------------------------------- resultado

@pytest.mark.parametrize("game, player, family, at, side, value, won", [
    (77, 8, "player_sog", 2.5, "over", 3, 1),
    (77, 8, "player_sog", 3.5, "over", 3, 0),
    (77, 8, "player_sog", 2.5, "under", 3, 0),
    (77, 8, "player_sog", 3.5, "under", 3, 1),
    (77, 8, "player_sog", 3.0, "over", 3, None),                  # igual a la línea: sin resultado
    (77, 8, "player_points_1plus", 0.5, "over", 1, 1),            # puntos = goles + asistencias
    (77, 9, "player_points_1plus", 0.5, "over", 0, 0),
    (77, 9, "player_assists_1plus", 0.5, "over", 0, 0),
    (77, 9, "player_sog", 0.5, "over", 0, 0),                     # cero deducido: la suma cuadra con el total del equipo
    (78, 9, "player_sog", 0.5, "over", None, None),               # no cuadra: sin dato, nunca 0
    (77, 10, "player_sog", 1.5, "over", None, None),              # no jugó: la casa anula
    (77, 11, "player_sog", 1.5, "over", None, None),              # 0 minutos y un 0 escrito: no jugó, no es un fallo
    (99, 8, "player_sog", 1.5, "over", None, None),               # partido que aún no está guardado
    (77, 8, "player_desconocido", 1.5, "over", None, None),       # familia sin estadística en la configuración
])
def test_the_result_comes_from_the_stored_game_with_the_dossiers_own_rules(game, player, family, at, side, value, won):
    from sports import player_log

    pg, tg = nhl_gold()
    out = player_log.settle(NHL, logged((game, player, family, at, side)), pg, tg).iloc[0]
    assert (pd.isna(out["value"]) if value is None else out["value"] == value), out["value"]
    assert (pd.isna(out["won"]) if won is None else out["won"] == won), out["won"]


def test_the_statistic_of_each_family_comes_from_each_sports_own_config():
    from sports import player_log

    pg = pd.DataFrame([dict(game_id=5, team_id=1, player_id=1, seconds=1900, pts=20, reb=7, ast=5, fg3m=2),
                       dict(game_id=5, team_id=1, player_id=2, seconds=1500, pts=10, reb=None, ast=3, fg3m=0),
                       dict(game_id=5, team_id=1, player_id=3, seconds=0, pts=0, reb=0, ast=0, fg3m=0)])
    log = logged((5, 1, "player_pra", 31.5, "over"), (5, 1, "player_pra", 32.5, "over"), (5, 2, "player_pra", 10.5, "over"),
                 (5, 2, "player_points", 9.5, "over"), (5, 1, "player_threes", 1.5, "over"), (5, 3, "player_points", 0.5, "under"))
    out = player_log.settle(NBA, log, pg, None)
    assert out["value"].tolist()[:2] == [32, 32] and out["won"].tolist()[:2] == [1, 0]     # puntos + rebotes + asistencias
    assert pd.isna(out.loc[2, "value"]) and pd.isna(out.loc[2, "won"])                     # falta un sumando: sin dato
    assert out.loc[3, ["value", "won"]].tolist() == [10, 1] and out.loc[4, ["value", "won"]].tolist() == [2, 1]
    assert pd.isna(out.loc[5, "won"])                                                      # 0 minutos: no jugó
    assert len(out) == len(log) and list(out["family"]) == list(log["family"])
    empty = player_log.settle(NBA, log, pd.DataFrame(), None)
    assert empty["won"].isna().all() and len(empty) == len(log)


def test_the_stored_log_is_settled_with_the_stored_games(store):
    from sports import player_log

    pg, tg = nhl_gold()
    pg.to_sql("player_game", store("nhl").gold, index=False, if_exists="replace")
    tg.to_sql("team_game", store("nhl").gold, index=False, if_exists="replace")
    before = START - timedelta(hours=2)
    player_log.log_rows(NHL, 77, START, [line(8, at=2.5, model=0.4), line(9, at=0.5, model=0.8, model_name=SIMPLE),
                                         line(10, model=0.5)], "x", before, now=before)
    player_log.log_rows(NHL, 500, START, [line(8, model=0.5)], "x", before, now=before)            # partido sin jugar todavía
    s = player_log.settled_log(NHL).set_index(["game_id", "player_id"])
    assert s.loc[(77, 8), ["value", "won"]].tolist() == [3, 1] and s.loc[(77, 9), ["value", "won"]].tolist() == [0, 0]
    assert pd.isna(s.loc[(77, 10), "won"]) and pd.isna(s.loc[(500, 8), "won"])
    assert player_log.settled_log(NBA).empty and {"value", "won"} <= set(player_log.settled_log(NBA).columns)


def test_two_models_inside_one_game_are_counted_apart():
    from sports import player_log

    row = lambda name, model, fair, won, game=77, pid=8, family="player_sog": dict(  # noqa: E731
        game_id=game, player_id=pid, family=family, model_name=name, model=model, fair=fair, best_odds=None if fair is None else 1.9,
        won=won)
    settled = pd.DataFrame([row(ENGINE, 0.6, 0.5, 1), row(ENGINE, 0.4, 0.5, 0, pid=9), row(ENGINE, 0.7, None, 1, game=78),
                            row(ENGINE, 0.9, 0.5, np.nan, game=78, pid=9),                # sin resultado: no cuenta
                            row(SIMPLE, 0.8, 0.6, 0, pid=10), row(SIMPLE, 0.3, 0.4, 1, pid=11, family="player_points_1plus")])
    t = player_log.by_model(settled).set_index(["model_name", "family"])
    assert list(t.index) == [(ENGINE, "player_sog"), (SIMPLE, "player_points_1plus"), (SIMPLE, "player_sog")]
    e = t.loc[(ENGINE, "player_sog")]
    assert (e["rows"], e["games"], e["players"], e["priced"]) == (3, 2, 2, 2)
    assert e["hit"] == pytest.approx(2 / 3) and e["model"] == pytest.approx((0.6 + 0.4 + 0.7) / 3)
    assert e["brier_model"] == pytest.approx((0.16 + 0.16 + 0.09) / 3)
    assert e["brier_model_priced"] == pytest.approx(0.16) and e["brier_market"] == pytest.approx(0.25)   # solo filas con cuota
    s = t.loc[(SIMPLE, "player_sog")]
    assert (s["rows"], s["priced"], s["hit"]) == (1, 1, 0) and s["brier_market"] == pytest.approx(0.36)
    assert player_log.by_model(settled.iloc[0:0]).empty


# ----------------------------------------------------------------------------- el registro del partido no cambia

def _team_rows():
    return [dict(family="moneyline", scope="game", side="home", line=None, model=0.6, fair=0.55, mix=0.575, best_odds=1.8,
                 best_house="Rushbet", n=20),
            dict(family="total", scope="regulation", side="over", line=5.5, model=0.5, fair=0.52, mix=0.51, best_odds=1.9,
                 best_house="BetPlay", n=20)]


def _snapshot(cfg, game_id, fetched):
    """Una captura guardada con un mercado del partido y uno de jugador (el cierre se saca de aquí)."""
    from sports import odds as so, odds_store

    one = lambda family, side, at, odds, who: dict(  # noqa: E731
        house="rsico", offer_id=1, family=family, scope="game", includes_ot=True, includes_so=True, side=side, line=at, odds=odds,
        fair=0.5, overround=1.05, participant=who, label_en="x", event_id=9)
    by_house = pd.DataFrame([one("moneyline", "home", None, 1.8, None), one("player_sog", "over", 1.5, 1.85, "Jugador Ocho")])
    odds_store.save_snapshot(cfg, game_id, START, so.SportOdds("ok", 9, "x", fetched, pd.DataFrame(), by_house))


def _main_log_state(cfg, monkeypatch):
    """Todo lo que la app saca del registro del partido: la prueba de 200 partidos, las filas que cuentan con su
    resultado, la evidencia por familia y los cierres que guardaría la liquidación."""
    from core import settle
    from sports import prediction_log, reference_odds

    monkeypatch.setattr(reference_odds, "fetch", lambda *a, **k: pd.DataFrame(columns=reference_odds.COLUMNS))
    closing = create_engine("sqlite://")
    saved = settle.closing_us(cfg, None, now=START + timedelta(hours=6), engine=closing)
    closings = pd.read_sql("SELECT sport, match_id, market_key, house, odd FROM closing_price ORDER BY market_key", closing)
    scored = prediction_log.scored_log(prediction_log.read_log(cfg, settle=True))
    return prediction_log.progress(cfg), scored, prediction_log.evidence_rows(cfg), saved, closings


def test_player_rows_of_two_models_leave_the_games_own_log_as_it_was(store, monkeypatch):
    from sports import player_log, prediction_log

    _, tg = nhl_gold()
    tg.to_sql("team_game", store("nhl").gold, index=False, if_exists="replace")
    early, late = START - timedelta(hours=5), START - timedelta(hours=1)
    for when in (early, late):
        prediction_log.log_predictions(NHL, 77, START, _team_rows(), "x", when, now=when)
        _snapshot(NHL, 77, when)
    before = _main_log_state(NHL, monkeypatch)
    assert before[0]["games_logged"] == before[0]["games_settled"] == 1 and len(before[1]) == 2 and len(before[2]) == 2
    assert before[3] == 2 and [k.split(".")[0] for k in before[4]["market_key"]] == ["moneyline", "player_sog"]

    for when in (early, late):
        assert player_log.log_rows(NHL, 77, START, [line(8), line(9), line(10, model_name=SIMPLE)], "x", when, now=when) == 3
    assert len(player_log.read_log(NHL)) == 6
    after = _main_log_state(NHL, monkeypatch)
    assert after[0] == before[0] and after[3] == before[3]
    for a, b in zip(after, before):
        if isinstance(a, pd.DataFrame):
            pd.testing.assert_frame_equal(a, b)
    assert set(prediction_log.read_log(NHL)["family"]) == {"moneyline", "total"}                # ninguna fila de jugador allí


# ----------------------------------------------------------------------------- la exportación

@pytest.fixture(scope="module")
def league():
    from tests import nhl_gold_league as L

    tg, pg = L.gold_league()
    plist, _ = L.today(NHL, tg, pg[pg["team_id"].isin([L.HOME, L.AWAY])].reset_index(drop=True))
    view = L.view(tg)
    return dict(tg=tg, pg=pg, view=view, lines=L.house_lines(plist).markets,
                now=(pd.Timestamp(view["start_utc"]) - pd.Timedelta(hours=3)).to_pydatetime())


def _export(league, store, monkeypatch):
    from sports import odds as so, service

    gold = store("nhl").gold
    league["tg"].to_sql("team_game", gold, index=False, if_exists="replace")
    league["pg"].to_sql("player_game", gold, index=False, if_exists="replace")
    monkeypatch.setattr(so, "get_sport_odds",
                        lambda *a, **k: so.SportOdds("ok", 1, "x", league["now"], league["lines"].copy(), pd.DataFrame()))
    out = service.export_dossier(NHL, {**league["view"], "status_group": 2}, client=object(), check_data=False, now=league["now"])
    assert out["status"] == "ok"
    return out


def test_the_export_saves_every_priced_player_line_with_the_model_named_in_the_dossier(league, store, remote_db, monkeypatch):
    from sports import player_log, prediction_log

    out = _export(league, store, monkeypatch)
    props = [r for r in out["dossier"]["json"]["props"] if r["model"] is not None]
    assert len(props) >= 30 and out["saved_player_predictions"] == len(props)
    log = player_log.read_log(NHL)
    assert "nhl_player_prediction_log" in inspect(remote_db).get_table_names()
    key = lambda r: (int(r["player_id"]), r["family"], float(r["line"]))  # noqa: E731
    saved = {key(r): r for r in log.to_dict("records")}
    assert set(saved) == {key(r) for r in props} and len(saved) == len(log)
    for r in props:
        s = saved[key(r)]
        assert s["model"] == pytest.approx(r["model"]) and s["model_name"] == r["model_name"] and s["n"] == r["n"]
        assert (s["ci_low"], s["ci_high"]) == pytest.approx(tuple(r["ci90"])) and s["best_odds"] == r["best_odds"]
    assert set(log["game_id"]) == {int(league["view"]["game_id"])} and log["excluded"].isna().all()
    assert set(log["model_version"]) == {"nhl-simple-v4"} == {out["dossier"]["json"]["meta"]["model_version"]}
    assert out["saved_predictions"] == 0 and prediction_log.read_log(NHL).empty          # esta casa de mentira no trae mercados del partido
    assert out["progress"]["games_logged"] == 0                                           # la prueba de 200 partidos no los cuenta


def test_the_export_survives_a_player_log_that_cannot_be_written(league, store, remote_db, monkeypatch, caplog):
    from sports import player_log

    def broken(*a, **k):
        raise RuntimeError('connection to server at "ep-abc-123.us-east-2.aws.neon.tech" failed for user "user_x"')

    monkeypatch.setattr(player_log, "log_rows", broken)
    with caplog.at_level(logging.WARNING):
        out = _export(league, store, monkeypatch)
    assert out["saved_player_predictions"] == 0 and len(out["dossier"]["json"]["props"]) >= 30
    assert "RuntimeError" in caplog.text and not any(leak in caplog.text for leak in ("ep-abc-123", "neon.tech", "user_x"))


def test_an_export_that_does_not_count_for_the_test_is_marked_in_both_logs(league, store, remote_db, monkeypatch):
    from sports import player_log, service

    monkeypatch.setattr(service, "_sample_reasons", lambda *a, **k: ["faltan partidos del local"])
    out = _export(league, store, monkeypatch)
    log = player_log.read_log(NHL)
    assert out["saved_player_predictions"] == len(log) > 0 and set(log["excluded"]) == {"muestra incompleta"}
    assert player_log.scored(log).empty


def test_the_export_does_not_feed_the_evidence_per_family_from_the_player_log():
    """Decisión de esta ronda: la evidencia por familia (`core/mixing.py`) sigue saliendo solo del registro del partido."""
    from core import mixing
    from sports import player_log, service

    source = pyinspect.getsource(service)
    assert "player_log.log_safe(" in source and "player_log.evidence_rows" not in source
    settled = pd.DataFrame([dict(game_id=g, start_utc="2026-12-19T00:00:00Z", family="player_sog", side="over", model=0.6,
                                 fair=fair, best_odds=odds, won=won)
                            for g, fair, odds, won in [(1, 0.5, 1.9, 1), (2, 0.5, 1.9, 0), (3, None, None, 1), (4, 0.5, 1.9, np.nan)]])
    rows = player_log.evidence_rows(NHL, settled)                     # el formato está listo para cuando se quiera conectar
    assert list(rows.columns) == mixing.ROW_COLUMNS and set(rows["family"]) == {"jugadores"}
    assert list(rows["match_id"]) == [1, 2] and list(rows["y"]) == [1, 0]
    w = mixing.weights("nhl", "2026-12-25", rows, history=pd.DataFrame(columns=mixing.SUM_COLUMNS))
    assert w["jugadores"].n == 2 and not w["jugadores"].estimated


# ----------------------------------------------------------------------------- copia del historial

def test_the_history_copy_keeps_every_player_of_a_line(store, remote_db, tmp_path):
    from sports import player_log
    from tools.merge_history import KEYS, merge_table

    now = START - timedelta(hours=1)
    player_log.log_rows(NHL, 77, START, [line(8), line(9), line(9, at=2.5)], "x", now, now=now)   # dos jugadores en «1,5»
    copy = create_engine(f"sqlite:///{(tmp_path / 'copia.db').as_posix()}")
    assert {"nhl_player_prediction_log", "nba_player_prediction_log"} <= set(KEYS)
    assert merge_table(remote_db, copy, "nhl_player_prediction_log") == {"source": 3, "added": 3, "settled": 0}
    assert merge_table(remote_db, copy, "nhl_player_prediction_log")["added"] == 0              # repetir no duplica
    assert sorted(pd.read_sql("SELECT player_id FROM nhl_player_prediction_log", copy)["player_id"]) == [8, 9, 9]
    assert merge_table(remote_db, copy, "nba_player_prediction_log") is None                    # sin tabla en el origen


def test_nothing_in_the_module_belongs_to_one_sport():
    from sports import player_log

    source = pyinspect.getsource(player_log).lower()
    assert not any(word in source for word in ("hockey", "skater", "patinador", "goalie", "sog", "cfg.key ==", "rebote"))
