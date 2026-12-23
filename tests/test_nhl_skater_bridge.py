"""Puente del motor de patinadores NHL con el dossier (`sports/hockey/skater_bridge.py`).

Contrato común de jugadores: el puente recibe las filas que arma hoy `sports.dossier.player_props` (cada una con su
`player_id`) y las devuelve con la probabilidad, el intervalo, la proyección y la muestra del motor, más `model_name`
y `why`. No añade ni quita filas y no toca la línea, las cuotas ni los aciertos."""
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
STAT = {"player_sog": "sog", "player_points_1plus": "points", "player_goal": "goals"}
UNTOUCHED = ("team", "name", "family", "line", "kambi_line", "fair", "best_odds", "best_house", "p_simple", "starter",
             "exp_minutes", "has_history", "discarded", "sd", "hits15", "n15", "hits_season", "n_season_lines",
             "hits_similar", "n_similar", "hits_venue", "n_venue", "player_id")


@pytest.fixture(scope="module")
def league():
    """La liga, lo que arma hoy el dossier con las filas de los dos equipos, y la referencia de la liga guardada."""
    tg, pg = L.gold_league()
    two = pg[pg["team_id"].isin([L.HOME, L.AWAY])].reset_index(drop=True)
    plist, rows = L.today(CFG, tg, two)
    reference = json.loads(json.dumps(SE.league_reference(SF.skater_table(CFG, pg, tg), P).to_dict()))
    return dict(tg=tg, pg=pg, two=two, plist=plist, rows=rows, view=L.view(tg), extras={"reference": reference})


def engine_game(league, rows=None, reference=True):
    """El motor llamado a mano, como dice la receta: lo que el puente tiene que poner en las filas."""
    ref = SE.LeagueReference.from_dict(league["extras"]["reference"]) if reference else None
    engine = SE.SkaterEngine(SF.skater_table(CFG, league["two"] if rows is None else rows, league["tg"]), P, league=ref)
    return SE.game_projections(engine, league["tg"], L.HOME, L.AWAY)


def bridged(league, **kw):
    from sports.hockey.skater_bridge import with_engine

    args = dict(props=league["rows"], pg=league["two"], tg=league["tg"], view=league["view"], extras=league["extras"])
    args.update(kw)
    return with_engine(CFG, args["props"], args["pg"], args["tg"], args["view"], args["extras"])


def test_published_rows_take_probability_interval_projection_sample_and_model_name_from_the_engine(league):
    game = engine_game(league)
    out = bridged(league)
    published = [(r, o) for r, o in zip(league["rows"], out) if r["model"] is not None]
    assert len(published) >= 30 and {r["family"] for r, _ in published} == {"player_sog", "player_points_1plus"}
    for before, row in published:
        x = game[row["player_id"]][STAT[row["family"]]]
        assert row["model"] == pytest.approx(x.prob_over(row["line"]), abs=1e-12)
        assert row["ci90"] == pytest.approx(x.prob_interval(row["line"]), abs=1e-12)
        assert row["ci90"][0] <= row["model"] <= row["ci90"][1]
        assert row["proj"] == pytest.approx(x.mean, abs=1e-12) and row["n"] == x.games_used
        assert row["model_name"] == JOINT and row["why"].startswith("tasas acercadas a su posición en conjunto")
        assert "referencia de la liga guardada" in row["why"]
    assert any(abs(o["model"] - r["model"]) > 0.01 for r, o in published)        # no es el número de hoy con otro nombre


def test_the_bridge_adds_no_row_and_leaves_line_prices_and_hits_alone(league):
    out = bridged(league)
    assert len(out) == len(league["rows"])
    for before, row in zip(league["rows"], out):
        assert {k: row[k] for k in UNTOUCHED} == {k: before[k] for k in UNTOUCHED}
        assert set(before) | {"model_name", "why"} == set(row)
    assert all(r.get("model_name") is None for r in league["rows"])              # las filas que entran no se tocan


def test_who_gets_a_probability_is_exactly_who_gets_one_today(league):
    """Regla del dossier de hoy: 15 partidos contados desde una vuelta o un cambio de rol. El motor cuenta toda la
    temporada y por sí solo daría probabilidad a esos jugadores: el puente no la publica."""
    game = engine_game(league)
    out = bridged(league)
    assert [o["model"] is None for o in out] == [r["model"] is None for r in league["rows"]]
    held = [(r, o) for r, o in zip(league["rows"], out) if r["model"] is None]
    assert {o["player_id"] for _, o in held} == {L.RETURNED, L.ROLE} and len(held) == 4
    for before, row in held:
        x = game[row["player_id"]][STAT[row["family"]]]
        assert x.publishable and x.prob_over(row["line"]) is not None          # el motor solo sí la daría
        assert row["model"] is None and row["ci90"] is None
        assert row["n"] == before["n"] < 15 and row["discarded"] == "muestra menor de 15 partidos"
        assert row["proj"] == pytest.approx(x.mean, abs=1e-12)                 # la proyección sí es la del motor
        assert row["model_name"] == JOINT and row["why"].startswith(x.why)
        assert f"sin probabilidad: el dossier cuenta solo los partidos desde su vuelta o su cambio de rol y hay {before['n']} con el dato (mínimo 15)" in row["why"]


@pytest.mark.parametrize("extras", [None, {}, {"reference": None, "problem": "no hay referencia de la liga guardada"}])
def test_without_the_league_reference_the_simple_model_is_used_and_every_row_says_so(league, extras):
    """«Si falta un dato, usa el siguiente modelo más simple y dilo en el dossier»."""
    game = engine_game(league, reference=False)
    out = bridged(league, extras=extras)
    assert [o["model"] is None for o in out] == [r["model"] is None for r in league["rows"]]
    for row in out:
        x = game[row["player_id"]][STAT[row["family"]]]
        assert row["model_name"] == f"{P.name}/simple"
        assert "modelo simple porque falta la referencia de la liga" in row["why"]
        assert row["proj"] == pytest.approx(x.mean, abs=1e-12)
        if row["model"] is not None:
            assert row["model"] == pytest.approx(x.prob_over(row["line"]), abs=1e-12) and row["n"] == x.games_used
    if extras and extras.get("problem"):
        assert all("no hay referencia de la liga guardada" in row["why"] for row in out)


def test_a_stored_reference_that_cannot_be_read_counts_as_missing_and_the_row_says_it(league):
    out = bridged(league, extras={"reference": {"format": 99}})
    assert all(row["model_name"] == f"{P.name}/simple" for row in out)
    assert all("la referencia de la liga guardada no se pudo leer" in row["why"] for row in out)


def same_as_today(before: dict, row: dict) -> bool:
    return all(row[k] == before[k] for k in before)


def test_a_player_the_engine_does_not_price_keeps_todays_numbers_and_the_row_says_why(league):
    """Un portero (el motor es de jugadores de campo) o alguien sin partidos recientes: la fila queda como hoy."""
    from sports.hockey.skater_bridge import TODAY

    rows = [{**league["rows"][0], "player_id": L.GOALIE_HOME}, {**league["rows"][1], "player_id": 424242}]
    out = bridged(league, props=rows)
    for before, row in zip(rows, out):
        assert same_as_today(before, row) and row["model"] is not None
        assert row["model_name"] == TODAY and "el motor de patinadores no tiene partidos de este jugador" in row["why"]


def test_when_today_publishes_and_the_engine_cannot_todays_number_stays(league):
    """El motor exige 15 partidos también a los dos equipos; el cálculo de hoy, solo al jugador. Con un rival de 14
    partidos la fila sigue saliendo, con el número de hoy y dicho en la fila."""
    from sports.hockey.skater_bridge import TODAY

    tg, pg = league["tg"], league["two"]
    early = set(tg.loc[tg["team_id"] == L.AWAY, "game_id"].iloc[:10])                # el visitante se queda con 14
    tg, pg = tg[~tg["game_id"].isin(early)], pg[~pg["game_id"].isin(early)]
    assert (tg["team_id"] == L.AWAY).sum() == 14 and (tg["team_id"] == L.HOME).sum() >= 15
    _, rows = L.today(CFG, tg, pg)
    out = bridged(league, props=rows, pg=pg, tg=tg)
    published = [(r, o) for r, o in zip(rows, out) if r["model"] is not None]
    assert len(published) >= 10 and {o["team"] for _, o in published} == {f"Equipo {L.HOME}"}
    for before, row in published:
        assert same_as_today(before, row) and row["model_name"] == TODAY
        assert "uno de los dos equipos tiene menos de 15 partidos" in row["why"]
    assert [o["model"] is None for o in out] == [r["model"] is None for r in rows]


def test_a_market_the_engine_has_not_validated_keeps_todays_numbers(league):
    """«Anotará» está oculto en la app y en la lista `held_back` del motor: aunque la casa lo ofrezca y el dossier lo
    mostrara, el puente no pone ahí números del motor."""
    from sports.hockey.skater_bridge import TODAY

    raw = {**CFG.raw, "dossier": {**CFG.raw["dossier"], "hidden_props": []}}
    cfg = dataclasses.replace(CFG, raw=raw)
    _, rows = L.today(cfg, league["tg"], league["two"], goal=True)
    goal = [r for r in rows if r["family"] == "player_goal"]
    assert len(goal) >= 15 and "goals" in P.held_back
    out = [o for o in bridged(league, props=rows) if o["family"] == "player_goal"]
    for before, row in zip(goal, out):
        assert same_as_today(before, row) and row["model_name"] == TODAY
        assert "el motor de patinadores todavía no tiene validado este mercado" in row["why"]


def close(a: dict, b: dict) -> bool:
    """Dos filas iguales, con los números comparados sin exigir el último decimal."""
    def same(x, y):
        if isinstance(x, (tuple, list)) and isinstance(y, (tuple, list)):
            return len(x) == len(y) and all(same(i, j) for i, j in zip(x, y))
        if isinstance(x, float) and isinstance(y, float):
            return x == pytest.approx(y, abs=1e-12, nan_ok=True)
        return x == y
    return set(a) == set(b) and all(same(a[k], b[k]) for k in a)


def test_two_team_rows_say_the_same_as_the_whole_league_except_for_who_changed_team(league):
    """La app lee solo las filas de los dos equipos. Con la referencia guardada sale lo mismo que con la liga entera,
    salvo para quien cambió de equipo: sus partidos con el anterior no llegan, y la fila lo dice."""
    from sports.hockey.league_store import moved_skaters

    moved = moved_skaters(SF.skater_table(CFG, league["pg"], league["tg"]), P)
    assert moved == {str(L.TRADED): {str(L.OTHER): 6, str(L.HOME): 18}}
    extras = {**league["extras"], "moved": moved}
    cloud = bridged(league, extras=extras)
    whole = bridged(league, pg=league["pg"], extras=extras)
    changed = [(a, b) for a, b in zip(cloud, whole) if not close(a, b)]
    assert len(changed) == 2 and {a["player_id"] for a, _ in changed} == {L.TRADED}
    for a, b in changed:
        assert a["n"] == 18 and b["n"] == 24 and a["model"] is not None and b["model"] is not None
        assert "cambió de equipo: sus 6 partidos con el anterior no cuentan, solo los de su equipo de ahora" in a["why"]
        assert "cambió de equipo" not in b["why"]                              # con la liga entera sí cuentan
    assert all("cambió de equipo" not in r["why"] for r in cloud if r["player_id"] != L.TRADED)


def test_games_that_start_after_the_one_analysed_are_never_used(league):
    tg, pg = league["tg"], league["two"]
    cut = pd.Timestamp(L.START) + pd.Timedelta(days=20)
    view = {**league["view"], "start_utc": cut.tz_localize("UTC")}
    tg_before, pg_before = tg[tg["start_utc"] < cut], pg[pg["start_utc"] < cut]
    assert 0 < len(tg_before) < len(tg)
    _, rows = L.today(CFG, tg_before, pg_before)
    given_all = bridged(league, props=rows, pg=pg, tg=tg, view=view)
    given_past = bridged(league, props=rows, pg=pg_before, tg=tg_before, view=view)
    assert any(r["model"] is not None for r in given_past)
    assert all(close(a, b) for a, b in zip(given_all, given_past))


def test_an_old_reference_is_still_used_and_beyond_seven_days_the_row_says_how_old(league):
    """La antigüedad nunca apaga el modelo: con 14 días el cambio medio medido fue de 0,3 puntos de probabilidad,
    contra 2,7 a 3,6 sin referencia."""
    fresh = bridged(league, extras={**league["extras"], "age_days": 7})
    old = bridged(league, extras={**league["extras"], "age_days": 9})
    for a, b in zip(fresh, old):
        assert a["model_name"] == b["model_name"] == JOINT and a["model"] == b["model"] and a["ci90"] == b["ci90"]
        said = "; la referencia de la liga tiene 9 días"
        assert "días" not in a["why"] and said in b["why"] and b["why"].replace(said, "") == a["why"]


# ----------------------------------------------------------------------------- lo que el puente lee de la base

def test_load_extras_gives_the_stored_reference_with_its_age_and_the_bridge_uses_it(remote_db, league):
    from sports.hockey import league_store
    from sports.hockey.league_store import moved_skaters
    from sports.hockey.skater_bridge import load_extras

    table = SF.skater_table(CFG, league["pg"], league["tg"])
    league_store.save(CFG, SE.league_reference(table, P), moved_skaters(table, P), now=pd.Timestamp("2026-11-03 10:05", tz="UTC"))
    extras = load_extras(CFG, now=pd.Timestamp("2026-11-12 12:00", tz="UTC"))
    assert extras["reference"] == league["extras"]["reference"] and extras["problem"] is None
    assert extras["moved"] == {str(L.TRADED): {str(L.OTHER): 6, str(L.HOME): 18}}
    assert extras["last_game"] == "2026-11-02T07:00:00" and extras["saved_at"] == "2026-11-03T10:05:00Z"
    assert extras["age_days"] == 10                                  # del último partido que incluye a hoy
    out = bridged(league, extras=extras)
    assert all(r["model_name"] == JOINT and "la referencia de la liga tiene 10 días" in r["why"] for r in out)
    assert load_extras(CFG, now=pd.Timestamp("2026-11-03 12:00", tz="UTC"))["age_days"] == 1


def test_load_extras_without_a_stored_reference_says_so_and_the_bridge_falls_back(remote_db, league):
    from sports.hockey.skater_bridge import load_extras

    extras = load_extras(CFG)
    assert extras == {"reference": None, "problem": "no hay referencia de la liga guardada"}
    assert all(r["model_name"] == f"{P.name}/simple" and "no hay referencia de la liga guardada" in r["why"]
               for r in bridged(league, extras=extras))


def test_load_extras_never_raises_and_never_carries_the_connection(monkeypatch):
    from sports.hockey import league_store
    from sports.hockey.skater_bridge import load_extras

    def broken(*a, **k):
        raise RuntimeError('connection to server at "ep-abc-123.us-east-2.aws.neon.tech" failed for user "user_x"')

    monkeypatch.setattr(league_store, "load", broken)
    assert load_extras(CFG) == {"reference": None,
                                "problem": "no se pudo leer la referencia de la liga guardada (RuntimeError)"}


# ----------------------------------------------------------------------------- tabla de jugadores: una fuente por columna

def table_of(league, **kw):
    from sports.hockey.skater_bridge import players_table

    args = dict(plist=league["plist"], pg=league["two"], tg=league["tg"], view=league["view"], extras=league["extras"])
    args.update(kw)
    return players_table(CFG, args["plist"], args["pg"], args["tg"], args["view"], args["extras"])


def test_players_table_takes_shots_points_and_assists_from_the_engine_and_goals_stay_as_today(league):
    from sports.hockey.skater_bridge import TODAY

    game = engine_game(league)
    table = table_of(league)
    assert [p["player_id"] for p in table] == [p["player_id"] for p in league["plist"]]
    skaters = 0
    for before, p in zip(league["plist"], table):
        assert {k: v for k, v in p.items() if k != "stats"} == {k: v for k, v in before.items() if k != "stats"}
        assert p["stats"]["goals"] == {**before["stats"]["goals"], "model_name": TODAY}      # la columna de goles, la de hoy
        for stat in ("sog", "points", "assists"):
            new, old = p["stats"][stat], before["stats"][stat]
            if p["player_id"] in game:
                x = game[p["player_id"]][stat]
                assert new == {**old, "proj": pytest.approx(x.mean, abs=1e-12), "model_name": JOINT}
                assert abs(new["proj"] - old["proj"]) > 1e-6
            else:                                                                             # los porteros
                assert new == {**old, "model_name": TODAY}
        skaters += p["player_id"] in game
    assert skaters == 19 and len(table) == 21
    assert all("model_name" not in s for p in league["plist"] for s in p["stats"].values())   # la entrada no se toca


def test_the_players_table_and_the_rows_never_show_two_numbers_for_the_same_thing(league):
    """Fila con probabilidad, fila retenida o fila que se queda con el cálculo de hoy: la proyección de la tabla de
    jugadores es la de la fila, y el modelo que la hizo también."""
    tg, pg = league["tg"], league["two"]
    early = set(tg.loc[tg["team_id"] == L.AWAY, "game_id"].iloc[:10])                # un caso con el motor sin poder publicar
    short_tg, short_pg = tg[~tg["game_id"].isin(early)], pg[~pg["game_id"].isin(early)]
    short_plist, short_rows = L.today(CFG, short_tg, short_pg)
    cases = [(bridged(league), table_of(league)),
             (bridged(league, props=short_rows, pg=short_pg, tg=short_tg), table_of(league, plist=short_plist, pg=short_pg, tg=short_tg)),
             (bridged(league, extras=None), table_of(league, extras=None))]
    seen = set()
    for rows, table in cases:
        by = {p["player_id"]: p for p in table}
        for row in rows:
            stat = by[row["player_id"]]["stats"][STAT[row["family"]]]
            assert stat["proj"] == row["proj"] and stat["model_name"] == row["model_name"]
            seen.add((row["model_name"], row["model"] is None))
    assert len(seen) >= 5                                                             # los tres modelos, con y sin probabilidad
