"""B5: registro de selecciones CON VALOR / DIVERSIÓN, liquidación con 365Scores, corrección manual e informe."""
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

KICK = datetime(2026, 12, 18, 19, 45, tzinfo=timezone.utc)


def _sel(key, column, odds=2.0, family="goles", opta=None, label=None):
    return dict(market_key=key, label=label or key, family=family, column=column, house="Rushbet", odds=odds,
                model=0.55, fair=0.48, mix=0.515, value=0.515 * odds - 1, cost=1 - 0.48 * odds, opta_settled=opta)


def test_record_keeps_passing_rows_and_last_export_before_kickoff(fresh_dbs):
    from analysis import selection_log as SL

    sels = [_sel("ft.ou.2.5.over", "CON VALOR"), _sel("ft.btts.yes", "DIVERSIÓN"), _sel("ft.1x2.1", None)]
    n = SL.record_selections(7, KICK, "A", "B", sels, KICK - timedelta(hours=3), "futbol-v2",
                             now=KICK - timedelta(hours=2))
    assert n == 2
    # nueva exportación antes del inicio: reemplaza la anterior de esa versión
    SL.record_selections(7, KICK, "A", "B", [_sel("ft.ou.2.5.over", "DIVERSIÓN", odds=2.1)], KICK - timedelta(minutes=20),
                         "futbol-v2", now=KICK - timedelta(minutes=10))
    log = SL.load_log()
    assert list(log["market_key"]) == ["ft.ou.2.5.over"] and log["column"].iloc[0] == "DIVERSIÓN"
    assert log["odds"].iloc[0] == 2.1 and log["model_version"].iloc[0] == "futbol-v2"
    # después del inicio no se registra
    assert SL.record_selections(7, KICK, "A", "B", sels, KICK, "futbol-v2", now=KICK + timedelta(minutes=5)) == 0


def test_settle_rows_team_and_player_markets():
    from analysis import selection_log as SL

    log = pd.DataFrame([dict(match_id=7, market_key="ft.ou.2.5.over"), dict(match_id=7, market_key="ft.btts.yes"),
                        dict(match_id=7, market_key="player.sot.nueve.2"), dict(match_id=7, market_key="player.sot.otro.1")])
    homes = pd.DataFrame([dict(match_id=7, goals_for=1, goals_against=5)]).set_index("match_id")
    pstats = {(7, "nueve"): dict(minutes_played=90, shots_on_target=3)}
    out = SL.settle_rows(log, homes, pstats)
    assert out == [1, 1, 1, None]                 # el jugador sin planilla queda nulo, nunca 0


def test_correct_result_marks_manual(fresh_dbs):
    from analysis import selection_log as SL

    SL.record_selections(7, KICK, "A", "B", [_sel("count.sot_total.8.5.over", "DIVERSIÓN", family="tiros", opta=True)],
                         KICK - timedelta(hours=1), "futbol-v2", now=KICK - timedelta(hours=1))
    SL.correct_result(7, "futbol-v2", "count.sot_total.8.5.over", 0, note="Opta: 8 tiros a puerta")
    row = SL.load_log().iloc[0]
    assert row["outcome"] == 0 and row["manual"] == 1 and row["note"] == "Opta: 8 tiros a puerta"


def test_opta_check_only_for_shots_and_fouls():
    from analysis import selection_log as SL

    assert SL.needs_opta_check("count.sot_total.8.5.over") and SL.needs_opta_check("player.fouls.barella.2")
    assert SL.needs_opta_check("count.shots_home.12.5.over") and SL.needs_opta_check("count.fouls_total.22.5.under")
    assert not SL.needs_opta_check("ft.ou.2.5.over") and not SL.needs_opta_check("count.corners_total.9.5.over")
    assert SL.OPTA_URL == "https://optaplayerstats.statsperform.com/"


def test_report_by_family_odds_range_and_column():
    from analysis import selection_log as SL

    log = pd.DataFrame([
        dict(family="goles", odds=2.0, column="CON VALOR", outcome=1), dict(family="goles", odds=1.6, column="DIVERSIÓN", outcome=0),
        dict(family="tiros", odds=2.5, column="DIVERSIÓN", outcome=1), dict(family="tiros", odds=2.5, column="DIVERSIÓN", outcome=None),
    ])
    rep = SL.report(log)
    fam = rep["Mercado"].set_index("Grupo")
    assert fam.loc["goles", "Apuestas"] == 2 and fam.loc["goles", "Aciertos"] == 1
    assert fam.loc["goles", "Retorno"] == pytest.approx(((2.0 - 1) + (-1)) / 2)
    assert fam.loc["tiros", "Apuestas"] == 1 and fam.loc["tiros", "Pendientes o nulas"] == 1
    assert set(rep["Columna"]["Grupo"]) == {"CON VALOR", "DIVERSIÓN"}
    assert "1.50–1.79" in set(rep["Tramo de cuota"]["Grupo"])


def test_last_odds_before_kickoff(fresh_dbs):
    from sqlalchemy import text

    from analysis import selection_log as SL

    eng = SL._engine()
    with eng.begin() as c:
        for odd, at in ((1.9, "2026-12-18T15:00:00.000001"), (2.0, "2026-12-18T19:15:55.577209"),
                        (2.4, "2026-12-18T20:10:00.000000")):
            c.execute(text("INSERT INTO odds_snapshot (match_id, house, market_key, odd, fetched_at) "
                           "VALUES (7, 'Rushbet', 'ft.ou.2.5.over', :o, :f)"), {"o": odd, "f": at})
    with eng.connect() as c:
        assert SL._last_odds(c, 7, "ft.ou.2.5.over", "Rushbet", "2026-12-18T19:45:00Z") == 2.0
        assert SL._last_odds(c, 7, "ft.ou.2.5.over", None, "2026-12-18T19:45:00Z") == 2.0
        assert SL._last_odds(c, 7, "ft.btts.yes", "Rushbet", "2026-12-18T19:45:00Z") is None


def test_retrospective_rows_do_not_count(fresh_dbs):
    """19/12: las selecciones recalculadas después del partido son «retrospectivas»: no cuentan para el rendimiento
    ni para la prueba de 200 partidos. Solo cuentan las guardadas antes del inicio."""
    from analysis import selection_log as SL

    SL.record_selections(7, KICK, "A", "B", [_sel("ft.ou.2.5.over", "CON VALOR")], KICK - timedelta(hours=1),
                         "futbol-v2", now=KICK - timedelta(hours=1))
    SL.record_selections(8, KICK, "C", "D", [_sel("ft.btts.yes", "DIVERSIÓN"), _sel("ft.ou.1.5.over", "DIVERSIÓN")],
                         KICK - timedelta(hours=1), "futbol-v2", now=KICK + timedelta(days=1), retro=True)
    assert SL.mark_retrospective([7]) == 1 and SL.load_log()["retro"].fillna(0).astype(int).sum() == 3
    SL.record_selections(9, KICK, "E", "F", [_sel("ft.ou.2.5.under", "DIVERSIÓN")], KICK - timedelta(hours=1),
                         "futbol-v2", now=KICK - timedelta(hours=1))
    log = SL.load_log()
    log.loc[:, "outcome"] = 1
    log.loc[:, "settled_at"] = "2026-12-19T00:00:00Z"
    rep = SL.report(log)
    col = rep["Columna"].set_index("Grupo")
    assert list(col.index) == ["DIVERSIÓN"] and col.loc["DIVERSIÓN", "Apuestas"] == 1
    assert col.loc["DIVERSIÓN", "Partidos"] == 1
    s = SL.summary(log, version="futbol-v2")
    assert s == dict(selections=1, matches=1, settled=1, settled_matches=1, hits=1, retro_selections=3,
                     retro_matches=2, target_matches=200, hidden_selections=0, hidden_settled=0, hidden_hits=0,
                     hidden_return=None)


def test_card_rows_get_review_flag_on_settle(fresh_dbs, monkeypatch):
    from analysis import card_check
    from analysis import selection_log as SL

    SL.record_selections(7, KICK, "A", "B", [_sel("count.cards_total.4.5.over", "DIVERSIÓN", family="tarjetas"),
                                              _sel("ft.ou.2.5.over", "DIVERSIÓN")],
                         KICK - timedelta(hours=1), "futbol-v2", now=KICK - timedelta(hours=1))
    monkeypatch.setattr(card_check, "card_check_from_bronze",
                        lambda m: {"status": "revisar", "detail": "amarillas del local: estadísticas 2, eventos 3", "excluded": 0})
    monkeypatch.setattr(SL, "_homes", lambda ids: pd.DataFrame([dict(match_id=7, goals_for=2, goals_against=1,
                                                                    yellow_cards_for=2, yellow_cards_against=2,
                                                                    red_cards_for=0, red_cards_against=0)]).set_index("match_id"))
    assert SL.settle_pending() == 2
    log = SL.load_log().set_index("market_key")
    assert log.loc["count.cards_total.4.5.over", "review"].startswith("revisar")
    assert pd.isna(log.loc["ft.ou.2.5.over", "review"])


def test_hidden_rows_recorded_settled_and_reported_apart(fresh_dbs):
    """19/12: las filas ocultas (misma idea, límite de DIVERSIÓN) se guardan marcadas con su motivo, se liquidan igual,
    y su acierto y retorno van aparte: no suman al rendimiento de las visibles ni al contador de 200 partidos."""
    from analysis import selection_log as SL

    shown = _sel("ft.ou.2.5.under", "CON VALOR", odds=2.0)
    hid = dict(_sel("count.corners_home.3.5.under", "DIVERSIÓN", odds=3.0), shown=False,
               hidden_reason="misma idea que otra fila mostrada (menos ataque de A)")
    hid2 = dict(_sel("count.shots_home.12.5.under", "DIVERSIÓN", odds=1.8), shown=False, hidden_reason="límite de 6 por partido")
    n = SL.record_selections(7, KICK, "A", "B", [shown, hid, hid2, _sel("ft.1x2.1", None)], KICK - timedelta(hours=2),
                             "futbol-v2", now=KICK - timedelta(hours=1))
    assert n == 3
    # solo-ocultas en otro partido: no cuenta como partido
    SL.record_selections(8, KICK, "C", "D", [dict(hid, market_key="count.corners_home.4.5.under")],
                         KICK - timedelta(hours=2), "futbol-v2", now=KICK - timedelta(hours=1))
    log = SL.load_log()
    assert log["hidden"].fillna(0).astype(int).tolist().count(1) == 3
    assert "misma idea" in log.loc[log["market_key"] == "count.corners_home.3.5.under", "hidden_reason"].iloc[0]
    log.loc[:, "settled_at"] = "2026-12-19T00:00:00Z"
    log.loc[:, "outcome"] = 1
    vis = SL.summary(log, version="futbol-v2")
    assert vis["selections"] == 1 and vis["matches"] == 1 and vis["settled"] == 1 and vis["hits"] == 1
    assert vis["hidden_selections"] == 3 and vis["hidden_settled"] == 3
    hid_log = SL.hidden(log)
    assert len(hid_log) == 3 and set(hid_log["match_id"]) == {7, 8}
    assert SL.report(log)["Columna"].set_index("Grupo").loc["CON VALOR", "Apuestas"] == 1
    assert "DIVERSIÓN" not in set(SL.report(log)["Columna"]["Grupo"])
    hrep = SL.report(log, which="hidden")
    assert hrep["Columna"].set_index("Grupo").loc["DIVERSIÓN", "Apuestas"] == 3
    assert "Motivo" in hrep


def test_insert_quotes_reserved_column_name(monkeypatch, tmp_path):
    """19/12: en Postgres (Neon) `column` es palabra reservada; el INSERT sin comillas fallaba y el registro quedaba vacío.
    Toda sentencia que nombra la columna `column` la escribe entre comillas."""
    import re

    from sqlalchemy import create_engine, event

    from analysis import selection_log as slog
    from db import database

    eng = create_engine(f"sqlite:///{tmp_path / 't.db'}")
    seen = []
    event.listen(eng, "before_cursor_execute", lambda c, cur, stmt, *a: seen.append(stmt))
    monkeypatch.setattr(database, "engine_tracking", eng)
    sel = [{"market_key": "ft.total.over.2.5", "column": "CON VALOR", "odds": 1.9, "shown": True}]
    assert slog.record_selections(1, "2030-01-01T00:00:00Z", "A", "B", sel, "2029-12-31T00:00:00Z", "v", now="2029-12-31T00:00:00Z") == 1
    inserts = [s for s in seen if s.lstrip().upper().startswith("INSERT INTO SELECTION_LOG")]
    assert inserts and all(not re.search(r'(?<!")\bcolumn\b(?!")', s) for s in inserts), inserts


def test_log_keeps_weight_and_interval(fresh_dbs):
    from analysis import selection_log as SL

    SL.record_selections(9, KICK, "A", "B", [{**_sel("ft.btts.yes", "DIVERSIÓN"), "w": 0.11, "w_n": 546, "ci90": (0.41, 0.63)}],
                         KICK - timedelta(hours=1), "futbol-v5", now=KICK - timedelta(hours=1))
    r = SL.load_log().query("match_id == 9").iloc[0]
    assert (r["w"], r["w_n"], r["p05"], r["p95"]) == (0.11, 546, 0.41, 0.63)
