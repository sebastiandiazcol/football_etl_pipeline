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

    cfg = load_sport("nba")                                 # sin el motor que el deporte declare: aquí se prueba el puente
    base = {k: v for k, v in cfg.raw["dossier"].items() if k not in ("player_bridge", "player_extras", "player_table", "player_notes",
                                                                       "player_simulation")}
    return dataclasses.replace(cfg, raw={**cfg.raw, "dossier": {**base, **dossier}})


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

def _dossier(sport_json, mode="ok", extras=None, table="ok", **dossier):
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
    view = {**_view(10, 1), "fake": mode, "fake_table": table}
    d = build_dossier(_cfg(**dossier), view, tg, pg, odds, now=NOW, player_extras=extras)
    return {**d, "calls": view.get("calls", []), "table_calls": view.get("table_calls", [])}


def _table_row(md: str, name: str, title: str = "### Líneas de jugador de hoy", end: str = "## 10.") -> dict:
    lines = md.split(title)[1].split(end)[0].splitlines()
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
    assert _no_calc(d["json"]["selections"]) == _no_calc(today["json"]["selections"])
    assert _md_no_calc(d["md"]) == _md_no_calc(today["md"])  # el archivo de hoy; solo cambia lo que dice del cálculo


# ------------------------------------------------------------------------- «Cálculo» de cada selección (sección 10)

ONLY = dict(calc="jugador", calc_name="cálculo simple de jugadores", calc_why="único cálculo de jugadores")
CALC = ("calc", "calc_name", "calc_why")


def _no_calc(rows):
    return [{k: v for k, v in r.items() if k not in CALC} for r in rows]


def _md_no_calc(md: str) -> str:
    """El archivo sin lo que dice de qué cálculo hizo cada fila de jugador (columna «Cálculo» y su leyenda)."""
    lines = [ln for ln in md.splitlines() if not ln.startswith("Cálculos de las filas de hoy")]
    return "\n".join(lines).replace("| jugador (respaldo) |", "| jugador |").replace("| jugador (motor) |", "| jugador |")


def _legend(md: str) -> str:
    return next(ln for ln in md.splitlines() if ln.startswith("Cálculos de las filas de hoy"))


def test_calculation_without_an_engine_is_the_simple_one_untouched():
    """Deporte sin motor declarado, o fila que no pasó por el puente: el modelo simple es el único cálculo."""
    from sports import player_bridge as pb

    cfg = _cfg()
    got = pb.calculation(cfg, pb.fallback(cfg, [dict(name="Ana")], pb.NO_BRIDGE)[0], ONLY)
    assert got == ONLY and got is not ONLY
    assert pb.calculation(_cfg(player_bridge=FAKE), dict(name="sin pasar por el puente"), ONLY) == ONLY


def test_calculation_of_a_backup_row_says_why_the_engine_was_not_used():
    from sports import player_bridge as pb

    cfg = _cfg(player_bridge=FAKE)
    row = pb.fallback(cfg, [dict(name="Ana")], "el motor de jugadores falló (RuntimeError: se rompió)")[0]
    assert row["why"] == pb.simple_why(cfg, "el motor de jugadores falló (RuntimeError: se rompió)")
    assert pb.calculation(cfg, row, ONLY) == dict(
        calc="jugador (respaldo)", calc_name=ONLY["calc_name"],
        calc_why="modelo simple de respaldo: el motor de jugadores falló (RuntimeError: se rompió)")
    free = pb.calculation(cfg, dict(model_name=SIMPLE, why="No hubo datos."), ONLY)       # frase propia del motor: entera
    assert free == dict(calc="jugador (respaldo)", calc_name=ONLY["calc_name"], calc_why="modelo simple de respaldo: No hubo datos")


def test_calculation_of_an_engine_row_names_the_engine_and_not_the_rows_own_story():
    """El `why` de una fila del motor cuenta lo de ese jugador (partidos, minutos…): en la leyenda saldría una entrada
    por fila. La leyenda lleva lo que es igual para todas: qué cálculo es y por qué ese."""
    from sports import player_bridge as pb

    cfg = _cfg(player_bridge=FAKE)
    story = "Motor (falso-v1): 27 partidos; minutos esperados 32.5."
    got = pb.calculation(cfg, dict(model_name="falso-v1", why=story), ONLY)
    assert got["calc"] == "jugador (motor)" and "falso-v1" in got["calc_name"] and got["calc_why"]
    assert "27 partidos" not in got["calc_name"] + got["calc_why"]
    assert got == pb.calculation(cfg, dict(model_name="falso-v1", why="otra historia."), ONLY)
    own = pb.calculation(cfg, dict(model_name="falso-v1", why=story, calc_name="ritmo × minutos", calc_why="conoce su posición"), ONLY)
    assert own == dict(calc="jugador (motor)", calc_name="ritmo × minutos", calc_why="conoce su posición")


def test_dossier_selections_and_legend_say_which_calculation_made_each_player_row(sport_json):
    from sports.dossier import PLAYER_CALC

    def player_rows(d):
        rows = [s for s in d["json"]["selections"] if s["kind"] == "player"]
        assert rows and any(s["ref"] for s in rows)         # alguna sale impresa: la leyenda habla de ella
        return rows

    today = _dossier(sport_json)
    assert all({k: s[k] for k in CALC} == PLAYER_CALC for s in player_rows(today))
    assert "**jugador** = " in _legend(today["md"]) and "único cálculo de jugadores" in _legend(today["md"])

    d = _dossier(sport_json, player_bridge=FAKE)
    assert {(s["calc"], s["calc_name"]) for s in player_rows(d)} == {("jugador (motor)", "motor de jugadores falso-v1")}
    assert _legend(d["md"]).count("**jugador (motor)** = motor de jugadores falso-v1 (") == 1
    assert "**jugador** = " not in _legend(d["md"]) and "único cálculo de jugadores" not in d["md"]
    assert "| jugador (motor) |" in d["md"]

    broken = _dossier(sport_json, mode="raise", player_bridge=FAKE)
    assert {s["calc"] for s in player_rows(broken)} == {"jugador (respaldo)"}
    assert all(s["calc_name"] == PLAYER_CALC["calc_name"] and "se rompió el motor" in s["calc_why"] for s in player_rows(broken))
    assert f"**jugador (respaldo)** = {PLAYER_CALC['calc_name']} (modelo simple de respaldo: el motor de jugadores falló" in _legend(broken["md"])
    assert "único cálculo de jugadores" not in broken["md"]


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


# ------------------------------------------------------------------------- tabla de jugadores (sección 9) y notas

TABLE = "tests.test_player_bridge:fake_table"
NOTES = "tests.test_player_bridge:fake_notes"


def fake_table(cfg, plist, props, pg, tg, view, extras):
    """Motor de mentira para la tabla de jugadores: `view["fake_table"]` dice qué hace."""
    view.setdefault("table_calls", []).append(dict(n=len(plist), props=[dict(r) for r in props], extras=extras))
    mode = view.get("fake_table", "ok")
    out = [{**p, "exp_minutes": 33.3, "minutes_n": 21, "model_name": "falso-v1", "why": "motor de mentira",
            "stats": {c: (None if st is None else {**st, "proj": 7.7}) for c, st in p["stats"].items()}} for p in plist]
    if mode == "raise":
        raise RuntimeError("se rompió la tabla")
    if mode == "spoil_lines":
        for r in props:
            r["line"] = r["model"] = -1.0
    if mode == "spoil":
        for p in plist:
            p["exp_minutes"] = -1.0
            for st in p["stats"].values():
                if st is not None:
                    st["season"] = -1.0
        raise RuntimeError("se rompió a medias")
    if mode == "drop":
        return out[:-1]
    if mode == "swap":
        return out[::-1]
    if mode == "unnamed":
        return [{k: v for k, v in p.items() if k != "why"} for p in out]
    if mode == "no_stat":
        out[0]["stats"] = {c: st for c, st in out[0]["stats"].items() if c != "reb"}
    if mode.startswith("touch:"):
        out[0][mode.split(":", 1)[1]] = 123456
    if mode.startswith("stat:"):
        out[0]["stats"]["pts"][mode.split(":", 1)[1]] = 123456
    if mode == "stat_to_none":
        out[0]["stats"]["pts"] = None
    if mode == "stat_not_a_dict":
        out[0]["stats"]["pts"] = 7.7
    if mode == "stat_from_none":                            # inventa una estadística que los datos no traen
        out[0]["stats"]["blk"] = {"label": "Tapones", "proj": 1.0}
    return out


def fake_notes(cfg, plist, props, extras, now):
    if (extras or {}).get("notes") == "raise":
        raise RuntimeError("sin notas")
    if (extras or {}).get("notes") == "spoil":
        for r in [*plist, *props]:
            r["model_name"] = r["name"] = "estropeado"
    return dict(sources=[("Valores del motor de mentira", "cálculo propio", f"{len(plist)} jugadores, {now:%d/%m/%Y}")],
                alerts=["- Aviso del motor de mentira."], method=["Nota del motor de mentira.", ""])


def _players_setup(**dossier):
    from sports.dossier import players

    cfg, props, pg, tg = _setup(**dossier)
    return cfg, [{**p, "is_home": True} for p in players(cfg, pg, tg, 10, "Phoenix Suns")], props, pg, tg


def _apply_players(mode="ok", extras=None, **dossier):
    import copy

    from sports import player_bridge

    cfg, plist, props, pg, tg = _players_setup(**dossier)
    before = copy.deepcopy(plist)
    view = {"game_id": 7, "fake_table": mode}
    out = player_bridge.apply_players(cfg, plist, props, pg, tg, view, extras)
    assert plist == before                                  # las filas que entran no se tocan nunca
    return before, out, view.get("table_calls", [])


def test_players_without_a_bridge_keep_todays_numbers_and_say_so():
    before, out, calls = _apply_players()
    _assert_today(before, out, "no tiene motor de jugadores")
    assert calls == [] and len(out) == 7


def test_the_table_bridge_gets_players_and_lines_and_its_numbers_come_out():
    before, out, calls = _apply_players(extras={"ref": 3}, player_table=TABLE)
    assert len(calls) == 1 and calls[0]["n"] == 7 and calls[0]["extras"] == {"ref": 3}
    assert [r["family"] for r in calls[0]["props"]] == ["player_points", "player_rebounds"]   # las líneas, para cuadrar con ellas
    for b, p in zip(before, out):
        assert (p["exp_minutes"], p["minutes_n"], p["model_name"], p["why"]) == (33.3, 21, "falso-v1", "motor de mentira")
        assert p["stats"]["pts"]["proj"] == 7.7 and p["stats"]["pts"]["season"] == b["stats"]["pts"]["season"]
        assert (p["player_id"], p["name"], p["n_15"]) == (b["player_id"], b["name"], b["n_15"])


@pytest.mark.parametrize("mode, word", [("raise", "falló"), ("spoil", "falló"), ("drop", "no cuadran"), ("swap", "no cuadran"),
                                        ("unnamed", "no cuadran"), ("no_stat", "no cuadran")])
def test_a_table_bridge_that_fails_or_cheats_leaves_todays_players(mode, word):
    before, out, _ = _apply_players(mode, player_table=TABLE)
    _assert_today(before, out, word)


@pytest.mark.parametrize("mode", ["touch:player_id", "touch:team", "touch:name", "touch:is_home", "touch:mark", "touch:starter",
                                  "touch:n_5", "touch:n_15", "touch:n_season", "stat:label", "stat:last5", "stat:last10",
                                  "stat:season"])
def test_a_table_bridge_may_not_touch_who_the_player_is_nor_what_he_did(mode):
    before, out, _ = _apply_players(mode, player_table=TABLE)
    _assert_today(before, out, "no cuadran", mode.split(":")[1])


@pytest.mark.parametrize("mode", ["stat_to_none", "stat_not_a_dict", "stat_from_none"])
def test_a_table_bridge_may_not_drop_nor_invent_a_statistic(mode):
    stats = [["pts", "Puntos"], ["reb", "Rebotes"], ["ast", "Asistencias"], ["fg3m", "Triples"], ["blk", "Tapones"]]
    before, out, _ = _apply_players(mode, player_table=TABLE, player_stats=stats)
    assert before[0]["stats"]["blk"] is None and before[0]["stats"]["pts"] is not None      # «blk» no está en los datos
    _assert_today(before, out, "no cuadran", "blk" if mode == "stat_from_none" else "pts")


def test_table_bridge_and_notes_cannot_spoil_the_rows_they_are_shown():
    import copy

    from sports import player_bridge as pb

    cfg, plist, props, pg, tg = _players_setup(player_table=TABLE, player_notes=NOTES)
    plist, props = pb.fallback(cfg, plist, "x"), pb.fallback(cfg, props, "x")
    before = copy.deepcopy((plist, props))
    out = pb.apply_players(cfg, plist, props, pg, tg, {"fake_table": "spoil_lines"}, None)
    assert out[0]["model_name"] == "falso-v1" and (plist, props) == before
    assert pb.notes(cfg, plist, props, {"notes": "spoil"}, NOW)["models"] == {SIMPLE: 9} and (plist, props) == before


def test_notes_name_the_models_and_carry_the_sports_own_notes():
    from sports import player_bridge as pb

    cfg, plist, props, pg, tg = _players_setup(player_notes=NOTES)
    simple = pb.notes(cfg, pb.fallback(cfg, plist, "x"), pb.fallback(cfg, props, "x"), None, NOW)
    assert simple["version"] == SIMPLE and simple["models"] == {SIMPLE: 9}
    assert simple["sources"] == [("Valores del motor de mentira", "cálculo propio", "7 jugadores, 20/01/2027")]
    assert simple["alerts"] == ["- Aviso del motor de mentira."] and simple["method"] == ["Nota del motor de mentira.", ""]
    engine = [{**r, "model_name": "falso-v1"} for r in props] + [{**r, "model_name": "otro-v2"} for r in props[:1]]
    both = pb.notes(cfg, pb.fallback(cfg, plist, "x"), engine, None, NOW)
    assert both["version"] == f"{SIMPLE}; jugadores: falso-v1, otro-v2"
    assert both["models"] == {SIMPLE: 7, "falso-v1": 2, "otro-v2": 1}
    none = pb.notes(_cfg(), plist, props, None, NOW)                # sin notas declaradas y filas sin nombre
    assert none == dict(version=SIMPLE, models={}, sources=[], alerts=[], method=[])
    bad = pb.notes(cfg, plist, props, {"notes": "raise"}, NOW)      # las notas nunca rompen el dossier, y se dice
    assert bad["sources"] == [] and bad["method"] == [] and len(bad["alerts"]) == 1
    assert "Faltan las notas del motor de jugadores" in bad["alerts"][0] and "sin notas" in bad["alerts"][0]
    assert "no se pudo" in pb.notes(_cfg(player_notes="no.existe:f"), plist, props, None, NOW)["alerts"][0]


def test_dossier_players_table_header_and_notes(sport_json):
    d = _dossier(sport_json, extras={"ref": 2}, player_bridge=FAKE, player_table=TABLE, player_notes=NOTES)
    md = d["md"]
    assert len(d["table_calls"]) == 1 and d["table_calls"][0]["extras"] == {"ref": 2}
    got = d["table_calls"][0]["props"]                      # recibe las líneas ya pasadas por el motor
    assert len(got) == len(d["json"]["props"]) > 0 and all(r["model_name"] == "falso-v1" for r in got)
    row = _table_row(md, "Jugador 1000", "## 9. Jugadores", "### Líneas de jugador de hoy")
    assert row["Min. esperados"] == "33.3 (n=21)" and row["Modelo usado"] == "falso-v1"
    assert row["Puntos: proy · Últimos 5/Últimos 10/Temporada"].startswith("7.7 · ")
    player = next(p for p in d["json"]["players"] if p["name"] == "Jugador 1000")
    assert (player["model_name"], player["why"], player["exp_minutes"], player["stats"]["pts"]["proj"]) == \
        ("falso-v1", "motor de mentira", 33.3, 7.7)
    assert f"Versión del modelo: {SIMPLE}; jugadores: falso-v1. Versión de la plantilla" in md
    assert d["json"]["meta"]["model_version"] == SIMPLE     # la versión del deporte no cambia: cuenta los partidos de la prueba B
    assert d["json"]["meta"]["player_models"] == {"falso-v1": 7}
    sources = md.split("### De dónde sale cada dato")[1].split("## 3.")[0]
    assert "| Valores del motor de mentira | cálculo propio | 6 jugadores, 20/01/2027 |" in sources
    assert "- Aviso del motor de mentira." in md.split("## 3. Alertas")[1].split("## 4.")[0]
    section9 = md.split("## 9. Jugadores")[1]
    assert section9.index("Nota del motor de mentira.") < section9.index("| Equipo | Jugador |")


def test_dossier_players_without_a_bridge(sport_json):
    d = _dossier(sport_json)
    row = _table_row(d["md"], "Jugador 1000", "## 9. Jugadores", "### Líneas de jugador de hoy")
    player = next(p for p in d["json"]["players"] if p["name"] == "Jugador 1000")
    assert row["Modelo usado"] == SIMPLE and row["Min. esperados"].endswith(f"(n={player['n_5']})")
    assert player["model_name"] == SIMPLE and "modelo simple" in player["why"].lower()
    assert f"Versión del modelo: {SIMPLE}. Versión de la plantilla" in d["md"]
    assert d["json"]["meta"]["player_models"] == {SIMPLE: 7}


def test_dossier_survives_a_table_bridge_that_fails(sport_json):
    today = _dossier(sport_json)
    d = _dossier(sport_json, table="raise", player_table=TABLE)
    strip = lambda rows: [{k: v for k, v in r.items() if k != "why"} for r in rows]  # noqa: E731
    assert strip(d["json"]["players"]) == strip(today["json"]["players"]) and d["md"] == today["md"]
    assert "se rompió la tabla" in d["json"]["players"][0]["why"]
