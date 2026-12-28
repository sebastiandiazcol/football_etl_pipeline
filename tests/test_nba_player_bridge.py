"""Motor de jugadores NBA conectado al dossier (`sports/basketball/player_bridge.py`).

Lo que se comprueba, en un partido guardado de mentira: las ocho líneas de jugador muestran la probabilidad, el
intervalo, la muestra y el nombre del motor; quien tiene probabilidad es exactamente quien la tiene hoy; lo que el
motor no sabe calcular se queda con el número de hoy y lo dice (también el jugador sin posición conocida: sin ella sus
rebotes salen sesgados); si el motor falla entero sale el dossier de hoy con un aviso; la tabla de jugadores y la de
líneas no muestran dos números de lo mismo; y los escalones «N o más»."""
import dataclasses
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tests.test_player_bridge import _legend as legend, _md_no_calc as md_no_calc, _no_calc as no_calc
from tests.test_sports_model_nba import synthetic as nba_synthetic

ENGINE, SIMPLE = "nba-jugadores-v1", "nba-simple-v3"
NOW = datetime(2027, 1, 20, 15, 0, tzinfo=timezone.utc)
START = datetime(2027, 1, 21, 0, 0, tzinfo=timezone.utc)
FAMILIES = {"player_points": "pts", "player_rebounds": "reb", "player_assists": "ast", "player_threes": "fg3m",
            "player_pra": "pra", "player_pr": "pr", "player_pa": "pa", "player_ra": "ra"}
#        minutos, titular, rebotes, asistencias, triples intentados, dobles y libres anotados (por minuto)
ROLES = [(34, 1, .20, .18, .20, .13, .10), (32, 1, .12, .10, .22, .10, .07), (30, 1, .25, .06, .08, .15, .09),
         (28, 1, .15, .12, .15, .11, .06), (26, 1, .30, .05, .03, .14, .08), (20, 0, .16, .08, .14, .09, .05),
         (16, 0, .14, .07, .12, .08, .04), (18, 0, .18, .09, .10, .09, .05)]
STAR, SHORT, BACK, NO_AST = 1000, 1006, 1007, 1005      # titular habitual; llegó hace 8 partidos; volvió de una ausencia; sin asistencias
SIMULATION = False                                      # aquí se prueba el motor por separado; la simulación, en test_nba_sim_dossier
DNP = 1008                                              # en la lista del equipo, sin pisar la cancha en los últimos 6 partidos


@pytest.fixture(autouse=True)
def fresh_engine():
    """Cada prueba empieza sin proyección guardada (el puente recuerda la última para no repetirla)."""
    from sports.basketball import player_bridge as nb

    nb._LAST.clear()


def world(position: bool = True, dnp: bool = False, unplaced=()):
    """Liga de mentira y los jugadores de los equipos 10 y 1, con las columnas de Gold que el motor necesita.
    `position`: Gold trae la posición de cada jugador (`position_role`); `unplaced`: jugadores a los que les falta."""
    tg = nba_synthetic(days=60).assign(season_num=87)
    tg = tg.assign(start_utc=pd.to_datetime(tg.start_utc) + pd.Timedelta(days=30))
    rng = np.random.default_rng(11)
    rows = []
    for team in (10, 1):
        games = tg[tg.team_id == team].sort_values("start_utc").reset_index(drop=True)
        for i, g in enumerate(games.itertuples(index=False)):
            for j, (mins, started, reb, ast, fg3a, fg2m, ftm) in enumerate(ROLES):
                pid = team * 100 + j
                if pid == SHORT and i < len(games) - 8:
                    continue
                if pid == BACK and 30 <= i < len(games) - 10:
                    continue
                m = float(np.clip(mins + rng.normal(0, 3), 4, 46))
                a3, m2, ft = int(rng.poisson(fg3a * m)), int(rng.poisson(fg2m * m)), int(rng.poisson(ftm * m))
                m3 = int(rng.binomial(a3, 0.36))
                row = dict(game_id=g.game_id, team_id=team, player_id=pid, name=f"Jugador {pid}", start_utc=g.start_utc,
                           in_model=1, started=started, seconds=m * 60.0, reb=float(rng.poisson(reb * m)),
                           ast=np.nan if pid == NO_AST else float(rng.poisson(ast * m)), stl=float(rng.poisson(0.04 * m)),
                           fg3a=float(a3), fg3m=float(m3), fgm=float(m2 + m3), fga=float(a3 + 2 * m2), ftm=float(ft),
                           fta=float(ft + 1), pts=float(3 * m3 + 2 * m2 + ft))
                if position:
                    row["position_role"] = None if pid in unplaced else ["PG", "SG", "SF", "PF", "C", "PG", "SF", "C"][j]
                rows.append(row)
            if dnp and team == 10:                          # fila guardada con 0 segundos en sus últimos 6 partidos
                sat = i >= len(games) - 6
                rows.append(dict(game_id=g.game_id, team_id=team, player_id=DNP, name=f"Jugador {DNP}", start_utc=g.start_utc,
                                 in_model=1, started=0, seconds=0.0 if sat else 720.0, reb=0.0 if sat else 3.0,
                                 ast=0.0 if sat else 1.0, stl=0.0, fg3a=0.0 if sat else 2.0, fg3m=0.0 if sat else 1.0,
                                 fgm=0.0 if sat else 2.0, fga=0.0 if sat else 5.0, ftm=0.0 if sat else 1.0,
                                 fta=0.0 if sat else 1.0, pts=0.0 if sat else 6.0, **({"position_role": "SF"} if position else {})))
    return tg, pd.DataFrame(rows)


def cfg(wired: bool = True, steals: bool = False):
    """Configuración NBA: con el motor declarado (como en el repositorio) o sin él (el dossier de hoy)."""
    from sports.config import load_sport

    base = load_sport("nba")
    d = {**base.raw["dossier"], "player_simulation": SIMULATION}
    if not wired:
        for key in ("player_bridge", "player_table", "player_notes"):
            d.pop(key, None)
    if steals:                                              # un mercado que el motor no cubre
        d.update(prop_stats={**d["prop_stats"], "player_steals": ["stl"]}, player_stats=[*d["player_stats"], ["stl", "Robos"]],
                 prop_labels={**d["prop_labels"], "player_steals": "robos"})
    return dataclasses.replace(base, raw={**base.raw, "dossier": d})


def view(**extra):
    return {"game_id": 999, "home": {"id": 10, "name": "Local FC"}, "away": {"id": 1, "name": "Visita FC"},
            "start_utc": START, "start_local": "2027-01-20T19:00:00-05:00", "venue": "Arena", "game_type": "regular",
            "injuries": [{"team": "Local FC", "player": "Jugador 1001", "status": "Baja", "reason": "rodilla",
                          "expected_return": None, "checked_at": "20/01 10:00"}], **extra}


def lines(pg: pd.DataFrame, wanted):
    """Filas de cuota «más de» para (jugador, familia): la línea es la media del jugador redondeada a ,5."""
    rows = []
    for pid, family, *fixed in wanted:
        g = pg[pg.player_id == pid]
        cols = {"player_steals": ["stl"]}.get(family) or {"pts": ["pts"], "reb": ["reb"], "ast": ["ast"], "fg3m": ["fg3m"],
                                                         "pra": ["pts", "reb", "ast"], "pr": ["pts", "reb"],
                                                         "pa": ["pts", "ast"], "ra": ["reb", "ast"]}[FAMILIES[family]]
        mean = float(g[cols].sum(axis=1, min_count=1).mean())
        line = fixed[0] if fixed else (np.floor(mean) + 0.5) if np.isfinite(mean) else 2.5
        rows.append(dict(family=family, participant=f"Jugador {pid}", scope="game", includes_ot=True, includes_so=False,
                         side="over", line=line, fair=0.5, best_odds=1.9, best_house="Rushbet", is_main=True))
    return rows


def odds(sport_json, pg, wanted):
    from tests.test_sports_dossier import _odds as kambi_odds

    o = kambi_odds(sport_json, "nba")
    team_rows = o.markets[~o.markets["family"].astype(str).str.startswith("player")]
    o.markets = pd.concat([team_rows, pd.DataFrame(lines(pg, wanted))], ignore_index=True)
    return o


ALL = [(STAR, f) for f in FAMILIES] + [(1001, "player_points"), (101, "player_rebounds"), (SHORT, "player_points"),
                                       (BACK, "player_rebounds"), (NO_AST, "player_points"), (NO_AST, "player_pra")]


def dossier(sport_json, wired=True, wanted=ALL, steals=False, position=True, v=None, now=NOW, dnp=False, unplaced=()):
    from sports.dossier import build_dossier

    tg, pg = world(position, dnp, unplaced)
    return build_dossier(cfg(wired, steals), v or view(), tg, pg, odds(sport_json, pg, wanted), now=now)


def engine(position=True):
    """Lo que el motor dice por su cuenta para el mismo partido."""
    from sports.basketball import player_engine as pe

    tg, pg = world(position)
    par = pe.load_params()
    ctx = pe.default_context(tg, 10, 1, START.replace(tzinfo=None), game_id=999, max_games=par.max_games)
    return {p.player_id: p for p in pe.project_game(pg, tg, ctx, par)}


def prop(d, pid, family):
    return next(r for r in d["json"]["props"] if r["player_id"] == pid and r["family"] == family)


def player(d, pid):
    return next(p for p in d["json"]["players"] if p["player_id"] == pid)


def table(md: str, title: str, end: str):
    rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in md.split(title)[1].split(end)[0].splitlines()
            if ln.startswith("|")]
    return [dict(zip(rows[0], r)) for r in rows[2:]]


def strip(rows):
    return [{k: v for k, v in r.items() if k != "why"} for r in rows]


# ------------------------------------------------------------------------- A. las ocho líneas con el motor

def test_the_repository_declares_the_engine_for_nba():
    """Solo NBA: lo que declare otro deporte (NHL tendrá su propio motor) no es asunto de esta prueba."""
    from sports.config import load_sport

    d = load_sport("nba").raw["dossier"]
    assert d["player_bridge"] == "sports.basketball.player_bridge:with_engine"
    assert d["player_table"] == "sports.basketball.player_bridge:table_with_engine"
    assert d["player_notes"] == "sports.basketball.player_bridge:notes"
    assert d["model_version"] == SIMPLE                     # la versión del deporte no cambia: cuenta los partidos de la prueba B


def test_eight_markets_show_the_engines_probability_interval_sample_and_name(sport_json):
    d, e = dossier(sport_json), engine()[STAR]
    shown = {r["Mercado"]: r for r in table(d["md"], "### Líneas de jugador de hoy", "## 10.") if r["Jugador"] == f"Jugador {STAR}"}
    assert len(shown) == 8
    for family, stat in FAMILIES.items():
        r, s = prop(d, STAR, family), e.stats[stat]
        assert r["model"] == pytest.approx(s.prob_over(r["line"]), abs=1e-12) and 0.02 < r["model"] < 0.98
        assert list(r["ci90"]) == pytest.approx(list(e.prob_interval(stat, r["line"])), abs=1e-12)
        assert r["ci90"][0] < r["model"] < r["ci90"][1]
        assert r["proj"] == pytest.approx(s.mean) and r["n"] == s.games == 40 and r["exp_minutes"] == pytest.approx(e.minutes)
        assert r["range90"] == list(s.interval) and r["sd"] > 0
        assert r["model_name"] == ENGINE and r["why"].startswith(f"Motor de jugadores ({ENGINE}): 40 partidos; minutos esperados")
        row = shown[cfg().raw["dossier"]["prop_labels"][family]]
        assert row["Modelo usado"] == ENGINE and row["n"] == "40"
        assert row["Modelo más de (IC 90 %)"].startswith(f"{r['model'] * 100:.1f} %")


def test_who_gets_a_probability_is_exactly_who_gets_one_today(sport_json):
    today, d = dossier(sport_json, wired=False), dossier(sport_json)
    with_number = lambda x: {(r["player_id"], r["family"]) for r in x["json"]["props"] if r["model"] is not None}  # noqa: E731
    assert with_number(d) == with_number(today) and len(with_number(d)) == 11
    assert [(r["player_id"], r["family"], r["line"], r["fair"], r["best_odds"], r["hits_season"]) for r in d["json"]["props"]] == \
        [(r["player_id"], r["family"], r["line"], r["fair"], r["best_odds"], r["hits_season"]) for r in today["json"]["props"]]
    e = engine()
    for pid, family, said in ((SHORT, "player_points", "menos de 15 partidos con minutos (8)"),
                              (BACK, "player_rebounds", "volvió tras 20 partidos del equipo sin jugar; lleva 10")):
        r, t = prop(d, pid, family), prop(today, pid, family)
        assert r["model"] is None and r["ci90"] is None and t["model"] is None
        assert r["discarded"] == t["discarded"] == "muestra menor de 15 partidos"
        assert r["model_name"] == ENGINE and said in r["why"] and "Sin probabilidad, igual que con el modelo simple" in r["why"]
        assert r["proj"] == pytest.approx(e[pid].stats[FAMILIES[family]].mean)     # la proyección sí es la del motor


def test_a_market_the_engine_does_not_cover_keeps_todays_number_and_says_so(sport_json):
    wanted = [(STAR, "player_points"), (STAR, "player_steals")]
    today, d = dossier(sport_json, wired=False, wanted=wanted, steals=True), dossier(sport_json, wanted=wanted, steals=True)
    r, t = prop(d, STAR, "player_steals"), prop(today, STAR, "player_steals")
    assert t["model"] is not None and strip([r]) == strip([t])
    assert r["model_name"] == SIMPLE and "no cubre este mercado" in r["why"] and SIMPLE in r["why"]
    assert prop(d, STAR, "player_points")["model_name"] == ENGINE          # lo que sí cubre no se pierde por eso
    p, tp = player(d, STAR), player(today, STAR)
    assert p["model_name"] == ENGINE and p["stats"]["stl"] == tp["stats"]["stl"] and "robos" in p["why"]
    assert p["stats"]["pts"]["proj"] != tp["stats"]["pts"]["proj"]


def test_a_player_the_engine_cannot_price_keeps_todays_numbers_and_says_so(sport_json):
    today, d = dossier(sport_json, wired=False), dossier(sport_json)
    for family in ("player_points", "player_pra"):
        r, t = prop(d, NO_AST, family), prop(today, NO_AST, family)
        assert strip([r]) == strip([t]) and r["model_name"] == SIMPLE
        assert "le falta un dato de este jugador" in r["why"] and "asistencias" in r["why"]
    assert prop(today, NO_AST, "player_points")["model"] is not None        # hoy tiene número, y lo conserva
    p, tp = player(d, NO_AST), player(today, NO_AST)
    assert strip([p]) == strip([tp]) and p["model_name"] == SIMPLE and "asistencias" in p["why"]


def test_a_player_the_engine_does_not_project_keeps_todays_row_and_says_so(sport_json):
    """Quien no pisó la cancha en los últimos 5 partidos del equipo sigue en la lista de hoy; el motor no lo proyecta."""
    wanted = [(STAR, "player_points"), (DNP, "player_points")]
    today, d = dossier(sport_json, wired=False, wanted=wanted, dnp=True), dossier(sport_json, wanted=wanted, dnp=True)
    r, p = prop(d, DNP, "player_points"), player(d, DNP)
    assert strip([r]) == strip([prop(today, DNP, "player_points")]) and strip([p]) == strip([player(today, DNP)])
    for row in (r, p):
        assert row["model_name"] == SIMPLE and "no proyecta a este jugador" in row["why"]
    assert prop(d, STAR, "player_points")["model_name"] == ENGINE and player(d, STAR)["model_name"] == ENGINE


def test_a_line_that_does_not_fit_the_players_other_lines_stays_without_probability(sport_json):
    """La línea que hoy se descarta por no cuadrar con las otras del jugador tampoco tiene probabilidad con el motor."""
    wanted = [(1001, "player_points"), (1001, "player_pa", 5.5), (1001, "player_rebounds")]
    today, d = dossier(sport_json, wired=False, wanted=wanted), dossier(sport_json, wanted=wanted)
    e = engine()[1001]
    for family in ("player_points", "player_pa"):
        r, t = prop(d, 1001, family), prop(today, 1001, family)
        assert t["model"] is None and t["discarded"] == "línea incoherente con las otras del jugador"
        assert r["model"] is None and r["ci90"] is None and r["discarded"] == t["discarded"] and r["model_name"] == ENGINE
        assert r["why"].endswith("Sin probabilidad, igual que con el modelo simple: línea incoherente con las otras del jugador.")
        assert r["proj"] == pytest.approx(e.stats[FAMILIES[family]].mean)
    reb = prop(d, 1001, "player_rebounds")
    assert reb["model"] == pytest.approx(e.stats["reb"].prob_over(reb["line"])) and reb["model_name"] == ENGINE
    assert [s["label"] for s in d["json"]["selections"] if s["kind"] == "player"] == \
        [s["label"] for s in today["json"]["selections"] if s["kind"] == "player"]


def test_engine_numbers_are_plain_numbers_in_the_json(sport_json):
    """Lo que el motor pone en las filas se guarda como número, no como texto (el JSON convierte a texto lo que no entiende)."""
    import json

    from sports.dossier import to_json

    back = json.loads(to_json(dossier(sport_json)["json"]))
    r = next(x for x in back["props"] if x["player_id"] == STAR and x["family"] == "player_points")
    assert all(isinstance(x, float) for x in (r["model"], r["proj"], r["exp_minutes"], r["sd"], *r["ci90"]))
    assert all(type(x) is int for x in (r["n"], *r["range90"]))
    p = next(x for x in back["players"] if x["player_id"] == STAR)
    assert type(p["minutes_n"]) is int and isinstance(p["exp_minutes"], float) and isinstance(p["stats"]["reb"]["proj"], float)


def test_a_player_never_carries_two_models(sport_json, monkeypatch):
    """Si el motor se abstuviera donde hoy hay probabilidad, ese jugador sale entero con el modelo simple."""
    from sports.basketball import player_engine as pe

    real = pe.project_game

    def abstaining(*a, **k):
        out = real(*a, **k)
        for p in out:
            if p.player_id == STAR:
                p.stats["reb"].pmf = None
        return out

    today = dossier(sport_json, wired=False)
    monkeypatch.setattr(pe, "project_game", abstaining)
    d = dossier(sport_json)
    mine = lambda x: [r for r in x["json"]["props"] if r["player_id"] == STAR]  # noqa: E731
    assert strip(mine(d)) == strip(mine(today)) and all(r["model_name"] == SIMPLE for r in mine(d))
    assert "no da probabilidad en rebotes" in prop(d, STAR, "player_rebounds")["why"]
    assert strip([player(d, STAR)]) == strip([player(today, STAR)]) and "no lleva dos modelos" in player(d, STAR)["why"]
    assert prop(d, 1001, "player_points")["model_name"] == ENGINE          # los demás siguen con el motor


def test_engine_failing_whole_leaves_todays_dossier_plus_the_notice(sport_json, monkeypatch):
    from sports.basketball import player_engine as pe

    today = dossier(sport_json, wired=False)

    def boom(*a, **k):
        raise RuntimeError("tabla rota")

    monkeypatch.setattr(pe, "project_game", boom)
    d = dossier(sport_json)
    assert strip(d["json"]["props"]) == strip(today["json"]["props"]) and strip(d["json"]["players"]) == strip(today["json"]["players"])
    assert all(r["model_name"] == SIMPLE and "tabla rota" in r["why"] for r in d["json"]["props"] + d["json"]["players"])
    assert no_calc(d["json"]["selections"]) == no_calc(today["json"]["selections"])
    assert d["json"]["meta"]["player_models"] == {SIMPLE: 30}               # 14 líneas y 16 jugadores
    notice = [ln for ln in d["md"].split("## 3. Alertas")[1].split("## 4.")[0].splitlines() if "motor de jugadores" in ln.lower()]
    assert len(notice) == 1 and f"Motor de jugadores ({ENGINE}) sin usar" in notice[0] and "tabla rota" in notice[0]
    # el archivo de hoy más el aviso; y cada fila de jugador dice que salió del modelo simple, de respaldo, y por qué
    assert md_no_calc(d["md"].replace(notice[0] + "\n", "")) == md_no_calc(today["md"])
    rows = [s for s in d["json"]["selections"] if s["kind"] == "player"]
    assert rows and all(s["calc"] == "jugador (respaldo)" and "tabla rota" in s["calc_why"] for s in rows)
    assert legend(d["md"]).count("**jugador (respaldo)** = ") == 1 and "tabla rota" in legend(d["md"])
    assert f"Versión del modelo: {SIMPLE}. Versión" in d["md"]


# ------------------------------------------------------------------------- B. un número por jugador y estadística

def test_players_table_and_lines_table_never_show_two_numbers(sport_json):
    d, e = dossier(sport_json), engine()
    shown = {r["Jugador"]: r for r in table(d["md"], "## 9. Jugadores", "### Líneas de jugador de hoy")}
    for p in d["json"]["players"]:
        mine = [r for r in d["json"]["props"] if r["player_id"] == p["player_id"]]
        assert {r["model_name"] for r in mine} <= {p["model_name"]}        # un jugador, un modelo
        for r in mine:
            cols = cfg().raw["dossier"]["prop_stats"][r["family"]]
            assert r["exp_minutes"] == p["exp_minutes"]
            if len(cols) == 1:
                assert r["proj"] == p["stats"][cols[0]]["proj"]
                assert r["n"] == p["stats"][cols[0]]["n"]       # y la muestra que la acompaña es la del mismo modelo
        assert shown[p["name"]]["Modelo usado"] == p["model_name"]
    star = player(d, STAR)
    assert star["model_name"] == ENGINE and star["exp_minutes"] == pytest.approx(e[STAR].minutes) and star["minutes_n"] == 40
    assert [star["stats"][c]["proj"] for c in ("pts", "reb", "ast", "fg3m")] == \
        pytest.approx([e[STAR].stats[c].mean for c in ("pts", "reb", "ast", "fg3m")])
    assert [star["stats"][c]["n"] for c in ("pts", "reb", "ast", "fg3m")] == [40] * 4      # no los 15 del modelo simple
    assert shown[f"Jugador {STAR}"]["Min. esperados"] == f"{e[STAR].minutes:.1f} (n=40)"
    back = player(d, BACK)                                  # sin probabilidad, pero su proyección también es la del motor
    assert back["model_name"] == ENGINE and back["stats"]["reb"]["proj"] == pytest.approx(e[BACK].stats["reb"].mean)
    assert "volvió tras 20 partidos" in back["why"] and back["mark"] == "volvió tras 20 partidos del equipo sin jugar"
    assert sum(p["model_name"] == ENGINE for p in d["json"]["players"]) == 15 and len(d["json"]["players"]) == 16


def test_candidate_filter_reads_the_minutes_the_table_shows(sport_json):
    d = dossier(sport_json)
    sel = next(s for s in d["json"]["selections"] if s["kind"] == "player" and s["label"].startswith(f"Jugador {STAR} "))
    assert sel["exp_minutes"] == player(d, STAR)["exp_minutes"] and sel["sample"] == 40


# ------------------------------------------------------------------------- cabecera, frescura y cautelas

def test_each_player_selection_says_which_calculation_made_it(sport_json):
    """Sección 10: la columna «Cálculo» y su leyenda. Las filas del motor llevan un texto igual para todas (la leyenda
    lo imprime una vez, aunque el `why` de cada fila cuente lo de su jugador); las que se quedan con el modelo simple
    dicen que es el de respaldo y por qué."""
    from sports.dossier import PLAYER_CALC

    d = dossier(sport_json, dnp=True, wanted=ALL + [(DNP, "player_points")])
    rows = [s for s in d["json"]["selections"] if s["kind"] == "player"]
    by_engine = [s for s in rows if s["calc"] == "jugador (motor)"]
    backup = [s for s in rows if s["calc"] == "jugador (respaldo)"]
    assert by_engine and len(by_engine) + len(backup) == len(rows)
    assert len({r["why"] for r in d["json"]["props"] if r["model_name"] == ENGINE}) > 1      # cada fila, su historia
    assert len({(s["calc_name"], s["calc_why"]) for s in by_engine}) == 1                   # la leyenda, una sola vez
    name, why = by_engine[0]["calc_name"], by_engine[0]["calc_why"]
    assert name.startswith(f"motor de jugadores {ENGINE}: ") and "posición" in name and "escenarios de minutos" in name
    assert "posición" in why and "partidos" not in why
    assert legend(d["md"]).count("**jugador (motor)** = ") == 1 and f"**jugador (motor)** = {name} ({why})" in legend(d["md"])
    assert "**jugador** = " not in legend(d["md"]) and "único cálculo de jugadores" not in d["md"]
    for s in backup:                                                                     # el que el motor no proyecta
        assert s["calc_name"] == PLAYER_CALC["calc_name"] and s["calc_why"].startswith("modelo simple de respaldo: ")
    props = {(r["name"], r["team"]): r["model_name"] for r in d["json"]["props"]}
    assert all((props[(s["player"], s["team"])] == ENGINE) == (s["calc"] == "jugador (motor)") for s in rows)


def test_header_says_both_names_and_the_sport_version_stays(sport_json):
    d = dossier(sport_json)
    assert f"Versión del modelo: {SIMPLE}; jugadores: {ENGINE}. Versión de la plantilla" in d["md"]
    assert d["json"]["meta"]["model_version"] == SIMPLE
    assert d["json"]["meta"]["player_models"] == {ENGINE: 27, SIMPLE: 3}    # 12 líneas y 15 jugadores; el sin asistencias, 2 y 1


def test_typical_values_date_is_in_the_parameters_file():
    from sports.basketball import player_engine as pe

    cut = pd.Timestamp(pe.load_params().typical_cut)
    assert pd.Timestamp("2026-12-11") <= cut <= pd.Timestamp("2027-12-31") and cut == cut.normalize()


def _notes(now, cut="2026-12-23", monkeypatch=None):
    from sports.basketball import player_bridge as nb, player_engine as pe

    par = dataclasses.replace(pe.load_params(), typical_cut=cut)
    monkeypatch.setattr(pe, "load_params", lambda path=None: par)
    rows = [dict(model_name=ENGINE, why="x")]
    return nb.notes(cfg(), rows, rows, None, now)


def test_freshness_row_carries_the_cut_date(sport_json, monkeypatch):
    n = _notes(datetime(2026, 12, 25, 3, 0, tzinfo=timezone.utc), monkeypatch=monkeypatch)
    assert n["sources"] == [("Valores típicos del motor de jugadores (ritmos por posición y escenarios de minutos)",
                             "cálculo propio con los partidos guardados", "medidos con partidos hasta el 23/12/2026 (hace 2 días)")]
    assert n["alerts"] == []
    d = dossier(sport_json)
    assert "| Valores típicos del motor de jugadores" in d["md"].split("### De dónde sale cada dato")[1].split("## 3.")[0]


@pytest.mark.parametrize("days, warned", [(28, False), (29, True), (90, True)])
def test_warning_when_typical_values_are_older_than_28_days(days, warned, monkeypatch):
    n = _notes(datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc) + pd.Timedelta(days=days), monkeypatch=monkeypatch)
    assert len(n["alerts"]) == int(warned)
    if warned:
        assert n["alerts"][0].startswith("- ") and f"hace {days} días" in n["alerts"][0] and "23/12/2026" in n["alerts"][0]
        assert "volver a medirlos" in n["alerts"][0]


@pytest.mark.parametrize("now, text", [
    (datetime(2026, 12, 23, 22, 0, tzinfo=timezone.utc), "medidos con partidos hasta el 23/12/2026 (hoy)"),
    (datetime(2026, 12, 24, 1, 0, tzinfo=timezone.utc), "medidos con partidos hasta el 23/12/2026 (hace 1 día)"),
    # un dossier armado con fecha anterior a la medición (rehacer un partido pasado): sin «hace −3 días»
    (datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc), "medidos con partidos hasta el 23/12/2026"),
])
def test_freshness_text_never_shows_a_negative_age(now, text, monkeypatch):
    n = _notes(now, monkeypatch=monkeypatch)
    assert n["sources"][0][2] == text and n["alerts"] == []


def test_parameters_without_a_date_say_so(monkeypatch):
    n = _notes(NOW, cut=None, monkeypatch=monkeypatch)
    assert "sin fecha" in n["sources"][0][2] and len(n["alerts"]) == 1 and "no tienen fecha" in n["alerts"][0]


def test_fixed_cautions_and_method_are_in_section_9(sport_json):
    d = dossier(sport_json)
    section = d["md"].split("## 9. Jugadores")[1].split("| Equipo | Jugador |")[0]
    assert "**Qué modelo hace cada número de jugador.**" in section and f"«{ENGINE}»" in section and f"«{SIMPLE}»" in section
    for said in ("**Cautelas del motor de jugadores.**", "78 partidos", "titulares habituales", "la media de la temporada",
                 "80 % o más", "rebotes", "confirma quién juega", "nada de esto prueba valor"):
        assert said in section
    assert "solo lleva a jugadores cuya posición conoce" in section
    assert "beats" not in section and "supera a la casa" not in section


def test_position_comes_from_the_gold_column(sport_json):
    d = dossier(sport_json)
    assert "tasa encogida hacia la de su posición (base)" in prop(d, STAR, "player_points")["why"]
    assert "posición desconocida" not in prop(d, STAR, "player_points")["why"]
    assert "position_role" not in d["md"].split("## 3. Alertas")[1].split("## 4.")[0]


def test_without_positions_the_engine_carries_nobody_and_the_file_says_why(sport_json):
    """Gold sin la columna de posición (`main` hoy). Medido: sin ella los rebotes del motor salen altos en bases y
    escoltas y bajos en pívots, así que nadie sale con el motor y el archivo lo dice una vez."""
    from sports.dossier import PLAYER_CALC

    today, d = dossier(sport_json, wired=False, position=False), dossier(sport_json, position=False)
    assert strip(d["json"]["props"]) == strip(today["json"]["props"]) and strip(d["json"]["players"]) == strip(today["json"]["players"])
    assert no_calc(d["json"]["selections"]) == no_calc(today["json"]["selections"])
    assert d["json"]["meta"]["player_models"] == {SIMPLE: 30}
    assert all(r["model_name"] == SIMPLE and "no conoce la posición de este jugador" in r["why"] and "rebotes" in r["why"]
               for r in d["json"]["props"] + d["json"]["players"])
    notice = [ln for ln in d["md"].split("## 3. Alertas")[1].split("## 4.")[0].splitlines() if "motor de jugadores" in ln.lower()]
    assert len(notice) == 1 and notice[0].startswith(f"- Motor de jugadores ({ENGINE}) sin usar en este archivo")
    assert "`position_role`" in notice[0] and "rebotes" in notice[0] and SIMPLE in notice[0] and "este jugador" not in notice[0]
    # el archivo de hoy más el aviso; y «Cálculo» dice en cada fila de jugador que es el modelo simple, de respaldo
    assert md_no_calc(d["md"].replace(notice[0] + "\n", "")) == md_no_calc(today["md"])
    rows = [s for s in d["json"]["selections"] if s["kind"] == "player"]
    assert rows and {(s["calc"], s["calc_name"]) for s in rows} == {("jugador (respaldo)", PLAYER_CALC["calc_name"])}
    assert {s["calc_why"] for s in rows} == {"modelo simple de respaldo: el motor de jugadores no conoce la posición de este "
                                             "jugador (sin ella sus rebotes salen sesgados: altos en bases y escoltas, bajos en pívots)"}
    assert legend(d["md"]).count("**jugador (respaldo)** = ") == 1 and "| jugador (respaldo) |" in d["md"]
    assert "único cálculo de jugadores" in today["md"] and "único cálculo de jugadores" not in d["md"]
    assert f"Versión del modelo: {SIMPLE}. Versión" in d["md"]
    wanted = [(STAR, "player_points"), (DNP, "player_points")]             # aunque a alguno, además, no lo proyecte
    mixed = dossier(sport_json, position=False, dnp=True, wanted=wanted)
    assert "no proyecta a este jugador" in prop(mixed, DNP, "player_points")["why"]
    assert [ln for ln in mixed["md"].splitlines() if "sin usar en este archivo" in ln] == notice


def test_unused_engine_notice_gives_the_most_repeated_reason():
    from sports.basketball import player_bridge as nb

    rare, common = dict(model_name=SIMPLE, why="motivo raro."), dict(model_name=SIMPLE, why="motivo repetido.")
    n = nb.notes(cfg(), [common], [rare, common], None, NOW)
    assert n == {"alerts": [f"- Motor de jugadores ({ENGINE}) sin usar en este archivo. motivo repetido."]}
    assert nb.notes(cfg(), [], [], None, NOW) == {"alerts": []}            # sin filas de jugador no hay nada que avisar


def test_a_player_whose_position_is_unknown_keeps_todays_numbers_and_says_so(sport_json):
    today, d = dossier(sport_json, wired=False, unplaced=(1001,)), dossier(sport_json, unplaced=(1001,))
    r, p = prop(d, 1001, "player_points"), player(d, 1001)
    assert strip([r]) == strip([prop(today, 1001, "player_points")]) and strip([p]) == strip([player(today, 1001)])
    for row in (r, p):
        assert row["model_name"] == SIMPLE and "no conoce la posición de este jugador" in row["why"]
    assert prop(d, STAR, "player_points")["model_name"] == ENGINE and player(d, STAR)["model_name"] == ENGINE
    assert d["json"]["meta"]["player_models"] == {ENGINE: 25, SIMPLE: 5}    # el sin asistencias (2 y 1) y este (1 y 1)
    assert "sin usar" not in d["md"].split("## 3. Alertas")[1].split("## 4.")[0]


# ------------------------------------------------------------------------- lo que llega de la app

def test_dates_with_and_without_zone_and_text_columns_give_the_same(sport_json):
    """La app pasa la hora del partido con zona y las tablas pueden venir como texto: el resultado no cambia."""
    from sports.basketball import player_bridge as nb

    tg, pg = world()
    base = nb.projection(pg, tg, view())[1]
    as_text = nb.projection(pg.assign(start_utc=pg.start_utc.dt.strftime("%Y-%m-%d %H:%M:%S.%f"), seconds=pg.seconds.astype(str),
                                      team_id=pg.team_id.astype(str)),
                            tg.assign(start_utc=tg.start_utc.dt.strftime("%Y-%m-%dT%H:%M:%SZ"), team_id=tg.team_id.astype(str)),
                            view(start_utc="2027-01-21T00:00:00Z"))[1]
    naive = nb.projection(pg, tg, view(start_utc=START.replace(tzinfo=None)))[1]
    mine = engine()
    for other in (as_text, naive, mine):
        assert set(other) == set(base) and len(base) == 16
        for pid, p in base.items():
            assert other[pid].minutes == pytest.approx(p.minutes) and other[pid].stats["pra"].mean == pytest.approx(p.stats["pra"].mean)


def test_stored_absences_are_not_passed_to_the_engine(monkeypatch):
    """La lista de bajas guardada no entra (medido: con ella las probabilidades altas prometen de más)."""
    from sports.basketball import player_bridge as nb, player_engine as pe

    seen = {}
    real = pe.default_context

    def spy(*a, **k):
        seen.update(k, n=len(a))
        return real(*a, **k)

    monkeypatch.setattr(pe, "default_context", spy)
    tg, pg = world()
    nb.projection(pg, tg, view())
    assert "absent" not in seen and "playing" not in seen and seen["game_id"] == 999 and seen["max_games"] == 40


def test_the_engine_projects_the_game_once_per_dossier(sport_json, monkeypatch):
    from sports.basketball import player_bridge as nb, player_engine as pe

    calls = []
    real = pe.project_game
    monkeypatch.setattr(pe, "project_game", lambda *a, **k: calls.append(a[2]) or real(*a, **k))
    dossier(sport_json)
    assert len([c for c in calls if not c.out_today]) == 1
    assert len(calls) <= 4                                  # y como mucho tres más: «falta un compañero», los dos equipos a la vez
    del calls[1:]
    tg, pg = world()
    nb.projection(pg.assign(pts=pg.pts + 1), tg, view())    # otros datos: se vuelve a calcular
    assert len(calls) == 2


def test_a_projection_stored_by_another_call_in_between_is_never_returned(monkeypatch):
    """Dos sesiones de la app a la vez: lo que devuelve una llamada no puede ser lo que otra acaba de guardar."""
    from sports.basketball import player_bridge as nb

    class Crowded(dict):
        """Memoria en la que otra sesión guarda su partido justo después de cada escritura."""

        def _other_session(self):
            for key in list(self):
                dict.__setitem__(self, key, ("otro partido", {}) if isinstance(dict.__getitem__(self, key), tuple) else
                                 {} if isinstance(dict.__getitem__(self, key), dict) else "otro partido")

        def __setitem__(self, key, value):
            dict.__setitem__(self, key, value)
            self._other_session()

        def update(self, *a, **k):
            dict.update(self, *a, **k)
            self._other_session()

    monkeypatch.setattr(nb, "_LAST", Crowded())
    tg, pg = world()
    players = nb.projection(pg, tg, view())[1]
    assert len(players) == 16 and players[STAR].minutes == pytest.approx(engine()[STAR].minutes)


def test_the_app_page_has_no_player_numbers_of_its_own():
    """La pantalla NBA no calcula jugadores: salen solo del dossier, armado por la única llamada `export_dossier`."""
    import ast

    tree = ast.parse((Path(__file__).resolve().parents[1] / "ui" / "page_sport.py").read_text(encoding="utf-8"))
    imported = {(n.module or "") + "." + a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    imported |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not [m for m in imported if any(w in m for w in ("player_engine", "player_bridge", "simple_model", "player_props",
                                                           "player_variance", "dossier.players", "dossier.build_dossier"))]
    calls = [n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)]
    assert calls.count("export_dossier") == 1 and "players" not in calls and "player_props" not in calls


# ------------------------------------------------------------------------- D. escalones «N o más»

LADDERS = {"{n}+ Points Scored By The Player": "player_points", "{n}+ Rebounds By The Player": "player_rebounds",
           "{n}+ Assists By The Player": "player_assists", "{n}+ Three-Point Field Goals Made By The Player": "player_threes",
           "{n}+ Points, Rebounds & Assists By The Player": "player_pra", "{n}+ Points & Rebounds By The Player": "player_pr",
           "{n}+ Points & Assists By The Player": "player_pa", "{n}+ Rebounds & Assists By The Player": "player_ra"}


def stored_rungs(payload: dict, house: str):
    """Los escalones de una respuesta real de Kambi tal como los guarda el lector de escaleras: familia + «_ladder»,
    lado «más de», línea N − 0,5, cuota, casa y jugador."""
    out = []
    for offer in payload["betOffers"]:
        oc = offer["outcomes"]
        if len(oc) != 1 or oc[0].get("type") != "OT_YES" or not oc[0].get("line"):
            continue
        n = int(oc[0]["line"] // 1000)
        family = LADDERS.get(offer["criterion"]["englishLabel"].rsplit(" - ", 1)[0].replace(str(n), "{n}", 1))
        if family is not None:
            out.append(dict(house=house, family=family + "_ladder", side="over", line=n - 0.5, odds=oc[0]["odds"] / 1000.0,
                            participant=oc[0]["participant"], fetched_at="2026-12-23T16:36:00Z"))
    return out


def captured_world(sport_json):
    """Los dos jugadores de las capturas reales (Hawks–Pistons, 23/12/2026) con estadísticas de mentira."""
    payloads = {h: sport_json(f"kambi_nba_ladders_{h}.json") for h in ("betplay", "rsico")}
    offers = [o for h, p in payloads.items() for o in stored_rungs(p, h)]
    names = sorted({o["participant"] for o in offers})
    tg, pg = world()
    pg = pg.assign(name=pg["name"].where(~pg.player_id.isin([STAR, 1002]),
                                         pg.player_id.map({STAR: names[0], 1002: names[1]})))
    return offers, names, tg, pg


def test_rungs_of_two_real_captures_get_the_engines_at_least_n(sport_json):
    from sports.basketball import player_bridge as nb

    offers, names, tg, pg = captured_world(sport_json)
    assert names == ["Corey Kispert", "Dyson Daniels"] and len(offers) == 32
    rows = nb.rungs(cfg(), offers, pg, tg, view())
    e = nb.projection(pg, tg, view())[1]
    assert len(rows) == len(offers)
    for o, r in zip(offers, rows):                          # una fila por oferta, en su orden, con su precio intacto
        pid = {names[0]: STAR, names[1]: 1002}[o["participant"]]
        stat, n = FAMILIES[o["family"][:-len("_ladder")]], int(o["line"] + 0.5)
        s = e[pid].stats[stat]
        assert (r["player_id"], r["participant"], r["family"], r["stat"], r["n"], r["line"]) == \
            (pid, o["participant"], o["family"][:-len("_ladder")], stat, n, n - 0.5)
        assert (r["odds"], r["house"], r["fetched_at"]) == (o["odds"], o["house"], o["fetched_at"])
        assert r["model"] == pytest.approx(s.at_least(n), abs=1e-12)
        assert list(r["ci90"]) == pytest.approx(list(e[pid].prob_interval(stat, n - 0.5)), abs=1e-12)
        assert r["ci90"][0] <= r["model"] <= r["ci90"][1]
        assert (r["games"], r["model_name"]) == (s.games, ENGINE) and r["proj"] == pytest.approx(s.mean)
        assert r["why"].startswith(f"Motor de jugadores ({ENGINE}): ")
    by = {}
    for r in rows:
        by.setdefault((r["player_id"], r["stat"], r["house"]), []).append((r["n"], r["model"]))
    assert len(by) == 6
    for ladder in by.values():                              # pedir más nunca es más probable
        probs = [p for _, p in sorted(ladder)]
        assert all(a >= b for a, b in zip(probs, probs[1:])) and probs[0] > probs[-1]
    same = {}
    for r in rows:
        same.setdefault((r["player_id"], r["stat"], r["n"]), set()).add(round(r["model"], 12))
    assert all(len(v) == 1 for v in same.values())         # la misma apuesta en las dos casas: la misma probabilidad
    as_table = pd.DataFrame(offers).assign(player_id=np.nan, n=np.nan, scope="game")      # como sale de la base guardada
    assert nb.rungs(cfg(), as_table, pg, tg, view()) == rows


def test_rungs_accept_n_or_line_and_a_known_player_id(sport_json):
    from sports.basketball import player_bridge as nb

    tg, pg = world()
    e = nb.projection(pg, tg, view())[1][STAR]
    rows = nb.rungs(cfg(), [dict(player_id=STAR, family="player_points", n=10, odds=1.4, house="Rushbet", fetched_at=None),
                            dict(player_id=STAR, family="player_points_ladder", line=9.5, odds=1.38, house="BetPlay", fetched_at=None)],
                    pg, tg, view())
    assert [r["model"] for r in rows] == pytest.approx([e.stats["pts"].at_least(10)] * 2)
    assert [r["n"] for r in rows] == [10, 10] and rows[0]["name"] == f"Jugador {STAR}" and rows[0]["team_id"] == 10


def test_rungs_without_a_number_say_why(sport_json):
    from sports.basketball import player_bridge as nb

    tg, pg = world()
    offer = lambda family="player_rebounds_ladder", **k: dict(family=family, line=3.5, odds=1.5, house="Rushbet",  # noqa: E731
                                                              fetched_at=None, **k)
    rows = nb.rungs(cfg(), [offer(participant="Nadie Conocido"), offer(participant=f"Jugador {BACK}"),
                            offer(participant=f"Jugador {STAR}", family="player_steals_ladder"),
                            offer(participant=f"Jugador {NO_AST}", family="player_ra_ladder"),
                            offer(participant=f"Jugador {NO_AST}")], pg, tg, view())
    assert [r["model"] for r in rows[:4]] == [None] * 4 and all(r["ci90"] is None for r in rows[:4])
    assert rows[0]["player_id"] is None and "no se pudo identificar" in rows[0]["why"]
    assert rows[1]["player_id"] == BACK and "volvió tras 20 partidos" in rows[1]["why"] and rows[1]["proj"] is not None
    assert "no cubre este mercado" in rows[2]["why"]
    assert "falta un dato" in rows[3]["why"]
    assert rows[4]["model"] is not None                    # sus rebotes sí tienen número: un escalón no depende de otro mercado
    assert all(r["model_name"] == ENGINE for r in rows)
    quarter = nb.rungs(cfg(), [offer(participant=f"Jugador {STAR}", scope="q1")], pg, tg, view())[0]
    assert quarter["model"] is None and "solo calcula el partido completo" in quarter["why"] and quarter["player_id"] == STAR
    tg2, pg2 = world(unplaced=(STAR,))
    lost = nb.rungs(cfg(), [offer(participant=f"Jugador {STAR}")], pg2, tg2, view())[0]
    assert lost["model"] is None and lost["proj"] is None and lost["player_id"] == STAR
    assert "no conoce la posición de este jugador" in lost["why"]
    no_n, good = nb.rungs(cfg(), [dict(offer(participant=f"Jugador {STAR}"), line=float("nan")),      # una oferta sin N
                                  offer(participant=f"Jugador {STAR}")], pg, tg, view())              # no tumba a las demás
    assert no_n["model"] is None and no_n["n"] is None and no_n["line"] is None and "no dice cuántos" in no_n["why"]
    assert no_n["player_id"] == STAR and good["model"] is not None and good["n"] == 4


def test_no_rungs_no_work():
    from sports.basketball import player_bridge as nb

    assert nb.rungs(cfg(), [], pd.DataFrame(), pd.DataFrame(), view()) == []
    assert nb.rungs(cfg(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), view()) == []

