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


def _line(market, over, over_open):
    return [dict(market=market, side_key=market + ".over", odds=1.9, opening=1.9, fair=over, fair_open=over_open),
            dict(market=market, side_key=market + ".under", odds=1.9, opening=1.9, fair=1 - over, fair_open=1 - over_open)]


def test_openings_that_move_against_the_last_price_are_dropped():
    """Entre líneas del mismo mercado la probabilidad de un lado solo puede bajar (o solo subir) al subir la línea. Si la
    apertura va al revés que la última cuota, alguna está pegada al lado contrario: ese mercado se queda sin apertura."""
    sides = pd.DataFrame(_line("total.5.5", 0.62, 0.60) + _line("total.6.5", 0.52, 0.54) + _line("total.7.5", 0.38, 0.47)   # 7.5: baja de 6.5 a 7.5… y la apertura no
                         + _line("total.8.5", 0.30, 0.49)                                                                # al revés que la última
                         + _line("spread.-1.5", 0.40, 0.42) + _line("spread.1.5", 0.70, 0.66)                            # coherente
                         + _line("team_total.2.5", 0.55, 0.58)                                                           # una sola línea, mismo favorito
                         + [dict(market="moneyline.None", side_key="moneyline.None.home", odds=1.5, opening=2.9, fair=0.63, fair_open=0.33)])
    clean, bad = R.coherent_openings(sides)
    assert bad == ["total"] and list(clean.columns) == list(sides.columns) and len(clean) == len(sides)
    gone = clean["market"].str.startswith("total.")
    assert clean.loc[gone, ["opening", "fair_open"]].isna().all().all() and clean.loc[~gone, ["opening", "fair_open"]].notna().all().all()
    assert clean["fair"].equals(sides["fair"]) and clean["odds"].equals(sides["odds"])       # la última cuota no se toca
    assert R.coherent_openings(sides[~sides["market"].eq("total.8.5")])[1] == []


def test_an_opening_that_names_the_other_favourite_is_dropped_in_markets_with_a_line():
    """Con una sola línea no hay curva que comprobar. Lo que queda: si la apertura da por favorito al lado contrario que la
    última cuota, no se sabe si el mercado se movió o si la apertura está pegada al otro lado, y no se usa. En el ganador
    (sin línea) no se toca: ahí no se ha visto el defecto."""
    sides = pd.DataFrame(_line("total.5.5", 0.56, 0.42)                                # favorito cambiado: fuera
                         + _line("total.6.5", 0.44, 0.40)                              # mismo favorito y curva coherente con 5.5: se queda
                         + _line("team_total.2.5", 0.50, 0.45)                         # última cuota igualada: no hay favorito que contradecir
                         + [dict(market="moneyline.None", side_key="moneyline.None.home", odds=1.5, opening=2.9, fair=0.63, fair_open=0.33),
                            dict(market="moneyline.None", side_key="moneyline.None.away", odds=2.6, opening=1.4, fair=0.37, fair_open=0.67)])
    clean, bad = R.coherent_openings(sides)
    kept = clean.set_index("side_key")["fair_open"]
    assert bad == ["total"] and kept[["total.5.5.over", "total.5.5.under"]].isna().all()
    assert kept.drop(["total.5.5.over", "total.5.5.under"]).notna().all()


def test_market_sides_drop_the_openings_stored_on_the_wrong_side():
    payload = _football_payload()
    payload["lines"][2]["options"] = [_option(1, "Más de", 3.0, 1.36), _option(2, "Menos de", 1.36, 3.0)]   # apertura del 3.5 cambiada de lado
    found = []
    s = R.market_sides("football", payload, defects=found).set_index("side_key")
    assert found == ["ft.ou"] and s.loc[["ft.ou.2.5.over", "ft.ou.3.5.under"], "fair_open"].isna().all()
    assert s.loc["ft.1x2.1", "fair_open"] > 0 and s.loc["ft.ou.3.5.over", "odds"] == 3.0
    rows = R.load_rows_frame("football", _football_rows(1)).assign(match_id=1)
    kept = R.without_bad_openings(rows, s.reset_index().assign(match_id=1)).set_index("side_key")
    assert np.isnan(kept.loc["ft.ou.2.5.over", "fair_open"]) and kept.loc["ft.1x2.1", "fair_open"] == pytest.approx(0.46)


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


def test_gate_rows_judge_each_sport_as_its_own_app_does():
    """Evidencia = filas de la prueba histórica + registro del deporte; dos revisiones: la vigente y la siguiente."""
    rng = np.random.default_rng(4)
    lean = np.clip(rng.normal(0, 0.2, 240), -0.45, 0.45)
    won = (rng.uniform(size=240) < 0.5 + 0.9 * lean).astype(float)                    # el desvío del modelo acierta casi entero
    start = pd.Timestamp("2026-09-01", tz="UTC")
    rows = pd.DataFrame(dict(sport="nba", family="ganador", match_id=np.arange(240), model=0.5 + lean, fair=0.5, y=won,
                             known_at=start + pd.to_timedelta(np.arange(240) // 4, unit="D")))
    t = R.gate_rows({"nba": rows}, {}, "2026-10-20", n_boot=400).set_index("family").loc["ganador"]
    assert (t["sport"], t["in_force"], t["next"]) == ("nba", "2026-10-01", "2026-11-01")
    assert (t["n_in_force"], bool(t["proven_in_force"])) == (120, False)                # el 1/10 solo había 120 selecciones
    assert (t["matches"], t["n"], bool(t["examined"])) == (240, 240, True) and t["diff"] < 0 and bool(t["proven"])
    assert t["needed"] < 0 and t["diff"] <= t["needed"]                                # lo que hacía falta, y lo tiene
    record = {"nba": {"rows": rows.iloc[:8].assign(model=0.5, source="registro")}}     # 8 partidos también en el registro: ganan y cuentan una vez
    again = R.gate_rows({"nba": rows}, record, "2026-10-20", n_boot=400).set_index("family").loc["ganador"]
    assert (again["matches"], again["n"]) == (240, 240) and again["diff"] != t["diff"]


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
    assert "Revisión vigente: 01/10/2026" in text and "siguiente: 01/11/2026" in text       # último dato: 12/10/2026
    assert "Aperturas descartadas" in text and "archivo de evidencia de la app" not in text
    saved = pd.read_csv(tmp_path / "tablas" / "puerta.csv")
    assert set(saved["sport"]) == {"football", "nba"} and not saved["proven"].any() and not saved["examined"].any()
    alone = pd.read_csv(tmp_path / "tablas" / "familias.csv")
    assert set(alone["sport"]) == {"football", "nba"} and not alone["passes"].any()
    assert R.report(data, n_boot=300) == text                                               # mismas semillas, mismo informe
    file = tmp_path / "evidencia.csv"                                                       # el archivo que lee la app, si se da
    pd.DataFrame(dict(sport="nba", family="ganador", day=[f"2026-09-{d:02d}" for d in range(1, 31)], source="x", match_id=range(30), n=8, matches=1,
                      sxy=[0.01, -0.01] * 15, sxx=0.02, se_model=1.9, se_market=2.0)).to_csv(file, index=False)   # el desvío acierta un día sí y otro no
    with_file = R.report(data, n_boot=300, evidence_file=file, tables=tmp_path / "tablas2")
    assert "archivo de evidencia de la app" in with_file
    app = pd.read_csv(tmp_path / "tablas2" / "puerta_app.csv").set_index(["sport", "family"])
    assert app.loc[("nba", "ganador"), "n"] == 240 and bool(app.loc[("nba", "ganador"), "examined"])        # el archivo (el registro está vacío)
    assert app.loc[("nba", "ganador"), "n_in_force"] == 240 and not app["proven"].any()
