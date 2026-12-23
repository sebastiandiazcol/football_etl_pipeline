"""Informe de validación (`tools/validation_report.py`): filas guardadas, los dos lados de cada mercado, apuestas,
registro de la app y el informe completo sobre una carpeta de datos inventada."""
import gzip
import json
import sqlite3

import numpy as np
import pandas as pd
import pytest

from tools import validation_report as R


def _option(num, name, rate, opening):
    return {"num": num, "name": name, "rate": {"decimal": rate}, "originalRate": {"decimal": opening}}


def _football_payload(home=2.0):
    return {"lines": [
        {"bookmakerId": 4, "lineTypeId": 1, "options": [_option(1, "1", home, 2.1), _option(2, "X", 3.5, 3.4), _option(3, "2", 4.0, 3.9)]},
        {"bookmakerId": 4, "lineTypeId": 3, "internalOptionValue": "2.5",
         "options": [_option(1, "Más de", 1.9, 2.0), _option(2, "Menos de", 1.9, 1.8)]},
        {"bookmakerId": 4, "lineTypeId": 3, "internalOptionValue": "3.5",
         "options": [_option(1, "Más de", 3.0, 3.0), _option(2, "Menos de", 1.36, 1.36)]}]}


def _nba_payload(home=1.5):
    return {"lines": [
        {"bookmakerId": 4, "lineTypeId": 16, "lineId": 11, "options": [_option(1, "a", home, 1.6), _option(2, "b", 2.6, 2.4)]},
        {"bookmakerId": 4, "lineTypeId": 48, "lineId": 12, "internalOptionValue": "-5.5",
         "options": [_option(1, "a", 1.9, 1.95), _option(2, "b", 1.9, 1.85)]}]}


def _football_rows(match_id=1, known_at="2026-10-01"):
    return pd.DataFrame([
        dict(family="resultado", market_key="ft.1x2.1", match_id=match_id, known_at=known_at, model=0.5, fair=0.48, fair_open=0.46, odd=2.0, lo=np.nan, hi=np.nan, n=20, y=1.0),
        dict(family="resultado", market_key="ft.1x2.X", match_id=match_id, known_at=known_at, model=0.3, fair=0.28, fair_open=0.28, odd=3.5, lo=np.nan, hi=np.nan, n=20, y=0.0),
        dict(family="goles", market_key="ft.ou.2.5.over", match_id=match_id, known_at=known_at, model=0.6, fair=0.5, fair_open=0.47, odd=1.9, lo=np.nan, hi=np.nan, n=20, y=0.0)])


def _nba_rows(match_id=7, known_at="2026-11-01 01:00:00", y=1.0):
    return pd.DataFrame([
        dict(family="moneyline", market_key="moneyline.None", match_id=match_id, known_at=known_at, model=0.70, fair=0.634, fair_open=0.6, odd=1.5, lo=0.60, hi=0.80, n=15, y=y),
        dict(family="spread", market_key="spread.-5.5", match_id=match_id, known_at=known_at, model=0.45, fair=0.5, fair_open=0.49, odd=1.9, lo=0.35, hi=0.55, n=15, y=1.0 - y)])


# ----------------------------------------------------------------------------- filas guardadas

def test_load_rows_joins_the_parts_without_repeats_and_names_the_family_as_the_app_does(tmp_path):
    _football_rows().to_csv(tmp_path / "football_0.csv", index=False)
    pd.concat([_football_rows(), _football_rows(match_id=2)]).to_csv(tmp_path / "football_1.csv", index=False)
    _nba_rows().to_csv(tmp_path / "nba_0.csv", index=False)
    fb, nba = R.load_rows(tmp_path, "football"), R.load_rows(tmp_path, "nba")
    assert len(fb) == 6 and fb["match_id"].nunique() == 2 and set(fb["family"]) == {"ganador", "total"}
    assert list(fb["side_key"])[:3] == ["ft.1x2.1", "ft.1x2.X", "ft.ou.2.5.over"] and set(fb["sport"]) == {"football"}
    assert list(nba["family"]) == ["ganador", "hándicap"] and list(nba["side_key"]) == ["moneyline.None.home", "spread.-5.5.home"]
    assert R.load_rows(tmp_path, "nhl").empty


# ----------------------------------------------------------------------------- los dos lados de cada mercado

def test_market_sides_reads_every_side_with_price_opening_and_probability_without_margin():
    s = R.market_sides("football", _football_payload()).set_index("side_key")
    assert set(s.index) == {"ft.1x2.1", "ft.1x2.X", "ft.1x2.2", "ft.ou.2.5.over", "ft.ou.2.5.under", "ft.ou.3.5.over", "ft.ou.3.5.under"}
    assert s.loc["ft.1x2.2", "market"] == "ft.1x2" and s.loc["ft.ou.2.5.under", "market"] == "ft.ou.2.5"
    assert s.loc["ft.ou.2.5.over", ["odds", "opening", "fair"]].tolist() == pytest.approx([1.9, 2.0, 0.5])
    assert s.loc["ft.ou.2.5.over", "fair_open"] == pytest.approx((1 / 2.0) / (1 / 2.0 + 1 / 1.8))
    assert s.groupby("market")["fair"].sum().tolist() == pytest.approx([1.0, 1.0, 1.0])


def test_market_sides_of_nba_use_the_same_market_names_as_the_stored_rows():
    s = R.market_sides("nba", _nba_payload()).set_index("side_key")
    assert set(s.index) == {"moneyline.None.home", "moneyline.None.away", "spread.-5.5.home", "spread.-5.5.away"}
    assert s.loc["spread.-5.5.away", "market"] == "spread.-5.5" and s.loc["moneyline.None.away", "odds"] == 2.6


def test_complete_gives_the_other_side_what_is_left_of_the_model_and_of_the_result():
    rows = R.load_rows_frame("football", _football_rows())
    d = R.complete(rows, R.market_sides("football", _football_payload()).assign(match_id=1)).set_index("side_key")
    assert set(d.index) == {"ft.1x2.1", "ft.1x2.X", "ft.1x2.2", "ft.ou.2.5.over", "ft.ou.2.5.under"}        # 3,5 no tiene fila: fuera
    assert d.loc["ft.1x2.2", ["model", "y"]].tolist() == pytest.approx([0.2, 0.0])
    assert d.loc["ft.ou.2.5.under", ["model", "y", "odds", "opening"]].tolist() == pytest.approx([0.4, 1.0, 1.9, 1.8])
    assert d["primary"].sum() == 3 and not d.loc["ft.1x2.2", "primary"] and d.loc["ft.ou.2.5.under", "family"] == "total"
    assert d.loc["ft.1x2.2", "family"] == "ganador" and d["sigma"].isna().all()


def test_complete_passes_the_width_of_the_model_interval_to_both_sides():
    rows = R.load_rows_frame("nba", _nba_rows())
    d = R.complete(rows, R.market_sides("nba", _nba_payload()).assign(match_id=7)).set_index("side_key")
    assert d.loc["moneyline.None.away", ["model", "y"]].tolist() == pytest.approx([0.30, 0.0])
    assert d["sigma"].tolist() == pytest.approx([0.2 / 3.2897] * 4, rel=1e-4)


def test_value_bets_are_the_sides_the_model_alone_would_bet_at_that_price():
    rows = R.load_rows_frame("football", _football_rows())
    sides = R.complete(rows, R.market_sides("football", _football_payload()).assign(match_id=1))
    last = R.value_bets(sides, "odds").set_index("side_key")
    assert set(last.index) == {"ft.1x2.X", "ft.ou.2.5.over"}                       # 0,3 × 3,5 y 0,6 × 1,9 pasan de 1; 0,5 × 2,0 no
    assert last.loc["ft.ou.2.5.over", ["odds", "y"]].tolist() == [1.9, 0.0] and last["close_fair"].isna().all()
    first = R.value_bets(sides, "opening").set_index("side_key")
    assert set(first.index) == {"ft.1x2.1", "ft.1x2.X", "ft.ou.2.5.over"}          # a la apertura 0,5 × 2,1 también
    assert first.loc["ft.1x2.1", ["odds", "close_fair"]].tolist() == pytest.approx([2.1, 0.5 / (0.5 + 1 / 3.5 + 0.25)])


# ----------------------------------------------------------------------------- registro de la app

def _football_log():
    base = dict(label="", family="goles", period="ft", p05=0.5, p95=0.7, tier="A", house="Rushbet", flag="Sin valor",
                created_at="2026-12-19T10:00:00", home_name="A", away_name="B", fixture_date="2026-12-19T12:00:00",
                settled_at="2026-12-19T15:00:00", model_version="futbol-v7", w=0.15, close_odd=None, close_at=None)
    return pd.DataFrame([
        dict(base, match_id=1, market_key="ft.ou.2.5.over", prob=0.6, odd=1.9, fair_market=0.5, outcome=1.0),
        dict(base, match_id=1, market_key="ft.ou.1.5.over", prob=0.8, odd=1.2, fair_market=0.79, outcome=1.0),
        dict(base, match_id=1, market_key="ft.btts.yes", prob=0.55, odd=None, fair_market=None, outcome=0.0),        # sin cuota: fuera
        dict(base, match_id=2, market_key="ft.ou.2.5.over", prob=0.6, odd=1.9, fair_market=0.5, outcome=None),       # sin resultado: fuera
        dict(base, match_id=3, market_key="ft.ou.2.5.over", prob=0.4, odd=2.4, fair_market=0.4, outcome=0.0, fixture_date=None)])


def test_football_record_gives_the_rows_the_app_counts_and_their_bets_against_the_close():
    closing = pd.DataFrame([dict(sport="football", match_id=1, market_key="ft.ou.2.5.over", house="bwin", fair=0.55),
                            dict(sport="football", match_id=1, market_key="ft.ou.2.5.over", house="Rushbet", fair=None)])
    rows, bets = R.football_record(_football_log(), closing)
    assert len(rows) == 2 and set(rows["family"]) == {"total"} and set(rows["match_id"]) == {1} and set(rows["source"]) == {R.SOURCE_R}
    assert rows["model"].tolist() == [0.6, 0.8] and rows["fair"].tolist() == [0.5, 0.79] and rows["sigma"].tolist() == pytest.approx([0.2 / 3.2897] * 2, rel=1e-4)
    assert len(bets) == 1 and bets.iloc[0][["odds", "y", "close_fair"]].tolist() == [1.9, 1.0, 0.55]       # 0,8 × 1,2 no llega a 1


def _us_log():
    base = dict(scope="game", n=20, price_label="", odds_fetched_at="", model_version="nba-simple-v3", column=None, excluded=None, w=0.15,
                best_house="rsico", start_utc="2026-12-22T00:00:00Z", mix=0.6)
    return pd.DataFrame([
        dict(base, created_at="2026-12-21T10:00:00Z", game_id=7, family="moneyline", side="home", line=None, model=0.9, fair=0.6, best_odds=1.6),
        dict(base, created_at="2026-12-21T23:00:00Z", game_id=7, family="moneyline", side="home", line=None, model=0.7, fair=0.6, best_odds=1.6),
        dict(base, created_at="2026-12-21T23:00:00Z", game_id=7, family="moneyline", side="away", line=None, model=0.3, fair=0.4, best_odds=2.4),
        dict(base, created_at="2026-12-21T23:00:00Z", game_id=7, family="total", side="over", line=220.5, model=0.5, fair=0.5, best_odds=1.9),
        dict(base, created_at="2026-12-22T01:00:00Z", game_id=7, family="moneyline", side="home", line=None, model=0.1, fair=0.6, best_odds=1.6),
        dict(base, created_at="2026-12-21T23:00:00Z", game_id=8, family="moneyline", side="home", line=None, model=0.7, fair=0.6, best_odds=1.6)])


def test_us_record_keeps_the_last_export_before_the_start_and_one_side_per_market():
    results = pd.DataFrame([dict(game_id=7, hf=110.0, af=100.0, hr=110.0, ar=100.0)])                      # el 8 no tiene resultado
    closing = pd.DataFrame([dict(sport="nba", match_id=7, market_key="moneyline.game.home.", house="bwin", fair=0.65)])
    rows, bets = R.us_record("nba", _us_log(), results, closing)
    assert rows[["family", "match_id", "model", "fair", "y"]].values.tolist() == [["ganador", 7, 0.7, 0.6, 1.0], ["total", 7, 0.5, 0.5, 0.0]]
    assert bets[["family", "odds", "y", "close_fair"]].values.tolist() == [["ganador", 1.6, 1.0, 0.65]]     # 0,7 × 1,6 > 1; el resto no


# ----------------------------------------------------------------------------- piezas del informe

def test_last_matches_are_the_latest_share_in_time():
    rows = pd.DataFrame(dict(match_id=[1, 1, 2, 3, 4, 5], known_at=pd.to_datetime(["2026-01-05"] * 2 + ["2026-01-01", "2026-01-03", "2026-01-04", "2026-01-02"], utc=True)))
    assert sorted(R.last_matches(rows, 0.4)["match_id"].unique()) == [1, 4]                                # los 2 últimos de 5


def test_best_weight_is_the_share_of_the_model_that_would_have_made_the_blend_err_least():
    rows = pd.DataFrame(dict(sport="nba", family="ganador", match_id=range(12), model=0.6, fair=0.5, y=[1.0] * 8 + [0.0] * 4))
    few = rows.head(4).assign(family="total", y=[1.0, 0.0, 1.0, 0.0])
    t = R.best_weight(pd.concat([rows, few]), n_boot=500).set_index("family")
    assert t.loc["ganador", "w"] == pytest.approx(0.2 / 0.12)                  # Σ(modelo − mercado)(resultado − mercado) / Σ(modelo − mercado)²
    assert t.loc["ganador", "w_low"] < t.loc["ganador", "w"] < t.loc["ganador", "w_high"]
    assert t.loc["total", "w"] == pytest.approx(0.0) and np.isnan(t.loc["total", "w_low"])      # 4 partidos: sin intervalo
    same = R.best_weight(rows.assign(model=0.5), n_boot=500).iloc[0]
    assert np.isnan(same["w"])                                                # modelo igual al mercado: no hay peso que medir


def test_matches_needed_grow_with_the_square_of_how_small_the_edge_is():
    """Desviación por partido 0,08; ventaja 0,01; al 5 % con 80 % de potencia: ((1,645 + 0,842) × 0,08 / 0,01)² = 396."""
    assert R.matches_needed(0.08, 0.01, 0.05) == 396
    assert R.matches_needed(0.08, 0.005, 0.05) == pytest.approx(4 * 396, abs=2)
    assert R.matches_needed(0.08, 0.01, 0.05 / 6) > R.matches_needed(0.08, 0.01, 0.05)


def test_curse_table_shows_the_stated_value_of_the_pick_growing_with_the_sides_examined():
    """Mercado = verdad (50 % a cuota 1,90: se pierde un 5 %); el modelo se desvía al azar. Cuantos más lados se miran,
    más promete el elegido, y lo que devuelve no sube."""
    rng = np.random.default_rng(5)
    n = 300 * 20
    sides = pd.DataFrame(dict(sport="nba", match_id=np.repeat(np.arange(300), 20), side_key=np.tile(np.arange(20), 300).astype(str), fair=0.5,
                              model=0.5 + rng.normal(0, 0.05, n), odds=1.9, sigma=0.05, y=(rng.uniform(size=n) < 0.5).astype(float)))
    t = R.curse_table(sides, ks=(1, 5, None), w=1.0, n_boot=500).set_index("k")
    assert list(t.index) == [1, 5, 20] and t["matches"].tolist() == [300] * 3
    assert t.loc[1, "stated"] < t.loc[5, "stated"] < t.loc[20, "stated"] and t.loc[20, "stated"] > 0.10
    assert abs(t.loc[20, "realized"] + 0.05) < 0.15 and t.loc[20, "gap_low"] > 0                          # promete de más, con intervalo
    assert abs(t.loc[20, "corrected"] + 0.05) < 0.03 and t.loc[1, "corrected"] == pytest.approx(t.loc[1, "stated"])
    mixed = R.curse_table(sides, ks=(None,), w=0.15, n_boot=500).iloc[0]
    assert mixed["stated"] < t.loc[20, "stated"]                                                           # la mezcla promete menos


# ----------------------------------------------------------------------------- informe completo

def _folder(tmp_path):
    """Carpeta de datos inventada: 12 partidos de fútbol y 12 de NBA con cuotas de bwin y filas guardadas; registro vacío."""
    data = tmp_path / "data"
    (data / "market_backtest").mkdir(parents=True)
    conn = sqlite3.connect(data / "bwin_history.db")
    conn.execute("CREATE TABLE bwin_lines (sport TEXT, game_id INTEGER, fetched_at TEXT, n_lines INTEGER, payload BLOB)")
    fb, nba = [], []
    for i in range(12):
        day = f"2026-10-{i + 1:02d}"
        conn.execute("INSERT INTO bwin_lines VALUES ('football', ?, '', 3, ?)", (i, gzip.compress(json.dumps(_football_payload(2.0 + i / 50)).encode())))
        conn.execute("INSERT INTO bwin_lines VALUES ('nba', ?, '', 2, ?)", (100 + i, gzip.compress(json.dumps(_nba_payload(1.5 + i / 50)).encode())))
        fb.append(_football_rows(i, day).assign(y=[float(i % 2), 0.0, float(i % 3 == 0)]))
        nba.append(_nba_rows(100 + i, f"{day} 01:00:00", y=float(i % 2)))
    conn.commit()
    conn.close()
    pd.concat(fb).to_csv(data / "market_backtest" / "football_0.csv", index=False)
    pd.concat(nba).to_csv(data / "market_backtest" / "nba_0.csv", index=False)
    return data


def test_report_runs_on_a_data_folder_and_writes_every_section(tmp_path):
    data = _folder(tmp_path)
    text = R.report(data, n_boot=300, tables=tmp_path / "tablas")
    for title in ("## 1. Prueba histórica", "## 2. Qué familias pasan", "## 3. Registro de la app", "## 4. Calibración",
                  "## 5. Otras miradas", "## 6. Cuánto falta", "## 7. El mejor de N"):
        assert title in text
    assert "| ganador | 12 | 24 |" in text and "| total | 12 | 12 |" in text                # fútbol: 1X2 da dos filas por partido
    assert "faltan 176 selecciones y 18 partidos" in text and "sin registro" in text
    saved = pd.read_csv(tmp_path / "tablas" / "familias.csv")
    assert set(saved["sport"]) == {"football", "nba"} and not saved["passes"].any()
    assert R.report(data, n_boot=300) == text                                               # mismas semillas, mismo informe
