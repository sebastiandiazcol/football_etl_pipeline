"""Herramienta que mide cuánto cobra la casa en las escaleras de jugador (`tools/ladder_check.py`)."""
import os

import numpy as np
import pandas as pd
import pytest

from tests.test_ladder_margin import FAST, synthetic
from tools import ladder_check as check

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures", "sports")
RAW = [(h, os.path.join(FIXTURES, f"kambi_nba_ladders_{h}.json")) for h in ("rsico", "betplay")]
AT = "2026-12-23T16:36:00Z"


@pytest.fixture
def cfg():
    from sports.config import load_sport

    return load_sport("nba")


def test_raw_answers_of_one_run_are_one_capture(cfg):
    """Las respuestas de las dos casas que se pasan juntas son una sola consulta: comparten hora y se prestan el ancla."""
    table = check.add_capture(None, check.read_raw(cfg, RAW, AT), cfg)
    assert len(table) == 32 and set(table["fetched_at"]) == {AT} and set(table["house"]) == {"rsico", "betplay"}
    pr = table[(table.family == "player_pr") & (table.house == "rsico")]
    assert set(pr["anchor_house"]) == {"betplay"} and set(pr["stat"]) == {"pr"} and set(pr["kind"]) == {"ladder"}
    assert set(table["event_id"]) == {1028754430}


def test_table_grows_with_each_capture_and_never_repeats(cfg, tmp_path):
    path = str(tmp_path / "sub" / "escalones.csv")
    rows = check.read_raw(cfg, RAW, AT)
    table = check.add_capture(check.load_table(path), rows, cfg)                   # la tabla aún no existe
    check.save_table(table, path)
    assert b"\r" not in open(path, "rb").read()
    again = check.add_capture(check.load_table(path), rows, cfg)                   # lo mismo otra vez: nada nuevo
    assert len(again) == len(table) == 32
    later = check.add_capture(again, check.read_raw(cfg, RAW, "2026-12-23T22:00:00Z"), cfg)
    assert len(later) == 64 and later["fetched_at"].nunique() == 2
    check.save_table(later.assign(cost_measured=0.05), path)                       # las columnas medidas se recalculan
    loaded = check.load_table(path)
    assert len(loaded) == 64 and "cost_measured" not in loaded and loaded["rung"].dtype.kind == "i"
    assert loaded["anchor_line"].notna().all() and loaded["event_id"].dtype.kind == "i"


def test_only_the_last_capture_of_each_game_is_measured(cfg):
    table = check.add_capture(None, check.read_raw(cfg, RAW, AT), cfg)
    table = check.add_capture(table, check.read_raw(cfg, RAW[:1], "2026-12-23T22:00:00Z"), cfg)
    last = check.last_capture(table)
    assert len(table) == 48 and set(last["fetched_at"]) == {"2026-12-23T22:00:00Z"} and len(last) == 16


def test_stored_snapshot_is_read_like_a_raw_answer(cfg, tmp_path, monkeypatch):
    """Lo que guarda la app en su historial local sirve igual que la respuesta original."""
    import json

    from sqlalchemy import create_engine

    from sports import ladders, odds_store
    from sports.odds import SportOdds, devig, parse_event

    path = str(tmp_path / "odds.db").replace("\\", "/")
    engine = create_engine("sqlite:///" + path)
    monkeypatch.setattr(odds_store, "_target", lambda cfg: (engine, odds_store.LOCAL_TABLE))
    frames = []
    for house, file in RAW:
        payload = json.load(open(file, encoding="utf-8"))
        frames += [parse_event(cfg, payload, house), ladders.read(cfg, payload, house)[0]]
    by_house = devig(pd.concat(frames, ignore_index=True))
    odds = SportOdds("ok", 1028754430, "Atlanta Hawks - Detroit Pistons", pd.Timestamp(AT).to_pydatetime(), by_house.iloc[:0], by_house)
    assert odds_store.save_snapshot(cfg, 4812999, "2026-12-24T00:00:00Z", odds) == len(by_house)
    late = SportOdds("ok", 1028754430, "x", pd.Timestamp("2026-12-24T00:30:00Z").to_pydatetime(), by_house.iloc[:0], by_house)
    odds_store.save_snapshot(cfg, 4812999, "2026-12-24T00:00:00Z", late)           # ya empezado: no cuenta
    engine.dispose()
    rows = check.read_store(path)
    assert set(rows["fetched_at"]) == {AT}
    from_store, from_raw = (check.add_capture(None, r, cfg) for r in (rows, check.read_raw(cfg, RAW, AT)))
    cols = ["house", "participant", "family", "rung", "odds", "anchor_house", "anchor_line", "anchor_over", "anchor_under"]
    pd.testing.assert_frame_equal(from_store[cols].reset_index(drop=True), from_raw[cols].reset_index(drop=True))


def test_measure_finds_the_margin_used_to_make_the_prices():
    """Precios hechos con un margen conocido (nivel 7,4 %, el mismo corte en cada precio): la herramienta lo encuentra,
    con su intervalo, y lo dice en palabras."""
    table = pd.concat([synthetic(0.074, 1.0, seed=3),
                       synthetic(0.074, 1.0, seed=4, scale=2.0, family="player_points", stat="pts", mean=(12.0, 26.0))],
                      ignore_index=True)
    m = check.measure(table, resamples=300, **FAST)
    fit = m["fit"]
    assert m["unit"] == ["player_rebounds"] and fit["players"] == 14 and fit["ladders"] == 14
    assert fit["t"] == pytest.approx(1.0, abs=0.21) and fit["t_low"] <= fit["t"] <= fit["t_high"]
    assert fit["c"] == pytest.approx(0.074, abs=0.003) and fit["rms"] < 0.45 < fit["flat"]["rms"]
    by = m["by_family"].set_index("family")
    assert by.loc["player_points", "scale"] > 1.0 and by.loc["player_rebounds", "scale"] == 1.0   # puntos: de a más de uno
    assert pd.isna(by.loc["player_points", "t"]) and by.loc["player_rebounds", "t"] == fit["t"]
    price = m["by_price"].set_index("band")
    assert price["rungs"].sum() == len(table) and list(price.index) == [b[0] for b in check.BANDS]
    assert price.loc["1.30 a 1.60", "cost_measured"] < price.loc["1.30 a 1.60", "cost_flat"] < price.loc["más de 3.50", "cost_measured"]
    seen = price[price["rungs"] > 0]
    assert len(seen) >= 4 and ((seen["low"] <= seen["cost_measured"] + 1e-9) & (seen["cost_measured"] <= seen["high"] + 1e-9)).all()
    assert seen["cost_measured"].is_monotonic_increasing and seen["low"].is_monotonic_increasing    # cada rango con su intervalo
    rungs = m["rungs"]
    assert len(rungs) == len(table) and (rungs["p_fit"] - rungs["true_p"]).abs().max() < 0.03
    assert {"fair_flat", "fair_cut", "fair_measured", "cost_flat", "cost_cut", "cost_measured", "p_fit", "steps_off", "level"} <= set(rungs)
    text = check.report(m)
    for piece in ("reparto", "nivel", "pasos de precio", "1.30 a 1.60", "player_rebounds", "No se ha liquidado ningún escalón"):
        assert piece in text, piece
    assert "tiene valor" not in text and "le gana" not in text


def test_with_few_players_nothing_is_fitted_but_the_main_line_is_still_compared(cfg):
    table = check.add_capture(None, check.read_raw(cfg, RAW, AT), cfg)
    m = check.measure(table, resamples=50, **FAST)
    assert m["fit"] is None and m["main_line"]["n"] == 2 and m["main_line"]["same"] == 2 and m["players"] == 2
    assert m["houses"] == {"compared": 16, "same": 16}
    assert m["rungs"]["cost_flat"].notna().all() and m["rungs"]["cost_measured"].isna().all()
    text = check.report(m)
    assert "no alcanza para medir el reparto" in text and "2 de 2" in text


def test_real_width_gives_a_second_measure_that_does_not_fit_the_margin():
    """Con partidos reales: la anchura de la distribución sale de lo que hacen los jugadores, no de los precios."""
    table = synthetic(0.074, 1.0, seed=3)
    rng = np.random.default_rng(8)
    games = pd.DataFrame({"player_id": np.repeat(np.arange(80), 30), "seconds": 1900.0,
                          "start_utc": np.tile(pd.date_range("2026-10-20", periods=30, freq="2D").strftime("%Y-%m-%dT%H:%M:%SZ"), 80)})
    mean = np.repeat(rng.uniform(4, 11, 80), 30)
    games["reb"] = rng.negative_binomial(20, 20 / (20 + mean))              # la anchura con que se hicieron los precios: 8 a 40
    m = check.measure(table, resamples=300, games=games, prop_stats={"player_rebounds": ["reb"]}, **FAST)
    real = m["real"]["player_rebounds"]
    assert real["players"] == 80 and 8 < real["r"] < 45
    price = m["by_price"].set_index("band")
    assert price.loc["1.30 a 1.60", "cost_real"] == pytest.approx(price.loc["1.30 a 1.60", "cost_measured"], abs=0.02)
    assert price.loc["más de 3.50", "cost_real"] > price.loc["1.30 a 1.60", "cost_real"]
    assert price.loc["1.30 a 1.60", "real_low"] <= price.loc["1.30 a 1.60", "cost_real"] <= price.loc["1.30 a 1.60", "real_high"]
    assert "partidos reales" in check.report(m)


def test_command_line_adds_the_capture_and_prints_the_report(tmp_path, capsys):
    path = str(tmp_path / "escalones.csv")
    args = ["--sport", "nba", "--table", path, "--at", AT, "--resamples", "50", "--raw"] + [f"{h}={f}" for h, f in RAW]
    assert check.main(args) == 0
    out = capsys.readouterr().out
    assert "32 escalones" in out and "no alcanza para medir el reparto" in out
    saved = pd.read_csv(path)
    assert len(saved) == 32 and "cost_flat" in saved and b"\r" not in open(path, "rb").read()
    assert check.main(["--sport", "nba", "--table", path]) == 0                    # sin nada nuevo: mide lo que hay
    assert len(pd.read_csv(path)) == 32


def test_report_prints_on_a_windows_console(tmp_path, monkeypatch):
    """La consola de Windows (cp1252) no tiene todos los signos: el informe sale igual, sin romperse."""
    import io
    import sys

    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))
    args = ["--sport", "nba", "--table", str(tmp_path / "t.csv"), "--at", AT, "--resamples", "20", "--raw"] + [f"{h}={f}" for h, f in RAW]
    assert check.main(args) == 0
    sys.stdout.flush()
    assert "ESCALERAS DE JUGADOR" in raw.getvalue().decode("cp1252")
    table = synthetic(0.074, 1.0, seed=3)
    check.report(check.measure(table, resamples=50, **FAST)).encode("cp1252")       # también con el ajuste completo
