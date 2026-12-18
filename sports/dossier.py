"""Dossier NBA/NHL para la IA: resumen en Markdown (≤ 60 KB) y detalle en `datos_completos.json`.

Reglas: toda métrica lleva su n; un dato faltante se escribe «sin dato» (nunca 0); los atípicos se marcan y siguen en
los promedios; cada mercado dice si incluye prórroga; sin IA dentro de la app (mismos datos, mismo resultado).
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
from scipy.stats import norm, poisson

from analysis.odds import normalize_player
from sports.compare import season_games, walk_simple
from sports.service import ODDS_MARKETS, _scope_text
from sports.simple_model import market_interval, market_prob, project

SIN = "sin dato"
SPORT_NOUN = {"nba": "baloncesto (NBA)", "nhl": "hockey (NHL)"}
SPORT_RULE = {
    "nba": "Revisa el reporte oficial de lesiones, titulares, restricción de minutos y descanso. Si una estrella está "
           "en duda, espera.",
    "nhl": "Confirma el portero titular de ambos equipos y las líneas. Si un portero no está confirmado, el veredicto "
           "es ESPERAR ALINEACIÓN.",
}
SPORT_NEWS = {
    "nba": "a) Reporte oficial de lesiones (out, doubtful, questionable) y restricciones de minutos.\n"
           "b) Titulares probables: compara al menos 3 medios.\n"
           "c) Descanso: back-to-back, viajes, partidos seguidos.\n"
           "d) Declaraciones del entrenador y rotación.",
    "nhl": "a) Portero titular confirmado de ambos equipos.\n"
           "b) Líneas y unidades de superioridad: compara al menos 3 medios.\n"
           "c) Bajas, dudas y regresos de lesión.\n"
           "d) Descanso: back-to-back y viajes.",
}
PROMPT = """Actúa como analista de apuestas de {noun}, escéptico y prudente. Apuesto
poco y por diversión. Prefiero "no apostar" a una selección forzada.

FUENTES
- Cuotas, probabilidades y estadísticas: SOLO las del documento.
- Noticias: búscalas en la web. Nunca inventes datos, cuotas ni fuentes.

PASO 1. NOTICIAS (antes de mirar las cuotas)
Toma equipos, liga y fecha del documento. Prioridad a las últimas 24 horas:
{news}
Orden de confianza: web oficial de la liga o del equipo > prensa deportiva
nacional > prensa local > agregadores. No uses pronósticos como evidencia.
Entrega una tabla: noticia | fuente y fecha | confirmada, probable o
contradictoria | qué dato del documento cambia | mercados afectados.
Si algo no aparece, escribe "no encontrado".
{rule}

PASO 2. REVISA EL DOCUMENTO
- Señala bajas, dudas o titulares que las noticias contradigan.
- Cada probabilidad trae su n y su intervalo; con "muestra insuficiente", no la uses.
- Cada mercado dice si incluye prórroga. No mezcles mercados con y sin prórroga.
- Si la cuota no es "cuota de cierre", es la última guardada: revisa la actual.

PASO 3. EVALÚA
1. Mezcla = (prob. modelo + prob. mercado sin margen) / 2.
2. Valor = mezcla × cuota − 1. Exige +3% o más.
3. Si modelo y mercado difieren más de 15 puntos, la confianza máxima es
   BAJA y debes explicar qué puede saber el mercado.
4. Las noticias sirven para descartar o bajar la confianza. No inventes un
   ajuste numérico ni subas una probabilidad por una noticia.
5. Jugadores: solo si es titular confirmado. Usa los minutos esperados y los
   aciertos contra la línea de hoy. Si hay duda, descarta.
6. Las alertas de "cambio de tendencia" son avisos: no cambian la probabilidad.

RANGO
Cuota de 1.30 a 2.35. No rellenes para llegar a una cuota objetivo.

ENTREGA
1. Veredicto en una línea: APOSTAR, ESPERAR ALINEACIÓN o NO APOSTAR.
2. Tabla de noticias.
3. Máximo 3 selecciones: selección | cuota | casa | modelo | mercado |
   mezcla | valor | confianza.
4. Favorita: 2 o 3 razones, riesgo principal, cuota mínima aceptable y qué
   noticia la anularía.
5. Descartadas tentadoras, una línea cada una.
6. Línea final: PARA COMBINAR: partido | selección | cuota | mezcla |
   confianza. Solo UNA por partido, o "ninguna".
No propongas montos."""


def sport_prompt(cfg) -> str:
    return PROMPT.format(noun=SPORT_NOUN.get(cfg.key, cfg.label), news=SPORT_NEWS.get(cfg.key, ""),
                         rule=SPORT_RULE.get(cfg.key, ""))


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
    return [dict(team_id=int(team_id), game_id=int(r.game_id), date=pd.Timestamp(r.start_utc).strftime("%d/%m"),
                 opp=str(names.get(int(r.opp_id), r.opp_id)), margin=float(r.margin), z=float(zz))
            for r, zz in zip(t.itertuples(index=False), z) if abs(zz) >= k]


# ----------------------------------------------------------------------------- jugadores

def fill_omitted_zeros(cfg, pg: pd.DataFrame) -> pd.DataFrame:
    """Estadísticas que la API omite cuando valen 0 (verificado contra totales de equipo, ver TOML): 0 si el jugador
    jugó. Puntos = goles + asistencias. El resto de nulos sigue nulo («sin dato»)."""
    d = cfg.raw["dossier"]
    p = pg.copy()
    played = pd.to_numeric(p[d["minutes_col"]], errors="coerce") > 0
    if "is_goalie" in p.columns:
        played &= pd.to_numeric(p["is_goalie"], errors="coerce").fillna(0) != 1     # porteros: no se rellenan
    for col in d.get("zero_omitted", []):
        if col in p.columns:
            p.loc[played & p[col].isna(), col] = 0.0
    parts = d.get("points_from")
    if parts and all(c in p.columns for c in parts) and "points" in p.columns:
        ok = played & p[parts].notna().all(axis=1)
        p.loc[ok, "points"] = p.loc[ok, parts].sum(axis=1)
    return p


def _player_frame(cfg, pg: pd.DataFrame, tg: pd.DataFrame, team_id: int) -> pd.DataFrame:
    d = cfg.raw["dossier"]
    t = _team_rows(cfg, tg, team_id)
    p = fill_omitted_zeros(cfg, pg[(pg["team_id"].astype(int) == int(team_id)) & pg["game_id"].isin(t["game_id"])])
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
            kmin = float(d["player_k_minutes"])
            # temporada contraída hacia su posición (o rol), y los últimos 15 contraídos hacia esa temporada
            group = g[group_col].mode().iloc[0] if g[group_col].notna().any() else None
            prate = pos_rate.get(col, {}).get(group, rs / ms if ms > 0 else 0.0)
            season_rate = (rs + kmin * prate) / (ms + kmin)
            rate = (r15 + kmin * season_rate) / (m15 + kmin)
            row["stats"][col] = dict(label=label, proj=rate * exp_min, n=int(ok15.sum()), last5=_mean(l5[col]),
                                     last10=_mean(use.tail(10)[col]), season=_mean(s_all),
                                     sd=float(s_all.std(ddof=1)) if s_all.notna().sum() >= 5 else None,
                                     count15=r15)
        out.append(row)
    return sorted(out, key=lambda r: -r["exp_minutes"])


def _mean(s) -> Optional[float]:
    s = pd.to_numeric(s, errors="coerce").dropna()
    return float(s.mean()) if len(s) else None


def player_props(cfg, odds, plist: List[dict], pg: pd.DataFrame, tg: pd.DataFrame) -> List[dict]:
    """Línea de hoy (Kambi) por jugador y mercado, probabilidad del modelo con IC, y aciertos contra ESA línea."""
    d = cfg.raw["dossier"]
    if odds is None or odds.status != "ok" or odds.markets is None or odds.markets.empty:
        return []
    m = odds.markets[odds.markets["family"].isin(d["prop_stats"])]
    by_name = {normalize_player(p["name"]): p for p in plist}
    out = []
    for (fam, part), g in m.groupby(["family", "participant"], sort=False):
        p = by_name.get(normalize_player(str(part)))
        if p is None:
            continue
        cols = d["prop_stats"][fam]
        stats = [p["stats"].get(c) for c in cols]
        if any(s is None or s.get("proj") is None for s in stats):
            proj, n = None, min((s or {}).get("n", 0) for s in stats)
        else:
            proj, n = sum(s["proj"] for s in stats), min(s["n"] for s in stats)
        main = g[g["is_main"]] if g["is_main"].any() else g
        main = main.assign(thr=[_threshold(ln, sd) for ln, sd in zip(main["line"], main["side"])])
        sel = main[main["side"].isin(["over", "yes"])]
        if sel.empty:
            continue
        idx = (sel["thr"] - (proj or 0)).abs().idxmin() if proj is not None else sel.index[0]
        line, kambi_line = float(sel.loc[idx, "thr"]), sel.loc[idx, "line"]
        over = sel[sel["thr"] == line]
        prob = ci = None
        if proj is not None:
            if fam in d["normal_props"]:
                sd = max(math.sqrt(sum((s.get("sd") or 0) ** 2 for s in stats)), 1.0)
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
        out.append(dict(team=p["team"], name=p["name"], family=fam, line=line,
                        kambi_line=None if _missing(kambi_line) else float(kambi_line), proj=proj, n=n, model=prob, ci90=ci,
                        fair=float(over["fair"].iloc[0]) if len(over) and not _missing(over["fair"].iloc[0]) else None,
                        best_odds=float(over["best_odds"].iloc[0]) if len(over) else None,
                        best_house=over["best_house"].iloc[0] if len(over) else None, **hits))
    return out


def _hits(cfg, pg: pd.DataFrame, p: dict, cols: List[str], line: float, tg: pd.DataFrame) -> dict:
    """Aciertos contra la línea de hoy en partidos de la temporada actual (sin pretemporada)."""
    d = cfg.raw["dossier"]
    season = season_games(cfg, tg)["game_id"]
    g = fill_omitted_zeros(cfg, pg[(pg["player_id"].astype(int) == p["player_id"]) & pg["game_id"].isin(season)])
    g["start_utc"] = pd.to_datetime(g["start_utc"])
    g = g.sort_values("start_utc")
    g["min"] = pd.to_numeric(g[d["minutes_col"]], errors="coerce") / 60.0
    if any(c not in g.columns for c in cols):
        return dict(hits15=None, n15=0, hits_season=None, n_season_lines=0, hits_similar=None, n_similar=0)
    val = g[cols].apply(pd.to_numeric, errors="coerce").sum(axis=1, min_count=len(cols))
    ok = val.notna()
    v, mn = val[ok], g.loc[ok, "min"]
    w = float(d["player_minutes_window"])
    sim = (mn - p["exp_minutes"]).abs() <= w
    return dict(hits15=int((v.tail(15) > line).sum()), n15=int(len(v.tail(15))), hits_season=int((v > line).sum()),
                n_season_lines=int(len(v)), hits_similar=int((v[sim] > line).sum()), n_similar=int(sim.sum()))


def _threshold(line: Optional[float], side: str) -> float:
    """Umbral «más de». En mercados sí/no de Kambi la línea entera significa «al menos»: 1 → más de 0,5."""
    if line is None or _missing(line):
        return 0.5
    return float(line) - 0.5 if side == "yes" and float(line).is_integer() else float(line)


# ----------------------------------------------------------------------------- mercados

def market_rows(cfg, proj, odds, home: str, away: str) -> List[dict]:
    """Líneas principales de equipo: modelo (IC 90 %, n), mercado sin margen, mezcla, mejor cuota, valor."""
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
        fair = None if _missing(r.fair) else float(r.fair)
        mix = (model + fair) / 2 if model is not None and fair is not None else None
        rows.append(dict(family=r.family, market=ODDS_MARKETS[r.family].format(home=home, away=away), scope=r.scope,
                         scope_text=_scope_text(r.scope, r.includes_ot, r.includes_so), side=r.side,
                         side_text=sides.get(r.side, r.side), line=line, model=model, ci90=ci,
                         n=min(proj.n_h, proj.n_a), fair=fair, mix=mix, best_odds=float(r.best_odds),
                         best_house=r.best_house, value=(mix * float(r.best_odds) - 1) if mix is not None else None))
    order = {"game": 0, "regulation": 1}
    return sorted(rows, key=lambda x: (order.get(x["scope"], 2), x["scope"], list(ODDS_MARKETS).index(x["family"])))


def calibration(cfg, tg: pd.DataFrame, half_life: float, k: float) -> dict:
    """Calibración del método simple en la temporada (cada partido con datos anteriores a su día)."""
    wf = walk_simple(cfg, tg, half_life, k)
    if wf.empty:
        return {"n": 0}
    p, y = wf["p_home"].to_numpy(float), wf["y"].to_numpy(float)
    fav_p, fav_won = np.maximum(p, 1 - p), np.where(p >= 0.5, y, 1 - y)
    sel = fav_p >= 0.70
    return {"n": int(len(wf)), "brier": float(((p - y) ** 2).mean()),
            "fav70_n": int(sel.sum()), "fav70_prob": float(fav_p[sel].mean()) if sel.any() else None,
            "fav70_hit": float(fav_won[sel].mean()) if sel.any() else None, "walk": wf}


# ----------------------------------------------------------------------------- armado

def build_dossier(cfg, view: dict, tg: pd.DataFrame, pg: pd.DataFrame, odds, now: Optional[datetime] = None,
                  names: Optional[pd.Series] = None) -> dict:
    """{"md": resumen, "json": detalle, "filenames": {"md", "json"}}."""
    d = cfg.raw["dossier"]
    now = now or datetime.now(timezone.utc)
    names = names if names is not None else pd.Series(dtype=object)
    home, away = view["home"]["name"], view["away"]["name"]
    h, a = int(view["home"]["id"]), int(view["away"]["id"])
    hl, k = float(d["half_life_games"]), float(d["k"])
    cal = calibration(cfg, tg, hl, k)
    proj = project(cfg, tg, h, a, view["start_utc"], hl, k, walk=cal.get("walk"))
    ctx = {"home": team_context(cfg, tg, h), "away": team_context(cfg, tg, a)}
    outs = outliers(cfg, tg, h, names) + outliers(cfg, tg, a, names)
    plist = players(cfg, pg, tg, h, home) + players(cfg, pg, tg, a, away)
    props = player_props(cfg, odds, plist, pg, tg)
    mkts = market_rows(cfg, proj, odds, home, away)
    from sports.odds_store import price_label

    window = float(cfg.odds.get("closing_window_minutes", 15))
    price = price_label(odds.fetched_at if odds is not None and odds.status == "ok" else None, view["start_utc"], window)
    ts = pd.Timestamp(view["start_utc"])
    date = (ts if ts.tzinfo else ts.tz_localize("UTC")).tz_convert(cfg.timezone)
    base = re.sub(r"[^0-9A-Za-z]+", "_", f"dossier_{cfg.key}_{date:%Y-%m-%d}_{home}_vs_{away}").strip("_")
    games = season_games(cfg, tg)
    last_data = games["start_utc"].max() if len(games) else None
    md = _markdown(cfg, view, proj, ctx, outs, plist, props, mkts, cal, price, odds, now, last_data, names, include_all=True)
    if len(md.encode("utf-8")) > int(d["max_bytes"]):
        md = _markdown(cfg, view, proj, ctx, outs, plist[:16], props[:30], mkts, cal, price, odds, now, last_data, names,
                       include_all=False)
    payload = {
        "meta": {"sport": cfg.key, "game_id": view.get("game_id"), "home": home, "away": away,
                 "start_utc": _clean(view["start_utc"]), "generated_utc": _clean(now), "price_label": price,
                 "method": {"half_life_games": hl, "k": k, "k_status": "sin validar", "distribution": proj.dist}},
        "projection": {k2: _clean(v) for k2, v in proj.__dict__.items()},
        "markets": [{k2: _clean(v) for k2, v in r.items()} for r in mkts],
        "team_context": ctx, "outliers": outs,
        "players": [{**{k2: _clean(v) for k2, v in p.items() if k2 != "stats"},
                     "n": p["n_15"], "stats": {s: ({k3: _clean(v3) for k3, v3 in v.items()} if v else None)
                                               for s, v in p["stats"].items()}} for p in plist],
        "props": [{k2: _clean(v) for k2, v in r.items()} for r in props],
        "calibration": {k2: _clean(v) for k2, v in cal.items() if k2 != "walk"},
        "odds_by_house": ([] if odds is None or odds.status != "ok" else
                          [{k2: _clean(v) for k2, v in r.items()} for r in odds.by_house.to_dict("records")]),
        "injuries": view.get("injuries", []),
    }
    return {"md": md, "json": payload, "filenames": {"md": base + ".md", "json": "datos_completos.json"}}


def _nd(row: dict) -> int:
    """Proporciones (eFG%, % de paradas) con 3 decimales; el resto con 1."""
    v = row.get("season")
    return 3 if v is not None and abs(v) < 2 else 1


def _ci_text(ci) -> str:
    return SIN if ci is None else f"{ci[0] * 100:.0f}–{ci[1] * 100:.0f} %"


def _markdown(cfg, view, proj, ctx, outs, plist, props, mkts, cal, price, odds, now, last_data, names,
              include_all: bool) -> str:
    d = cfg.raw["dossier"]
    home, away = view["home"]["name"], view["away"]["name"]
    start = (view.get("start_local") or "")[:16].replace("T", " ")
    fetched = (pd.Timestamp(odds.fetched_at).tz_convert(cfg.timezone).strftime("%d/%m %H:%M")
               if odds is not None and odds.status == "ok" else None)
    L = [f"# {cfg.label}: {home} vs {away}", "",
         f"Inicio: {start} (Colombia) · Sede: {view.get('venue') or SIN} · Tipo: {view.get('game_type') or SIN} · "
         f"Generado: {pd.Timestamp(now).tz_convert(cfg.timezone):%d/%m/%Y %H:%M} · Datos hasta: "
         + (f"{pd.Timestamp(last_data):%d/%m/%Y}" if last_data is not None else SIN), "",
         "## Prompt sugerido", "", "> " + sport_prompt(cfg).replace("\n", "\n> "), "",
         "## Índice", "", "1. Resumen ejecutivo · 2. Partido y ajustes · 3. Bajas y dudas · 4. Cuotas y valor · "
         "5. Contexto de equipos · 6. Atípicos · 7. Jugadores · 8. Metodología · 9. Calibración · 10. Advertencias", ""]
    # 1. resumen
    L += ["## 1. Resumen ejecutivo", ""]
    if proj.status != "ok":
        L.append(f"**Muestra insuficiente:** {home} n = {proj.n_h}, {away} n = {proj.n_a} (mínimo {proj.min_prior}). "
                 "No se calculan probabilidades del modelo.")
    else:
        ml = market_prob(proj, "moneyline", "game", "home", None)
        ci = market_interval(proj, "moneyline", "game", "home", None)
        unit = "puntos" if proj.dist == "normal" else "goles"
        L.append(f"- Ganador con prórroga{' y penaltis' if cfg.key == 'nhl' else ''}: {home} {pct(ml)} "
                 f"(IC 90 % aprox. {_ci_text(ci)}; n = {proj.n_h} y {proj.n_a} partidos).")
        L.append(f"- Esperado (tiempo reglamentario): {home} {f(proj.mu_h)} – {away} {f(proj.mu_a)} {unit}.")
        mk = [r for r in mkts if r["family"] == "moneyline" and r["side"] == "home"]
        if mk and mk[0]["fair"] is not None:
            L.append(f"- Mercado sin margen: {home} {pct(mk[0]['fair'])} · mezcla {pct(mk[0]['mix'])}.")
    L.append(f"- Cuotas: {price}" + (f" ({fetched}, Colombia)." if fetched else "."))
    L += ["", "## 2. Partido y ajustes", "",
          f"- Sede: {view.get('venue') or SIN}. Viajes y husos horarios: {SIN} (tabla de sedes pendiente).",
          "- Descanso: ver «Contexto» (back-to-back solo si el calendario descargado cubre la ventana).", "",
          "## 3. Bajas y dudas (API, con hora de consulta)", "",
          "«Doubtful» (duda) no cuenta como ausencia en el modelo; el modelo no ajusta por bajas.", ""]
    inj = view.get("injuries") or []
    L.append(_table(["Equipo", "Jugador", "Estado", "Motivo", "Consultado"],
                    [[i.get("team") or SIN, i.get("player") or SIN, i.get("status") or SIN, i.get("reason") or SIN,
                      i.get("checked_at") or SIN] for i in inj]) if inj else "La API no informa bajas ni dudas.")
    # 4. cuotas
    L += ["", "## 4. Cuotas y valor", "",
          f"Rushbet y BetPlay = una referencia (mismo proveedor). {price[:1].upper() + price[1:]}"
          + (f" ({fetched})" if fetched else "") + ". Modelo con IC 90 % aprox. y n = partidos del equipo con menos datos. "
          "«sin modelo» = el método no cubre ese mercado (mitades, cuartos, períodos).", ""]
    L.append(_table(["Mercado", "Alcance", "Lado", "Línea", "Modelo (IC 90 %)", "n", "Mercado sin margen", "Mezcla",
                     "Mejor cuota", "Casa", "Valor"],
                    [[r["market"], r["scope_text"], r["side_text"], f(r["line"]) if r["line"] is not None else "—",
                      "sin modelo" if r["model"] is None else f"{pct(r['model'])} ({_ci_text(r['ci90'])})",
                      "—" if r["model"] is None else r["n"],
                      pct(r["fair"]), pct(r["mix"]), f(r["best_odds"], 2), r["best_house"],
                      SIN if r["value"] is None else f"{r['value'] * 100:+.1f} %"] for r in mkts])
          if mkts else "Sin cuotas para este partido.")
    # 5. contexto
    L += ["", "## 5. Contexto de equipos (últimos 5, últimos 10, temporada)", "",
          "Las alertas de «cambio de tendencia» son avisos: no cambian la probabilidad.", ""]
    for side, name in (("home", home), ("away", away)):
        L += [f"### {name}", "", _table(["Métrica", "Últimos 5", "Últimos 10", "Temporada", "Alerta"],
              [[r["label"], f"{f(r['last5'], _nd(r))} (n={r['n_5']})", f"{f(r['last10'], _nd(r))} (n={r['n_10']})",
                f"{f(r['season'], _nd(r))} (n={r['n_season']})", r["alert"] or "—"] for r in ctx[side]]), ""]
    # 6. atípicos
    L += ["## 6. Atípicos (marcados, no eliminados)", ""]
    L.append(_table(["Equipo", "Fecha", "Rival", "Margen", "Desviaciones"],
                    [[home if o["team_id"] == int(view["home"]["id"]) else away, o["date"], o["opp"], f(o["margin"]),
                      f(o["z"])] for o in outs]) + "\n\nCada atípico sigue dentro de los promedios."
             if outs else "Ninguno. (Si hubiera, se marcan y el partido sigue dentro de los promedios.)")
    # 7. jugadores
    L += ["", "## 7. Jugadores", "",
          f"Minutos esperados = media de los últimos 5 partidos jugados. Producción por minuto de los últimos 15, "
          f"contraída hacia su temporada, y la temporada hacia su posición o rol (los jugadores de ambos equipos), "
          f"con {d['player_k_minutes']:g} minutos (sin validar). Si cambió de rol o volvió "
          "de una ausencia, solo se usan los partidos desde ese cambio.", ""]
    stat_cols = [c for c, _ in d["player_stats"]]
    labels = dict((c, lab) for c, lab in d["player_stats"])
    rows = []
    for p in plist:
        cells = [p["team"], p["name"], p["mark"] or "—", f"{f(p['exp_minutes'])} (n={p['n_5']})"]
        for c in stat_cols:
            s = p["stats"].get(c)
            cells.append(SIN if s is None else
                         f"{f(s.get('proj'))} · {f(s.get('last5'))}/{f(s.get('last10'))}/{f(s.get('season'))}")
        rows.append(cells)
    L.append(_table(["Equipo", "Jugador", "Marca", "Min. esperados"] + [f"{labels[c]}: proy · Últimos 5/Últimos 10/Temporada"
                                                                          for c in stat_cols], rows)
             if rows else "Sin datos de jugadores (descarga los partidos de ambos equipos).")
    L += ["", "### Líneas de jugador de hoy", "",
          "«Más de» = umbral (en «anotará» o «al menos N» de Kambi, línea N = más de N − 0,5). "
          "Aciertos contados contra la línea de hoy (no contra la línea de cada partido). «Min. similares» = partidos "
          f"con minutos a ±{d['player_minutes_window']:g} de los esperados hoy.", ""]
    L.append(_table(["Equipo", "Jugador", "Mercado", "Línea hoy", "Proyección", "Modelo más de (IC 90 %)", "n",
                     "Mercado sin margen", "Cuota", "Últimos 15", "Temporada", "Min. similares"],
                    [[r["team"], r["name"], r["family"], f(r["line"]), f(r["proj"]),
                      "muestra insuficiente" if r["model"] is None else f"{pct(r['model'])} ({_ci_text(r['ci90'])})",
                      r["n"], pct(r["fair"]), f(r["best_odds"], 2),
                      f"{r['hits15']} de {r['n15']}" if r["hits15"] is not None else SIN,
                      f"{r['hits_season']} de {r['n_season_lines']}" if r["hits_season"] is not None else SIN,
                      f"{r['hits_similar']} de {r['n_similar']}" if r["hits_similar"] is not None else SIN]
                     for r in props]) if props else "Sin líneas de jugador de Kambi para este partido.")
    # 8-10
    unit = "normal sobre margen y total reglamentarios" if proj.dist == "normal" else "Poisson por equipo (60 minutos)"
    L += ["", "## 8. Metodología y supuestos", "",
          f"- Método simple (elegido en la comparación del paso 2): estimado = (n × promedio del equipo + k × promedio de "
          f"la liga) / (n + k), con k = {proj.k:g} (sin validar) y recencia de vida media {proj.half_life:g} partidos.",
          f"- Distribución: {unit}. Empate reglamentario repartido con la tasa de la liga de victorias locales en "
          f"prórroga ({pct(proj.q_ot_home)}).",
          "- Solo temporada actual, sin pretemporada. Liga: " + f"{proj.n_league} partidos.",
          "- IC 90 % aprox.: mueve las medias ±1,645 errores estándar; no incluye errores del método.",
          "- Sin ajuste por bajas, portero, viajes ni minutos sin un compañero (aproximaciones pendientes, paso 5).", "",
          "## 9. Calibración del método (temporada actual, cada partido con datos previos)", ""]
    if cal.get("n"):
        L.append(f"n = {cal['n']} partidos · Brier {f(cal['brier'], 4)} · favoritos ≥70 %: {cal['fav70_n']} partidos, "
                 f"probabilidad media {pct(cal.get('fav70_prob'))}, ganaron {pct(cal.get('fav70_hit'))}. "
                 "Menos de 200 partidos con cuota: calibración contra el mercado pendiente.")
    else:
        L.append("muestra insuficiente")
    L += ["", "## 10. Advertencias", "",
          "- EN PRUEBA: el método no se ha medido contra la casa (se necesitan 200 partidos con cuota y resultado).",
          "- Nunca se apuesta automáticamente. Las cuotas guardadas no son «cuota de cierre» salvo que se indique.",
          ("" if include_all else "- Recortado para no pasar de 60 KB: el detalle completo está en datos_completos.json.")]
    return "\n".join(L).rstrip() + "\n"


def to_json(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=1, default=str)
