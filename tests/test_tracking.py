import numpy as np
import pandas as pd
import pytest
from sqlalchemy import text

from analysis import tracking as T
from tests.test_value import _markets, _odds


def _home_row(**over):
    row = {"goals_for": 2, "goals_against": 1, "goals_ht_for": 1, "goals_ht_against": 0,
           "goals_2h_for": 1, "goals_2h_against": 1, "corners_for": 6, "corners_against": 3,
           "yellow_cards_for": 2, "yellow_cards_against": 3, "red_cards_for": 0, "red_cards_against": 0,
           "stats_missing": 0, "stats_missing_ht": 0, "stats_missing_2h": 0}
    row.update(over)
    return pd.Series(row)


@pytest.mark.parametrize("key,expected", [
    ("ft.1x2.1", 1), ("ft.1x2.X", 0), ("ft.ou.2.5.over", 1), ("ft.ou.3.5.over", 0), ("ft.ou.3.5.under", 1),
    ("ft.btts.yes", 1), ("ht.1x2.1", 1), ("2h.ou.0.5.over", 1), ("ft.ah.-1.home", None), ("ft.ah.-0.5.home", 1),
    ("ft.ah.-1.5.home", 0), ("ft.ah.-1.5.away", 1), ("ft.h3w.-1.X", 1), ("ft.h3w.-1.1", 0),
    ("count.corners_total.8.5.over", 1), ("count.corners_1x2.1", 1), ("count.cards_home.2.5.under", 1),
    ("count.cards_home.1.5.under", 0), ("count.corners_away.3.5.under", 1), ("htft.ht_ft.1/1", 1),
    ("htft.ht_ft.X/1", 0), ("ft.dnb.1", 1), ("ft.dc.X2", 0), ("ft.home_totals.1.5.over", 1),
    ("ft.clean_sheet.away", 0), ("ft.win_to_nil.home", 0), ("count.red_card.yes", 0), ("count.red_card.no", 1),
    ("htft.goal_both_halves.yes", 1), ("htft.goal_both_halves.no", 0), ("htft.both_halves.home", 0),
    ("player.goal.messi.1", None), ("ft.unknown.x", None),
])
def test_outcome_each_family(key, expected):
    assert T.outcome(key, _home_row()) == expected


def test_outcome_missing_stats_is_none():
    row = _home_row(stats_missing=1, stats_missing_ht=1)
    assert T.outcome("count.corners_total.8.5.over", row) is None
    assert T.outcome("count.corners_total_ht.4.5.over", row) is None
    assert T.outcome("count.corners_total_2h.4.5.over", row) is None  # columna ausente
    assert T.outcome("count.corners_total.8.5.over", _home_row(corners_for=np.nan)) is None
    assert T.outcome("ht.1x2.1", _home_row(goals_ht_for=None)) is None
    assert T.outcome("ft.1x2.1", row) == 1  # los goles no dependen de stats_missing


def _mk(match_id=10):
    markets = _markets([{"market_key": "ft.1x2.1", "prob": .6, "p05": .5, "p95": .7, "ranked": True},
                        {"market_key": "ft.1x2.X", "prob": .2, "ranked": False},
                        {"market_key": "ft.btts.yes", "prob": .5, "ranked": False}])
    value = pd.DataFrame({"market_key": ["ft.btts.yes"], "odd": [1.9], "house": ["Rushbet"],
                          "fair_market": [.5], "flag": ["Sin valor"]})
    return markets, value


def _count(table="prediction_log"):
    from db.database import engine_gold
    with engine_gold.connect() as c:
        return c.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()


def test_log_only_scheduled_with_match_id(fresh_dbs):
    markets, value = _mk()
    assert T.log_predictions(10, "2026-12-20", "A", "B", markets, value, False) == 0
    assert T.log_predictions(None, "2026-12-20", "A", "B", markets, value, True) == 0
    assert _count() == 0
    assert T.log_predictions(10, "2026-12-20", "A", "B", markets, value, True) == 2  # rankeado + con cuota
    log = T.load_log().set_index("market_key")
    assert set(log.index) == {"ft.1x2.1", "ft.btts.yes"}
    assert log.loc["ft.btts.yes", "odd"] == 1.9 and log.loc["ft.btts.yes", "flag"] == "Sin valor"
    assert pd.isna(log.loc["ft.1x2.1", "odd"]) and pd.isna(log.loc["ft.1x2.1", "outcome"])


def test_relog_replaces(fresh_dbs):
    markets, value = _mk()
    T.log_predictions(10, "2026-12-20", "A", "B", markets, value, True)
    markets2 = markets.copy()
    markets2.loc[markets2.market_key == "ft.1x2.1", "prob"] = 0.65
    markets2 = markets2[markets2.market_key != "ft.btts.yes"]
    T.log_predictions(10, "2026-12-20", "A", "B", markets2, value.assign(market_key="ft.1x2.1"), True)
    log = T.load_log()
    assert list(log["market_key"]) == ["ft.1x2.1"] and log["prob"].iloc[0] == 0.65


def test_settle_pending_sets_outcome(fresh_dbs):
    markets, value = _mk()
    T.log_predictions(10, "2026-12-20", "A", "B", markets, value, True)
    T.log_predictions(11, "2026-12-21", "C", "D", markets, value, True)
    assert T.settle_pending() == 0
    with fresh_dbs.engine_gold.begin() as c:
        c.execute(text("INSERT INTO fact_team_match (match_id, team_id, opponent_id, is_home, goals_for, goals_against, "
                       "goals_ht_for, goals_ht_against, goals_2h_for, goals_2h_against) "
                       "VALUES (10, 1, 2, 1, 2, 1, 1, 0, 1, 1)"))
        c.execute(text("INSERT INTO fact_team_match (match_id, team_id, opponent_id, is_home, goals_for, goals_against) "
                       "VALUES (10, 2, 1, 0, 1, 2)"))
    assert T.settle_pending() == 2
    log = T.load_log().set_index(["match_id", "market_key"])
    assert log.loc[(10, "ft.1x2.1"), "outcome"] == 1 and log.loc[(10, "ft.btts.yes"), "outcome"] == 1
    assert log.loc[(10, "ft.1x2.1"), "settled_at"]
    assert pd.isna(log.loc[(11, "ft.1x2.1"), "outcome"])
    assert T.settle_pending() == 0


def test_settle_skips_unplayed_home_row(fresh_dbs):
    markets, value = _mk()
    T.log_predictions(12, "2026-12-22", "E", "F", markets, value, True)
    with fresh_dbs.engine_gold.begin() as c:
        c.execute(text("INSERT INTO fact_team_match (match_id, team_id, opponent_id, is_home, goals_for, goals_against) "
                       "VALUES (12, 1, 2, 1, NULL, NULL)"))
    assert T.settle_pending() == 0
    assert T.load_log()["settled_at"].isna().all()


def test_odds_movement(fresh_dbs):
    first = _odds([{"market_key": "ft.1x2.1", "odd": 2.0}, {"market_key": None, "odd": 5.0, "mapped": False}])
    assert T.log_odds_snapshot(10, first) == 1
    assert T.log_odds_snapshot(10, first) == 0  # misma cuota que la última: no se repite
    assert T.log_odds_snapshot(None, first) == 0
    assert T.log_odds_snapshot(10, None) == 0
    T.log_odds_snapshot(10, _odds([{"market_key": "ft.1x2.1", "odd": 2.2}]))
    assert _count("odds_snapshot") == 2
    mv = T.odds_movement(10)
    assert list(mv.columns) == ["market_key", "house", "first_odd", "last_odd", "change_pct"]
    r = mv.iloc[0]
    assert r["first_odd"] == 2.0 and r["last_odd"] == 2.2 and abs(r["change_pct"] - 10.0) < 1e-9
    assert T.odds_movement(99).empty


def test_calibration_synthetic():
    log = pd.DataFrame({"prob": [0.7] * 100, "outcome": [1] * 70 + [0] * 30, "family": "resultado",
                        "odd": 2.0, "flag": "Valor posible"})
    cal = T.calibration(log)
    assert cal["n"] == 100 and abs(cal["brier"] - 0.21) < 1e-9
    b = cal["bins"]
    assert len(b) == 1 and abs(b.iloc[0]["observed"] - 0.7) < 1e-9 and abs(b.iloc[0]["expected"] - 0.7) < 1e-9
    assert b.iloc[0]["bin_low"] == pytest.approx(0.6) and b.iloc[0]["bin_high"] == pytest.approx(0.8)
    assert cal["log_loss"] == pytest.approx(-(0.7 * np.log(0.7) + 0.3 * np.log(0.3)))
    fam = cal["by_family"].iloc[0]
    assert fam["n"] == 100 and fam["hit_rate"] == pytest.approx(0.7) and fam["roi"] == pytest.approx(0.4)
    assert cal["by_flag"].iloc[0]["flag"] == "Valor posible"


def test_calibration_empty_and_unsettled():
    cal = T.calibration(pd.DataFrame(columns=["prob", "outcome", "family", "odd", "flag"]))
    assert cal["n"] == 0 and cal["brier"] is None and cal["log_loss"] is None and cal["bins"].empty
    cal = T.calibration(pd.DataFrame({"prob": [0.5], "outcome": [np.nan], "family": ["x"], "odd": [2.0], "flag": [None]}))
    assert cal["n"] == 0


def test_import_export_roundtrip(fresh_dbs, tmp_path):
    markets, value = _mk()
    T.log_predictions(10, "2026-12-20", "A", "B", markets, value, True)
    log = T.load_log()
    path = tmp_path / "log.csv"
    log.to_csv(path, index=False)
    with fresh_dbs.engine_gold.begin() as c:
        c.execute(text("DELETE FROM prediction_log"))
    assert T.import_log(pd.read_csv(path)) == 2
    back = T.load_log()
    pd.testing.assert_frame_equal(back.sort_values("market_key").reset_index(drop=True),
                                  log.sort_values("market_key").reset_index(drop=True), check_dtype=False)
    assert T.import_log(pd.read_csv(path)) == 2 and _count() == 2  # idempotente


# ----------------------------------------------------------------------------- I-5: un lado por mercado

def _side_markets():
    return _markets([
        {"market_key": "ft.ou.2.5.over", "prob": .58, "ranked": True},
        {"market_key": "ft.ou.2.5.under", "prob": .42, "ranked": True},
        {"market_key": "ft.ou.3.5.over", "prob": .35, "ranked": True},
        {"market_key": "ft.ou.3.5.under", "prob": .65, "ranked": True},
        {"market_key": "ft.ah.-0.5.home", "prob": .45, "ranked": True},
        {"market_key": "ft.ah.-0.5.away", "prob": .55, "ranked": True},
        {"market_key": "ft.1x2.1", "prob": .45, "ranked": True},
        {"market_key": "ft.1x2.X", "prob": .30, "ranked": True},
        {"market_key": "ft.1x2.2", "prob": .25, "ranked": True},
        {"market_key": "count.corners_1x2.1", "prob": .5, "ranked": True},
        {"market_key": "count.corners_1x2.X", "prob": .1, "ranked": True},
        {"market_key": "count.corners_1x2.2", "prob": .4, "ranked": True},
        {"market_key": "htft.ht_ft.1/1", "prob": .25, "ranked": False},
        {"market_key": "htft.ht_ft.X/X", "prob": .15, "ranked": False},
        {"market_key": "htft.goal_both_halves.yes", "prob": .6, "ranked": False},
        {"market_key": "htft.goal_both_halves.no", "prob": .4, "ranked": False},
        {"market_key": "ft.btts.yes", "prob": .5, "ranked": False},  # sin rankear y sin cuota: no se registra
    ])


def _side_value():
    rows = [("ft.ou.2.5.under", "Valor posible"), ("ft.1x2.2", "Valor firme"), ("ft.ah.-0.5.home", "Sin valor"),
            ("htft.ht_ft.1/1", "Sin intervalo"), ("htft.ht_ft.X/X", "Sin valor"),
            ("htft.goal_both_halves.no", "Sin valor")]
    return pd.DataFrame({"market_key": [k for k, _ in rows], "odd": 2.0, "house": "Rushbet", "fair_market": .4,
                         "flag": [f for _, f in rows]})


def test_select_log_rows_one_side_per_market():
    keys = set(T.select_log_rows(_side_markets(), _side_value())["market_key"])
    assert keys == {
        "ft.ou.2.5.under",          # el lado con valor manda sobre el más probable
        "ft.ou.3.5.under",          # lado con prob >= 0.5
        "ft.ah.-0.5.away",          # el lado con cuota no tiene valor: se registra el más probable
        "ft.1x2.1", "ft.1x2.2",     # 1X2: el más probable y el que tiene valor
        "count.corners_1x2.1",
        "htft.ht_ft.1/1",           # 9 salidas, una sola fila (la más probable)
        "htft.goal_both_halves.yes",
    }


def test_select_log_rows_keeps_the_side_the_calculation_points_at_when_the_family_has_not_passed():
    """«Sin prueba» = el cálculo da valor pero la familia no ha pasado la prueba: se registra el mismo lado que antes,
    para poder medir después qué devolvieron esas filas."""
    unproven = _side_value().replace({"flag": {"Valor posible": "Sin prueba", "Valor firme": "Sin prueba"}})
    assert set(T.select_log_rows(_side_markets(), unproven)["market_key"]) == set(T.select_log_rows(_side_markets(), _side_value())["market_key"])


def test_log_predictions_logs_one_side(fresh_dbs):
    n = T.log_predictions(20, "2026-12-20", "A", "B", _side_markets(), _side_value(), True)
    log = T.load_log()
    assert n == len(log) == 8
    assert log.set_index("market_key").loc["ft.ou.2.5.under", "flag"] == "Valor posible"


def test_calibration_reports_matches():
    log = pd.DataFrame({"match_id": [1, 1, 2, 3], "prob": [.6, .7, .55, .8], "outcome": [1, 0, 1, np.nan],
                        "family": "goles", "odd": np.nan, "flag": None})
    cal = T.calibration(log)
    assert cal["n"] == 3 and cal["n_matches"] == 2
    assert T.calibration(pd.DataFrame(columns=["prob", "outcome"]))["n_matches"] == 0


def test_calibration_flags_in_flag_order():
    from analysis import value as V

    log = pd.DataFrame({"match_id": [1, 2, 3, 4], "prob": .6, "outcome": [1, 0, 1, 0], "family": "goles", "odd": 2.0,
                        "flag": ["Sin valor", "Valor posible", None, "Sin intervalo"]})
    flags = list(T.calibration(log)["by_flag"]["flag"])
    assert flags == ["Valor posible", "Sin intervalo", "Sin valor", "Sin cuota"]
    assert T.FLAG_ORDER[:-1] == V.FLAGS


# ----------------------------------------------------------------------------- punto 24: Brier por familia, cierre, jugadores
def test_calibration_by_family_brier_vs_market():
    log = pd.DataFrame({
        "match_id": [1, 1, 2, 2], "market_key": ["a", "b", "c", "d"], "family": ["goles", "goles", "goles", "corners"],
        "prob": [0.8, 0.6, 0.7, 0.5], "fair_market": [0.9, 0.5, None, None], "odd": [1.2, 1.9, None, None],
        "flag": ["Sin valor"] * 4, "outcome": [1, 0, 1, 1]})
    fam = T.calibration(log)["by_family"].set_index("family")
    g = fam.loc["goles"]
    assert g["n"] == 3 and abs(g["gap"] - (2 / 3 - 0.7)) < 1e-9
    assert abs(g["brier"] - (0.04 + 0.36 + 0.09) / 3) < 1e-9
    # modelo y mercado sobre las mismas dos filas con cuota
    assert g["n_market"] == 2 and abs(g["brier_model_priced"] - 0.20) < 1e-9 and abs(g["brier_market"] - 0.13) < 1e-9
    assert fam.loc["corners", "n_market"] == 0 and np.isnan(fam.loc["corners", "brier_market"])


def test_player_outcome():
    played = {"minutes_played": 80, "goals": 1, "shots_on_target": 2, "fouls_committed": 0, "yellow_cards": 0, "red_cards": 1}
    assert T.player_outcome("player.goal.juan perez.1", played) == 1
    assert T.player_outcome("player.sot.juan perez.2", played) == 1 and T.player_outcome("player.sot.juan perez.3", played) == 0
    assert T.player_outcome("player.fouls.juan perez.1", played) == 0
    assert T.player_outcome("player.card.juan perez.1", played) == 1          # la roja cuenta como tarjeta
    assert T.player_outcome("player.goal.juan perez.1", dict(played, minutes_played=0)) is None   # no jugó: nula
    assert T.player_outcome("player.goal.juan perez.1", None) is None


def test_closing_line_and_player_settlement(fresh_dbs):
    from sqlalchemy import text
    from db.database import engine_gold

    log = pd.DataFrame([
        {"match_id": 7, "market_key": "ft.ou.2.5.over", "family": "goles", "prob": .6, "odd": 2.00, "house": "Rushbet"},
        {"match_id": 7, "market_key": "ft.1x2.1", "family": "goles", "prob": .5, "odd": 1.80, "house": "Rushbet"},
        {"match_id": 7, "market_key": "ft.btts.yes", "family": "goles", "prob": .5, "odd": 1.70, "house": "Rushbet"},
        {"match_id": 7, "market_key": "player.goal.juan perez.1", "family": "jugadores", "prob": .3, "odd": 3.0, "house": "Rushbet"},
    ])
    assert T.import_log(log) == 4
    with engine_gold.begin() as conn:
        for key, odds in (("ft.ou.2.5.over", (2.00, 1.80)), ("ft.1x2.1", (1.80, 2.00)), ("ft.btts.yes", (1.70,))):
            for i, o in enumerate(odds):
                conn.execute(text("INSERT INTO odds_snapshot (match_id, house, market_key, odd, fetched_at) VALUES (7, 'Rushbet', :k, :o, :t)"),
                             {"k": key, "o": o, "t": f"2026-01-0{i + 1}T00:00:00"})
        conn.execute(text("INSERT INTO fact_team_match (match_id, team_id, opponent_id, is_home, goals_for, goals_against) VALUES (7, 1, 2, 1, 2, 1)"))
        conn.execute(text("INSERT INTO dim_player (player_id, player_name) VALUES (55, 'Juan Pérez')"))
        conn.execute(text("INSERT INTO fact_player_match (match_id, player_id, team_id, minutes_played, goals, shots_on_target, "
                          "fouls_committed, yellow_cards, red_cards) VALUES (7, 55, 1, 90, 1, 2, 0, 0, 0)"))
    cl = T.closing_line(T.load_log()).set_index("family")
    # 2.00 tomada y cerró en 1.80 (+11.1%); 1.80 tomada y cerró en 2.00 (-10%); la de una sola consulta no cuenta
    assert cl.loc["goles", "n"] == 2 and abs(cl.loc["goles", "avg_clv"] - ((2 / 1.8 - 1) + (1.8 / 2 - 1)) / 2) < 1e-9
    assert cl.loc["goles", "beat_close"] == 0.5 and cl.loc["Todas", "n"] == 2
    assert T.settle_pending() == 4
    out = T.load_log().set_index("market_key")["outcome"]
    assert out["player.goal.juan perez.1"] == 1 and out["ft.ou.2.5.over"] == 1 and out["ft.btts.yes"] == 1


def test_analysis_without_odds_never_replaces_one_with_odds(fresh_dbs):
    markets, value = _mk(21)
    nothing = value.iloc[0:0]
    save = lambda v, m=21: T.log_predictions(m, "2027-01-09", "A", "B", markets, v, True)  # noqa: E731
    odds = lambda m=21: T.load_log().query("match_id == @m")["odd"].dropna().tolist()  # noqa: E731
    assert save(nothing) > 0 and odds() == []                      # sin nada antes, se guarda aunque no haya cuota
    assert save(value) > 0 and odds() == [1.9]                     # con cuota sí reemplaza
    before = len(T.load_log())
    assert save(nothing) == 0 and odds() == [1.9] and len(T.load_log()) == before
    assert save(value.assign(odd=2.05)) > 0 and odds() == [2.05]   # una cuota nueva reemplaza a la vieja
    assert save(nothing, 22) > 0                                   # otro partido no se ve afectado


def test_player_outcome_with_unknown_stat_is_void_not_lost():
    for unknown in (None, float("nan")):
        stats = {"minutes_played": 90, "goals": 1, "shots_on_target": unknown, "yellow_cards": 0, "red_cards": 0}
        assert T.player_outcome("player.sot.juan perez.1", stats) is None
        assert T.player_outcome("player.goal.juan perez.1", stats) == 1


def test_a_family_with_a_new_calculation_does_not_inherit_old_evidence():
    """Lo registrado con el cálculo anterior no decide si el nuevo le gana al mercado; las demás familias conservan todo."""
    from analysis.selection_football import football_cfg

    row = dict(match_id=1, outcome=1, prob=0.6, fair_market=0.5, odd=1.9, fixture_date="2026-12-20")
    keys = [("corners", "count.corners_total.9.5.over", "futbol-v6"), ("corners", "count.corners_total.8.5.over", "futbol-v7"),
            ("corners", "count.corners_total.7.5.over", "futbol-v10"), ("tiros", "count.shots_home.9.5.over", None),
            ("jugadores", "player.sot.Ana.1", "futbol-v6"), ("goles", "ft.ou.2.5.over", None), ("goles", "ft.ou.1.5.over", "futbol-v6")]
    log = pd.DataFrame([{**row, "family": f, "market_key": k, "model_version": v} for f, k, v in keys])
    # futbol-v10 volvió a empezar los córners (su total sale de la simulación conjunta): de los tres registros solo cuenta el de v10
    assert list(T.evidence_rows(log)["family"]) == ["corners", "total", "total"]
    assert list(T.evidence_rows(log.drop(columns="model_version"))["family"]) == ["total", "total"]
    d = football_cfg().raw["dossier"]
    assert set(d["evidence_since"]) == {"corners", "shots", "sot", "jugadores", "ht_ft", "both_halves", "goal_both_halves"}
    assert all(T.version_number(v) <= T.version_number(d["model_version"]) for v in d["evidence_since"].values())


def test_evidence_reads_the_version_of_the_row_that_counts():
    """Con filas sin liquidar o sin cuota entre medias, decide la versión de la fila que cuenta, no la de su vecina."""
    # los córners volvieron a empezar en futbol-v10: esa es la versión que cuenta y futbol-v9 el cálculo anterior
    row = dict(match_id=1, outcome=1, fair_market=0.5, odd=1.9, fixture_date="2026-12-20", family="corners")
    rows = [dict(row, prob=0.61, market_key="count.corners_total.9.5.over", model_version="futbol-v10", outcome=None),   # sin liquidar
            dict(row, prob=0.62, market_key="count.corners_total.8.5.over", model_version="futbol-v9"),                 # cálculo anterior
            dict(row, prob=0.63, market_key="count.corners_total.7.5.over", model_version="futbol-v10", odd=None),       # sin cuota
            dict(row, prob=0.64, market_key="count.corners_total.6.5.over", model_version="futbol-v10"),                 # la única que cuenta
            dict(row, prob=0.65, market_key="count.corners_total.5.5.over", model_version="futbol-v10", fair_market=None)]
    for index in (range(5), [40, 10, 30, 20, 50], list("abcde")):   # el orden y los nombres de las filas no importan
        log = pd.DataFrame(rows, index=list(index))
        assert list(T.evidence_rows(log)["model"]) == [0.64]
