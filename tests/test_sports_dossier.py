"""Paso 3: dossier NBA/NHL. Reglas: ninguna métrica sin su n, atípicos marcados pero dentro de los promedios,
dato faltante = «sin dato» (nunca 0), mercados con y sin prórroga nunca mezclados, ≤ 60 KB, prompt del deporte."""
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from tests.test_sports_compare import nhl_synthetic
from tests.test_sports_model_nba import synthetic as nba_synthetic

NOW = datetime(2027, 1, 20, 15, 0, tzinfo=timezone.utc)
START = datetime(2027, 1, 21, 0, 0, tzinfo=timezone.utc)


def _players(tg, stats, minutes_col, scale):
    rng = np.random.default_rng(5)
    rows = []
    for r in tg.itertuples(index=False):
        for j in range(3):
            pid = r.team_id * 100 + j
            row = dict(game_id=r.game_id, team_id=r.team_id, player_id=pid, name=f"Jugador {pid}", start_utc=r.start_utc,
                       in_model=1, started=int(j == 0))
            row[minutes_col] = float(scale * (30 - 8 * j) + rng.normal(0, scale))
            for s in stats:
                row[s] = float(rng.poisson(3 + 4 * (j == 0)))
            rows.append(row)
    return pd.DataFrame(rows)


def _view(h, a, hn="Local FC", an="Visita FC"):
    return {"game_id": 999, "home": {"id": h, "name": hn}, "away": {"id": a, "name": an}, "start_utc": START,
            "start_local": "2027-01-20T19:00:00-05:00", "venue": "Arena", "game_type": "regular",
            "injuries": [{"team": hn, "player": "Jugador X", "status": "Doubtful", "reason": "rodilla",
                          "expected_return": None, "checked_at": "20/01 10:00"}]}


def _odds(sport_json, sport):
    from sports import odds as so
    from sports.config import load_sport

    cfg = load_sport(sport)
    by_house = so.devig(pd.concat([so.parse_event(cfg, sport_json(f"kambi_{sport}_event_{h}.json"), h)
                                   for h in ("rsico", "betplay")], ignore_index=True))
    return so.SportOdds("ok", 1, "x", NOW, so.main_lines(so.combine(by_house)), by_house)


def _nhl(sport_json, tg=None):
    from sports.config import load_sport
    from sports.dossier import build_dossier

    tg = nhl_synthetic(days=70) if tg is None else tg
    tg = tg.assign(start_utc=pd.to_datetime(tg.start_utc) + pd.Timedelta(days=30))
    pg = _players(tg, ["goals", "assists", "points", "sog"], "toi_s", 60)
    return tg, build_dossier(load_sport("nhl"), _view(10, 1), tg, pg, _odds(sport_json, "nhl"), now=NOW)


def _nba(sport_json):
    from sports.config import load_sport
    from sports.dossier import build_dossier

    tg = nba_synthetic(days=60).assign(season_num=87)
    tg = tg.assign(start_utc=pd.to_datetime(tg.start_utc) + pd.Timedelta(days=30))
    pg = _players(tg, ["pts", "reb", "ast", "fg3m"], "seconds", 60)
    return tg, build_dossier(load_sport("nba"), _view(10, 1), tg, pg, _odds(sport_json, "nba"), now=NOW)


def test_no_metric_without_n(sport_json):
    for _, d in (_nhl(sport_json), _nba(sport_json)):
        j = d["json"]
        assert j["team_context"] and all(r["n_5"] is not None and r["n_10"] is not None and r["n_season"] is not None
                                         for t in j["team_context"].values() for r in t)
        assert j["markets"] and all(r["n"] is not None for r in j["markets"])
        assert all((r["model"] is None) or (r["ci90"] is not None) for r in j["markets"])
        assert all(r["n"] is not None for r in j["players"])


def test_outliers_marked_and_kept_in_average(sport_json):
    tg = nhl_synthetic(days=70)
    gid = tg[(tg.team_id == 10) & (tg.is_home == 1)].game_id.iloc[3]
    sel = tg.game_id == gid
    tg.loc[sel & (tg.team_id == 10), ["goals_final", "goals_reg"]] = 14
    tg.loc[sel & (tg.team_id != 10), ["opp_goals_final", "opp_goals_reg"]] = 14
    tg2, d = _nhl(sport_json, tg)
    out = d["json"]["outliers"]
    assert any(o["game_id"] == gid for o in out)
    row = next(r for r in d["json"]["team_context"]["home"] if r["metric"] == "goals_final")
    season = tg2[(tg2.team_id == 10)]["goals_final"].mean()
    assert row["season"] == pytest.approx(season) and "sigue dentro de los promedios" in d["md"]


def test_missing_stat_is_sin_dato_never_zero(sport_json):
    _, d = _nhl(sport_json)                         # la liga sintética no trae tiros ni % de paradas
    row = next(r for r in d["json"]["team_context"]["home"] if r["metric"] == "sog")
    assert row["season"] is None and row["n_season"] == 0
    line = next(l for l in d["md"].splitlines() if l.startswith("| Tiros a puerta |"))
    assert "sin dato" in line and " 0.0 " not in line and "| 0 |" not in line


def test_overtime_and_regulation_markets_never_mixed(sport_json):
    from sports.simple_model import market_prob

    _, d = _nhl(sport_json)
    rows = d["json"]["markets"]
    assert all(r["scope_text"] for r in rows)
    ml = [r for r in rows if r["family"] == "moneyline"]
    x12 = [r for r in rows if r["family"] == "match_3way"]
    assert ml and x12 and all(r["scope"] == "game" for r in ml) and all(r["scope"] == "regulation" for r in x12)
    tot_game = next(r for r in rows if r["family"] == "total" and r["scope"] == "game")
    tot_reg = next(r for r in rows if r["family"] == "total" and r["scope"] == "regulation")
    assert tot_game["scope_text"] != tot_reg["scope_text"]
    per = [r for r in rows if r["scope"].startswith("p")]
    assert per and all(r["model"] is None for r in per)


def test_size_prompt_and_files(sport_json):
    for sport, (_, d) in (("nhl", _nhl(sport_json)), ("nba", _nba(sport_json))):
        assert len(d["md"].encode("utf-8")) <= 60000
        add = ("NHL: portero titular de ambos equipos. Sin confirmar, el veredicto es" if sport == "nhl" else
               "NBA: reporte oficial de lesiones y restricciones de minutos. Si una")
        assert add in d["md"]
        assert d["filenames"]["json"] == "datos_completos.json" and d["filenames"]["md"].endswith(".md")
        assert "Doubtful" in d["md"] and "no cuenta como ausencia" in d["md"]


def test_player_lines_counted_against_today_and_three_windows(sport_json):
    _, d = _nba(sport_json)
    assert "Últimos 5" in d["md"] and "Últimos 10" in d["md"] and "Temporada" in d["md"]
    assert "contados contra la línea de hoy" in d["md"]
    p = d["json"]["players"][0]
    assert {"exp_minutes", "n_5", "n_15", "n_season"} <= set(p)


def test_player_windows_use_only_current_season_and_ignore_data_gaps():
    from sports.config import load_sport
    from sports.dossier import _hits, players

    cfg = load_sport("nba")
    tg = nba_synthetic(days=40).assign(season_num=87)
    pg = _players(tg, ["pts", "reb", "ast", "fg3m"], "seconds", 60)
    pre = pg[pg.team_id == 10].head(6).assign(game_id=lambda d: d.game_id + 900000, in_model=0)  # pretemporada
    gap_games = tg[tg.team_id == 10].game_id.iloc[-9:-5]                                         # 4 partidos sin jugadores
    pg2 = pd.concat([pg[~pg.game_id.isin(gap_games)], pre], ignore_index=True)
    plist = players(cfg, pg2, tg, 10, "Local")
    star = next(p for p in plist if p["player_id"] == 1000)
    assert star["mark"] is None                                        # hueco de datos ≠ ausencia del jugador
    h = _hits(cfg, pg2, star, ["pts"], 0.5, tg)
    assert h["n_season_lines"] == star["n_season"] == len(tg[tg.team_id == 10]) - 4


def test_nhl_zero_omitted_stats_and_at_least_lines(sport_json):
    """365scores omite los ceros de algunas estadísticas NHL (verificado con totales de equipo): cuentan como 0 si el
    jugador jugó. «Anotará» con línea 1 = al menos 1 gol (umbral 0,5)."""
    from sports.config import load_sport
    from sports.dossier import _hits, players

    cfg = load_sport("nhl")
    tg = nhl_synthetic(days=40)
    pg = _players(tg, ["goals", "assists", "points", "sog"], "toi_s", 60)
    pg["goals"] = 0.0
    pg.loc[pg.index % 4 == 0, "goals"] = 1.0
    pg.loc[pg.index % 2 == 1, "assists"] = 0.0
    pg["points"] = np.where(pg["goals"] + pg["assists"] > 0, pg["goals"] + pg["assists"], np.nan)   # API: sin el 0
    star = next(p for p in players(cfg, pg, tg, 10, "Local") if p["player_id"] == 1000)
    sub = pg[pg.player_id == 1000]
    assert star["stats"]["points"]["season"] == pytest.approx((sub.goals + sub.assists).mean())
    h = _hits(cfg, pg, star, ["goals"], 0.5, tg)
    assert h["hits_season"] == int((sub.goals >= 1).sum())


def test_yes_line_threshold():
    from sports.dossier import _threshold

    assert _threshold(1.0, "yes") == 0.5 and _threshold(2.0, "yes") == 1.5
    assert _threshold(1.5, "over") == 1.5 and _threshold(None, "yes") == 0.5


def test_player_rate_shrinks_toward_position_and_goalie_untouched():
    from sports.config import load_sport
    from sports.dossier import players

    cfg = load_sport("nhl")
    tg = nhl_synthetic(days=40)
    pg = _players(tg, ["goals", "assists", "points", "sog"], "toi_s", 60).assign(position="Forward", is_goalie=0)
    pg.loc[pg.player_id == 1001, "goals"] = 0.0                       # nunca anota en la temporada
    pg.loc[pg.player_id == 1002, ["is_goalie", "position"]] = [1, "Goalie"]
    pg.loc[pg.player_id == 1002, "sog"] = np.nan
    plist = {p["player_id"]: p for p in players(cfg, pg, tg, 10, "Local")}
    assert plist[1001]["stats"]["goals"]["proj"] > 0                  # contraído hacia su posición, no 0
    assert plist[1002]["stats"]["sog"]["season"] is None and "portero" in plist[1002]["mark"]


def test_zero_deduced_only_when_team_total_matches():
    from sports.config import load_sport
    from sports.dossier import fill_omitted_zeros

    cfg = load_sport("nhl")
    pg = pd.DataFrame([
        dict(game_id=1, team_id=5, player_id=1, toi_s=900.0, is_goalie=0, sog=3.0, goals=0.0, assists=0.0, points=None),
        dict(game_id=1, team_id=5, player_id=2, toi_s=800.0, is_goalie=0, sog=None, goals=1.0, assists=0.0, points=1.0),
        dict(game_id=2, team_id=5, player_id=1, toi_s=900.0, is_goalie=0, sog=2.0, goals=0.0, assists=1.0, points=1.0),
        dict(game_id=2, team_id=5, player_id=2, toi_s=800.0, is_goalie=0, sog=None, goals=0.0, assists=0.0, points=None),
        dict(game_id=2, team_id=5, player_id=9, toi_s=3600.0, is_goalie=1, sog=None, goals=0.0, assists=0.0, points=None),
    ])
    tg = pd.DataFrame([dict(game_id=1, team_id=5, sog=3.0), dict(game_id=2, team_id=5, sog=4.0)])   # partido 2 no cuadra
    out = fill_omitted_zeros(cfg, pg, tg).set_index(["game_id", "player_id"])
    assert out.loc[(1, 2), "sog"] == 0.0 and bool(out.loc[(1, 2), "sog_deduced"])
    assert pd.isna(out.loc[(2, 2), "sog"]) and not bool(out.loc[(2, 2), "sog_deduced"])          # «sin dato»
    assert pd.isna(out.loc[(2, 9), "sog"])                                                         # portero
    assert out.loc[(1, 1), "points"] == 0.0 and bool(out.loc[(1, 1), "points_deduced"])


def test_deduced_zeros_are_marked_in_markdown(sport_json):
    tg, d = _nhl(sport_json)
    assert "0 deducido" in d["md"] or all(
        not (p["stats"].get("sog") or {}).get("deduced") for p in d["json"]["players"])


USER_PROMPT_START = "Actúa como analista de apuestas deportivas, escéptico y prudente. Apuesto poco\ny por diversión."
USER_PROMPT_END = "Cuotas y estadísticas: solo las de este documento. No inventes datos ni\nfuentes. Di cuándo algo es " \
                  "diversión y no valor. No propongas montos."


def test_new_prompt_first_and_verbatim(sport_json):
    from sports.dossier import PROMPT

    assert PROMPT.startswith(USER_PROMPT_START) and PROMPT.endswith(USER_PROMPT_END)
    assert "ESPERAR ALINEACIÓN" in PROMPT and "PARA COMBINAR" not in PROMPT
    for _, d in (_nhl(sport_json), _nba(sport_json)):
        md = d["md"]
        assert md.startswith("## PROMPT PARA LA IA") and PROMPT in md


def test_nhl_selections_never_con_valor_and_goal_hidden(sport_json):
    _, d = _nhl(sport_json)
    j = d["json"]
    assert j["selections"] and all(s["column"] != "CON VALOR" for s in j["selections"])
    assert all("modelo sin ventaja demostrada" in s["failed_value"] for s in j["selections"] if s["failed_value"])
    assert all(p["family"] != "player_goal" for p in j["props"])
    assert "modelo sin ventaja demostrada" in d["md"]


def test_selection_rows_show_failed_filter(sport_json):
    _, d = _nba(sport_json)
    sel = d["json"]["selections"]
    assert {"mix", "value", "cost", "obs_total", "obs_venue", "value_simple", "column", "failed_value",
            "failed_fun"} <= set(sel[0])
    assert "## 5. Selecciones que PASAN" in d["md"] and "## 6. Fallan un solo filtro" in d["md"]


def test_calibration_test_half_with_bins(sport_json):
    for _, d in (_nhl(sport_json), _nba(sport_json)):
        cal = d["json"]["calibration"]
        assert cal["split"] == "segunda mitad" and cal["n"] == sum(b["n"] for b in cal["bins"])
        assert {"tramo", "n", "esperado", "observado"} <= set(cal["bins"][0])
        assert "| Tramo | n | Esperado | Observado |" in d["md"]
    assert "empates a 60 min" in _nhl(sport_json)[1]["md"]


def test_model_version_in_meta(sport_json):
    from sports.config import load_sport

    _, d = _nhl(sport_json)
    assert d["json"]["meta"]["model_version"] == load_sport("nhl").raw["dossier"]["model_version"]
    assert d["json"]["projection"]["tie_ratio"] is not None


SPORT_ORDER = ["## PROMPT PARA LA IA", "## 2. Partido, horarios y alineaciones", "## 3. Alertas", "## 4. Bajas",
               "## 5. Selecciones que PASAN", "## 6. Fallan un solo filtro", "## 7. Comparación de equipos",
               "## 8. Últimos 10 partidos", "## 9. Jugadores", "## 10. Árbitro y calibración"]


def test_same_section_order_as_football(sport_json):
    """B4: NBA y NHL usan el mismo orden que fútbol; sin índice, metodología ni tabla larga de cuotas en el .md."""
    for _, d in (_nhl(sport_json), _nba(sport_json)):
        md = d["md"]
        pos = [md.index(h) for h in SPORT_ORDER]
        assert pos == sorted(pos)
        assert "## Índice" not in md and "Metodología" not in md and "## 4. Cuotas y valor" not in md
        last10 = md[md.index("## 8. Últimos 10 partidos"):md.index("## 9. Jugadores")]
        assert "| Fecha | Rival | Sede |" in last10
        import re
        assert not re.search(r"\| -?\d+\.0+ \|", last10)          # conteos enteros sin decimales («2», no «2.000»)


def test_prop_names_are_clear_spanish_not_internal(sport_json):
    """19/12: nada de «player_points_1plus» ni otros nombres internos en el resumen."""
    import re

    from sports.config import load_sport
    from sports.dossier import prop_label

    for sport in ("nhl", "nba"):
        cfg = load_sport(sport)
        for fam in cfg.raw["dossier"]["prop_stats"]:
            text = prop_label(cfg, fam)
            assert not re.search(r"player_|_", text), (sport, fam, text)
    assert prop_label(load_sport("nhl"), "player_points_1plus") == "puntos (gol o asistencia)"
    for _, d in (_nhl(sport_json), _nba(sport_json)):
        assert not re.search(r"\bplayer_[a-z0-9_]+", d["md"])


def test_prompt_summary_per_selection_has_all_columns():
    """19/12 RESUMEN POR PARTIDO: por selección, cuota, modelo, mercado, mezcla, valor, costo, observado total y sede."""
    from sports.dossier import PROMPT

    line = " ".join(PROMPT.split("Hasta 2 CON VALOR y 2 de DIVERSIÓN:", 1)[1].split("- Favorita")[0].split())
    cols = [c.strip(" .") for c in line.split("|")]
    for need in ("selección", "cuota", "casa", "modelo", "mercado", "mezcla", "valor", "costo", "observado total",
                 "observado sede", "confianza"):
        assert need in cols, (need, cols)
    assert max(len(x) for x in PROMPT.splitlines()) <= 80
