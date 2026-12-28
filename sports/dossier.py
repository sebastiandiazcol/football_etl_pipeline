"""Dossier NBA/NHL para la IA: resumen en Markdown (≤ 66 KB) y detalle en `datos_completos.json`.

Reglas: toda métrica lleva su n; un dato faltante se escribe «sin dato» (nunca 0); los atípicos se marcan y siguen en
los promedios; cada mercado dice si incluye prórroga; sin IA dentro de la app (mismos datos, mismo resultado).
"""
from __future__ import annotations

import dataclasses
import itertools
import json
import math
import re
from datetime import datetime, timezone
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
from scipy.stats import norm, poisson

from core import absences, confirm, mixing, quality as Q, template
from core.names import resolve
from sports.compare import calibration_bins, season_games, walk_simple
from sports.hockey import team_block
from sports.ladders import without_ladders
from sports.line_check import REASON as LINE_REASON, incoherent
from core import odds_history
from core.selection import (CANDIDATE, CON_VALOR, RANK, bias_sides, classify, favours, limit_candidates, min_prices, observed_team,
                            odds_range, ranges_text, refs_text, utc_text)
from sports.service import ODDS_MARKETS, _scope_text
from sports.simple_model import market_interval, market_prob, project

SIN = "sin dato"


# ----------------------------------------------------------------------------- formato

def _missing(x) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def f(x, nd: int = 1) -> str:
    """Número con `nd` decimales; «sin dato» si falta (nunca 0)."""
    return SIN if _missing(x) else f"{x:.{nd}f}"


def pct(p) -> str:
    return SIN if _missing(p) else f"{p * 100:.1f} %"


def _table(headers: List[str], rows) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def local_day(cfg, ts) -> pd.Timestamp:
    """Fecha y hora de Colombia. Gold guarda UTC sin zona: un partido de las 19:30 aparecía con la fecha del día siguiente."""
    t = pd.Timestamp(ts)
    return (t.tz_localize("UTC") if t.tzinfo is None else t).tz_convert(cfg.timezone)


def _clean(v):
    if isinstance(v, (np.floating, float)):
        return None if math.isnan(float(v)) else float(v)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (pd.Timestamp, datetime)):
        return pd.Timestamp(v).isoformat()
    return v


# ----------------------------------------------------------------------------- equipos

def _team_rows(cfg, tg: pd.DataFrame, team_id: int) -> pd.DataFrame:
    c = cfg.raw["compare"]
    t = tg[(tg["team_id"].astype(int) == int(team_id)) & (tg["in_model"].astype(float) == 1)].copy()
    if "season_num" in tg.columns and tg["season_num"].notna().any():
        t = t[t["season_num"] == tg.loc[tg["in_model"].astype(float) == 1, "season_num"].max()]
    t["start_utc"] = pd.to_datetime(t["start_utc"])
    hr, ar = c["score_reg"]
    hf, af = c["score_final"]
    on_final = c["evaluate_totals_on"] == "final"
    a, b = (hf, af) if on_final else (hr, ar)
    t["total"] = t[a] + t[b]
    t["margin"] = t[a] - t[b]
    return t.sort_values("start_utc")


def team_context(cfg, tg: pd.DataFrame, team_id: int) -> List[dict]:
    """Últimos 5, últimos 10 y temporada por métrica, con n y alerta de cambio de tendencia (solo aviso)."""
    d = cfg.raw["dossier"]
    t = _team_rows(cfg, tg, team_id)
    rows = []
    for col, label in d["team_metrics"]:
        s = pd.to_numeric(t[col], errors="coerce").dropna() if col in t.columns else pd.Series(dtype=float)
        l5, l10 = s.tail(5), s.tail(10)
        season = float(s.mean()) if len(s) else None
        alert = None
        if len(s) >= 10 and s.std(ddof=1) > 0:
            z = (l5.mean() - season) / (s.std(ddof=1) / math.sqrt(len(l5)))
            if abs(z) >= float(d["trend_z"]):
                alert = "cambio de tendencia (al alza)" if z > 0 else "cambio de tendencia (a la baja)"
        rows.append(dict(metric=col, label=label, last5=float(l5.mean()) if len(l5) else None, n_5=int(len(l5)),
                         last10=float(l10.mean()) if len(l10) else None, n_10=int(len(l10)), season=season,
                         n_season=int(len(s)), alert=alert))
    return rows


def outliers(cfg, tg: pd.DataFrame, team_id: int, names: pd.Series) -> List[dict]:
    """Partidos con margen a ≥ outlier_sd desviaciones de la media del equipo. Se marcan; no se quitan."""
    k = float(cfg.raw["dossier"]["outlier_sd"])
    t = _team_rows(cfg, tg, team_id)
    m = t["margin"].astype(float)
    if len(m) < 5 or m.std(ddof=1) == 0:
        return []
    z = (m - m.mean()) / m.std(ddof=1)
    return [dict(team_id=int(team_id), game_id=int(r.game_id), date=local_day(cfg, r.start_utc).strftime("%d/%m"),
                 opp=str(names.get(int(r.opp_id), r.opp_id)), margin=float(r.margin), z=float(zz))
            for r, zz in zip(t.itertuples(index=False), z) if abs(zz) >= k]


# ----------------------------------------------------------------------------- jugadores

def fill_omitted_zeros(cfg, pg: pd.DataFrame, tg: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    """La API omite algunas estadísticas NHL cuando valen 0. Se deduce el 0 («0 deducido», columna `<stat>_deduced`)
    solo para jugadores de campo con minutos y solo si, en ese partido, la suma de los jugadores cuadra con el total del
    equipo. Si no cuadra, queda nulo («sin dato»). Puntos = goles + asistencias."""
    d = cfg.raw["dossier"]
    p = pg.copy()
    played = pd.to_numeric(p[d["minutes_col"]], errors="coerce") > 0
    if "is_goalie" in p.columns:
        played &= pd.to_numeric(p["is_goalie"], errors="coerce").fillna(0) != 1
    for col, team_col in dict(d.get("zero_omitted", {})).items():
        if col not in p.columns:
            continue
        p[f"{col}_deduced"] = False
        if tg is None or team_col not in tg.columns:
            continue
        sums = p.groupby(["game_id", "team_id"])[col].sum(min_count=0).rename("_sum").reset_index()
        tot = tg[["game_id", "team_id", team_col]].rename(columns={team_col: "_tot"})
        ok = sums.merge(tot, on=["game_id", "team_id"], how="left")
        ok = ok[ok["_tot"].notna() & (ok["_sum"] == ok["_tot"])][["game_id", "team_id"]]
        match = p.set_index(["game_id", "team_id"]).index.isin(pd.MultiIndex.from_frame(ok))
        fill = played & p[col].isna() & match
        p.loc[fill, col] = 0.0
        p.loc[fill, f"{col}_deduced"] = True
    parts = d.get("points_from")
    if parts and all(c in p.columns for c in parts) and "points" in p.columns:
        ok = played & p[parts].notna().all(axis=1)
        p["points_deduced"] = ok & p["points"].isna()
        p.loc[ok, "points"] = p.loc[ok, parts].sum(axis=1)
    return p


def _player_frame(cfg, pg: pd.DataFrame, tg: pd.DataFrame, team_id: int) -> pd.DataFrame:
    d = cfg.raw["dossier"]
    t = _team_rows(cfg, tg, team_id)
    p = fill_omitted_zeros(cfg, pg[(pg["team_id"].astype(int) == int(team_id)) & pg["game_id"].isin(t["game_id"])], tg)
    p["start_utc"] = pd.to_datetime(p["start_utc"])
    p["min"] = pd.to_numeric(p[d["minutes_col"]], errors="coerce") / 60.0
    return p.sort_values("start_utc")


def _since_change(g: pd.DataFrame, team_games: pd.Series) -> tuple:
    """(partidos desde el cambio, marca). Ausencia: el equipo jugó ≥ 3 partidos sin él entre dos apariciones."""
    idx = {gid: i for i, gid in enumerate(team_games)}
    pos = g["game_id"].map(idx).to_numpy()
    mark = None
    start = 0
    for i in range(1, len(pos)):
        if pos[i] - pos[i - 1] - 1 >= 3:
            start, mark = i, f"volvió tras {int(pos[i] - pos[i - 1] - 1)} partidos del equipo sin jugar"
    if len(g) >= 10 and "started" in g.columns and g["started"].notna().all():
        before, last = g["started"].iloc[:-5].astype(float).mean(), g["started"].tail(5).astype(float).mean()
        if abs(last - before) >= 0.6 and start < len(g) - 5:
            start, mark = len(g) - 5, "cambio de rol (titular/suplente)"
    return g.iloc[start:], mark


def players(cfg, pg: pd.DataFrame, tg: pd.DataFrame, team_id: int, team_name: str) -> List[dict]:
    """Por jugador: minutos esperados (últimos 5), producción por minuto (últimos 15 contraída hacia su temporada)."""
    d = cfg.raw["dossier"]
    if pg is None or pg.empty:
        return []
    p = _player_frame(cfg, pg, tg, team_id)
    team_games = _team_rows(cfg, tg, team_id)["game_id"]
    # solo partidos del equipo con filas de jugadores: un hueco de datos no es una ausencia del jugador
    team_games = team_games[team_games.isin(p["game_id"])].reset_index(drop=True)
    recent = set(team_games.tail(5))
    group_col = "position" if "position" in p.columns else "started"
    pos_rate = {}
    for col, _ in d["player_stats"]:
        if col in p.columns:
            ok = p[col].notna() & (p["min"] > 0)
            pos_rate[col] = (p[ok].groupby(group_col)[col].sum() / p[ok].groupby(group_col)["min"].sum()).to_dict()
    from sports.player_variance import combined, position_dispersion

    normal = {fam: d["prop_stats"][fam] for fam in d["normal_props"] if all(c in p.columns for c in d["prop_stats"][fam])}
    played = p[p["min"] > 0]
    disp = {fam: position_dispersion(played, cols, group_col) for fam, cols in normal.items()}
    out = []
    for pid, g in p.groupby("player_id", sort=False):
        if not set(g["game_id"]) & recent:
            continue
        g = g[g["min"].notna()]
        if g.empty:
            continue
        use, mark = _since_change(g, team_games)
        l5, l15 = use.tail(5), use.tail(15)
        exp_min = float(l5["min"].mean())
        if "is_goalie" in g.columns and float(g["is_goalie"].iloc[-1] or 0) == 1:
            mark = "portero" + (f"; {mark}" if mark else "")
        row = dict(team=team_name, player_id=int(pid), name=str(g["name"].iloc[-1]), mark=mark, exp_minutes=exp_min,
                   starter=_starter(cfg, g, exp_min),
                   n_5=int(len(l5)), n_15=int(len(l15)), n_season=int(len(g)),
                   played_last5_team=int(len(set(g["game_id"]) & recent)), stats={})
        for col, label in d["player_stats"]:
            if col not in g.columns:
                row["stats"][col] = None
                continue
            s_all = pd.to_numeric(g[col], errors="coerce")
            ok15, okall = l15[col].notna() & (l15["min"] > 0), s_all.notna() & (g["min"] > 0)
            if ok15.sum() < int(d["min_games_for_rate"]):
                row["stats"][col] = dict(label=label, proj=None, n=int(ok15.sum()), last5=_mean(l5[col]),
                                         last10=_mean(use.tail(10)[col]), season=_mean(s_all))
                continue
            m15, r15 = float(l15.loc[ok15, "min"].sum()), float(l15.loc[ok15, col].sum())
            ms, rs = float(g.loc[okall, "min"].sum()), float(s_all[okall].sum())
            kmin = _player_k(d, col)
            # temporada contraída hacia su posición (o rol), y los últimos 15 contraídos hacia esa temporada
            group = g[group_col].mode().iloc[0] if g[group_col].notna().any() else None
            prate = pos_rate.get(col, {}).get(group, rs / ms if ms > 0 else 0.0)
            season_rate = (rs + kmin * prate) / (ms + kmin)
            rate = (r15 + kmin * season_rate) / (m15 + kmin)
            row["stats"][col] = dict(label=label, proj=rate * exp_min, n=int(ok15.sum()), last5=_mean(l5[col]),
                                     deduced=int(g[f"{col}_deduced"].sum()) if f"{col}_deduced" in g.columns else 0,
                                     last10=_mean(use.tail(10)[col]), season=_mean(s_all),
                                     sd=float(s_all.std(ddof=1)) if s_all.notna().sum() >= 5 else None,
                                     count15=r15)
        row["variance"] = {}
        role = g[group_col].mode().iloc[0] if g[group_col].notna().any() else None
        for fam, cols in normal.items():
            v = combined(g[g["min"] > 0], cols).dropna()
            row["variance"][fam] = dict(var=float(v.var(ddof=1)) if len(v) >= 2 else None, n=int(len(v)),
                                        dispersion=disp[fam].get(role, disp[fam].get(None)))
        out.append(row)
    return sorted(out, key=lambda r: -r["exp_minutes"])


def _player_k(d: dict, col: str) -> float:
    """k (minutos «de previa») por estadística, elegido con la primera mitad de la temporada (`player_backtest`)."""
    k = d["player_k_minutes"]
    return float(k.get(col, max(k.values()))) if isinstance(k, dict) else float(k)


def _starter(cfg, g: pd.DataFrame, exp_min: float) -> bool:
    """NBA: titular en al menos 3 de sus últimos 5. NHL (todos juegan): minutos esperados altos para el deporte."""
    if cfg.raw["dossier"].get("starter_from", "started") == "started" and "started" in g.columns:
        return bool(pd.to_numeric(g["started"].tail(5), errors="coerce").fillna(0).sum() >= 3)
    return exp_min >= float(cfg.raw["selection"]["player_min_minutes"])


def _mean(s) -> Optional[float]:
    s = pd.to_numeric(s, errors="coerce").dropna()
    return float(s.mean()) if len(s) else None


SAMPLE_REASON = "muestra menor de {n} partidos"


def _prop_sd(cfg, p: dict, family: str, expected: float) -> Optional[float]:
    """Desviación típica de la línea: la del jugador acercada a la de su posición (`sports.player_variance`)."""
    from sports.player_variance import shrunk_sd

    v = (p.get("variance") or {}).get(family)
    if v is None:
        return None
    sd = shrunk_sd(v["var"], v["n"], expected, v["dispersion"], float(cfg.raw["dossier"]["player_variance_k"]))
    return None if sd is None else max(sd, 1.0)


def _game_lines(markets: pd.DataFrame) -> Dict[str, float]:
    """{familia: línea principal «más de»} de un jugador, para comprobar que cuadran entre sí."""
    m = markets[markets["side"] == "over"].dropna(subset=["line"])
    main = m[m["is_main"].astype(bool)]
    return {fam: float((main[main["family"] == fam] if (main["family"] == fam).any() else g)["line"].iloc[0])
            for fam, g in m.groupby("family")}


def match_names(cfg, view: dict, odds, pg: pd.DataFrame, squads: Optional[dict] = None, aliases: Optional[dict] = None) -> dict:
    """{nombre en la casa: `core.names.Match`} de los jugadores con cuota, contra las plantillas de los dos equipos."""
    from core.squads import roster

    if odds is None or odds.status != "ok" or odds.markets is None or odds.markets.empty or pg is None or pg.empty:
        return {}
    m = odds.markets[odds.markets["family"].astype(str).str.startswith("player") & odds.markets["participant"].notna()]
    saved = []
    for tid, g in pg.groupby(pg["team_id"].astype(int)):
        dates = sorted(pd.to_datetime(g["start_utc"]).unique())[-5:]
        for pid, p in g.groupby(g["player_id"].astype(int)):
            last = pd.to_datetime(p["start_utc"]).max()
            goalie = "is_goalie" in p.columns and float(pd.to_numeric(p["is_goalie"], errors="coerce").max() or 0) == 1
            saved.append(dict(id=int(pid), name=str(p["name"].iloc[-1]), team_id=int(tid), last=str(last),
                              recent=last >= dates[0], position="Goalie" if goalie else None,
                              aliases=(aliases or {}).get(int(pid), [])))
    people = roster(saved, squads, {int(view[s]["id"]): view[s]["name"] for s in ("home", "away")})
    return resolve([dict(name=str(n), markets=set(g["family"])) for n, g in m.groupby("participant")], people)


def player_props(cfg, odds, plist: List[dict], pg: pd.DataFrame, tg: pd.DataFrame, names: Optional[dict] = None) -> List[dict]:
    """Línea de hoy (Kambi) por jugador y mercado, probabilidad del modelo con IC, y aciertos contra ESA línea.

    Solo líneas del partido completo (las de un cuarto son otro mercado). Sin probabilidad, con el motivo en
    `discarded`: muestra menor de `min_games_publish` partidos o línea que no cuadra con las otras del jugador."""
    d = cfg.raw["dossier"]
    if odds is None or odds.status != "ok" or odds.markets is None or odds.markets.empty:
        return []
    m = odds.markets[odds.markets["family"].isin(d["prop_stats"])
                     & ~odds.markets["family"].isin(d.get("hidden_props", []))
                     & (odds.markets["scope"] == "game")]
    suspicious = {part: incoherent(_game_lines(g)) for part, g in m.groupby("participant")}
    min_games = int(d["min_games_publish"])
    by_id = {int(p["player_id"]): p for p in plist}
    if names is None:
        names = resolve([str(x) for x in m["participant"].dropna().unique()],
                        [dict(id=int(p["player_id"]), name=p["name"]) for p in plist])
    out = []
    for (fam, part), g in m.groupby(["family", "participant"], sort=False):
        match = names.get(part)
        p = by_id.get(match.player_id) if match is not None and match.ok else None
        if p is None:                                  # sin resolver, o sin partidos recientes con el equipo
            continue
        cols = d["prop_stats"][fam]
        stats = [p["stats"].get(c) for c in cols]
        if any(s is None or s.get("proj") is None for s in stats):
            proj, n = None, min((s or {}).get("n", 0) for s in stats)
        else:
            proj, n = sum(s["proj"] for s in stats), min(s["n"] for s in stats)
        main = g[g["is_main"]] if g["is_main"].any() else g
        main = main.assign(thr=[_threshold(ln, sd) for ln, sd in zip(main["line"], main["side"])],
                           thr_yes=[_threshold(ln, "yes" if sd == "no" else sd) for ln, sd in zip(main["line"], main["side"])])
        sel = main[main["side"].isin(["over", "yes"])]
        if sel.empty:
            continue
        idx = (sel["thr"] - (proj or 0)).abs().idxmin() if proj is not None else sel.index[0]
        line, kambi_line = float(sel.loc[idx, "thr"]), sel.loc[idx, "line"]
        over = sel[sel["thr"] == line]
        prob = ci = sd = None
        discarded = (LINE_REASON if fam in suspicious.get(part, ()) else
                     SAMPLE_REASON.format(n=min_games) if n < min_games else None)
        if fam in d["normal_props"] and proj is not None:
            sd = _prop_sd(cfg, p, fam, proj)
        if proj is not None and discarded is None:
            if fam in d["normal_props"]:
                se = sd / math.sqrt(max(n, 1))
                prob = float(1 - norm.cdf((line - proj) / sd))
                ci = (float(1 - norm.cdf((line - (proj - 1.645 * se)) / sd)),
                      float(1 - norm.cdf((line - (proj + 1.645 * se)) / sd)))
            else:
                cnt = max(sum(s.get("count15", 0) for s in stats), 1.0)
                lo, hi = proj * max(1 - 1.645 / math.sqrt(cnt), 0.05), proj * (1 + 1.645 / math.sqrt(cnt))
                sf = lambda mu: float(poisson.sf(math.floor(line), mu))
                prob, ci = sf(proj), (sf(lo), sf(hi))
        hits = _hits(cfg, pg, p, cols, line, tg)
        other = {}
        if fam in d.get("both_sides", ()):                          # la casa vende también el «no» y su lado está medido
            against = main[main["side"].isin(["under", "no"]) & (main["thr_yes"] == line)]
            if len(against) and not _missing(against["fair"].iloc[0]):
                other = dict(other_fair=float(against["fair"].iloc[0]), other_odds=float(against["best_odds"].iloc[0]),
                             other_house=against["best_house"].iloc[0])
        p_simple = None
        if discarded is None and all(s is not None and s.get("season") is not None for s in stats):
            mu_s = sum(s["season"] for s in stats)
            if fam in d["normal_props"]:
                p_simple = float(1 - norm.cdf((line - mu_s) / sd))
            else:
                p_simple = float(poisson.sf(math.floor(line), max(mu_s, 1e-6)))
        out.append(dict(team=p["team"], player_id=int(p["player_id"]), name=p["name"], family=fam, line=line, p_simple=p_simple,
                        starter=p.get("starter"), exp_minutes=p["exp_minutes"], has_history=proj is not None,
                        discarded=discarded, sd=sd,
                        kambi_line=None if _missing(kambi_line) else float(kambi_line), proj=proj, n=n, model=prob, ci90=ci,
                        fair=float(over["fair"].iloc[0]) if len(over) and not _missing(over["fair"].iloc[0]) else None,
                        best_odds=float(over["best_odds"].iloc[0]) if len(over) else None,
                        best_house=over["best_house"].iloc[0] if len(over) else None, **other, **hits))
    return out


def _hits(cfg, pg: pd.DataFrame, p: dict, cols: List[str], line: float, tg: pd.DataFrame) -> dict:
    """Aciertos contra la línea de hoy en partidos de la temporada actual (sin pretemporada)."""
    d = cfg.raw["dossier"]
    season = season_games(cfg, tg)["game_id"]
    g = fill_omitted_zeros(cfg, pg[pg["game_id"].isin(season) & pg["team_id"].isin(pg.loc[
        pg["player_id"].astype(int) == p["player_id"], "team_id"].unique())], tg)
    g = g[g["player_id"].astype(int) == p["player_id"]].copy()
    g["start_utc"] = pd.to_datetime(g["start_utc"])
    g = g.sort_values("start_utc")
    g["min"] = pd.to_numeric(g[d["minutes_col"]], errors="coerce") / 60.0
    if any(c not in g.columns for c in cols):
        return dict(hits15=None, n15=0, hits_season=None, n_season_lines=0, hits_similar=None, n_similar=0,
                    hits_venue=None, n_venue=0)
    venue = g[["game_id", "team_id"]].merge(tg[["game_id", "team_id", "is_home"]].drop_duplicates(["game_id", "team_id"]),
                                            on=["game_id", "team_id"], how="left")["is_home"].to_numpy()
    val = g[cols].apply(pd.to_numeric, errors="coerce").sum(axis=1, min_count=len(cols))
    ok = val.notna()
    v, mn = val[ok], g.loc[ok, "min"]
    w = float(d["player_minutes_window"])
    sim = (mn - p["exp_minutes"]).abs() <= w
    same = pd.Series(pd.to_numeric(venue, errors="coerce") == (1.0 if p.get("is_home") else 0.0), index=g.index)[ok]
    return dict(hits15=int((v.tail(15) > line).sum()), n15=int(len(v.tail(15))), hits_season=int((v > line).sum()),
                n_season_lines=int(len(v)), hits_similar=int((v[sim] > line).sum()), n_similar=int(sim.sum()),
                hits_venue=int((v[same] > line).sum()), n_venue=int(same.sum()))


def _threshold(line: Optional[float], side: str) -> float:
    """Umbral «más de». En mercados sí/no de Kambi la línea entera significa «al menos»: 1 → más de 0,5."""
    if line is None or _missing(line):
        return 0.5
    return float(line) - 0.5 if side == "yes" and float(line).is_integer() else float(line)


# ----------------------------------------------------------------------------- mercados

def market_rows(cfg, proj, odds, home: str, away: str, weights: Optional[dict] = None, step=None) -> List[dict]:
    """Líneas principales de equipo: modelo (IC 90 %, n), mercado sin margen, mezcla, mejor cuota, valor.
    `step` (`period_step`, NBA): da el modelo de las filas que el modelo del dossier deja «sin modelo» y él sí publica
    (mitad y cuarto); esas filas dicen además qué modelo es, de dónde sale el número y lo medido."""
    if odds is None or odds.status != "ok" or odds.markets is None or odds.markets.empty:
        return []
    m = odds.markets[odds.markets["is_main"] & odds.markets["family"].isin(ODDS_MARKETS)]
    sides = {"home": home, "away": away, "draw": "Empate", "over": "Más de", "under": "Menos de"}
    rows = []
    for r in m.itertuples(index=False):
        line = None if _missing(r.line) else float(r.line)
        model = ci = None
        if proj.status == "ok":
            model = market_prob(proj, r.family, r.scope, r.side, line)
            if model is not None:
                ci = market_interval(proj, r.family, r.scope, r.side, line)
        extra = (step.row(r.family, r.scope, r.side, line) if step is not None and model is None else None) or {}
        model, ci = extra.pop("model", model), extra.pop("ci90", ci)
        fair = None if _missing(r.fair) else float(r.fair)
        w = mixing.weight_for(weights, mixing.group(cfg.key, r.family, scope=r.scope))
        mix = mixing.mix(model, fair, w.w) if model is not None and fair is not None else None
        rows.append(dict(family=r.family, market=ODDS_MARKETS[r.family].format(home=home, away=away), scope=r.scope,
                         scope_text=_scope_text(r.scope, r.includes_ot, r.includes_so), side=r.side,
                         side_text=sides.get(r.side, r.side), line=line, model=model, ci90=ci,
                         n=min(proj.n_h, proj.n_a), fair=fair, w=w.w, mix=mix, best_odds=float(r.best_odds),
                         best_house=r.best_house, value=(mix * float(r.best_odds) - 1) if mix is not None else None, **extra))
    order = {"game": 0, "regulation": 1}
    return sorted(rows, key=lambda x: (order.get(x["scope"], 2), x["scope"], list(ODDS_MARKETS).index(x["family"])))


# ----------------------------------------------------------------------------- mitad y cuarto (NBA, paso 1)

PERIOD_REASON = "mercado por periodo en prueba: sin ventaja medida"
PERIOD_CALC = "media del partido × la parte de los puntos que cae en ese periodo en la liga, con la dispersión medida de ese periodo"


def period_step(cfg, proj, tg: pd.DataFrame, h: int, a: int, start, game_id=None):
    """NBA: mitad y cuarto alrededor de la proyección del dossier (`sports/basketball/team_markets.py`). NHL: los periodos de la
    simulación del partido (`sports/hockey/sim_markets.py`), si `[dossier] joint_simulation` está encendido. Si no, None."""
    if cfg.key == "nhl" and cfg.raw["dossier"].get("joint_simulation", False):
        from sports.hockey.sim_markets import sim_markets

        return sim_markets(proj, tg, start, game_id)
    if cfg.key != "nba":
        return None
    from sports.basketball.team_markets import period_markets

    return period_markets(proj, tg, h, a, start, str(cfg.raw["dossier"]["model_version"]))


def _period_selection(cfg) -> bool:
    """¿Pueden las filas de mitad y cuarto del paso entrar en CON VALOR o CANDIDATA? (`[selection] period_selection_enabled`)."""
    return bool(cfg.raw["selection"].get("period_selection_enabled", False))


def period_info(cfg, sels: List[dict], mkts: List[dict]) -> List[dict]:
    """Filas de equipo que calculó el paso (`market_rows` las marca con `model_name`): dicen con qué modelo se calcularon y,
    mientras el interruptor esté apagado, solo informan: ni CON VALOR ni CANDIDATA, con el motivo delante. Las demás filas,
    de cualquier deporte, salen como entraron."""
    on = _period_selection(cfg)
    by = {(r["family"], r["scope"], r["side"], r["line"]): r for r in mkts if "model_name" in r}
    out = []
    for s in sels:
        r = by.get((s["family"], s["scope"], s["side"], s.get("line"))) if s.get("kind") == "team" else None
        if r is not None:
            s = {**s, **{k: r.get(k) for k in ("model_name", "source", "note")}, "calc": "periodo",
                 "calc_name": r.get("calc_name") or f"{PERIOD_CALC} ({r['model_name']})",
                 "calc_why": "el cálculo de equipo no da mitades ni cuartos" if on else PERIOD_REASON}
            if not on:
                s = {**s, "column": None, "info_only": True, "failed_value": [PERIOD_REASON, *s["failed_value"]],
                     "failed_fun": [PERIOD_REASON, *s["failed_fun"]]}
        out.append(s)
    return out


def _period_block(cfg, step, info: List[dict], home: str, away: str) -> List[str]:
    """Mitad y cuarto en el resumen: lo esperado de cada periodo con su dispersión, lo medido y las filas con cuota. Las
    que solo informan se imprimen aquí, por mercado y no por valor, y no están en las secciones 5 y 6."""
    if step is None:
        return []
    only = not _period_selection(cfg)
    L = ["", f"### {getattr(step, 'title', 'Mitad y cuarto')} · EN PRUEBA" + (", solo información" if only else ""), ""]
    if only:
        L += [f"Estas filas no pueden ser CON VALOR ni CANDIDATA: {PERIOD_REASON}. No están en las secciones 5 y 6.", ""]
    L += step.text(home, away)
    if hasattr(step, "table"):                                 # NHL: tabla corta propia
        return L + step.table(info)
    if info:
        sides = ("home", "away", "over", "under")
        place = lambda r: (r["scope"], list(ODDS_MARKETS).index(r["family"]), sides.index(r["side"]) if r["side"] in sides else 9)  # noqa: E731
        L += ["", _table(["Selección", "Cuota", "Casa", "Cálculo", "Modelo", "Intervalo 90 %", "Mercado", "Observado total (n)",
                          "Observado sede (n)", "Lo medido", "Por qué no entra"],
                         [[r["label"], f(r["odds"], 2), r["house"], r.get("model_name") or r.get("calc") or SIN, pct(r["model"]),
                           _ci_text(r.get("ci90")), pct(r["fair"]), f"{pct(r.get('obs_total'))} ({r.get('n_total', 0)})",
                           f"{pct(r.get('obs_venue'))} ({r.get('n_venue', 0)})", r.get("note") or "—", ", ".join(r["failed_fun"])]
                          for r in sorted(info, key=place)])]
    return L


def calibration(cfg, tg: pd.DataFrame, half_life: float, k: float, features: tuple = ()) -> dict:
    """Calibración del método SOLO en la segunda mitad de la temporada (los parámetros se eligieron con la primera):
    Brier, favoritos ≥ 70 %, tramos (esperado, observado, n) y, en hockey, empates a 60 minutos previstos vs reales."""
    wf = walk_simple(cfg, tg, half_life, k, features=tuple(features))
    if wf.empty:
        return {"n": 0, "split": "segunda mitad", "bins": [], "walk": wf}
    # mismo corte que la comparación (paso 2): mitad de los partidos evaluables
    cut = wf["start_utc"].sort_values().iloc[int(len(wf) * float(cfg.raw["compare"]["validation_share"]))]
    t = wf[wf["start_utc"] >= cut]
    if t.empty:
        return {"n": 0, "split": "segunda mitad", "cut": cut, "bins": [], "walk": wf}
    p, y = t["p_home"].to_numpy(float), t["y"].to_numpy(float)
    fav_p, fav_won = np.maximum(p, 1 - p), np.where(p >= 0.5, y, 1 - y)
    sel = fav_p >= 0.70
    out = {"n": int(len(t)), "split": "segunda mitad", "cut": cut, "brier": float(((p - y) ** 2).mean()),
           "fav70_n": int(sel.sum()), "fav70_prob": float(fav_p[sel].mean()) if sel.any() else None,
           "fav70_hit": float(fav_won[sel].mean()) if sel.any() else None,
           "bins": calibration_bins(p, y).to_dict("records"), "walk": wf}
    if cfg.raw["compare"]["distribution"] == "poisson" and "p_tie_reg" in t.columns:
        out.update(tie_pred=float(t["p_tie_reg"].mean()), tie_obs=float((t["margin"] == 0).mean()))
    return out


def _b2b(cfg, tg: pd.DataFrame, team_id: int, start) -> Optional[bool]:
    """¿Jugó el día anterior (hora local)? None si no hay partidos previos."""
    t = tg[(tg["team_id"].astype(int) == int(team_id))]
    st = pd.to_datetime(t["start_utc"])
    ts = pd.Timestamp(start)
    ts = ts.tz_convert("UTC").tz_localize(None) if ts.tzinfo else ts
    prev = st[st < ts]
    if prev.empty:
        return None
    day = lambda x: x.tz_localize("UTC").tz_convert(cfg.timezone).date()  # noqa: E731
    return (day(ts) - day(prev.max())).days == 1


def _simple_projection(cfg, tg: pd.DataFrame, proj, h: int, a: int):
    """Mismo cálculo con promedios simples de la temporada (sin recencia ni contracción)."""
    if proj.status != "ok":
        return None
    own, opp = cfg.raw["compare"]["score_reg"]
    g = tg[tg["game_id"].isin(season_games(cfg, tg)["game_id"])]
    m = lambda team, col: float(pd.to_numeric(g.loc[g["team_id"].astype(int) == team, col], errors="coerce").mean())  # noqa
    return dataclasses.replace(proj, mu_h=(m(h, own) + m(a, opp)) / 2, mu_a=(m(a, own) + m(h, opp)) / 2)


def prop_label(cfg, family: str) -> str:
    """Texto en español del mercado de jugador (`[dossier] prop_labels`); sin texto configurado, el nombre interno."""
    return str((cfg.raw["dossier"].get("prop_labels") or {}).get(family, family))


def _weight_fields(cfg, weights: Optional[dict], family: str, scope: Optional[str] = None) -> dict:
    group = mixing.group(cfg.key, family, scope=scope)
    w = mixing.weight_for(weights, group)
    return dict(w=w.w, w_n=w.n, w_matches=w.matches, w_estimated=w.estimated, family_ok=w.beats_market,
                w_family=mixing.LABELS.get(group, group), w_brier_model=w.brier_model, w_brier_market=w.brier_market)


TEAM_CALC = "promedio de la temporada de cada equipo acercado al de la liga; lo reciente pesa más"
PLAYER_CALC = dict(calc="jugador", calc_name="producción por minuto de sus últimos partidos, acercada a su temporada y a su "
                                             "posición, × minutos esperados",
                   calc_why="único cálculo de jugadores; los minutos esperados son la media de sus últimos 5 partidos")


def _team_calc(goalies: Optional[dict]) -> dict:
    """«Modelo usado y por qué» de las filas de equipo. En NHL depende de si el efecto del portero titular pudo entrar."""
    if goalies is None:
        return dict(calc="equipo", calc_name=TEAM_CALC, calc_why="único cálculo de equipo de la app en este deporte")
    if all(g.get("status") == "confirmado" for g in goalies.values()):
        return dict(calc="equipo+portero", calc_name=TEAM_CALC + "; los goles en contra se ajustan con el portero titular",
                    calc_why="los dos porteros titulares están confirmados")
    return dict(calc="equipo (sin portero)", calc_name=TEAM_CALC,
                calc_why="falta confirmar el portero titular: se calcula sin su efecto")


def selections(cfg, tg: pd.DataFrame, proj, mkts: List[dict], props: List[dict], h: int, a: int,
               weights: Optional[dict] = None, priced_at=None, goalies: Optional[dict] = None) -> List[dict]:
    """Cada fila con modelo: mezcla, valor, costo, observado (total y sede), valor con promedio simple, MISMO SESGO,
    columna (CON VALOR / CANDIDATA / ninguna) y los filtros que falla. Además, lo que la fila dice de sí misma (sección
    10): con qué se calculó y por qué, la hora de su cuota (`priced_at`: la de la consulta), su familia y, en jugadores, de quién es."""
    c = cfg.raw["selection"]
    about = dict(odds_at=utc_text(priced_at), **_team_calc(goalies), player=None, team=None)
    sides = bias_sides(mkts, float(c["same_bias"]))
    simple = _simple_projection(cfg, tg, proj, h, a)
    from sports import player_bridge                    # el «Cálculo» de una fila de jugador lo dice el modelo que la hizo

    out = []
    for r in mkts:
        if r["model"] is None:
            continue
        obs = observed_team(cfg, tg, h, a, r)
        ps = market_prob(simple, r["family"], r["scope"], r["side"], r["line"]) if simple is not None else None
        line = "" if r["line"] is None else f" {f(r['line'])}"
        sel = dict(kind="team", family=r["family"], side=r["side"], scope=r["scope"],
                   line=r["line"], label=f"{r['market']} · {r['side_text']}{line} ({r['scope_text']})", model=r["model"],
                   fair=r["fair"], odds=r["best_odds"], house=r["best_house"], p_simple=ps, ci90=r["ci90"],
                   sample=r["n"], **_weight_fields(cfg, weights, r["family"], r["scope"]), same_bias=favours(r, sides), **obs, **about)
        sel.update(team_block.row_calc(cfg, proj, sel))            # NHL: el hándicap corregido dice su propio cálculo
        out.append({**sel, **classify(cfg, sel)})
    for r in props:
        if r["model"] is None or r["fair"] is None or r["best_odds"] is None:
            continue
        tot = r["hits_season"] / r["n_season_lines"] if r.get("n_season_lines") else None
        ven = r["hits_venue"] / r["n_venue"] if r.get("n_venue") else None
        who = f"{r['name']} ({r['team']}) · {prop_label(cfg, r['family'])}"
        sel = dict(kind="player", family=r["family"], side="over", scope="game", label=f"{who} más de {f(r['line'])}", model=r["model"],
                   fair=r["fair"], odds=r["best_odds"], house=r["best_house"], obs_total=tot,
                   n_total=r.get("n_season_lines", 0), obs_venue=ven, n_venue=r.get("n_venue", 0), ci90=r.get("ci90"),
                   sample=r["n"], **_weight_fields(cfg, weights, r["family"]), p_simple=r.get("p_simple"), same_bias=False, starter=r.get("starter"),
                   has_history=r.get("has_history"), exp_minutes=r.get("exp_minutes"),
                   **{**about, **player_bridge.calculation(cfg, r, PLAYER_CALC), "player": r["name"], "team": r["team"]})
        out.append({**sel, **classify(cfg, sel)})
        if r.get("other_odds") is not None:                          # el otro lado: la misma cuenta al revés, con su cuota
            no = lambda x: None if x is None else 1 - x  # noqa: E731
            ci = r.get("ci90")
            sel = {**sel, "side": "under", "label": f"{who} menos de {f(r['line'])}", "model": no(r["model"]), "fair": r["other_fair"],
                   "odds": r["other_odds"], "house": r["other_house"], "p_simple": no(r.get("p_simple")), "obs_total": no(tot),
                   "obs_venue": no(ven), "ci90": None if ci is None else (no(ci[1]), no(ci[0]))}
            out.append({**sel, **classify(cfg, sel)})
    out = period_info(cfg, out, mkts)
    out = limit_candidates(out, cfg)
    return sorted(out, key=lambda x: (RANK[x["column"]], not x["shown"], -(x["value"] if x["value"] is not None else -9)))


# ----------------------------------------------------------------------------- armado

def build_dossier(cfg, view: dict, tg: pd.DataFrame, pg: pd.DataFrame, odds, now: Optional[datetime] = None,
                  names: Optional[pd.Series] = None, freshness: Optional[dict] = None, weights: Optional[dict] = None,
                  squads: Optional[dict] = None, aliases: Optional[dict] = None, sample_reasons: Optional[List[str]] = None,
                  player_extras=None) -> dict:
    """{"md": resumen, "json": detalle, "filenames": {"md", "json"}, "names", "quality"}. `weights`: `core.mixing.weights`;
    `squads`/`aliases`: plantillas y equivalencias guardadas; `sample_reasons`: caídas de muestra sin explicación;
    `player_extras`: lo que el motor de jugadores del deporte necesita de fuera (`sports.player_bridge.load_extras`)."""
    d = cfg.raw["dossier"]
    now = now or datetime.now(timezone.utc)
    names = names if names is not None else pd.Series(dtype=object)
    home, away = view["home"]["name"], view["away"]["name"]
    h, a = int(view["home"]["id"]), int(view["away"]["id"])
    hl, k = float(d["half_life_games"]), float(d["k"])
    feats = tuple(d.get("features", []))
    cal = calibration(cfg, tg, hl, k, feats)
    goalies = _goalies(cfg, view, pg, h, a)
    proj = project(cfg, tg, h, a, view["start_utc"], hl, k, walk=cal.get("walk"), features=feats,
                   min_games=int(d["min_games_publish"]),
                   goalies=(goalies["home"]["factor"], goalies["away"]["factor"]) if goalies else (1.0, 1.0),
                   b2b_h=_b2b(cfg, tg, h, view["start_utc"]), b2b_a=_b2b(cfg, tg, a, view["start_utc"]))
    step = period_step(cfg, proj, tg, h, a, view["start_utc"], view.get("game_id"))
    ctx = {"home": team_context(cfg, tg, h), "away": team_context(cfg, tg, a)}
    outs = outliers(cfg, tg, h, names) + outliers(cfg, tg, a, names)
    plist = [{**p, "is_home": True} for p in players(cfg, pg, tg, h, home)] + \
            [{**p, "is_home": False} for p in players(cfg, pg, tg, a, away)]
    matched = match_names(cfg, view, odds, pg, squads, aliases)
    props = player_props(cfg, odds, plist, pg, tg, matched)
    from sports import player_bridge                    # motor de jugadores del deporte, si lo declara; si no, las filas de hoy

    pview = view
    if step is not None and d.get("player_simulation"):              # NBA: el partido de la simulación conjunta
        pview = {**view, "team_projection": step.projection}
    props = player_bridge.apply(cfg, props, pg, tg, pview, player_extras)
    plist = player_bridge.apply_players(cfg, plist, props, pg, tg, pview, player_extras)
    pnotes = player_bridge.notes(cfg, plist, props, player_extras, now)
    mkts = market_rows(cfg, proj, odds, home, away, weights, step=step)
    sels = selections(cfg, tg, proj, mkts, props, h, a, weights, goalies=goalies,
                      priced_at=odds.fetched_at if odds is not None and odds.status == "ok" else None)
    quality, sels = Q.review(_checks(cfg, view, odds, proj, matched, freshness, goalies, sample_reasons), sels, now)
    sels = annotate(cfg, sels)
    facts = _facts(view, odds, goalies)

    def team_rows(gs: dict) -> tuple:
        """Proyección y filas de equipo ya revisadas con esos porteros: el mismo camino de arriba, sin jugadores."""
        p = project(cfg, tg, h, a, view["start_utc"], hl, k, walk=cal.get("walk"), features=feats,
                    min_games=int(d["min_games_publish"]), goalies=(gs["home"]["factor"], gs["away"]["factor"]),
                    b2b_h=proj.b2b_h, b2b_a=proj.b2b_a)
        rows = selections(cfg, tg, p, market_rows(cfg, p, odds, home, away, weights), [], h, a, weights, goalies=gs,
                          priced_at=odds.fetched_at if odds is not None and odds.status == "ok" else None)
        return p, Q.review(_checks(cfg, view, odds, p, matched, freshness, gs, sample_reasons), rows, now)[1]

    scen = goalie_scenarios(cfg, view, pg, h, a, goalies, sels, team_rows)
    if scen:
        facts.goalie_scenarios = tuple(r["ref"] for r in scen["rows"])
    absent = None
    if cfg.key == "nba":                                  # escenario «falta un compañero»: no toca ninguna selección
        from sports.basketball import missing_teammate

        absent = missing_teammate.build(cfg, view, pg, tg, props, sels)
        facts.teammate_scenarios = missing_teammate.refs(absent)
    ref = _consensus_rows(odds, home, away)
    from sports.odds_store import price_label

    window = float(cfg.odds.get("closing_window_minutes", 15))
    price = price_label(odds.fetched_at if odds is not None and odds.status == "ok" else None, view["start_utc"], window)
    ts = pd.Timestamp(view["start_utc"])
    date = (ts if ts.tzinfo else ts.tz_localize("UTC")).tz_convert(cfg.timezone)
    base = re.sub(r"[^0-9A-Za-z]+", "_", f"dossier_{cfg.key}_{date:%Y-%m-%d}_{home}_vs_{away}").strip("_")
    games = season_games(cfg, tg)
    last_data = games["start_utc"].max() if len(games) else None
    last = {"home": last_games(cfg, tg, h, names, outs), "away": last_games(cfg, tg, a, names, outs)}
    md = _markdown(cfg, view, proj, ctx, outs, plist, props, mkts, cal, price, odds, now, last_data, names,
                   include_all=True, sels=sels, last=last, freshness=freshness, goalies=goalies, ref=ref,
                   quality=quality, matched=matched, weights=weights, facts=facts, scenarios=scen, pnotes=pnotes, periods=step, absent=absent)
    if len(md.encode("utf-8")) > int(d["max_bytes"]) and hasattr(step, "shortened"):       # NHL: antes que jugadores, se quitan los periodos
        step = step.shortened()
        md = _markdown(cfg, view, proj, ctx, outs, plist, props, mkts, cal, price, odds, now, last_data, names,
                       include_all=True, sels=sels, last=last, freshness=freshness, goalies=goalies, ref=ref,
                       quality=quality, matched=matched, weights=weights, facts=facts, scenarios=scen, pnotes=pnotes, periods=step, absent=absent)
    if len(md.encode("utf-8")) > int(d["max_bytes"]):
        md = _markdown(cfg, view, proj, ctx, outs, plist[:16], props[:30], mkts, cal, price, odds, now, last_data, names,
                       include_all=False, sels=sels, last=last, freshness=freshness, goalies=goalies, ref=ref,
                       quality=quality, matched=matched, weights=weights, facts=facts, scenarios=scen, pnotes=pnotes, periods=step, absent=absent)
    payload = {
        "meta": {"sport": cfg.key, "game_id": view.get("game_id"), "home": home, "away": away,
                 "start_utc": _clean(view["start_utc"]), "generated_utc": _clean(now), "price_label": price,
                 "model_version": str(d["model_version"]), "template_version": template.VERSION, "data_freshness": freshness,
                 "player_models": pnotes["models"],
                 "method": {"half_life_games": hl, "k": k, "features": list(feats),
                            "player_k_minutes": d["player_k_minutes"],
                            "k_status": "elegidos con la primera mitad de la temporada", "distribution": proj.dist}},
        "projection": {k2: _clean(v) for k2, v in proj.__dict__.items()},
        "period_markets": step.summary() if step is not None else None,
        "markets": [{k2: _clean(v) for k2, v in r.items()} for r in mkts],
        "team_context": ctx, "outliers": outs, "last_games": last,
        "players": [{**{k2: _clean(v) for k2, v in p.items() if k2 != "stats"},
                     "n": p["n_15"], "stats": {s: ({k3: _clean(v3) for k3, v3 in v.items()} if v else None)
                                               for s, v in p["stats"].items()}} for p in plist],
        "props": [{k2: _clean(v) for k2, v in r.items()} for r in props],
        "selections": [{k2: (v if isinstance(v, list) else _clean(v)) for k2, v in r.items()} for r in sels],
        "confirm": confirm_items(cfg, sels, facts),
        "scenarios": {"goalies": scen} if cfg.key == "nhl" else {"missing_teammate": absent} if absent else {},
        "calibration": {k2: ([{k3: _clean(v3) for k3, v3 in b.items()} for b in v] if k2 == "bins" else _clean(v))
                        for k2, v in cal.items() if k2 != "walk"},
        "odds_by_house": ([] if odds is None or odds.status != "ok" else       # sin escalones: aún no se muestran
                          [{k2: _clean(v) for k2, v in r.items()} for r in without_ladders(odds.by_house).to_dict("records")]),
        "injuries": view.get("injuries", []), "goalies": goalies, "quality": quality.as_dict(),
        "player_names": [m.as_dict() for m in matched.values()], "weights": {k2: w._asdict() for k2, w in (weights or {}).items()},
        "consensus": [{k2: _clean(v) for k2, v in r.items()} for r in ref],
    }
    return {"md": md, "json": payload, "filenames": {"md": base + ".md", "json": "datos_completos.json"}, "names": matched,
            "quality": quality, "selections": sels}


def _facts(view: dict, odds, goalies: Optional[dict]) -> confirm.Facts:
    """Lo que hay que confirmar fuera del archivo en un partido de NBA o NHL: alineación, dudas, bajas y porteros."""
    ref = getattr(odds, "reference", None)
    inj = view.get("injuries") or []
    missing: Dict[str, int] = {}
    for i in inj:
        if i.get("status") in ("Baja", "Missing"):
            missing[str(i.get("team"))] = missing.get(str(i.get("team")), 0) + 1
    return confirm.Facts(
        lineup=view.get("lineup"), missing=missing,
        doubts=[dict(team=i.get("team"), player=i.get("player")) for i in inj if i.get("status") in ("Duda", "Doubtful")],
        goalies={s: dict(team=view[s]["name"], name=g.get("name"), status=g.get("status")) for s, g in goalies.items()} if goalies else None,
        providers=2 if ref is not None and not ref.empty else 1)


def _checks(cfg, view: dict, odds, proj, matched: dict, freshness, goalies, sample_reasons) -> Q.Checks:
    """Lo que el control común necesita saber de un partido de NBA o NHL."""
    from sports.freshness import STALE_REASON
    from sports.hockey.goalies import REASON

    ok = odds is not None and odds.status == "ok" and odds.markets is not None and not odds.markets.empty
    blocking = [STALE_REASON] if freshness and freshness.get("stale") else []
    if goalies and any(g["status"] != "confirmado" for g in goalies.values()):
        blocking.append(REASON)
    small = [f"{view[s]['name']} n={n}" for s, n in (("home", proj.n_h), ("away", proj.n_a)) if n < Q.MIN_GAMES]
    ref = getattr(odds, "reference", None)
    return Q.Checks(start_utc=view["start_utc"], has_odds=ok, odds_fetched_at=odds.fetched_at if ok else None,
                    sample_drops=list(sample_reasons or []), small_samples=small, blocking=blocking,
                    names=list(matched.values()), lineup=view.get("lineup"), providers=2 if ref is not None and not ref.empty else 1)


def _goalies(cfg, view: dict, pg, h: int, a: int) -> Optional[dict]:
    """NHL: titular de cada equipo según la alineación publicada (`view["goalies"]`), con su efecto si está confirmado."""
    if cfg.key != "nhl":
        return None
    from sports.hockey import goalies as G

    out = {}
    for side, team in (("home", h), ("away", a)):
        r = G.report(pg, team, view["start_utc"], (view.get("goalies") or {}).get(side))
        if r["status"] == G.CONFIRMED:
            r["factor"] = G.factor(pg, team, r["player_id"], view["start_utc"], float(cfg.raw["dossier"]["goalie_k_shots"]))
        out[side] = r
    return out


SCENARIO_GOALIES = 2          # porteros por equipo en «Escenarios por portero»: el de hoy y el de más titularidades


def _may_start(g: dict) -> List[dict]:
    """Porteros de un equipo que pueden salir: el elegido hoy (si lo hay) y después los de más titularidades."""
    roster = [r for r in g.get("roster") or [] if r.get("starts")]
    today = [r for r in roster if r["player_id"] == g.get("player_id")]
    return (today + [r for r in roster if r not in today])[:SCENARIO_GOALIES]


def goalie_scenarios(cfg, view: dict, pg, h: int, a: int, goalies: Optional[dict], sels: List[dict], team_rows) -> Optional[dict]:
    """NHL, «cada portero» (sección 10): las filas de equipo impresas, calculadas otra vez con cada pareja de porteros que
    puede salir. `team_rows(porteros) -> (proyección, filas de equipo revisadas)` es el camino del archivo con esos dos
    confirmados: cada columna dice lo que diría el archivo exportado con esa pareja. Con los dos de hoy confirmados se dan
    las filas que se pueden elegir (CON VALOR y candidatas); si falta uno, las que solo bloquea el portero, y el archivo
    sigue sin selecciones. None si no hay historial de porteros de los dos equipos."""
    from sports.hockey.goalies import CONFIRMED, REASON

    if not goalies:
        return None
    options = {side: _may_start(goalies[side]) for side in ("home", "away")}
    if not options["home"] or not options["away"]:
        return None
    tables = shown_tables(cfg, sels)
    ready = all(g["status"] == CONFIRMED for g in goalies.values())
    rows = [r for r in (tables["V"] + tables["C"] if ready else tables["F"])
            if r.get("kind") == "team" and (ready or r["failed_fun"] == [REASON])]
    key = lambda r: (r["family"], r["scope"], r["side"], r["line"])  # noqa: E731
    pairs, cells = [], {r["ref"]: {} for r in rows}
    for i, (gh, ga) in enumerate(itertools.product(options["home"], options["away"]), 1):
        chosen = {"home": {"player_id": gh["player_id"], "status": CONFIRMED}, "away": {"player_id": ga["player_id"], "status": CONFIRMED}}
        gs = _goalies(cfg, {**view, "goalies": chosen}, pg, h, a)
        proj, found = team_rows(gs)
        by = {key(r): r for r in annotate(cfg, found)}
        pairs.append(dict(id=f"P{i}", today=ready and all(goalies[s]["player_id"] == chosen[s]["player_id"] for s in chosen),
                          **{s: dict(player_id=gs[s]["player_id"], name=gs[s]["name"], factor=gs[s]["factor"]) for s in chosen},
                          mu_home=_clean(proj.mu_h), mu_away=_clean(proj.mu_a)))
        for r in rows:
            s = by.get(key(r))
            cells[r["ref"]][f"P{i}"] = None if s is None else dict(
                model=_clean(s["model"]), mix=_clean(s["mix"]), value=_clean(s["value"]), column=s["column"],
                failed_value=list(s["failed_value"]), failed_fun=list(s["failed_fun"]),
                min_odds=s["min_odds_value"] if s["column"] == CON_VALOR else s["min_odds_even"])
    return dict(pairs=pairs, rows=[dict(ref=r["ref"], label=r["label"], odds=r["odds"], house=r["house"], by_pair=cells[r["ref"]])
                                   for r in rows])


def _scenario_cell(c: Optional[dict]) -> str:
    if not c or c.get("model") is None or c.get("mix") is None:
        return SIN
    column = c["column"] or "ninguna (" + ", ".join(c["failed_fun"]) + ")"
    return f"{pct(c['model'])} → {pct(c['mix'])} · {f(c['min_odds'], 2)} · {column}"


def _goalie_scenario_lines(scen: Optional[dict], home: str, away: str) -> List[str]:
    """Tabla «Escenarios por portero» de la sección 5; vacío si no hay escenarios o no hay filas de equipo impresas."""
    if not scen or not scen["rows"]:
        return []
    today = any(p["today"] for p in scen["pairs"])
    name = lambda p: p["id"] + (" (hoy)" if p["today"] else "")  # noqa: E731
    L = ["### Escenarios por portero", "",
         ("Las filas de equipo de arriba, calculadas otra vez con cada pareja de porteros que puede salir (el de hoy y el de más "
          "titularidades de cada equipo): mismo cálculo y mismos filtros, solo cambia el portero. Si el titular cambia, vale la "
          "columna de esa pareja; si la pareja no está, la fila se descarta. Las filas de jugadores no cambian: su cálculo no usa "
          "el portero." if today else
          "Sin portero confirmado no hay selecciones. Esto es lo que quedaría de cada fila de equipo de la sección 6 que solo "
          "bloquea el portero, con cada pareja que puede salir (los de más titularidades de cada equipo): mismo cálculo y mismos "
          "filtros. Cuando se confirme, vuelve a exportar."), "",
         _table(["Escenario", f"Portero de {home} (factor de goles en contra)", f"Portero de {away} (factor)",
                 f"Goles esperados de {home}", f"Goles esperados de {away}"],
                [[name(p), f"{p['home']['name']} ({f(p['home']['factor'], 3)})", f"{p['away']['name']} ({f(p['away']['factor'], 3)})",
                  f(p["mu_home"], 2), f(p["mu_away"], 2)] for p in scen["pairs"]]), "",
         "Celda: modelo → mezcla · cuota mínima · columna que tendría la fila con esa pareja. Cuota mínima: en CON VALOR, la más "
         "baja con la que el valor llega a su umbral; en las demás, 1 ÷ mezcla. «ninguna» = no pasaría, con el filtro que falla.", "",
         _table(["N.º", "Selección", "Cuota", *[name(p) for p in scen["pairs"]]],
                [[r["ref"], str(r["label"]).replace("|", "/"), f(r["odds"], 2), *[_scenario_cell(r["by_pair"].get(p["id"])) for p in scen["pairs"]]]
                 for r in scen["rows"]])]
    return L


def _missing_lines(absent: Optional[dict]) -> List[str]:
    if not absent:
        return []
    from sports.basketball import missing_teammate

    return missing_teammate.markdown(absent, _table, pct)


def _goalie_source(g: dict) -> str:
    if g["status"] == "sin dato":
        return SIN
    if not g.get("source"):
        return "alineación de 365Scores"
    at = pd.to_datetime(g.get("at"), utc=True, errors="coerce")
    when = "" if pd.isna(at) else f", {at.tz_convert('America/Bogota'):%d/%m %H:%M}"
    return g["source"] + (f" ({g['by']}{when})" if g.get("by") else " (sin noticia)")


def _goalie_block(goalies: dict, home: str, away: str) -> List[str]:
    from sports.hockey.goalies import CONFIRMED

    L = ["### Portero titular", ""]
    if any(g["status"] != CONFIRMED for g in goalies.values()):
        L += ["**Portero sin confirmar: no hay selecciones.** Se toma de la alineación de 365Scores o de Daily Faceoff, y solo cuenta "
              "«confirmado». Suele publicarse el mismo día: vuelve a exportar más cerca del partido.", ""]
    rows = []
    for side, name in (("home", home), ("away", away)):
        g = goalies[side]
        rows.append([name, g["name"] or SIN, g["status"], _goalie_source(g), pct(g["save_pct"]), g["shots"] if g["shots"] is not None else SIN,
                     g["starts_7d"] if g["starts_7d"] is not None else SIN,
                     g["days_since_start"] if g["days_since_start"] is not None else SIN, f(g["factor"], 3)])
    L.append(_table(["Equipo", "Titular", "Estado", "Fuente", "% de paradas", "Tiros recibidos", "Titularidades últ. 7 días",
                     "Días desde la última", "Factor de goles en contra"], rows))
    L += ["", _table(["Equipo", "Portero", "Titularidades", "% de paradas", "Tiros recibidos", "Últ. 7 días", "Días desde la última"],
                     [[name, r["name"], r["starts"], pct(r["save_pct"]), r["shots"], r["starts_7d"],
                       r["days_since_start"] if r["days_since_start"] is not None else SIN]
                      for side, name in (("home", home), ("away", away)) for r in goalies[side]["roster"]])]
    return L


def _consensus_rows(odds, home: str, away: str) -> List[dict]:
    """Líneas principales con el precio de cada proveedor y el consenso sin margen (informativo hasta la Fase 3)."""
    ref = getattr(odds, "reference", None)
    if odds is None or odds.status != "ok" or odds.by_house is None or odds.by_house.empty:
        return []
    from sports.reference_odds import KEYS, consensus

    parts = [odds.by_house] + ([ref] if ref is not None and not ref.empty else [])
    c = consensus(pd.concat(parts, ignore_index=True)[[*KEYS, "house", "fair"]])
    m = odds.markets[odds.markets["is_main"] & odds.markets["family"].isin(ODDS_MARKETS)]
    m = m[[*KEYS, "best_odds", "best_house", "fair"]].merge(c, on=KEYS, how="inner")
    m = m[m["scope"] == "game"]
    ref_key = {} if ref is None or ref.empty else {(r.family, r.side, None if _missing(r.line) else r.line): r
                                                   for r in ref.itertuples(index=False)}
    sides = {"home": home, "away": away, "over": "Más de", "under": "Menos de"}
    rows = []
    for r in m.itertuples(index=False):
        line = None if _missing(r.line) else float(r.line)
        x = ref_key.get((r.family, r.side, line))
        rows.append(dict(market=ODDS_MARKETS[r.family].format(home=home, away=away), side_text=sides.get(r.side, r.side),
                         family=r.family, side=r.side, line=line, kambi=r.fair, kambi_odds=r.best_odds,
                         ref_house=x.house if x else None, ref_odds=x.odds if x else None,
                         ref_opening=x.opening if x else None, ref_fair=x.fair if x else None,
                         consensus=r.consensus, n_providers=int(r.n_providers), providers=r.providers))
    return rows


def _consensus_block(ref: List[dict]) -> List[str]:
    L = ["### Consenso de casas (sin margen)", "",
         "Rushbet y BetPlay comparten proveedor (Kambi): son UNA opinión. bwin (Entain) llega por 365Scores. El consenso "
         "promedia proveedores. Apertura = primera cuota que vio 365Scores, sin hora.", ""]
    if all(r["n_providers"] < 2 for r in ref):
        L += ["**Solo hay un proveedor: no es una comparación independiente; confianza baja.**", ""]
    L.append(_table(["Mercado", "Lado", "Kambi", "Cuota Kambi", "bwin", "Cuota bwin", "Apertura bwin", "Consenso", "Proveedores"],
                    [[r["market"], r["side_text"] + ("" if r["line"] is None else f" {f(r['line'])}"), pct(r["kambi"]),
                      f(r["kambi_odds"], 2), pct(r["ref_fair"]), f(r["ref_odds"], 2), f(r["ref_opening"], 2),
                      pct(r["consensus"]), r["n_providers"]] for r in ref]))
    return L


def _nd(row: dict) -> int:
    """Proporciones (eFG%, % de paradas) con 3 decimales; el resto con 1."""
    v = row.get("season")
    return 3 if v is not None and abs(v) < 2 else 1


def _ci_text(ci) -> str:
    return SIN if ci is None else f"{ci[0] * 100:.0f}–{ci[1] * 100:.0f} %"


def _when(r: dict, tz: str) -> str:
    """Hora de la cuota de esa fila, en la zona del archivo (Colombia)."""
    at = pd.to_datetime(r.get("odds_at"), utc=True, errors="coerce") if r.get("odds_at") is not None else pd.NaT
    return SIN if pd.isna(at) else at.tz_convert(tz).strftime("%d/%m %H:%M")


def _sel_rows(rows: List[dict], failed: bool, tz: str = "America/Bogota") -> str:
    head = ["N.º", "Selección", "Cuota", "Casa", "Hora", "Columna", "Cálculo", "Modelo", "Intervalo 90 %", "Muestra (partidos)",
            "Mercado", "Familia: w (muestra)", "Mezcla", "Cuota mínima (valor ≥ umbral)", "Observado total (n)",
            "Observado sede (n)", "Valor", "Valor prom. simple", "Costo"] + (["Filtro que falla"] if failed else
                                                                            ["Por qué no CON VALOR"])
    opta = any("opta_settled" in r for r in rows)         # fútbol: «Resuelto con Opta» según el texto de Kambi
    if opta:
        head = head[:-1] + ["Resuelto con Opta"] + head[-1:]
    body = []
    for r in rows:
        fails = r["failed_fun"] if r["column"] is None else r["failed_value"]
        cells = [r.get("ref") or "—", r["label"], f(r["odds"], 2), r["house"], _when(r, tz), r["column"] or "ninguna",
                 r.get("calc") or SIN, pct(r["model"]), _ci_text(r.get("ci90")), _sample_text(r), pct(r["fair"]), _w_text(r),
                 pct(r["mix"]), f(r.get("min_odds_value"), 2) if r.get("family_ok") else NO_PROOF,
                 f"{pct(r.get('obs_total'))} ({r.get('n_total', 0)})",
                 f"{pct(r.get('obs_venue'))} ({r.get('n_venue', 0)})", _pp(r["value"]), _pp(r.get("value_simple")),
                 _pp(r["cost"])]
        if opta:
            cells.append(_yn(r.get("opta_settled")))
        body.append(cells + [", ".join(fails) or "—"])
    return _table(head, body)


def _candidate_rows(rows: List[dict], dv: dict, tz: str = "America/Bogota") -> str:
    """Candidatas por tramo de cuota: qué tan probable es, cuánto debe acertar y qué deja de media."""
    head = ["N.º", "Tramo", "Selección", "Cuota", "Casa", "Hora", "Probabilidad (mezcla)", "Debe acertar (1 ÷ cuota)",
            "Resultado medio por 100", "Cuota mínima (1 ÷ mezcla)", "Cálculo", "Modelo", "Intervalo 90 %", "Muestra (partidos)",
            "Mercado", "Familia: w (muestra)", "Costo", "Observado total (n)", "Observado sede (n)"]
    body = []
    for r in sorted(rows, key=lambda r: (odds_range(dv, r["odds"]) or 0, -r["value"])):
        a, b = dv["ranges"][odds_range(dv, r["odds"]) or 0]
        body.append([r.get("ref") or "—", f"{a:.2f}–{b:.2f}", r["label"], f(r["odds"], 2), r["house"], _when(r, tz), pct(r["mix"]),
                     pct(1 / r["odds"]), f"{r['value'] * 100:+.1f}", f(1 / r["mix"], 2), r.get("calc") or SIN, pct(r["model"]),
                     _ci_text(r.get("ci90")), _sample_text(r), pct(r["fair"]), _w_text(r), _pp(r["cost"]),
                     f"{pct(r.get('obs_total'))} ({r.get('n_total', 0)})", f"{pct(r.get('obs_venue'))} ({r.get('n_venue', 0)})"])
    return _table(head, body)


def _sample_text(r: dict) -> str:
    return SIN if _missing(r.get("sample")) else f"{r['sample']:g}"


NO_PROOF, PROOF = "sin prueba", "prueba superada"       # la familia frente al mercado: `core.validation.gate`


def _w_text(r: dict) -> str:
    """Familia de mercado de la fila, su peso («por defecto» = sin medir) y si la familia ha pasado la prueba frente al
    mercado (`family_ok`); sin ella ninguna de sus filas puede llevar etiqueta de valor."""
    text = mixing.Weight(r["w"], int(r.get("w_n") or 0), int(r.get("w_matches") or 0), bool(r.get("w_estimated"))).text
    text = f"{text[:-1]}; {PROOF if r.get('family_ok') else NO_PROOF})"
    return f"{r['w_family']}: {text}" if r.get("w_family") else text


def shown_tables(cfg, sels: List[dict]) -> Dict[str, List[dict]]:
    """Las filas que se imprimen, en su orden: V = CON VALOR, C = candidatas (por tramo de cuota y resultado medio) y
    F = las que fallan un solo filtro. La letra y la posición forman la referencia de la fila (V1, C2, F3…)."""
    sc = cfg.raw["selection"]
    dv = sc["diversion"]
    passing = [r for r in sels if r["column"] is not None and r.get("shown", True)]
    fun = sorted((r for r in passing if r["column"] == CANDIDATE), key=lambda r: (odds_range(dv, r["odds"]) or 0, -r["value"]))
    one = [r for r in sels if r["column"] is None and len(r["failed_fun"]) == 1 and not r.get("info_only")][:int(sc["max_failing_shown"])]
    return {"V": [r for r in passing if r["column"] == CON_VALOR], "C": fun, "F": one}


def annotate(cfg, sels: List[dict]) -> List[dict]:
    """Las mismas filas, en el mismo orden, con lo que el archivo imprime de cada una y no sale de los filtros: sus dos
    cuotas mínimas (`core.selection.min_prices`) y `ref`, el nombre corto con el que la citan las tablas y «Qué
    confirmar» (None si no se imprime). Solo añade campos; repetirlo da lo mismo."""
    out = [{**r, **min_prices(cfg, r), "ref": None} for r in sels]
    for letter, rows in shown_tables(cfg, out).items():
        for i, r in enumerate(rows, 1):
            r["ref"] = f"{letter}{i}"
    return out


def _legend(cfg, tables: Dict[str, List[dict]]) -> List[str]:
    """Qué significan las columnas que no se explican solas y, de las filas impresas, con qué se calculó cada una y por qué."""
    rows = [r for t in tables.values() for r in t]
    if not rows:
        return []
    cv = cfg.raw["selection"]["con_valor"]
    L = ["«Hora» = la de esa cuota (Colombia) · «Cálculo» = con qué se calculó «Modelo» (abajo, cuál es y por qué) · «Muestra» = "
         "partidos detrás de «Modelo» · «Familia: w (muestra)» = peso del modelo en esa familia de mercado, sin separar periodos "
         f"(«por defecto» = sin medir o con pocas selecciones), y si ha pasado la prueba frente al mercado: «{NO_PROOF}» = la "
         "familia no ha pasado la prueba frente al mercado y ninguna de sus filas puede llevar etiqueta de valor · Cuota mínima: en "
         f"CON VALOR y sección 6, la más baja con la que el valor llega a su umbral ({cv['min_value'] * 100:g} %; "
         f"{cv['min_value_main'] * 100:g} % si paga más de {cv['max_odds']:.2f} en ganador, empate, hándicap o total), sin contar otros "
         f"filtros; en una familia sin prueba ninguna cuota da etiqueta de valor y la celda dice «{NO_PROOF}»; en candidatas, "
         "1 ÷ mezcla · en candidatas, valor = «Resultado medio por 100»."]
    calcs: Dict[tuple, list] = {}                          # (qué es, por qué) -> nombres cortos que lo comparten
    for r in rows:
        if r.get("calc") and r["calc"] not in calcs.setdefault((r.get("calc_name"), r.get("calc_why")), []):
            calcs[(r.get("calc_name"), r.get("calc_why"))].append(r["calc"])
    if calcs:
        L.append("Cálculos de las filas de hoy: " + " · ".join(
            ", ".join(f"**{t}**" for t in tags) + f" = {name or SIN}" + (f" ({why})" if why else "") for (name, why), tags in calcs.items()) + ".")
    unmeasured: Dict[tuple, list] = {}
    for r in rows:
        if r.get("w_family") and not r.get("w_estimated"):
            unmeasured.setdefault((r["w_family"], int(r.get("w_n") or 0)), []).append(r["ref"])
    if unmeasured:
        L.append("Familias sin medir en las filas de hoy (w por defecto): "
                 + "; ".join(f"{fam} (n={n}): {refs_text(refs)}" for (fam, n), refs in unmeasured.items()) + ".")
    return L


def confirm_items(cfg, sels: List[dict], facts: confirm.Facts) -> List[dict]:
    """«Qué confirmar» de un partido como lista de dicts (para `datos_completos.json`): la misma del resumen."""
    return confirm.as_dicts(confirm.items(cfg, shown_tables(cfg, annotate(cfg, sels)), facts))


def selection_block(cfg, sels: List[dict], pass_title: str = "## Selecciones que PASAN",
                    fail_title: str = "### Fallan un solo filtro", weights: Optional[dict] = None,
                    facts: Optional[confirm.Facts] = None, after_confirm: Optional[List[str]] = None) -> List[str]:
    """Bloque común (fútbol, NBA, NHL): reglas de las columnas, selecciones que pasan, «Qué confirmar» (si se pasan los
    hechos del partido, `facts`), los escenarios del deporte (`after_confirm`) y las que fallan un filtro."""
    sc = cfg.raw["selection"]
    L: List[str] = []
    sels = annotate(cfg, sels)
    tables = shown_tables(cfg, sels)
    value_rows, fun_rows, one = tables["V"], tables["C"], tables["F"]
    passing = value_rows + fun_rows
    hidden = [r for r in sels if r["column"] is not None and not r.get("shown", True)]
    cv, dv = sc["con_valor"], sc["diversion"]
    tz = getattr(cfg, "timezone", "America/Bogota")
    L += [pass_title, "",
          "mezcla = w × modelo + (1 − w) × mercado sin margen · valor = mezcla × cuota − 1 · costo = 1 − mercado × cuota · "
          + sc.get("observed_text", "observado = frecuencia en la temporada contra la línea de hoy (total y en la sede "
                   "de hoy) · valor prom. simple = valor usando promedios simples de la temporada en vez del modelo."),
          f"w = peso del modelo por familia de mercado, calculado solo con selecciones liquidadas con cuota antes de este "
          f"partido; con menos de {mixing.MIN_SELECTIONS} selecciones o {mixing.MIN_MATCHES} partidos, w = {mixing.DEFAULT_W:.2f}.",
          f"CON VALOR: valor ≥ {cv['min_value'] * 100:g} %, mínimo del intervalo del 90 % mayor que el mercado, familia con la "
          f"prueba frente al mercado superada, costo ≤ {cv['max_cost'] * 100:g} %, diferencia "
          f"modelo-mercado ≤ {cv['max_diff'] * 100:g} puntos, ambos observados > 1/cuota, valor prom. simple ≥ 0, sin "
          f"MISMO SESGO, cuota {cv['min_odds']:.2f}–{cv['max_odds']:.2f} (hasta {cv['max_odds_main']:.2f} en ganador, "
          f"empate, hándicap y total con valor ≥ {cv['min_value_main'] * 100:g} %); jugadores titulares y con historial.",
          f"CANDIDATA (solo diversión, sin ventaja demostrada): cuota {ranges_text(dv)}, costo ≤ {dv['max_cost'] * 100:g} %, "
          f"diferencia ≤ {dv['max_diff'] * 100:g} puntos, sin MISMO SESGO; jugadores titulares "
          f"con {sc['player_min_minutes']:g}+ minutos esperados. Hasta {dv['max_per_range']} por tramo de cuota, las de mejor resultado medio (mezcla × cuota − 1), una por mercado y por jugador.",
          mixing.rule_text(weights), *_legend(cfg, tables), ""]
    if not sc.get("value_enabled", True):
        L += [f"**CON VALOR desactivado en {cfg.label}: {sc.get('disabled_note')}.** Solo CANDIDATA.", ""]
    elif not sc.get("player_value_enabled", True):
        L += [f"**Jugadores fuera de CON VALOR: {sc.get('player_disabled_note')}.** Solo CANDIDATA en props.", ""]
    if weights:
        L += ["Prueba histórica del modelo actual partido a partido, cada uno solo con datos anteriores, contra bwin; más lo ya "
              "liquidado por la app:", ""]
        L += [_table(["Familia", "w", "Selecciones", "Partidos", "Brier modelo", "Brier mercado"], mixing.rows_text(weights)), ""]
    L.append(f"Mercados revisados: {len(sels)}. CON VALOR: {len(value_rows) or 'ninguna'}. Candidatas: {len(fun_rows) or 'ninguna'}."
             + ("" if passing else " Ninguna selección pasa los filtros."))
    if value_rows:
        L += ["", _sel_rows(value_rows, failed=False, tz=tz)]
    if fun_rows:
        L += ["", "### Candidatas (sin ventaja: a la larga se pierde lo que dice «Resultado medio»)", "", _candidate_rows(fun_rows, dv, tz)]
    if facts is not None:
        L += ["", *confirm.lines(confirm.items(cfg, tables, facts), tables)]
    if after_confirm:
        L += ["", *after_confirm]
    if passing and getattr(cfg, "key", None) == "football":
        L += ["", "### Antecedentes por tramo de cuota (fútbol)", "",
              f"Apostar siempre lo mismo a todo lo que pagaba esa cuota ({odds_history.MATCHES} partidos desde 2010, 1X2 y 2.5 goles):", "",
              _table(odds_history.HEAD, odds_history.rows_text()), "",
              "Ningún tramo gana a precio normal. Cambia más el precio de la casa que el tramo.", "",
              _table(odds_history.COMBO_HEAD, odds_history.combo_rows()), "",
              "Combinar aumenta el premio y casi siempre la pérdida media. Reinvertir lo ganado equivale a una combinada."]
    if hidden:
        n_cv = sum(r["column"] == CON_VALOR for r in hidden)
        more = f"{len(hidden) - n_cv} CANDIDATA" + (f" y {n_cv} CON VALOR" if n_cv else "")
        L += ["", f"No mostradas por repetir idea u opinión o por haber otras mejores: {more} más en datos_completos.json (con el motivo)."]
    L += ["", f"{fail_title} (hasta {sc['max_failing_shown']})", ""]
    L.append(_sel_rows(one, failed=True, tz=tz) if one else "Ninguna.")
    return L


def _yn(x) -> str:
    return SIN if x is None else ("sí" if x else "no")


def _pp(x) -> str:
    return SIN if _missing(x) else f"{x * 100:+.1f} %"


def last_games(cfg, tg: pd.DataFrame, team_id: int, names: pd.Series, outs: List[dict], n: int = 10) -> List[dict]:
    """Últimos `n` partidos de la temporada con las métricas del equipo; marca los atípicos (no se quitan)."""
    d = cfg.raw["dossier"]
    flagged = {int(o["game_id"]) for o in outs}
    rows = []
    for r in _team_rows(cfg, tg, team_id).tail(n).to_dict("records"):
        rows.append(dict(game_id=int(r["game_id"]), date=local_day(cfg, r["start_utc"]).strftime("%d/%m"),
                         opp=str(names.get(int(r["opp_id"]), r["opp_id"])),
                         venue="Casa" if float(r.get("is_home") or 0) == 1 else "Fuera",
                         stats={c: (None if _missing(r.get(c)) else float(r[c])) for c, _ in d["team_metrics"]},
                         outlier=int(r["game_id"]) in flagged))
    return rows


def _game_cell(v, nd: int) -> str:
    """Un partido: los conteos enteros sin decimales; proporciones y medias con sus decimales."""
    if v is None:
        return SIN
    return str(int(v)) if float(v).is_integer() else f(v, nd)


def _source_rows(cfg, view, proj, price, fetched, last_data, goalies, ref) -> List[tuple]:
    until = f"hasta el {local_day(cfg, last_data):%d/%m/%Y}" if last_data is not None else SIN
    checked = next((i.get("checked_at") for i in view.get("injuries") or [] if i.get("checked_at")), None)
    rows = [("Resultados, estadísticas y jugadores", "365Scores, base propia",
             f"temporada {until} ({view['home']['name']} {proj.n_h} partidos, {view['away']['name']} {proj.n_a}); lo más reciente pesa "
             f"más (cada {proj.half_life:g} partidos el peso baja a la mitad)"),
            ("Probabilidad del modelo", "cálculo propio con esos partidos", "no usa noticias ni cuotas"),
            ("Cuotas", "Rushbet y BetPlay (mismo proveedor, Kambi)", f"{price}, {fetched}" if fetched else "sin cuotas"),
            ("Cuotas de contraste", "bwin, por 365Scores", "misma consulta" if any(r["ref_odds"] for r in ref or []) else SIN),
            ("Alineaciones, bajas y dudas", "365Scores", f"consultado a las {checked}" if checked else "sin bajas informadas")]
    if goalies:
        rows.append(("Portero titular", "; ".join(dict.fromkeys(_goalie_source(goalies[s]) for s in ("home", "away"))), "sección 4"))
    return rows + team_block.source_rows(cfg, view, proj)      # NHL: de cuándo es el valor de liga del hándicap


def _markdown(cfg, view, proj, ctx, outs, plist, props, mkts, cal, price, odds, now, last_data, names,
              include_all: bool, sels: Optional[List[dict]] = None, last: Optional[dict] = None, freshness=None,
              goalies: Optional[dict] = None, ref: Optional[List[dict]] = None, quality: Optional[Q.Quality] = None,
              matched: Optional[dict] = None, weights: Optional[dict] = None, facts: Optional[confirm.Facts] = None,
              scenarios: Optional[dict] = None, pnotes: Optional[dict] = None, periods=None, absent: Optional[dict] = None) -> str:
    d = cfg.raw["dossier"]
    pn = pnotes or {}                                   # lo que el archivo dice de los modelos de jugador (`player_bridge.notes`)
    home, away = view["home"]["name"], view["away"]["name"]
    start = (view.get("start_local") or "")[:16].replace("T", " ")
    fetched = (pd.Timestamp(odds.fetched_at).tz_convert(cfg.timezone).strftime("%d/%m %H:%M")
               if odds is not None and odds.status == "ok" else None)
    sels = sels or []
    info = [r for r in sels if r.get("info_only")]              # mitad y cuarto: se imprimen aparte, en la sección 7
    sels = [r for r in sels if not r.get("info_only")]
    last = last or {"home": [], "away": []}
    no_odds = odds is None or odds.status != "ok" or odds.markets is None or odds.markets.empty
    L = template.header(quality or Q.Quality(), not no_odds, f"{cfg.label}: {home} vs {away} · EN PRUEBA",
                        pn.get("version") or d["model_version"], sport=cfg.key)
    # 2. partido
    L += ["## 2. Partido, horarios y alineaciones", "",
          f"- Inicio: {start} (Colombia) · Sede: {view.get('venue') or SIN} · Tipo: {view.get('game_type') or SIN}",
          f"- Generado: {pd.Timestamp(now).tz_convert(cfg.timezone):%d/%m/%Y %H:%M} · Datos hasta: "
          + (f"{local_day(cfg, last_data):%d/%m/%Y}" if last_data is not None else SIN),
          f"- Cuotas: {price}" + (f" (consultadas {fetched}, Colombia)." if fetched else "."),
          f"- Alineaciones: {'oficiales, publicadas por 365Scores' if view.get('lineup') == 'oficial' else 'sin publicar en 365Scores'}; "
          "bajas y dudas en la sección 4.",
          f"- Descanso: back-to-back local {_yn(proj.b2b_h)}, visitante {_yn(proj.b2b_a)}"
          + ("" if "b2b" in proj.features else " (informativo: este modelo no lo usa)") + ".",
          "- Viajes y husos horarios: " + SIN + " (tabla de sedes pendiente).", "",
          *template.sources(_source_rows(cfg, view, proj, price, fetched, last_data, goalies, ref) + pn.get("sources", []), cfg.key)]
    # 3. alertas
    from sports.freshness import banner

    L += ["## 3. Alertas", ""] + ([f"- {banner(freshness)}"] if freshness and freshness.get("stale") else []) + [
          "- EN PRUEBA: el método no se ha medido contra la casa (se necesitan 200 partidos con cuota y resultado, "
          "por versión del modelo).",
          "- Nunca se apuesta automáticamente. Las cuotas guardadas no son «cuota de cierre» salvo que se indique."]
    L += pn.get("alerts", [])
    if proj.status != "ok":
        L.append(f"- **Muestra insuficiente:** {home} n = {proj.n_h}, {away} n = {proj.n_a} (mínimo {proj.min_prior}). "
                 "No se calculan probabilidades del modelo.")
    for side, name in (("home", home), ("away", away)):
        for r in ctx[side]:
            if r["alert"]:
                L.append(f"- {name}: {r['label']} con {r['alert']} (aviso; no cambia la probabilidad).")
    if outs:
        L.append(f"- Atípicos marcados: {len(outs)} partido(s) con margen extremo (sección 8). Cada atípico sigue "
                 "dentro de los promedios.")
    if not include_all:
        L.append("- Recortado para no pasar de 66 KB: el detalle completo está en datos_completos.json.")
    L += ["", *template.names_lines((matched or {}).values())]
    # 4. bajas
    L += ["", "## 4. Bajas (API, con hora de consulta)", "",
          "«Doubtful» (duda) no cuenta como ausencia en el modelo.", "", absences.note(cfg.key), ""]
    inj = view.get("injuries") or []
    L.append(_table(["Equipo", "Jugador", "Estado", "Motivo", "Consultado"],
                    [[i.get("team") or SIN, i.get("player") or SIN, i.get("status") or SIN, i.get("reason") or SIN,
                      i.get("checked_at") or SIN] for i in inj]) if inj else "La API no informa bajas ni dudas.")
    if goalies:
        L += ["", *_goalie_block(goalies, home, away)]
    if ref:
        L += ["", *_consensus_block(ref)]
    # 5-6. selecciones
    L += ["", *selection_block(cfg, sels, "## 5. Selecciones que PASAN", "## 6. Fallan un solo filtro", weights, facts,
                               after_confirm=_goalie_scenario_lines(scenarios, home, away) + _missing_lines(absent))]
    # 7. comparación
    L += ["", "## 7. Comparación de equipos", ""]
    if proj.status == "ok":
        ml = market_prob(proj, "moneyline", "game", "home", None)
        ci = market_interval(proj, "moneyline", "game", "home", None)
        unit = "puntos" if proj.dist == "normal" else "goles"
        L.append(f"- Modelo: gana {home} {pct(ml)} con prórroga{' y penaltis' if cfg.key == 'nhl' else ''} "
                 f"(IC 90 % aprox. {_ci_text(ci)}; n = {proj.n_h} y {proj.n_a} partidos). Esperado en tiempo "
                 f"reglamentario: {home} {f(proj.mu_h)} – {away} {f(proj.mu_a)} {unit}.")
        mk = [r for r in mkts if r["family"] == "moneyline" and r["side"] == "home"]
        if mk and mk[0]["fair"] is not None:
            L.append(f"- Mercado sin margen: {home} {pct(mk[0]['fair'])} · mezcla {pct(mk[0]['mix'])}.")
        L.append(f"- Método: (n × promedio del equipo + k × promedio de la liga) / (n + k), k = {proj.k:g}, recencia "
                 f"de vida media {proj.half_life:g} partidos"
                 + (f", corrección de empates a 60 min × {proj.tie_ratio:.2f}" if "tie" in proj.features else "")
                 + ". Solo temporada actual. Detalle en datos_completos.json.")
        L.append("")
    L += team_block.lines(cfg, view, proj)                     # NHL: nota del hándicap y conteos esperados (información)
    hr, ar = {r["metric"]: r for r in ctx["home"]}, {r["metric"]: r for r in ctx["away"]}
    cells = lambda r, k: SIN if r is None or r[k] is None else f"{f(r[k], _nd(r))} (n={r['n_' + k[4:]] if k.startswith('last') else r['n_season']})"  # noqa: E731
    rows = []
    for col, label in d["team_metrics"]:
        a, b = hr.get(col), ar.get(col)
        alert = "; ".join(x for x in ((a or {}).get("alert") and f"{home}: {a['alert']}",
                                      (b or {}).get("alert") and f"{away}: {b['alert']}") if x)
        rows.append([label, cells(a, "last5"), cells(a, "last10"), cells(a, "season"), cells(b, "last5"),
                     cells(b, "last10"), cells(b, "season"), alert or "—"])
    L.append(_table(["Métrica", f"{home} últ. 5", f"{home} últ. 10", f"{home} temporada", f"{away} últ. 5",
                     f"{away} últ. 10", f"{away} temporada", "Alerta"], rows))
    L += _period_block(cfg, periods, info, home, away)
    # 8. últimos 10
    L += ["", "## 8. Últimos 10 partidos", "",
          "Atípico = margen extremo; se marca y sigue dentro de los promedios.", ""]
    for side, name in (("home", home), ("away", away)):
        nd = {r["metric"]: _nd(r) for r in ctx[side]}
        L += [f"### {name}", ""]
        L.append(_table(["Fecha", "Rival", "Sede"] + [lab for _, lab in d["team_metrics"]] + ["Atípico"],
                        [[g["date"], g["opp"], g["venue"]]
                         + [_game_cell(g["stats"][c], nd.get(c, 1)) for c, _ in d["team_metrics"]]
                         + ["sí" if g["outlier"] else "—"] for g in last[side]])
                 if last[side] else "Sin partidos de la temporada.")
        L.append("")
    # 9. jugadores
    L += ["## 9. Jugadores", "",
          f"Minutos esperados = media de los últimos 5 partidos jugados. Producción por minuto de los últimos 15, "
          f"contraída hacia su temporada, y la temporada hacia su posición o rol (los jugadores de ambos equipos), "
          f"con k minutos por estadística elegido con la primera mitad de la temporada ("
          + ", ".join(f"{labels_k}: {_player_k(d, c):g}" for c, labels_k in d["player_stats"]) + "). "
          "«Anotará» oculto hasta aprobar su calibración. Si cambió de rol o volvió "
          "de una ausencia, solo se usan los partidos desde ese cambio.", ""] + pn.get("method", [])
    stat_cols = [c for c, _ in d["player_stats"]]
    labels = dict((c, lab) for c, lab in d["player_stats"])
    rows = []
    for p in plist:
        cells_p = [p["team"], p["name"], p["mark"] or "—", f"{f(p['exp_minutes'])} (n={p.get('minutes_n', p['n_5'])})"]
        for c in stat_cols:
            s = p["stats"].get(c)
            cells_p.append(SIN if s is None else
                           f"{f(s.get('proj'))} · {f(s.get('last5'))}/{f(s.get('last10'))}/{f(s.get('season'))}"
                           + (f" ({s['deduced']} «0 deducido»)" if s.get("deduced") else ""))
        rows.append(cells_p + [p.get("model_name") or SIN])
    L.append(_table(["Equipo", "Jugador", "Marca", "Min. esperados"] + [f"{labels[c]}: proy · Últimos 5/Últimos 10/Temporada"
                                                                          for c in stat_cols] + ["Modelo usado"], rows)
             if rows else "Sin datos de jugadores (descarga los partidos de ambos equipos).")
    L += ["", "### Líneas de jugador de hoy", "",
          "«Más de» = umbral (en «anotará» o «al menos N» de Kambi, línea N = más de N − 0,5). "
          "Aciertos contados contra la línea de hoy (no contra la línea de cada partido). «Min. similares» = partidos "
          f"con minutos a ±{d['player_minutes_window']:g} de los esperados hoy.", ""]
    L.append(_table(["Equipo", "Jugador", "Mercado", "Línea hoy", "Proyección", "Modelo más de (IC 90 %)", "n",
                     "Mercado sin margen", "Cuota", "Últimos 15", "Temporada", "Min. similares", "Modelo usado"],
                    [[r["team"], r["name"], prop_label(cfg, r["family"]), f(r["line"]), f(r["proj"]),
                      (r["discarded"] or "muestra insuficiente") if r["model"] is None else f"{pct(r['model'])} ({_ci_text(r['ci90'])})",
                      r["n"], pct(r["fair"]), f(r["best_odds"], 2),
                      f"{r['hits15']} de {r['n15']}" if r["hits15"] is not None else SIN,
                      f"{r['hits_season']} de {r['n_season_lines']}" if r["hits_season"] is not None else SIN,
                      f"{r['hits_similar']} de {r['n_similar']}" if r["hits_similar"] is not None else SIN,
                      r.get("model_name") or SIN]
                     for r in props]) if props else "Sin líneas de jugador de Kambi para este partido.")
    # 10. árbitro y calibración
    L += ["", "## 10. Árbitro y calibración", "",
          f"- Árbitro: {SIN} (la API de 365scores no lo trae en los datos que usa la app para {cfg.label}).", "",
          "### Calibración del método (segunda mitad de la temporada; parámetros elegidos con la primera)", ""]
    if cal.get("n"):
        L.append(f"n = {cal['n']} partidos · Brier {f(cal['brier'], 4)} · favoritos ≥70 %: {cal['fav70_n']} partidos, "
                 f"probabilidad media {pct(cal.get('fav70_prob'))}, ganaron {pct(cal.get('fav70_hit'))}.")
        L += ["", "Probabilidad del local (ganador):", "",
              _table(["Tramo", "n", "Esperado", "Observado"],
                     [[b["tramo"], b["n"], pct(b["esperado"]), pct(b["observado"])] for b in cal["bins"]])]
        if cal.get("tie_pred") is not None:
            L += ["", f"Empates a 60 min: previstos {pct(cal['tie_pred'])}, reales {pct(cal['tie_obs'])} (n = {cal['n']})."]
        L.append("\nMenos de 200 partidos con cuota: calibración contra el mercado pendiente.")
    else:
        L.append("muestra insuficiente")
    L += ["", "_Todo lo demás (todas las cuotas por casa, metodología, proyección completa) está en "
              "`datos_completos.json`._"]
    return "\n".join(L).rstrip() + "\n"


def to_json(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=1, default=str)
