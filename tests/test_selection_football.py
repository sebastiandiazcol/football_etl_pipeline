"""B3 fútbol: CON VALOR / CANDIDATA con los mismos filtros que NBA/NHL, umbrales en config/sports/football.toml."""
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest


def _block(name, n=20):
    return SimpleNamespace(name=name, sample=pd.DataFrame({"competition_tier": [1] * n}))


def _value(rows):
    base = dict(label="x", family="resultado", period="FT", tier="Media", house="Rushbet", obs_rate=0.6, obs_venue_rate=0.6,
                obs_home_n=10, obs_away_n=10, obs_venue_n=10, opinion="x", w=0.5, family_ok=True)
    return pd.DataFrame([{**base, **r} for r in rows])


def test_simple_weights_equal_for_official_matches():
    from analysis.selection_football import simple_weights

    sample = pd.DataFrame({"competition_tier": [1, 4, 1], "stats_missing": [0, 0, 1]})
    w = pd.DataFrame({"w": [0.9, 0.2, 0.5], "w_counts": [0.9, 0.2, 0.0], "w_goals": [0.9, 0.2, 0.5]})
    out = simple_weights(sample, w)
    assert list(out["w"]) == [1.0, 0.0, 1.0] and list(out["w_counts"]) == [1.0, 0.0, 0.0]
    assert list(out["w_goals"]) == [1.0, 0.0, 1.0]


def test_rows_classified_and_plus_five_percent_not_hidden():
    """B1.7: una fila con mezcla +5,1 % ya no queda «Sin valor» por nivel Baja: pasa por los filtros de B3."""
    from analysis.selection_football import selection_rows

    v = _value([dict(market_key="ft.ou.2.5.over", prob=0.58, p05=0.54, p95=0.62, fair_market=0.53, odd=1.95, tier="Baja",
                     opinion="Más goles", label="Más de 2.5"),
                dict(market_key="ft.1x2.1", prob=0.50, fair_market=0.49, odd=1.98, opinion="A favor de A",
                     label="Gana A")])
    res = SimpleNamespace(value=v, aux={"simple_prob": {"ft.ou.2.5.over": 0.56, "ft.1x2.1": 0.47}, "player_obs": {}},
                          players=pd.DataFrame(), home=_block("A"), away=_block("B"))
    rows = {r["market_key"]: r for r in selection_rows(res)}
    over = rows["ft.ou.2.5.over"]
    assert over["value"] == pytest.approx(0.555 * 1.95 - 1) and over["column"] == "CON VALOR"
    assert rows["ft.1x2.1"]["column"] in ("CANDIDATA", None) and rows["ft.1x2.1"]["failed_value"]


def test_same_bias_from_market_guard():
    from analysis.selection_football import selection_rows

    v = _value([dict(market_key="ft.1x2.1", prob=0.62, fair_market=0.50, odd=1.95, opinion="A favor de A"),
                dict(market_key="ft.dc.1X", prob=0.80, fair_market=0.72, odd=1.30, opinion="A favor de A"),
                dict(market_key="ft.ou.2.5.over", prob=0.56, fair_market=0.53, odd=1.95, opinion="Más goles")])
    res = SimpleNamespace(value=v, aux={"simple_prob": {}, "player_obs": {}}, players=pd.DataFrame(),
                          home=_block("A"), away=_block("B"))
    rows = {r["market_key"]: r for r in selection_rows(res)}
    assert rows["ft.1x2.1"]["same_bias"] and rows["ft.dc.1X"]["same_bias"] and not rows["ft.ou.2.5.over"]["same_bias"]


def test_player_rows_use_minutes_starter_and_history():
    from analysis.selection_football import selection_rows

    v = _value([dict(market_key="player.sot.nueve.1", prob=0.62, p05=0.53, p95=0.71, fair_market=0.52, odd=1.85, family="jugadores",
                     label="Nueve: 1+ tiros a puerta", opinion="Nueve: tiros a puerta")])
    players = pd.DataFrame([dict(player_name="Nueve", probable_starter=True, expected_minutes=82.0, apps=9,
                                 available=True)])
    res = SimpleNamespace(value=v, aux={"simple_prob": {"player.sot.nueve.1": 0.6},
                                        "player_obs": {"player.sot.nueve.1": dict(obs_total=0.7, n_total=9,
                                                                                    obs_venue=0.75, n_venue=4)}},
                          players=players, home=_block("A"), away=_block("B"))
    r = selection_rows(res)[0]
    assert r["kind"] == "player" and r["starter"] and r["has_history"] and r["exp_minutes"] == 82.0
    assert r["column"] == "CON VALOR"


def test_player_observed_skips_games_with_unknown_stat():
    """Un partido con la estadística excluida no es un partido sin cumplir: sale de la cuenta."""
    from analysis.selection_football import player_observed

    raw = pd.DataFrame({"player_name": ["Nueve"] * 4, "team_id": [1] * 4, "minutes_played": [90] * 4,
                        "is_home": [1, 0, 1, 0], "shots_on_target": [2, 1, None, None],
                        "match_date": pd.date_range("2026-11-01", periods=4)})
    o = player_observed(raw, ["player.sot.nueve.1"], home_id=1)["player.sot.nueve.1"]
    assert (o["obs_total"], o["n_total"]) == (1.0, 2) and (o["obs_venue"], o["n_venue"]) == (1.0, 1)
    assert player_observed(raw.assign(shots_on_target=None), ["player.sot.nueve.1"], home_id=1) == {}


def test_player_observed_last_ten_total_and_venue():
    from analysis.selection_football import player_observed

    raw = pd.DataFrame({"player_name": ["Nueve"] * 12, "team_id": [1] * 12, "minutes_played": [90] * 11 + [0],
                        "match_date": pd.date_range("2026-01-01", periods=12, freq="7D"),
                        "is_home": [1, 0] * 6, "shots_on_target": [0, 0, 1, 1, 2, 0, 1, 1, 0, 1, 2, 3]})
    o = player_observed(raw, ["player.sot.nueve.1"], home_id=1)["player.sot.nueve.1"]
    # últimas 10 con minutos: índices 1..10 → aciertos 1,1,2,0,1,1,0,1,2 y 0 → 7 de 10; en casa (is_home=1): 2,4,6,8,10
    assert (o["n_total"], round(o["obs_total"], 2)) == (10, 0.7)
    assert o["n_venue"] == 5 and o["obs_venue"] == pytest.approx(4 / 5)
    from scipy.stats import poisson
    assert o["p_simple"] == pytest.approx(1 - poisson.cdf(0, 9 / 10))       # media simple 0,9 por partido


def test_pipeline_attaches_selections(fixture_json, fresh_dbs):
    from tests.test_pipeline import _gold, _odds_result, _run

    _gold(fixture_json, fresh_dbs)
    res = _run(fixture_json, odds_fetcher=lambda *a, **k: _odds_result(), is_scheduled=True)
    assert "ft.1x2.1" in res.aux["simple_prob"]
    assert {r["market_key"] for r in res.selections} == {"ft.1x2.1", "ft.btts.yes"}
    assert all("failed_value" in r for r in res.selections)


def test_approx_and_estimated_market_marked_and_never_con_valor():
    """Tarjetas con liquidación aproximada no entran en CON VALOR; mercado de un solo lado se marca como estimado."""
    from analysis.selection_football import selection_rows

    v = _value([dict(market_key="count.cards_total.3.5.over", prob=0.60, fair_market=0.52, odd=1.95, approx=True,
                     fair_estimated=False, label="Tarjetas más de 3.5", opinion="Más tarjetas"),
                dict(market_key="count.corners_total.9.5.over", prob=0.58, fair_market=0.50, odd=1.84, approx=False,
                     fair_estimated=True, label="Córners más de 9.5", opinion="Más córners")])
    res = SimpleNamespace(value=v, aux={"simple_prob": {"count.cards_total.3.5.over": 0.58,
                                                        "count.corners_total.9.5.over": 0.56}, "player_obs": {}},
                          players=pd.DataFrame(), home=_block("A"), away=_block("B"))
    rows = {r["market_key"]: r for r in selection_rows(res)}
    cards = rows["count.cards_total.3.5.over"]
    assert cards["column"] == "CANDIDATA" and "liquidación aproximada" in cards["failed_value"]
    assert "(liquidación aprox.)" in cards["label"]
    assert "(mercado estimado)" in rows["count.corners_total.9.5.over"]["label"]


def test_selection_carries_opta_settled_flag():
    from analysis.selection_football import selection_rows

    v = _value([dict(market_key="count.sot_total.8.5.over", prob=0.58, fair_market=0.50, odd=1.84, opta=True,
                     label="Tiros a puerta más de 8.5", opinion="Más tiros a puerta"),
                dict(market_key="ft.ou.2.5.over", prob=0.56, fair_market=0.52, odd=1.90, opta=None, label="Más de 2.5",
                     opinion="Más goles")])
    res = SimpleNamespace(value=v, aux={"simple_prob": {}, "player_obs": {}}, players=pd.DataFrame(),
                          home=_block("A"), away=_block("B"))
    rows = {r["market_key"]: r for r in selection_rows(res)}
    assert rows["count.sot_total.8.5.over"]["opta_settled"] is True and rows["ft.ou.2.5.over"]["opta_settled"] is None


def test_value_table_keeps_opta_column():
    from analysis.value import VALUE_COLUMNS

    assert "opta" in VALUE_COLUMNS


def test_pipeline_records_selections_for_scheduled_match(fixture_json, fresh_dbs, monkeypatch):
    """B5: un análisis programado con match_id guarda sus selecciones (si pasan) con la versión del modelo."""
    from datetime import datetime, timezone

    from analysis import selection_log as SL
    from analysis.selection_football import football_cfg
    from tests.test_pipeline import _gold, _odds_result, _run

    calls = []
    monkeypatch.setattr(SL, "record_selections", lambda *a, **k: calls.append((a, k)) or 0)
    _gold(fixture_json, fresh_dbs)
    _run(fixture_json, odds_fetcher=lambda *a, **k: _odds_result(), is_scheduled=True, match_id=4732607,
         kickoff_utc=datetime(2026, 12, 6, 11, 30, tzinfo=timezone.utc))
    assert len(calls) == 1
    args = calls[0][0]
    assert args[0] == 4732607 and args[6] == football_cfg().raw["dossier"]["model_version"]


# ----------------------------------------------------------------------------- sección 10: lo que dice cada fila

def _rows(keys, aux=None, players=None, odds=None, **row):
    from analysis.selection_football import selection_rows

    v = _value([dict({"market_key": k, "prob": 0.55, "p05": 0.50, "p95": 0.60, "fair_market": 0.54, "odd": 1.75, "label": k,
                      "opinion": k}, **row) for k in keys])
    res = SimpleNamespace(value=v, aux={"simple_prob": {}, "player_obs": {}, **(aux or {})},
                          players=pd.DataFrame() if players is None else players, home=_block("A"), away=_block("B"), odds=odds)
    return {r["market_key"]: r for r in selection_rows(res)}


def test_each_row_says_which_calculation_made_it_and_why():
    """«Modelo usado y por qué» en cada fila, con lo que el análisis ya sabe: si hubo xG, si los conteos salieron de la
    regresión o del promedio y por qué, y qué mitad es."""
    from analysis.count_engine import CountEngine

    keys = ["ft.ou.2.5.over", "ht.away_totals.0.5.under", "2h.ou.1.5.over", "htft.ht_ft.1/1", "count.corners_total.9.5.over",
            "count.corners_home_ht.2.5.over", "count.shots_total.24.5.over", "count.cards_total.3.5.over", "count.red_card.yes"]
    aux = {"lambdas": {"ft": {"goles": {}, "xg": {}, "mezcla": {}}},
           "counts": {"ft": {"corners": {"source": "regresión"}, "shots": {"source": "promedio"}, "cards": {"source": "promedio"}},
                      "ht": {"corners": {"source": "regresión"}}},
           "count_engine": CountEngine(log_means={"corners": np.zeros(2)}, skipped={"shots": "menos de 8 partidos con el dato"})}
    rows = _rows(keys, aux)
    assert {k: r["calc"] for k, r in rows.items()} == {
        "ft.ou.2.5.over": "goles+xG", "ht.away_totals.0.5.under": "goles 1T", "2h.ou.1.5.over": "goles 2T", "htft.ht_ft.1/1": "1T+2T",
        "count.corners_total.9.5.over": "regresión", "count.corners_home_ht.2.5.over": "regresión",
        "count.shots_total.24.5.over": "promedio (respaldo)", "count.cards_total.3.5.over": "promedio", "count.red_card.yes": "expulsión"}
    assert all(r["calc_name"] and r["calc_why"] for r in rows.values())
    assert "xG" in rows["ft.ou.2.5.over"]["calc_name"] and "mitad" in rows["ht.away_totals.0.5.under"]["calc_name"]
    assert "menos de 8 partidos con el dato" in rows["count.shots_total.24.5.over"]["calc_why"]
    assert "único cálculo" in rows["count.cards_total.3.5.over"]["calc_why"]
    no_xg = _rows(["ft.ou.2.5.over"], {**aux, "lambdas": {"ft": {"goles": {}, "mezcla": {}}}})["ft.ou.2.5.over"]
    assert no_xg["calc"] == "solo goles" and "no hay xG suficiente" in no_xg["calc_why"]      # el cálculo más sencillo lo dice
    unknown = _rows(["ft.ou.2.5.over", "count.corners_total.9.5.over"])                       # análisis sin ese detalle
    assert unknown["ft.ou.2.5.over"]["calc"] == "goles" and unknown["count.corners_total.9.5.over"]["calc"] == "conteos"


def test_half_rows_say_how_this_version_splits_the_match(monkeypatch):
    """futbol-v8: cada mitad es lo esperado del partido por su parte típica. La fila lo dice con la parte que usa hoy
    el modelo, y si el reparto vuelve a ser otro, lo dice también (no afirma un cálculo que no se hizo)."""
    from analysis import models as m

    share = m.first_half_goal_share()
    rows = _rows(["ht.away_totals.0.5.under", "2h.ou.1.5.over"])
    first, second = rows["ht.away_totals.0.5.under"], rows["2h.ou.1.5.over"]
    assert m.HALF_SPLIT == "match"
    assert first["calc_name"] == second["calc_name"]                          # un solo renglón de leyenda para las dos mitades
    assert f"1T {share * 100:.0f} %" in first["calc_name"] and f"2T {(1 - share) * 100:.0f} %" in first["calc_name"]
    assert "goles esperados del partido" in first["calc_name"] and "los dos equipos" in first["calc_name"]
    assert "azar" in first["calc_why"]
    monkeypatch.setattr(m, "HALF_SPLIT", "model")
    old = _rows(["ht.away_totals.0.5.under"])["ht.away_totals.0.5.under"]
    assert "goles de cada mitad" in old["calc_name"] and "%" not in old["calc_name"]
    monkeypatch.setattr(m, "HALF_SPLIT", "team")
    own = _rows(["ht.away_totals.0.5.under"])["ht.away_totals.0.5.under"]
    assert "de cada equipo" in own["calc_name"] and own["calc"] == "goles 1T"


def test_half_rows_say_they_come_from_the_match_table_when_the_analysis_split_it():
    """futbol-v10: los goles de 1T, 2T y descanso/final salen del marcador del partido completo repartido gol a gol. La fila
    lo dice con su propio nombre; un análisis que no hizo ese reparto conserva los nombres de antes."""
    from analysis import models as m

    keys = ["ht.away_totals.0.5.under", "2h.ou.1.5.over", "htft.ht_ft.1/1", "htft.both_halves.home", "ft.ou.2.5.over"]
    rows = _rows(keys, {"halves": "partido"})
    assert [rows[k]["calc"] for k in keys] == ["reparto 1T", "reparto 2T", "reparto 1T+2T", "reparto 1T+2T", "goles"]
    first = rows["ht.away_totals.0.5.under"]
    assert len({(rows[k]["calc_name"], rows[k]["calc_why"]) for k in keys[:4]}) == 1          # un solo renglón de leyenda
    assert "marcador del partido completo" in first["calc_name"] and f"{m.first_half_goal_share() * 100:.0f} %" in first["calc_name"]
    assert "suman" in first["calc_why"]
    old = _rows(keys, {"halves": "tablas"})
    assert [old[k]["calc"] for k in keys[:4]] == ["goles 1T", "goles 2T", "1T+2T", "1T+2T"]


def test_count_rows_read_from_the_runs_say_so():
    """futbol-v10: en remates, tiros a puerta y córners de la regresión, el total, «quién tiene más» y las mitades se leen de
    la simulación conjunta. Solo esas filas cambian de nombre; la línea de un equipo en el partido sigue siendo «regresión»."""
    aux = {"counts": {"ft": {"corners": {"source": "regresión", "joint": ("total", "most")},
                             "shots": {"source": "regresión", "joint": ("total",)}, "sot": {"source": "regresión"}},
                      "ht": {"corners": {"source": "regresión", "joint": ("total", "home", "away", "most")}}}}
    tags = {"count.corners_total.9.5.over": "regresión+simulación", "count.corners_1x2.1": "regresión+simulación",
            "count.corners_home.4.5.over": "regresión", "count.corners_home_ht.2.5.over": "regresión+simulación",
            "count.corners_1x2_ht.X": "regresión+simulación", "count.shots_total.24.5.over": "regresión+simulación",
            "count.shots_1x2.1": "regresión", "count.sot_total.8.5.over": "regresión"}
    rows = _rows(list(tags), aux)
    assert {k: r["calc"] for k, r in rows.items()} == tags
    moved = rows["count.corners_total.9.5.over"]
    assert "20.000" in moved["calc_name"] and "regresión" in moved["calc_name"] and moved["calc_why"]


def test_player_row_names_its_calculation_and_who_it_is_about():
    players = pd.DataFrame([dict(player_name="Nueve", team_name="A", probable_starter=True, expected_minutes=82.0, apps=9,
                                 available=True, minutes_basis="titular (alineación oficial)")])
    r = _rows(["player.sot.nueve.1"], players=players, family="jugadores")["player.sot.nueve.1"]
    assert r["calc"] == "jugador" and "minutos" in r["calc_name"] and "titular (alineación oficial)" in r["calc_why"]
    assert (r["player"], r["team"]) == ("Nueve", "A")
    team = _rows(["ft.1x2.1"])["ft.1x2.1"]
    assert team["player"] is None and team["team"] is None


def test_each_row_carries_the_time_of_its_own_price():
    """Con cuotas guardadas cada precio tiene su hora; en una consulta de ahora, todas la de la consulta."""
    from datetime import datetime, timezone

    fetched = datetime(2026, 12, 6, 14, 30, tzinfo=timezone.utc)
    saved = SimpleNamespace(status="ok", fetched_at=fetched,
                            times={("BetPlay", "ft.ou.2.5.over"): datetime(2026, 12, 6, 9, 0, tzinfo=timezone.utc)})
    rows = _rows(["ft.ou.2.5.over", "ft.1x2.1"], odds=saved, house="BetPlay")
    assert rows["ft.ou.2.5.over"]["odds_at"] == "2026-12-06T09:00:00+00:00"
    assert rows["ft.1x2.1"]["odds_at"] == "2026-12-06T14:30:00+00:00"                          # sin hora propia: la del archivo
    assert _rows(["ft.1x2.1"])["ft.1x2.1"]["odds_at"] is None


def test_each_row_names_its_market_family_and_how_it_has_done():
    from core.mixing import Weight

    aux = {"weights": {"total": Weight(0.11, 546, 155, True, 0.2080, 0.2029), "corners": Weight(0.15, 32, 30, False, 0.2235, 0.2423)}}
    rows = _rows(["ht.away_totals.0.5.under", "ft.ou.2.5.over", "ht.ou.0.5.over", "count.corners_home.4.5.over"], aux)
    assert rows["ht.away_totals.0.5.under"]["w_family"] == "total por equipo"
    assert (rows["ht.away_totals.0.5.under"]["w_brier_model"], rows["ht.away_totals.0.5.under"]["w_brier_market"]) == (None, None)
    for key in ("ft.ou.2.5.over", "ht.ou.0.5.over"):                                           # la familia no separa periodos
        assert (rows[key]["w_family"], rows[key]["w_brier_model"], rows[key]["w_brier_market"]) == ("total", 0.2080, 0.2029)
    assert rows["count.corners_home.4.5.over"]["w_family"] == "córners"
