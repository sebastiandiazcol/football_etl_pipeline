"""Lo que el dossier de NHL enseña del motor de equipos: la nota del hándicap, los conteos esperados (información, con
el modelo que los hizo y sin porcentaje) y de cuándo es el valor de liga del hándicap."""
import dataclasses
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from sports.simple_model import Projection
from tests.test_nhl_team_engine import synthetic

PLAYS = ["att", "opp_att", "sog_p1", "sog_p2", "sog_p3", "opp_sog_p1", "opp_sog_p2", "opp_sog_p3", "miss", "blk_own", "en_for",
         "opp_en_for"]
NOW = datetime(2026, 11, 17, 2, 0, tzinfo=timezone.utc)           # antes del partido de la vista (17/11 08:00 UTC)
WITH_VALUE = Projection("ok", "poisson", mu_h=3.2, mu_a=2.7, n_h=40, n_a=40, margin_shift=0.4080, margin_games=384,
                        margin_until="2026-12-20")
PUBLISHED = dataclasses.replace(WITH_VALUE, margin_shift=None, margin_games=0, margin_until=None)


@pytest.fixture(scope="module")
def data():
    return synthetic()


@pytest.fixture(scope="module")
def cfg():
    from sports.config import load_sport

    return load_sport("nhl")


def _view(tg, home=10, away=1, **more):
    start = (pd.Timestamp(tg["start_utc"].max()) + pd.Timedelta(days=1)).tz_localize("UTC").to_pydatetime()
    return {"game_id": 999, "home": {"id": home, "name": "Local FC"}, "away": {"id": away, "name": "Visita FC"}, "start_utc": start,
            "start_local": "2026-11-17T19:00:00-05:00", "venue": "Arena", "game_type": "regular", "injuries": [], **more}


def _plays(tg):
    """La jugada a jugada cruda que daría esas columnas: un evento por tiro a puerta, desviado o bloqueado."""
    rows = []
    for r in tg.itertuples():
        side = 1 if r.is_home == 1 else 2
        event = lambda period, kind, comment="": dict(game_id=int(r.game_id), period=str(period), type_name=kind, type_id=1,  # noqa: E731
                                                      competitor_num=side, comment=comment)
        for period in (1, 2, 3):
            rows += [event(period, "Shot")] * int(getattr(r, f"sog_p{period}"))
        rows += [event(2, "Miss", "Tiro desviado")] * int(r.miss) + [event(3, "Miss", "Tiro bloqueado")] * int(r.blk_own)
    out = pd.DataFrame(rows)
    return out.assign(event_id=range(len(out)), seq=range(len(out)))


def _row(counts, key):
    return next(r for r in counts["rows"] if r["key"] == key)


# ----------------------------------------------------------------------------- los conteos que viajan en la vista

def test_fill_leaves_the_expected_counts_with_their_model_and_sample(data, cfg):
    from sports.hockey import team_block
    from sports.hockey.team_engine import load_params, predict

    tg, pg = data
    view = _view(tg)
    filled = team_block.fill(cfg, view, tg, pg)
    counts = filled["team_counts"]
    assert "team_counts" not in view and filled["home"] == view["home"]              # la vista de entrada no se toca
    res = predict(cfg, load_params(), tg, pg, 10, 1, view["start_utc"], walk=pd.DataFrame())
    assert counts["status"] == "ok" and counts["model"] == res.model
    assert [r["key"] for r in counts["rows"]] == ["sog", "attempts", "sog_p1"]
    for key, dist in (("sog", res.shots), ("attempts", res.attempts), ("sog_p1", res.period_shots[1])):
        for side in ("home", "away"):
            cell = _row(counts, key)[side]
            assert cell["mean"] == pytest.approx(dist[side].mean) and cell["n"] == dist[side].n >= 15
            assert cell["model"] == dist[side].model and cell["model"].startswith("nhl-equipos") and cell["note"] == ""
    assert set(_row(counts, "sog")["home"]) == {"mean", "n", "model", "note"}        # ni probabilidad ni línea
    json.dumps(counts)                                                               # números y textos: cabe en el JSON


def test_without_play_by_play_attempts_and_first_period_are_empty_and_say_why(data, cfg):
    from sports.hockey import team_block

    tg, pg = data
    counts = team_block.fill(cfg, _view(tg), tg.drop(columns=PLAYS), pg)["team_counts"]
    assert counts["status"] == "ok" and _row(counts, "sog")["home"]["mean"] > 0
    for key in ("attempts", "sog_p1"):
        for side in ("home", "away"):
            cell = _row(counts, key)[side]
            assert cell["mean"] is None and "jugada a jugada" in cell["note"]         # vacío, nunca cero, y con el motivo


def test_local_plays_give_the_same_counts_as_a_table_that_already_has_them(data, cfg):
    from sports.hockey import team_block

    tg, pg = data
    view = _view(tg)
    direct = team_block.fill(cfg, view, tg, pg)["team_counts"]
    from_plays = team_block.fill(cfg, view, tg.drop(columns=PLAYS), pg, _plays(tg))["team_counts"]
    for key in ("sog", "attempts", "sog_p1"):
        for side in ("home", "away"):
            assert _row(from_plays, key)[side]["mean"] == pytest.approx(_row(direct, key)[side]["mean"])
            assert _row(from_plays, key)[side]["note"] == ""


def test_with_plays_of_a_few_games_only_nothing_is_made_up(data, cfg):
    """La nube solo tiene la jugada a jugada de lo que acaba de bajar: ni intentos ni primer periodo, y dice por qué."""
    from sports.hockey import team_block

    tg, pg = data
    last_day = tg[tg["start_utc"] >= tg["start_utc"].max() - pd.Timedelta(days=2)]
    counts = team_block.fill(cfg, _view(tg), tg.drop(columns=PLAYS), pg, _plays(last_day))["team_counts"]
    assert _row(counts, "sog")["home"]["mean"] > 0
    assert _row(counts, "attempts")["home"]["mean"] is None and "partidos con este dato" in _row(counts, "attempts")["home"]["note"]
    assert _row(counts, "sog_p1")["away"]["mean"] is None and "hacen falta 60" in _row(counts, "sog_p1")["away"]["note"]


def test_counts_use_only_games_played_before_the_start(data, cfg):
    from sports.hockey import team_block

    tg, pg = data
    middle = pd.Timestamp(tg["start_utc"].min()).normalize() + pd.Timedelta(days=25)
    view = {**_view(tg), "start_utc": middle.tz_localize("UTC").to_pydatetime()}
    seen = team_block.fill(cfg, view, tg, pg)["team_counts"]
    later = tg.copy()                                                   # lo jugado desde ese día, con números disparatados
    later.loc[later["start_utc"] >= middle, ["sog", "opp_sog", "att", "opp_att", "sog_p1", "opp_sog_p1"]] = 500.0
    assert team_block.fill(cfg, view, later, pg)["team_counts"] == seen
    assert seen["status"] == "ok" and _row(seen, "sog")["home"]["n"] == 25          # un partido al día: los 25 anteriores
    assert _row(seen, "sog")["home"]["mean"] != _row(team_block.fill(cfg, _view(tg), tg, pg)["team_counts"], "sog")["home"]["mean"]


def test_fewer_than_15_games_means_no_counts_and_the_reason(data, cfg):
    from sports.hockey import team_block

    tg, pg = data
    short = tg[tg["start_utc"] < tg["start_utc"].min() + pd.Timedelta(days=10)]
    counts = team_block.fill(cfg, _view(short), short, pg)["team_counts"]
    assert counts["status"] == "muestra_insuficiente" and "15" in counts["reason"] and counts["rows"] == []


def test_fill_never_breaks_the_export(data, cfg, monkeypatch):
    from sports.config import load_sport
    from sports.hockey import team_block, team_engine

    tg, pg = data
    view = _view(tg)
    assert team_block.fill(load_sport("nba"), view, tg, pg) is view                  # otro deporte: no hace nada

    def boom(*args, **kwargs):
        raise RuntimeError("tabla rota")

    monkeypatch.setattr(team_engine, "predict", boom)
    counts = team_block.fill(cfg, view, tg, pg)["team_counts"]
    assert counts["status"] == "error" and "RuntimeError" in counts["reason"] and counts["rows"] == []


def test_local_plays_reads_the_stored_play_by_play_or_gives_none(sport_dbs, cfg, data):
    from sports.hockey import team_block
    from sports.hockey.team_features import pbp_team_features

    assert team_block.local_plays(cfg) is None                                       # tabla vacía: como la nube
    plays = _plays(data[0].head(4))
    plays.to_sql("pbp_event", sport_dbs("nhl").silver, index=False, if_exists="append")
    read = team_block.local_plays(cfg)
    assert len(read) == len(plays)
    pd.testing.assert_frame_equal(pbp_team_features(read), pbp_team_features(plays))


# ----------------------------------------------------------------------------- el bloque del dossier

def _lines(cfg, view, proj=WITH_VALUE):
    from sports.hockey import team_block

    return team_block.lines(cfg, view, proj)


def test_block_shows_counts_with_model_and_sample_and_no_percentage(data, cfg):
    from sports.hockey import team_block

    tg, pg = data
    filled = team_block.fill(cfg, _view(tg), tg, pg)
    text = _lines(cfg, filled)
    table = [line for line in text if line.startswith("|")]
    assert table[0] == "| Conteo | Local FC | Visita FC | Modelo | Nota |" and len(table) == 5
    shots = _row(filled["team_counts"], "sog")
    assert table[2] == (f"| Tiros a puerta del partido | {shots['home']['mean']:.1f} (n={shots['home']['n']}) | "
                        f"{shots['away']['mean']:.1f} (n={shots['away']['n']}) | nhl-equipos-v2 | — |")
    assert table[3].startswith("| Intentos de tiro") and table[4].startswith("| Tiros a puerta en el 1.er periodo")
    assert not any("%" in line for line in table)                                    # información, no probabilidad
    intro = next(line for line in text if line.startswith("Conteos esperados"))
    assert "no son probabilidades" in intro


def test_block_says_why_a_count_is_empty(data, cfg):
    from sports.hockey import team_block

    tg, pg = data
    table = [line for line in _lines(cfg, team_block.fill(cfg, _view(tg), tg.drop(columns=PLAYS), pg)) if line.startswith("|")]
    assert table[3] == "| Intentos de tiro (a puerta, desviados y bloqueados) | sin dato | sin dato | nhl-equipos-v2 | sin jugada a jugada: falta este dato |"
    assert "| sin dato | sin dato |" in table[4] and "sin jugada a jugada: falta este dato" in table[4]


def test_block_without_counts_or_without_sample_says_so(data, cfg):
    tg, _ = data
    assert any("no se calcularon" in line for line in _lines(cfg, _view(tg)))
    short = _view(tg, team_counts={"status": "muestra_insuficiente", "reason": "menos de 15 partidos de alguno de los dos equipos: sin probabilidad",
                                   "model": "nhl-equipos-v2", "rows": []})
    text = _lines(cfg, short)
    assert any("menos de 15 partidos" in line for line in text) and not any(line.startswith("|") for line in text)


def test_handicap_note_names_the_league_value_its_games_and_its_day(data, cfg):
    text = "\n".join(_lines(cfg, _view(data[0])))
    assert "### Hándicap y conteos esperados" in text
    assert "+0.41" in text and "384 partidos" in text and "20/12/2026" in text
    assert "Quién gana" in text                                                       # dice qué no cambia


def test_handicap_note_says_when_the_published_calculation_is_used(data, cfg):
    text = "\n".join(_lines(cfg, _view(data[0]), PUBLISHED))
    assert "falta el valor de liga" in text and "cálculo publicado" in text and "384" not in text


def test_handicap_note_carries_the_side_gap_with_its_number(data, cfg):
    from sports.hockey.team_engine import load_params

    note = load_params()["margins"]["side_note"]
    assert "6.0" in note and "+1.1" in note and "+10.7" in note and "48.3 %" in note and "53.7 %" in note
    assert note in "\n".join(_lines(cfg, _view(data[0])))
    assert note not in "\n".join(_lines(cfg, _view(data[0]), PUBLISHED))              # sin corrección no hay nada que matizar


def test_without_probabilities_there_is_no_handicap_note_and_no_source_row(data, cfg):
    """Con muestra insuficiente el dossier no calcula el hándicap: no se dice con qué valor «se corrigió»."""
    from sports.hockey import team_block

    for status in ("muestra_insuficiente", "sin_datos"):
        for proj in (dataclasses.replace(WITH_VALUE, status=status), dataclasses.replace(PUBLISHED, status=status)):
            text = "\n".join(team_block.lines(cfg, _view(data[0]), proj))
            assert "### Hándicap y conteos esperados" in text and "valor de liga" not in text and "cálculo publicado" not in text
            assert team_block.source_rows(cfg, _view(data[0]), proj) == []


def test_other_sports_get_no_block_and_no_source_row(data):
    from sports.config import load_sport
    from sports.hockey import team_block

    nba = load_sport("nba")
    assert team_block.lines(nba, _view(data[0]), WITH_VALUE) == [] and team_block.source_rows(nba, _view(data[0]), WITH_VALUE) == []


# ----------------------------------------------------------------------------- de cuándo es el valor de liga

def test_source_row_says_how_old_the_league_value_is(data, cfg):
    from sports.hockey import team_block

    view = _view(data[0])
    view["start_utc"] = datetime(2026, 12, 24, 0, 30, tzinfo=timezone.utc)            # 23/12 a las 19:30 en Colombia
    (row,) = team_block.source_rows(cfg, view, WITH_VALUE)
    assert len(row) == 3 and "Hándicap" in row[0] and "valor de liga" in row[0]
    assert "384 partidos" in row[2] and "20/12/2026" in row[2] and "3 días antes de este partido" in row[2]
    assert "actualízalo" not in row[2]


def test_source_row_asks_for_a_refresh_when_the_value_is_old(data, cfg):
    from sports.hockey import team_block
    from sports.hockey.team_engine import load_params

    limit = load_params()["margins"]["stale_after_days"]
    view = _view(data[0])
    view["start_utc"] = datetime(2026, 12, 20, 23, 0, tzinfo=timezone.utc) + pd.Timedelta(days=limit + 1)
    (row,) = team_block.source_rows(cfg, view, WITH_VALUE)
    assert f"{limit + 1} días antes" in row[2] and "actualízalo" in row[2] and "tools.nhl_margin_refresh --write" in row[2]
    view["start_utc"] = datetime(2026, 12, 20, 23, 0, tzinfo=timezone.utc) + pd.Timedelta(days=limit)
    assert "actualízalo" not in team_block.source_rows(cfg, view, WITH_VALUE)[0][2]


def test_a_league_value_of_zero_is_a_value_and_not_a_missing_one(data, cfg):
    from sports.hockey import team_block

    zero = dataclasses.replace(WITH_VALUE, margin_shift=0.0)
    text = "\n".join(_lines(cfg, _view(data[0]), zero))
    assert "valor de liga de +0.00" in text and "falta el valor" not in text
    (row,) = team_block.source_rows(cfg, _view(data[0]), zero)
    assert "NO está" not in row[1] and "384 partidos" in row[2]


def test_source_row_says_when_the_value_is_missing(data, cfg):
    from sports.hockey import team_block

    (row,) = team_block.source_rows(cfg, _view(data[0]), PUBLISHED)
    assert "valor de liga" in row[0] and "NO está" in row[1] and "cálculo publicado" in row[2]


# ----------------------------------------------------------------------------- dentro del dossier y de la exportación

def _dossier(sport_json, cfg, view_extra=None, goalies=None):
    """`goalies`: None = sin historial de porteros; () = con historial y nadie confirmado; (local, visitante) = confirmados."""
    from sports.dossier import build_dossier
    from tests.test_sports_dossier import _odds, _players, _view as dossier_view
    from tests.test_sports_compare import nhl_synthetic

    tg = nhl_synthetic(days=70)
    tg = tg.assign(start_utc=pd.to_datetime(tg.start_utc) + pd.Timedelta(days=30))
    pg = _players(tg, ["goals", "assists", "points", "sog"], "toi_s", 60)
    view = {**dossier_view(10, 1), **(view_extra or {})}
    if goalies is not None:
        from tests.test_dossier_scope import _goalie_rows

        pg = pd.concat([pg, _goalie_rows(tg)], ignore_index=True)
        if goalies:
            view["goalies"] = {side: {"player_id": pid, "status": "confirmado"} for side, pid in zip(("home", "away"), goalies)}
    return build_dossier(cfg, view, tg, pg, _odds(sport_json, "nhl"), now=datetime(2027, 1, 20, 15, 0, tzinfo=timezone.utc))


def test_the_dossier_carries_the_block_and_the_freshness_row(sport_json, cfg):
    out = _dossier(sport_json, cfg, {"team_counts": {"status": "ok", "reason": "", "model": "nhl-equipos-v2", "rows": [
        {"key": "sog", "label": "Tiros a puerta del partido",
         "home": {"mean": 31.24, "n": 40, "model": "nhl-equipos-v2", "note": ""},
         "away": {"mean": 28.06, "n": 39, "model": "nhl-equipos-v2", "note": ""}}]}})
    md = out["md"]
    sources = md[md.index("### De dónde sale cada dato"):md.index("## 3. Alertas")]
    value = cfg.raw["dossier"]["handicap_margins"]
    assert "Hándicap: valor de liga" in sources and f"{value['games']} partidos" in sources
    section = md[md.index("## 7. Comparación de equipos"):md.index("## 8. Últimos 10 partidos")]
    assert "### Hándicap y conteos esperados" in section
    assert "| Tiros a puerta del partido | 31.2 (n=40) | 28.1 (n=39) | nhl-equipos-v2 | — |" in section
    assert section.index("### Hándicap y conteos esperados") < section.index("| Métrica |")       # antes de la tabla de promedios
    assert out["json"]["projection"]["margin_shift"] == value["shift"] and out["json"]["projection"]["margin_games"] == value["games"]


def test_the_dossier_says_when_the_handicap_is_the_published_one(sport_json, cfg):
    plain = dataclasses.replace(cfg, raw={**cfg.raw, "dossier": {k: v for k, v in cfg.raw["dossier"].items() if k != "handicap_margins"}})
    with_value, without = _dossier(sport_json, cfg), _dossier(sport_json, plain)
    assert "falta el valor de liga" in without["md"] and "cálculo publicado" in without["md"]
    assert "falta el valor de liga" not in with_value["md"]
    assert without["json"]["projection"]["margin_shift"] is None
    spread = lambda d: [r["model"] for r in d["json"]["markets"] if r["family"] == "spread" and r["scope"] in ("game", "regulation")]  # noqa: E731
    other = lambda d: [r["model"] for r in d["json"]["markets"] if r["family"] != "spread"]  # noqa: E731
    assert spread(with_value) and spread(with_value) != spread(without)               # el hándicap cambia con el valor…
    assert other(with_value) == other(without)                                        # …y nada más


def _plain(cfg):
    """La misma configuración sin el valor de liga: el hándicap publicado."""
    return dataclasses.replace(cfg, raw={**cfg.raw, "dossier": {k: v for k, v in cfg.raw["dossier"].items() if k != "handicap_margins"}})


@pytest.mark.parametrize("goalies, tag, base", [((1007, 107), "equipo+portero+márgenes", "equipo+portero"),
                                                (None, "equipo+márgenes (sin portero)", "equipo (sin portero)")])
def test_nhl_handicap_rows_say_their_own_calculation(sport_json, cfg, goalies, tag, base):
    """Sección 10: cada fila dice con qué se calculó. El hándicap corregido no es el cálculo de equipo a secas."""
    value = cfg.raw["dossier"]["handicap_margins"]
    team = lambda d: [s for s in d["json"]["selections"] if s["kind"] == "team"]  # noqa: E731
    out = _dossier(sport_json, cfg, goalies=goalies)
    spread, rest = [s for s in team(out) if s["family"] == "spread"], [s for s in team(out) if s["family"] != "spread"]
    assert spread and rest and {s["calc"] for s in spread} == {tag} and {s["calc"] for s in rest} == {base}
    for s in spread:
        assert s["calc_name"].startswith(rest[0]["calc_name"]) and "por cuántos goles se gana" in s["calc_name"]
        assert f"{value['shift']:+.2f}" in s["calc_name"] and f"{value['games']} partidos" in s["calc_name"]
        assert s["calc_why"].startswith(rest[0]["calc_why"]) and "un gol" in s["calc_why"]
    if any(s.get("ref") for s in spread):                                    # impresa: la leyenda la explica con su nombre
        assert f"**{tag}** = " in out["md"]
    plain = team(_dossier(sport_json, _plain(cfg), goalies=goalies))
    assert plain and {s["calc"] for s in plain} == {base}                    # sin valor de liga: el cálculo de equipo de siempre


def test_each_pair_of_goalies_is_scored_with_the_corrected_margins(sport_json, cfg):
    """«Escenarios por portero» calcula otra vez cada fila de equipo con cada pareja que puede salir: el hándicap de
    cada pareja lleva la misma corrección que la fila del archivo, y las demás filas no se mueven."""
    def cells(c):
        d = _dossier(sport_json, c, goalies=())                              # hay historial de porteros y nadie confirmado
        family = {s["ref"]: s["family"] for s in d["json"]["selections"] if s.get("ref")}
        sc = d["json"]["scenarios"]["goalies"]
        assert [p["id"] for p in sc["pairs"]] == ["P1", "P2"]
        return {(family[r["ref"]], r["label"], pair): cell["model"] for r in sc["rows"] for pair, cell in r["by_pair"].items()}

    fixed, published = cells(cfg), cells(_plain(cfg))
    spread = [k for k in fixed if k[0] == "spread" and k in published]
    assert spread and {k[2] for k in spread} == {"P1", "P2"}
    assert all(abs(fixed[k] - published[k]) > 0.01 for k in spread)
    rest = [k for k in fixed if k[0] != "spread" and k in published]
    assert rest and all(fixed[k] == published[k] for k in rest)


def test_the_nba_dossier_does_not_change(sport_json):
    from tests.test_sports_dossier import _nba

    _, out = _nba(sport_json)
    assert "Hándicap y conteos esperados" not in out["md"] and "valor de liga" not in out["md"]
    assert out["json"]["projection"]["margin_shift"] is None


def _league(sport_dbs, tg):
    gold = tg.drop(columns=[c for c in tg.columns if c in PLAYS or c.startswith("opp_sog_p")])
    gold.assign(season_num=118).to_sql("team_game", sport_dbs("nhl").gold, index=False, if_exists="replace")


def _export(monkeypatch, cfg, view):
    from sports import odds, service

    monkeypatch.setattr(odds, "get_sport_odds", lambda *a, **k: SimpleNamespace(
        status="sin_evento", markets=None, by_house=pd.DataFrame(), fetched_at=None, raw=None))
    out = service.export_dossier(cfg, view, client=object(), check_data=False, now=NOW)
    assert out["status"] == "ok", out
    return out["dossier"]["md"]


def test_the_export_computes_the_counts_once_and_shows_them(sport_dbs, monkeypatch, data, cfg):
    tg, _ = data
    _league(sport_dbs, tg)
    view = {**_view(tg), "status_group": 2}
    md = _export(monkeypatch, cfg, view)
    table = [line for line in md.splitlines() if line.startswith("| Tiros a puerta del partido") or line.startswith("| Intentos de tiro")
             or line.startswith("| Tiros a puerta en el 1.er periodo")]
    assert len(table) == 3 and "(n=40)" in table[0] and "nhl-equipos-v2" in table[0]
    assert "sin jugada a jugada: falta este dato" in table[1] and "sin jugada a jugada: falta este dato" in table[2]


def test_the_export_uses_the_stored_play_by_play_when_there_is_one(sport_dbs, monkeypatch, data, cfg):
    tg, _ = data
    _league(sport_dbs, tg)
    _plays(tg).to_sql("pbp_event", sport_dbs("nhl").silver, index=False, if_exists="append")
    md = _export(monkeypatch, cfg, {**_view(tg), "status_group": 2})
    attempts = next(line for line in md.splitlines() if line.startswith("| Intentos de tiro"))
    first = next(line for line in md.splitlines() if line.startswith("| Tiros a puerta en el 1.er periodo"))
    assert "sin dato" not in attempts and "(n=40)" in attempts and "sin dato" not in first and "(n=40)" in first
