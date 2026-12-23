"""Puente de jugadores (pieza común de NBA y NHL). Cada línea de jugador sale con el modelo que dio sus números y por
qué; un motor que falla, o que toca lo que no debe, deja las filas de hoy y lo dice. Se prueba con un motor de mentira."""
import dataclasses
from datetime import datetime, timezone

import pandas as pd
import pytest

from tests.test_fase1_props import _odds, _row, _world

SIMPLE = "nba-simple-v3"
FAKE = "tests.test_player_bridge:fake_bridge"
NOW = datetime(2027, 1, 20, 15, 0, tzinfo=timezone.utc)


def fake_bridge(cfg, props, pg, tg, view, extras):
    """Motor de mentira: `view["fake"]` dice qué hace y en `view["calls"]` queda con qué lo llamaron (pytest y el
    puente cargan este archivo con nombres distintos: una lista del módulo no serviría)."""
    view.setdefault("calls", []).append(dict(cfg=cfg, props=[dict(r) for r in props], pg=pg, tg=tg, extras=extras))
    mode = view.get("fake", "ok")
    out = [{**r, "model": 0.9, "ci90": (0.85, 0.95), "proj": 99.0, "n": 33, "model_name": "falso-v1",
            "why": "motor de mentira"} for r in props]
    if mode == "raise":
        raise RuntimeError("se rompió el motor")
    if mode == "spoil":
        for r in props:
            r["model"] = -1.0
            r["line"] = -1.0
        raise RuntimeError("se rompió a medias")
    if mode == "drop":
        return out[:-1]
    if mode == "add":
        return out + [dict(out[0])]
    if mode == "swap":
        return out[::-1]
    if mode == "unnamed":
        return [{k: v for k, v in r.items() if k != "model_name"} for r in out]
    if mode == "silent":
        return [{**r, "why": "  "} for r in out]
    if mode == "not_rows":
        return "nada"
    if mode.startswith("touch:"):
        key = mode.split(":", 1)[1]
        out[0][key] = 123456
    return out


def _cfg(**dossier):
    from sports.config import load_sport

    cfg = load_sport("nba")
    return dataclasses.replace(cfg, raw={**cfg.raw, "dossier": {**cfg.raw["dossier"], **dossier}})


def _setup(**dossier):
    from sports.dossier import player_props, players

    cfg = _cfg(**dossier)
    tg, pg = _world(30)
    plist = [{**p, "is_home": True} for p in players(cfg, pg, tg, 10, "Phoenix Suns")]
    props = player_props(cfg, _odds([_row("player_points", 17.5), _row("player_rebounds", 4.5)]), plist, pg, tg)
    assert len(props) == 2 and all(r["model"] is not None for r in props)
    return cfg, props, pg, tg


def _apply(mode="ok", extras=None, **dossier):
    from sports import player_bridge

    cfg, props, pg, tg = _setup(**dossier)
    before = [dict(r) for r in props]
    view = {"game_id": 7, "fake": mode}
    out = player_bridge.apply(cfg, props, pg, tg, view, extras)
    assert props == before                                  # las filas que entran no se tocan nunca
    return before, out, view.get("calls", [])


def _assert_today(before, out, *words):
    """Las filas de hoy, con el nombre del modelo simple y un motivo en palabras llanas."""
    assert [{k: v for k, v in r.items() if k not in ("model_name", "why")} for r in out] == before
    for r in out:
        assert r["model_name"] == SIMPLE
        assert "modelo simple" in r["why"].lower() and SIMPLE in r["why"]
        for w in words:
            assert w in r["why"]


def test_each_row_says_whose_it_is():
    """El motor necesita saber de qué jugador es cada fila: el nombre de la casa no basta."""
    _, props, pg, _ = _setup()
    assert [r["player_id"] for r in props] == [0, 0]
    assert all(isinstance(r["player_id"], int) for r in props)


def test_without_a_bridge_rows_keep_todays_numbers_and_say_so():
    before, out, calls = _apply()
    _assert_today(before, out, "no tiene motor de jugadores")
    assert calls == []


def test_the_bridge_gets_the_rows_and_its_numbers_come_out():
    before, out, calls = _apply(extras={"ref": 1}, player_bridge=FAKE)
    assert len(calls) == 1
    c = calls[0]
    assert c["props"] == before and c["extras"] == {"ref": 1}
    assert c["cfg"].key == "nba" and len(c["pg"]) and len(c["tg"])
    assert [(r["model"], r["ci90"], r["proj"], r["n"], r["model_name"], r["why"]) for r in out] == \
        [(0.9, (0.85, 0.95), 99.0, 33, "falso-v1", "motor de mentira")] * 2
    for b, r in zip(before, out):                           # y lo demás, igual que hoy
        assert {k: r[k] for k in b if k not in ("model", "ci90", "proj", "n")} == \
            {k: v for k, v in b.items() if k not in ("model", "ci90", "proj", "n")}


def test_a_bridge_that_fails_leaves_todays_rows_and_the_reason():
    before, out, _ = _apply("raise", player_bridge=FAKE)
    _assert_today(before, out, "falló", "se rompió el motor")


def test_a_bridge_that_fails_halfway_cannot_spoil_the_rows():
    before, out, _ = _apply("spoil", player_bridge=FAKE)
    _assert_today(before, out, "falló")


@pytest.mark.parametrize("mode", ["drop", "add", "swap", "not_rows"])
def test_a_bridge_may_not_add_remove_or_reorder_rows(mode):
    before, out, _ = _apply(mode, player_bridge=FAKE)
    _assert_today(before, out, "no cuadran")


@pytest.mark.parametrize("key", ["line", "kambi_line", "fair", "best_odds", "best_house", "hits15", "n15", "hits_season",
                                 "n_season_lines", "hits_similar", "n_similar", "hits_venue", "n_venue", "player_id",
                                 "name", "team", "family"])
def test_a_bridge_may_not_touch_line_prices_or_hits(key):
    before, out, _ = _apply(f"touch:{key}", player_bridge=FAKE)
    _assert_today(before, out, "no cuadran", key)


@pytest.mark.parametrize("mode", ["unnamed", "silent"])
def test_a_bridge_must_name_its_model_and_say_why_on_every_row(mode):
    before, out, _ = _apply(mode, player_bridge=FAKE)
    _assert_today(before, out, "no cuadran")


@pytest.mark.parametrize("spec", ["no.existe.modulo:funcion", "tests.test_player_bridge:no_existe", "sin_dos_puntos", 7])
def test_a_bridge_that_cannot_be_loaded_falls_back(spec):
    before, out, _ = _apply(player_bridge=spec)
    _assert_today(before, out, "no se pudo cargar")


def test_an_empty_price_left_as_it_was_is_not_a_change():
    from sports import player_bridge

    cfg, props, pg, tg = _setup(player_bridge=FAKE)
    props[0]["best_odds"] = float("nan")
    out = player_bridge.apply(cfg, props, pg, tg, {"fake": "ok"})
    assert [r["model_name"] for r in out] == ["falso-v1"] * 2


def test_no_rows_no_call():
    from sports import player_bridge

    view = {"fake": "raise"}
    assert player_bridge.apply(_cfg(player_bridge=FAKE), [], pd.DataFrame(), pd.DataFrame(), view) == []
    assert "calls" not in view


# ------------------------------------------------------------------------- dato adicional del deporte

def fake_extras(cfg):
    if cfg.raw["dossier"].get("fake_extras_fail"):
        raise OSError("tabla sin leer")
    return {"sport": cfg.key, "age_days": 2}


def test_extras_absent_declared_and_failing():
    from sports import player_bridge as pb

    assert pb.load_extras(_cfg()) is None and pb.extras_reason(_cfg()) is None
    ok = _cfg(player_extras="tests.test_player_bridge:fake_extras")
    assert pb.load_extras(ok) == {"sport": "nba", "age_days": 2} and pb.extras_reason(ok) is None
    bad = _cfg(player_extras="tests.test_player_bridge:fake_extras", fake_extras_fail=True)
    assert pb.load_extras(bad) is None                      # nunca rompe la exportación
    assert "tabla sin leer" in pb.extras_reason(bad) and "OSError" in pb.extras_reason(bad)
    assert pb.load_extras(_cfg(player_extras="no.existe:f")) is None and "no.existe" in pb.extras_reason(_cfg())
    assert pb.load_extras(ok) is not None and pb.extras_reason(ok) is None      # el motivo no sobrevive a una lectura buena


# ------------------------------------------------------------------------- dentro del dossier

def _dossier(sport_json, mode="ok", extras=None, **dossier):
    from sports.dossier import build_dossier
    from tests.test_sports_dossier import _odds as kambi_odds, _players, _view
    from tests.test_sports_model_nba import synthetic

    tg = synthetic(days=60).assign(season_num=87)
    tg = tg.assign(start_utc=pd.to_datetime(tg.start_utc) + pd.Timedelta(days=30))
    pg = _players(tg, ["pts", "reb", "ast", "fg3m"], "seconds", 60)
    odds = kambi_odds(sport_json, "nba")
    m = odds.markets
    one = m[(m["family"] == "player_points") & (m["side"] == "over") & (m["scope"] == "game")].iloc[[0]]
    odds.markets = pd.concat([m, one.assign(participant="Jugador 1000", line=6.5)], ignore_index=True)
    view = {**_view(10, 1), "fake": mode}
    d = build_dossier(_cfg(**dossier), view, tg, pg, odds, now=NOW, player_extras=extras)
    return {**d, "calls": view.get("calls", [])}


def _table_row(md: str, name: str) -> dict:
    lines = md.split("### Líneas de jugador de hoy")[1].split("## 10.")[0].splitlines()
    table = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines if ln.startswith("|")]
    return next(dict(zip(table[0], row)) for row in table[2:] if name in row)


def test_dossier_rows_and_table_name_the_model(sport_json):
    d = _dossier(sport_json, extras={"ref": 2}, player_bridge=FAKE)
    assert len(d["calls"]) == 1 and d["calls"][0]["extras"] == {"ref": 2}
    row = next(r for r in d["json"]["props"] if r["name"] == "Jugador 1000")
    assert (row["model"], row["model_name"], row["why"], row["player_id"]) == (0.9, "falso-v1", "motor de mentira", 1000)
    assert _table_row(d["md"], "Jugador 1000")["Modelo usado"] == "falso-v1"
    assert "motor de mentira" not in d["md"]                # el porqué completo va en el JSON


def test_dossier_without_a_bridge_names_the_simple_model(sport_json):
    d = _dossier(sport_json)
    row = next(r for r in d["json"]["props"] if r["name"] == "Jugador 1000")
    assert row["model_name"] == SIMPLE and "modelo simple" in row["why"].lower()
    assert _table_row(d["md"], "Jugador 1000")["Modelo usado"] == SIMPLE


def test_dossier_survives_a_bridge_that_fails(sport_json):
    today = _dossier(sport_json)
    d = _dossier(sport_json, mode="raise", player_bridge=FAKE)
    strip = lambda rows: [{k: v for k, v in r.items() if k != "why"} for r in rows]  # noqa: E731
    assert strip(d["json"]["props"]) == strip(today["json"]["props"])
    assert "se rompió el motor" in next(r for r in d["json"]["props"] if r["name"] == "Jugador 1000")["why"]
    assert d["md"] == today["md"]                           # el mismo archivo de hoy; el motivo, en el JSON


def test_export_asks_for_the_sports_extras(sport_dbs, monkeypatch):
    """`service.export_dossier` pide el dato adicional del deporte y se lo pasa al dossier."""
    from sports import dossier, player_bridge
    from tests.test_fase1_historial import _export, _league, _view

    seen = {}
    real = dossier.build_dossier

    def spy(*a, **k):
        seen.update(k)
        return real(*a, **k)

    _league(sport_dbs)
    monkeypatch.setattr(dossier, "build_dossier", spy)
    monkeypatch.setattr(player_bridge, "load_extras", lambda cfg: {"asked_for": cfg.key})
    assert _export(monkeypatch, _view())["status"] == "ok"
    assert seen["player_extras"] == {"asked_for": "nhl"}
