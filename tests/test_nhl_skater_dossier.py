"""El dossier NHL con el motor de patinadores conectado por el puente común (`sports.player_bridge`).

Liga inventada con la forma de Gold (`tests/nhl_gold_league.py`). El mismo partido se arma cuatro veces: como salía
antes (sin motor declarado), con el motor y las filas de los dos equipos (lo que lee la app), con el motor y sin
referencia de la liga, y con el motor y las filas de toda la liga.
"""
import dataclasses
import json

import pandas as pd
import pytest

from sports.config import load_sport
from sports.hockey import skater_engine as SE, skater_features as SF
from tests import nhl_gold_league as L

CFG = load_sport("nhl")
P = SE.load_params()
JOINT = f"{P.name}/conjunto-caja"
SIMPLE = "nhl-simple-v4"
STAT = {"player_sog": "sog", "player_points_1plus": "points", "player_assists_1plus": "assists"}
BRIDGE_KEYS = ("player_bridge", "player_extras", "player_table", "player_notes")
NO_REFERENCE = {"reference": None, "problem": "no hay referencia de la liga guardada"}


def _dossier(cfg, world, pg, extras):
    from sports import odds as so
    from sports.dossier import build_dossier

    odds = so.SportOdds("ok", 1, "x", world["now"], world["lines"].copy(), pd.DataFrame())
    return build_dossier(cfg, world["view"], world["tg"], pg, odds, now=world["now"], player_extras=extras)


@pytest.fixture(scope="module")
def world():
    tg, pg = L.gold_league()
    two = pg[pg["team_id"].isin([L.HOME, L.AWAY])].reset_index(drop=True)
    plist, _ = L.today(CFG, tg, two)
    view = L.view(tg)
    now = (pd.Timestamp(view["start_utc"]) - pd.Timedelta(hours=3)).to_pydatetime()
    reference = json.loads(json.dumps(SE.league_reference(SF.skater_table(CFG, pg, tg), P).to_dict()))
    extras = {"reference": reference, "age_days": 1}
    w = dict(tg=tg, pg=pg, two=two, view=view, now=now, extras=extras,
             lines=L.house_lines(plist, goal=True).markets)             # la casa ofrece también «anotará»
    w["plain"] = dataclasses.replace(CFG, raw={**CFG.raw, "dossier": {k: v for k, v in CFG.raw["dossier"].items() if k not in BRIDGE_KEYS}})
    w["today"] = _dossier(w["plain"], w, two, None)
    w["wired"] = _dossier(CFG, w, two, extras)
    w["bare"] = _dossier(CFG, w, two, NO_REFERENCE)
    w["whole"] = _dossier(CFG, w, pg, extras)
    w["old"] = _dossier(CFG, w, two, {"reference": reference, "age_days": 9})      # la misma referencia, con 9 días
    return w


def engine_game(world, reference=True, rows="two"):
    ref = SE.LeagueReference.from_dict(world["extras"]["reference"]) if reference else None
    engine = SE.SkaterEngine(SF.skater_table(CFG, world[rows], world["tg"]), P, league=ref)
    return SE.game_projections(engine, world["tg"], L.HOME, L.AWAY)


def lines_table(md: str) -> list:
    """La tabla «Líneas de jugador de hoy» del archivo, fila por fila."""
    text = md.split("### Líneas de jugador de hoy")[1].split("## 10.")[0].splitlines()
    table = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in text if ln.startswith("|")]
    return [dict(zip(table[0], row)) for row in table[2:]]


def test_nhl_declares_the_skater_bridge_and_nba_does_not():
    from sports import player_bridge

    d = CFG.raw["dossier"]
    assert d["player_bridge"] == "sports.hockey.skater_bridge:with_engine"
    assert d["player_extras"] == "sports.hockey.skater_bridge:load_extras"
    assert callable(player_bridge._load(d["player_bridge"])) and callable(player_bridge._load(d["player_extras"]))
    assert d["model_version"] == SIMPLE                                   # la versión del deporte no se toca
    assert "hockey" not in str(load_sport("nba").raw["dossier"].get("player_bridge", ""))


def test_the_dossier_shows_the_engines_probability_interval_sample_and_model_name(world):
    from sports.dossier import _ci_text, f, pct

    game = engine_game(world)
    rows, table = world["wired"]["json"]["props"], lines_table(world["wired"]["md"])
    assert len(rows) == len(table) == 57 and {r["family"] for r in rows} == set(STAT)
    published = [(r, t) for r, t in zip(rows, table) if r["model"] is not None]
    assert len(published) == 51
    for row, cells in published:
        x = game[row["player_id"]][STAT[row["family"]]]
        assert row["model"] == pytest.approx(x.prob_over(row["line"]), abs=1e-12)
        assert tuple(row["ci90"]) == pytest.approx(x.prob_interval(row["line"]), abs=1e-12)
        assert row["proj"] == pytest.approx(x.mean, abs=1e-12) and row["n"] == x.games_used >= 15
        assert row["model_name"] == JOINT and row["why"].startswith("tasas acercadas a su posición en conjunto")
        assert "referencia de la liga guardada, con partidos hasta el 2026-11-02" in row["why"]
        assert cells["Jugador"] == row["name"] and cells["Proyección"] == f(x.mean)
        assert cells["Modelo más de (IC 90 %)"] == f"{pct(row['model'])} ({_ci_text(row['ci90'])})"
        assert cells["n"] == str(x.games_used) and cells["Modelo usado"] == JOINT
    before = {(r["player_id"], r["family"]): r for r in world["today"]["json"]["props"]}
    moved = [abs(r["model"] - before[r["player_id"], r["family"]]["model"]) for r, _ in published]
    assert max(moved) > 0.03 and sum(m > 0.005 for m in moved) > 20            # no es el número de antes con otro nombre


def test_assists_have_a_house_line_and_the_dossier_prices_them(world):
    """Rushbet las vende el día de partido (visto el 28/12/2026): fila propia, con el motor y sin confundirse con puntos."""
    assert "assists" in P.display and CFG.raw["dossier"]["prop_stats"]["player_assists_1plus"] == ["assists"]
    shown = [t for t in lines_table(world["wired"]["md"]) if t["Mercado"] == "asistencias"]
    priced = [r for r in world["wired"]["json"]["props"] if r["family"] == "player_assists_1plus" and r["model"] is not None]
    assert len(shown) >= 15 and len(priced) >= 15 and {r["line"] for r in priced} == {0.5}
    points = {r["player_id"]: r["model"] for r in world["wired"]["json"]["props"] if r["family"] == "player_points_1plus"}
    assert all(r["model"] < points[r["player_id"]] for r in priced)           # una asistencia ya es un punto


def test_the_no_side_of_assists_is_the_mirror_of_the_yes_side(world):
    """La casa vende «sí» y «no»: las dos son selecciones, con su propia cuota y sin inventar otra probabilidad."""
    mine = [x for x in world["wired"]["selections"] if x["family"] == "player_assists_1plus"]
    yes, no = ({x["player"]: x for x in mine if x["side"] == side} for side in ("over", "under"))
    assert len(yes) >= 15 and set(yes) == set(no)
    for name, y in yes.items():
        n = no[name]
        assert n["model"] == pytest.approx(1 - y["model"]) and n["p_simple"] == pytest.approx(1 - y["p_simple"])
        assert n["ci90"] == pytest.approx((1 - y["ci90"][1], 1 - y["ci90"][0])) and n["ci90"][0] <= n["model"] <= n["ci90"][1]
        assert (y["odds"], n["odds"]) == (2.3, 1.53) and (y["fair"], n["fair"]) == (0.4, 0.6)
        assert n["obs_total"] == pytest.approx(1 - y["obs_total"]) and n["n_total"] == y["n_total"]
        assert " asistencias más de 0.5" in y["label"] and " asistencias menos de 0.5" in n["label"]
    others = {x["side"] for x in world["wired"]["selections"] if x["kind"] == "player" and x["family"] != "player_assists_1plus"}
    assert others == {"over"}                                                  # los demás mercados siguen como estaban


def test_a_held_back_market_never_appears(world):
    """La casa ofrece «anotará» y el motor calcula goles, bloqueos y golpes, pero ninguno está validado para mostrarse:
    ni fila, ni número del motor en ninguna parte del archivo."""
    assert (world["lines"]["family"] == "player_goal").sum() >= 19 and set(P.held_back) == {"blocks", "hits", "goals"}
    for key in ("today", "wired", "bare", "whole"):
        d = world[key]
        assert {r["family"] for r in d["json"]["props"]} == set(STAT)
        assert all("anotará" not in t["Mercado"] for t in lines_table(d["md"]))
        assert not any(s["kind"] == "player" and s["family"] not in STAT for s in d["selections"])
    stats = {c for c, _ in CFG.raw["dossier"]["player_stats"]}
    assert not stats & {"blocks", "hits"}                                     # ni siquiera tienen columna en la tabla de jugadores


def test_without_the_league_reference_the_simple_model_is_used_and_the_dossier_says_so(world):
    """«Si falta un dato, usa el siguiente modelo más simple y dilo en el dossier»."""
    game = engine_game(world, reference=False)
    rows, table = world["bare"]["json"]["props"], lines_table(world["bare"]["md"])
    assert len(rows) == 57
    for row, cells in zip(rows, table):
        x = game[row["player_id"]][STAT[row["family"]]]
        assert row["model_name"] == cells["Modelo usado"] == f"{P.name}/simple"
        assert "modelo simple porque falta la referencia de la liga" in row["why"]
        assert "no hay referencia de la liga guardada" in row["why"]
        assert row["proj"] == pytest.approx(x.mean, abs=1e-12)
        if row["model"] is not None:
            assert row["model"] == pytest.approx(x.prob_over(row["line"]), abs=1e-12)
    wired = world["wired"]["json"]["props"]
    assert any(abs(a["model"] - b["model"]) > 0.01 for a, b in zip(rows, wired) if a["model"] is not None)


def test_two_team_rows_give_the_same_dossier_as_the_whole_league_except_who_changed_team(world):
    """La app solo lee las filas de los dos equipos. Con la referencia guardada sale lo mismo que con la liga entera,
    salvo el límite conocido: de quien cambió de equipo solo cuentan los partidos con el de ahora."""
    two, whole = world["wired"]["json"]["props"], world["whole"]["json"]["props"]
    assert [(r["player_id"], r["family"], r["line"]) for r in two] == [(r["player_id"], r["family"], r["line"]) for r in whole]
    traded = 0
    for a, b in zip(two, whole):
        if a["player_id"] == L.TRADED:
            traded += 1
            assert (a["n"], b["n"]) == (18, 24) and a["model"] != b["model"]
            continue
        assert a["n"] == b["n"] and a["model_name"] == b["model_name"] and a["why"] == b["why"]
        for key in ("model", "proj"):
            assert (a[key] is None and b[key] is None) or a[key] == pytest.approx(b[key], abs=1e-9)
        assert (a["ci90"] is None and b["ci90"] is None) or tuple(a["ci90"]) == pytest.approx(tuple(b["ci90"]), abs=1e-9)
    assert traded == 3


def test_who_gets_a_probability_is_exactly_who_gets_one_today(world):
    """Ni una fila más ni una menos, y la probabilidad sale para los mismos jugadores que antes de conectar el motor."""
    today, table_today = world["today"]["json"]["props"], lines_table(world["today"]["md"])
    kept = ("team", "player_id", "name", "family", "line", "kambi_line", "fair", "best_odds", "best_house", "hits15", "n15",
            "hits_season", "n_season_lines", "hits_similar", "n_similar", "hits_venue", "n_venue", "discarded", "exp_minutes")
    for key in ("wired", "bare", "whole"):
        rows, table = world[key]["json"]["props"], lines_table(world[key]["md"])
        # con las filas de toda la liga el propio cálculo de hoy cuenta distinto a quien cambió de equipo: no es del motor
        same = [i for i, r in enumerate(rows) if key != "whole" or r["player_id"] != L.TRADED]
        assert len(same) >= 36 and [{k: rows[i][k] for k in kept} for i in same] == [{k: today[i][k] for k in kept} for i in same]
        assert [r["model"] is None for r in rows] == [r["model"] is None for r in today]
        held = [(r, t, b, tb) for r, t, b, tb in zip(rows, table, today, table_today) if r["model"] is None]
        assert {r["player_id"] for r, *_ in held} == {L.RETURNED, L.ROLE} and len(held) == 6
        for row, cells, before, cells_before in held:
            assert row["ci90"] is None and row["n"] == before["n"] < 15
            assert cells["Modelo más de (IC 90 %)"] == cells_before["Modelo más de (IC 90 %)"] == "muestra menor de 15 partidos"
            assert cells["n"] == cells_before["n"]
            assert "sin probabilidad: el dossier cuenta solo los partidos desde su vuelta o su cambio de rol" in row["why"]
    assert all(r["model_name"] == SIMPLE and "no tiene motor de jugadores conectado" in r["why"] for r in today)
    assert all(t["Modelo usado"] == SIMPLE for t in table_today)


def test_no_engine_row_trips_the_common_checks(world):
    """Lo que revisa `core.quality.row_problem` de cada fila: probabilidad posible e intervalo que la contiene."""
    from core.quality import row_problem

    for key in ("wired", "bare", "whole"):
        d = world[key]
        for r in d["json"]["props"]:
            if r["model"] is not None:
                assert 0 < r["model"] < 1 and r["ci90"][0] - 0.02 <= r["model"] <= r["ci90"][1] + 0.02
        players = [s for s in d["selections"] if s["kind"] == "player"]
        assert len(players) == 68 and not any(row_problem(s) for s in players)
        assert not [e for e in d["quality"].excluded if "intervalo" in str(e) or "imposible" in str(e)]


def test_each_player_selection_says_which_calculation_made_it(world):
    """Sección 10: la columna «Cálculo» de las secciones 5 y 6 y su leyenda «Cálculos de las filas de hoy». Con el motor
    conectado una fila de jugador no puede seguir describiendo el cálculo simple: dice «jugador (motor)» y la leyenda
    nombra el modelo de patinadores y por qué se usó. Sin motor declarado sale lo de siempre."""
    rates, game = "tasas por minuto de sus últimos 40 partidos como mucho", "× minutos esperados × entorno del partido"
    engine = f"motor de patinadores {JOINT}: {rates}, acercadas a su posición en conjunto (estadísticas de la caja), {game}"
    why = "el motor tiene validado este mercado y partidos de este jugador"
    for key in ("wired", "whole"):
        rows = [s for s in world[key]["json"]["selections"] if s["kind"] == "player"]
        assert len(rows) == 68 and {(s["calc"], s["calc_name"], s["calc_why"]) for s in rows} == {("jugador (motor)", engine, why)}
        md = world[key]["md"]
        assert f"**jugador (motor)** = {engine} ({why})" in md and "único cálculo de jugadores" not in md
        printed = [ln for ln in md.split("## 6.")[1].split("## 7.")[0].splitlines() if ln.startswith("| F") and "Jugador" in ln]
        assert len(printed) >= 10 and all("| jugador (motor) |" in ln for ln in printed)
    # sin referencia de la liga: el modelo simple DEL MOTOR, con su nombre y con el motivo
    bare = [s for s in world["bare"]["json"]["selections"] if s["kind"] == "player"]
    assert len(bare) == 68 and {(s["calc"], s["calc_name"], s["calc_why"]) for s in bare} == {
        ("jugador (motor)", f"motor de patinadores {P.name}/simple: {rates}, cada una acercada sola a la media de su posición, {game}",
         "modelo simple porque falta la referencia de la liga y la tabla solo trae 2 equipos (la media de cada posición sale "
         "solo de ellos)")}
    # sin motor declarado: el único cálculo de jugadores, como hasta ahora
    today = [s for s in world["today"]["json"]["selections"] if s["kind"] == "player"]
    assert len(today) == 68 and {s["calc"] for s in today} == {"jugador"}
    assert "**jugador** = producción por minuto de sus últimos partidos" in world["today"]["md"]


def test_rows_without_the_columns_the_engine_needs_leave_todays_dossier_and_say_why(world):
    """Gold de NHL siempre trae la posición; si un día faltara, el dossier sigue saliendo con el modelo simple."""
    pg = world["two"].drop(columns=["position"])
    d, today = _dossier(CFG, world, pg, world["extras"]), _dossier(world["plain"], world, pg, None)
    strip = lambda rows: [{k: v for k, v in r.items() if k != "why"} for r in rows]  # noqa: E731
    assert len(today["json"]["props"]) == 57 and strip(d["json"]["props"]) == strip(today["json"]["props"])
    assert strip(d["json"]["players"]) == strip(today["json"]["players"])
    for r in d["json"]["props"] + d["json"]["players"]:
        assert r["model_name"] == SIMPLE and "faltan columnas en las filas de jugadores: position" in r["why"]
    # el archivo es el de hoy más lo que el motor dice de sí mismo (que no se usó, y de cuándo es su referencia) y el
    # «Cálculo» de las filas de jugador, que ya no es «jugador» sino «jugador (respaldo)» con el motivo
    backup = "modelo simple de respaldo: el motor de jugadores falló (ValueError: faltan columnas en las filas de jugadores: position)"
    rest = lambda md: [ln.replace("| jugador (respaldo) |", "| jugador |") for ln in md.splitlines()  # noqa: E731
                       if ln.strip() and "otor de patinadores" not in ln and not ln.startswith("Cálculos de las filas de hoy")]
    assert rest(d["md"]) == rest(today["md"])
    assert ("**jugador (respaldo)** = producción por minuto de sus últimos partidos, acercada a su temporada y a su posición, "
            f"× minutos esperados ({backup})") in d["md"]
    players = [s for s in d["json"]["selections"] if s["kind"] == "player"]
    assert len(players) == 68 and {(s["calc"], s["calc_why"]) for s in players} == {("jugador (respaldo)", backup)}
    assert {s["calc"] for s in today["json"]["selections"] if s["kind"] == "player"} == {"jugador"}
    assert "**Motor de patinadores.** No se usó en este archivo: todas las proyecciones de jugador salen del modelo simple" in d["md"]
    assert "| Referencia de la liga (motor de patinadores) | cálculo propio con los partidos de toda la liga |" in d["md"]
    assert d["json"]["meta"]["player_models"] == {SIMPLE: 57 + 21}


# ----------------------------------------------------------------------------- tabla de jugadores y notas del motor

def players_table(md: str) -> list:
    """La tabla de jugadores de la sección 9 del archivo, fila por fila."""
    text = md.split("## 9. Jugadores")[1].split("### Líneas de jugador de hoy")[0].splitlines()
    table = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in text if ln.startswith("|")]
    return [dict(zip(table[0], row)) for row in table[2:]]


def alerts(md: str) -> list:
    """Los avisos de la sección 3 que hablan de los jugadores."""
    return [ln for ln in md.split("## 3. Alertas")[1].split("## 4.")[0].splitlines() if ln.startswith("- Jugadores:")]


def test_nhl_declares_the_players_table_and_the_engines_notes():
    from sports import player_bridge

    d = CFG.raw["dossier"]
    assert d["player_table"] == "sports.hockey.skater_bridge:players_table"
    assert d["player_notes"] == "sports.hockey.skater_bridge:notes"
    assert callable(player_bridge._load(d["player_table"])) and callable(player_bridge._load(d["player_notes"]))
    nba = load_sport("nba").raw["dossier"]
    assert not any("hockey" in str(nba.get(key, "")) for key in BRIDGE_KEYS)


def test_the_players_table_takes_shots_points_and_assists_from_the_engine_and_goals_from_the_simple_model(world):
    """«Una fuente por columna, con su nombre»: tiros, puntos y asistencias del motor donde el motor proyecta al jugador;
    goles, el cálculo de siempre, y lo dice. Quién sale, sus minutos y lo que ya hizo no cambian."""
    from sports.dossier import f

    game = engine_game(world)
    before = {p["player_id"]: p for p in world["today"]["json"]["players"]}
    players, table = world["wired"]["json"]["players"], players_table(world["wired"]["md"])
    assert [p["player_id"] for p in players] == list(before) and len(table) == len(players) == 21   # los mismos, en su orden
    column = {c: next(k for k in table[0] if k.startswith(label + ":")) for c, label in CFG.raw["dossier"]["player_stats"]}
    skaters = 0
    for p, cells in zip(players, table):
        old, mine = before[p["player_id"]], game.get(p["player_id"])
        assert p["stats"]["goals"]["proj"] == old["stats"]["goals"]["proj"] and p["stats"]["goals"]["model_name"] == SIMPLE
        assert (p["exp_minutes"], p["n_5"], p["mark"]) == (old["exp_minutes"], old["n_5"], old["mark"])
        assert cells["Jugador"] == p["name"] and cells[column["goals"]].startswith(f(old["stats"]["goals"]["proj"]) + " · ")
        if mine is None:                                                      # el portero: todo como hoy, y lo dice
            assert p["model_name"] == cells["Modelo usado"] == SIMPLE and p["why"].startswith(f"Se usó el modelo simple ({SIMPLE}): ")
            assert all(p["stats"][c].get("proj") == old["stats"][c].get("proj") for c in column)
            continue
        skaters += 1
        assert p["model_name"] == cells["Modelo usado"] == JOINT
        assert "Asistencias, Puntos y Tiros a puerta: motor de patinadores" in p["why"]
        assert f"Goles: modelo simple ({SIMPLE})" in p["why"]
        for stat in ("sog", "points", "assists"):
            s = p["stats"][stat]
            assert s["proj"] == pytest.approx(mine[stat].mean, abs=1e-12) and s["model_name"] == JOINT
            assert cells[column[stat]].startswith(f(mine[stat].mean) + " · ")
            assert (s["last5"], s["last10"], s["season"]) == tuple(old["stats"][stat][k] for k in ("last5", "last10", "season"))
    assert skaters == 19
    moved = [abs(p["stats"]["sog"]["proj"] - before[p["player_id"]]["stats"]["sog"]["proj"]) for p in players
             if p["player_id"] in game and before[p["player_id"]]["stats"]["sog"].get("proj") is not None]
    assert len(moved) >= 15 and max(moved) > 0.05                              # no es el número de antes con otro nombre


def test_a_player_never_shows_two_numbers_for_the_same_statistic(world):
    """La proyección de una línea de «Líneas de jugador de hoy» es la misma que la de ese jugador en la tabla, con el
    mismo modelo: con la referencia, sin ella, con la liga entera y con la referencia vieja."""
    for key in ("today", "wired", "bare", "whole", "old"):
        table = {p["player_id"]: p for p in world[key]["json"]["players"]}
        rows = world[key]["json"]["props"]
        assert len(rows) == 57
        for r in rows:
            s = table[r["player_id"]]["stats"][STAT[r["family"]]]
            assert (r["proj"] is None and s["proj"] is None) or s["proj"] == pytest.approx(r["proj"], abs=1e-12), (key, r["name"])
            assert key == "today" or s["model_name"] == r["model_name"]


def test_the_dossier_names_both_models_and_says_how_old_the_league_reference_is(world):
    """La edad de la referencia sale junto a la fecha de los datos («De dónde sale cada dato»); la cabecera nombra el
    modelo de los mercados del partido y el de los jugadores; la versión del deporte no cambia."""
    md, meta = world["wired"]["md"], world["wired"]["json"]["meta"]
    row = next(ln for ln in md.splitlines() if ln.startswith("| Referencia de la liga (motor de patinadores) |"))
    assert "partidos hasta el 02/11/2026 (hace 1 día); 192 partidos de 16 equipos" in row
    assert md.index("### De dónde sale cada dato") < md.index(row) < md.index("## 3. Alertas")
    assert alerts(md) == []                                                    # menos de 7 días: sin aviso
    head = next(ln for ln in md.splitlines() if ln.startswith("Versión del modelo:"))
    assert head.startswith(f"Versión del modelo: {SIMPLE}; jugadores: {JOINT}.")
    assert meta["model_version"] == SIMPLE and meta["player_models"] == {JOINT: 57 + 19, SIMPLE: 2}
    method = next(ln for ln in md.split("## 9. Jugadores")[1].splitlines() if ln.startswith("**Motor de patinadores.**"))
    assert f"Asistencias, Puntos y Tiros a puerta salen del motor de patinadores ({JOINT}) en 19 de 21 jugadores" in method
    assert f"Goles sale siempre del modelo simple ({SIMPLE})" in method
    assert "Referencia de la liga (motor de patinadores)" not in world["today"]["md"]
    assert "Motor de patinadores" not in world["today"]["md"]


def test_a_league_reference_older_than_a_week_is_still_used_and_the_dossier_says_its_age(world):
    """«Age alone never switches the model off; beyond 7 days the dossier says how old it is.»"""
    old, wired = world["old"], world["wired"]
    assert alerts(old["md"]) == ["- Jugadores: la referencia de la liga del motor de patinadores tiene 9 días (partidos hasta "
                                 "el 02/11/2026; compara con «Datos hasta»). Se sigue usando: la actualización diaria la refresca."]
    assert "partidos hasta el 02/11/2026 (hace 9 días)" in old["md"]
    for a, b in zip(old["json"]["props"], wired["json"]["props"]):
        assert a["model_name"] == b["model_name"] == JOINT and a["model"] == b["model"] and a["proj"] == b["proj"]
        assert "la referencia de la liga tiene 9 días" in a["why"] and "la referencia de la liga tiene" not in b["why"]
    assert [p["stats"]["sog"]["proj"] for p in old["json"]["players"]] == [p["stats"]["sog"]["proj"] for p in wired["json"]["players"]]


def test_without_the_league_reference_the_table_and_the_notes_say_so(world):
    game = engine_game(world, reference=False)
    md, players = world["bare"]["md"], world["bare"]["json"]["players"]
    assert ("| Referencia de la liga (motor de patinadores) | sin dato | no hay referencia de la liga guardada: el motor de "
            "patinadores usa su modelo simple |") in md
    assert alerts(md) == [f"- Jugadores: no hay referencia de la liga guardada. El motor de patinadores usa su modelo simple "
                          f"({P.name}/simple): cada estadística se acerca sola a la media de su posición en estos dos equipos."]
    assert {p["model_name"] for p in players} == {f"{P.name}/simple", SIMPLE}
    for p in players:
        if p["player_id"] in game:
            assert p["stats"]["sog"]["proj"] == pytest.approx(game[p["player_id"]]["sog"].mean, abs=1e-12)
            assert p["stats"]["sog"]["model_name"] == f"{P.name}/simple"


def test_the_players_table_with_two_team_rows_equals_the_whole_league_except_who_changed_team(world):
    two = {p["player_id"]: p for p in world["wired"]["json"]["players"]}
    whole = {p["player_id"]: p for p in world["whole"]["json"]["players"]}
    assert set(two) == set(whole) and L.TRADED in two
    for pid, p in two.items():
        for stat in ("sog", "points", "assists"):
            a, b = p["stats"][stat]["proj"], whole[pid]["stats"][stat]["proj"]
            if pid == L.TRADED:
                assert abs(a - b) > 1e-6                                      # el límite conocido: solo sus partidos con el equipo de ahora
            else:
                assert (a is None and b is None) or a == pytest.approx(b, abs=1e-9)


# ----------------------------------------------------------------------------- de la base al archivo (lo que hace la app)

def _export(world, monkeypatch):
    from sports import odds as so, service

    monkeypatch.setattr(so, "get_sport_odds",
                        lambda *a, **k: so.SportOdds("ok", 1, "x", world["now"], world["lines"].copy(), pd.DataFrame()))
    out = service.export_dossier(CFG, {**world["view"], "status_group": 2}, client=object(), check_data=False, now=world["now"])
    assert out["status"] == "ok"
    return out["dossier"]


def test_the_export_reads_the_stored_reference_and_says_so_when_there_is_none(world, sport_dbs, remote_db, monkeypatch):
    """Igual que en la app: la app lee Gold de los dos equipos y la referencia guardada en la base del registro.
    Sin referencia guardada el archivo sale con el modelo simple del motor y lo dice; después de refrescarla, con el
    modelo completo."""
    from sports.hockey import league_store, skater_bridge

    gold = sport_dbs("nhl").gold
    world["tg"].to_sql("team_game", gold, index=False, if_exists="replace")
    world["pg"].to_sql("player_game", gold, index=False, if_exists="replace")
    monkeypatch.setattr(skater_bridge, "_now", lambda: pd.Timestamp(world["now"]))

    first = _export(world, monkeypatch)["json"]["props"]
    assert len(first) == 57 and all(r["model_name"] == f"{P.name}/simple" for r in first)
    assert all("no hay referencia de la liga guardada" in r["why"] for r in first)

    assert league_store.refresh(CFG)["status"] == "guardada"
    d = _export(world, monkeypatch)
    rows = d["json"]["props"]
    assert all(r["model_name"] == JOINT and "con partidos hasta el 2026-11-02" in r["why"] for r in rows)
    assert not any("la referencia de la liga tiene" in r["why"] for r in rows)                  # tiene menos de 7 días
    wired = {(r["player_id"], r["family"]): r for r in world["wired"]["json"]["props"]}
    for r in rows:                                                # lo mismo que el dossier armado a mano con esa referencia
        w = wired[r["player_id"], r["family"]]
        assert (r["model"] is None and w["model"] is None) or r["model"] == pytest.approx(w["model"], abs=1e-9)
        assert r["n"] == w["n"]
    traded = next(r for r in rows if r["player_id"] == L.TRADED)
    assert "cambió de equipo: sus 6 partidos con el anterior no cuentan, solo los de su equipo de ahora" in traded["why"]
    assert d["json"]["meta"]["model_version"] == SIMPLE                                          # la versión del deporte no cambia


def test_the_export_survives_a_store_that_cannot_give_the_reference(world, sport_dbs, remote_db, monkeypatch):
    from sports.hockey import league_store

    def broken(*a, **k):
        raise RuntimeError('connection to server at "ep-abc-123.us-east-2.aws.neon.tech" failed for user "user_x"')

    gold = sport_dbs("nhl").gold
    world["tg"].to_sql("team_game", gold, index=False, if_exists="replace")
    world["two"].to_sql("player_game", gold, index=False, if_exists="replace")
    monkeypatch.setattr(league_store, "load", broken)
    d = _export(world, monkeypatch)
    rows = d["json"]["props"]
    assert len(rows) == 57 and all(r["model_name"] == f"{P.name}/simple" for r in rows)
    assert all("no se pudo leer la referencia de la liga guardada (RuntimeError)" in r["why"] for r in rows)
    text = d["md"] + json.dumps(d["json"], default=str)
    assert not any(leak in text for leak in ("ep-abc-123", "neon.tech", "user_x"))


# ----------------------------------------------------------------------------- pantalla

def test_the_nhl_page_shows_player_numbers_only_through_the_dossier_call():
    """En NBA la tarjeta de la pantalla y el dossier llegaron a usar dos modelos para el mismo partido. En NHL la
    pantalla no calcula nada de jugadores: lo único que los enseña es el dossier, y sale de una sola llamada."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    page = (root / "ui" / "page_sport.py").read_text(encoding="utf-8")
    card = page.split("def _render_projection")[1].split("\ndef ")[0]
    assert 'if cfg.key != "nba"' in card.split("\n", 4)[2] or 'if cfg.key != "nba"' in card[:400]      # la tarjeta de proyección es de NBA
    assert page.count("service.export_dossier(") == 1 and "build_dossier" not in page
    for name in ("skater_engine", "skater_bridge", "player_props", "player_bridge", "league_store", "dossier.players"):
        for path in (root / "ui").glob("*.py"):
            assert name not in path.read_text(encoding="utf-8"), (name, path.name)
