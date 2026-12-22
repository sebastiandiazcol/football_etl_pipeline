# ui/charts.py
"""Constructores puros de figuras Plotly (sin Streamlit), conscientes del modo claro/oscuro.

Convenciones: el título va en la sección de la página, no en la figura; marcas finas; texto en tinta (nunca en color
de serie); símbolos además de color donde la identidad importa.

Reglas anti-solape (criterio de aceptación): un eje y por panel; a lo sumo 3 series por panel; leyenda horizontal
debajo del área, anclada al borde inferior del contenedor, con margen inferior calculado (etiquetas del eje x +
título + filas de leyenda); etiquetas del eje x de a lo sumo 14 caracteres y giradas −35° si hay más de 8; alturas
explícitas; ninguna anotación dentro del área de datos.
"""
from __future__ import annotations

import re
from typing import Dict, Iterable, Optional

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from ui import theme

DIST_METRICS = [
    ("goals_for", "Goles a favor"), ("goals_against", "Goles en contra"), ("xg_for", "xG a favor"),
    ("shots_on_target_for", "Tiros a puerta"), ("corners_for", "Córners"), ("fouls_for", "Faltas"), ("yellow_cards_for", "Amarillas"),
]
MINUTE_BINS = [(0, 15, "0-15"), (16, 30, "16-30"), (31, 45, "31-45"), (46, 60, "46-60"), (61, 75, "61-75"), (76, 200, "76-90+")]
MONTHS = {1: "ene", 2: "feb", 3: "mar", 4: "abr", 5: "may", 6: "jun", 7: "jul", 8: "ago", 9: "sep", 10: "oct", 11: "nov", 12: "dic"}

MAX_TICK_CHARS = 14
ROTATE_AFTER = 8
TICK_ANGLE = -35
LEGEND_ROW_PX = 22
MIN_CHART_PX = 480   # ancho mínimo de un gráfico en pareja (dos columnas)
FULL_CHART_PX = 760  # ancho mínimo supuesto de un gráfico a todo el ancho (ventana de 1024 px)


def _t(mode: Optional[str]) -> dict:
    return theme.tokens(mode or theme.current_mode())


def _is_dark(mode: Optional[str]) -> bool:
    return (mode or theme.current_mode()) == "dark"


def _short(name: str, n: int = 16) -> str:
    name = str(name or "")
    return name if len(name) <= n else name[: n - 1].rstrip() + "…"


def _wrap(name: str, n: int = 20) -> str:
    """Parte una etiqueta en dos líneas como mucho (pantallas estrechas): deja más ancho al gráfico."""
    words, lines, cur = str(name or "").split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > n:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    lines.append(cur)
    if len(lines) > 2:
        lines = [lines[0], _short(" ".join(lines[1:]), n)]
    return "<br>".join(lines)


def _labels(sample: pd.DataFrame) -> list:
    """Etiqueta corta del eje x por partido (≤ 14 caracteres): rival, con '@' delante si se jugó de visita."""
    out = []
    for opp, home in zip(sample.get("opponent_name", pd.Series("", index=sample.index)), sample.get("is_home", pd.Series(1, index=sample.index))):
        prefix = "" if int(home if pd.notna(home) else 1) == 1 else "@ "
        out.append(_short(prefix + str(opp or "?"), MAX_TICK_CHARS))
    return out


def _date_text(d) -> str:
    return "sin fecha" if pd.isna(d) else f"{d.day:02d} {MONTHS[d.month]} {d.year}"


def _tick_px(texts: list, rotated: bool, font_px: float = 11.0) -> int:
    """Alto aproximado que ocupan las etiquetas del eje x (para reservar margen)."""
    longest = max((len(str(s)) for s in texts), default=0)
    if not rotated:
        return int(font_px * 1.6) + 4
    return int(longest * font_px * 0.52 * np.sin(np.radians(abs(TICK_ANGLE))) + font_px * 1.3) + 4


def _x_ticks(fig: go.Figure, positions: list, texts: list, row: Optional[int] = None, col: Optional[int] = None) -> int:
    """Ticks categóricos sobre posiciones numéricas (nunca se fusionan rivales repetidos). Devuelve su alto en px."""
    texts = [_short(t_, MAX_TICK_CHARS) if "<" not in str(t_) else t_ for t_ in texts]
    rotated = len(positions) > ROTATE_AFTER
    kwargs = dict(row=row, col=col) if row is not None else {}
    fig.update_xaxes(tickmode="array", tickvals=list(positions), ticktext=list(texts), tickangle=TICK_ANGLE if rotated else 0,
                     tickfont=dict(size=11), **kwargs)
    plain = [re.sub(r"<[^>]+>", "", str(s)) for s in texts]
    return _tick_px(plain, rotated)


def _legend_rows(names: list, width_px: int = MIN_CHART_PX) -> int:
    names = [n for n in names if n]
    if not names:
        return 0
    rows, used = 1, 0.0
    for n in names:
        w = 40 + 6.4 * len(n)
        if used and used + w > width_px - 32:
            rows += 1
            used = w
        else:
            used += w
    return rows


def _finish(fig: go.Figure, plot_px: int, mode: Optional[str], tick_px: int = 22, x_title: bool = False,
            legend: Optional[list] = None, top_px: int = 12, width_px: int = FULL_CHART_PX) -> go.Figure:
    """Layout base + alto explícito = área de datos + márgenes; la leyenda va anclada al pie del contenedor y el
    margen inferior reserva etiquetas, título del eje x y filas de leyenda, así nada se pisa."""
    fig = theme.base_layout(fig, 100, mode)
    names = legend if legend is not None else [tr.name for tr in fig.data if getattr(tr, "showlegend", None) is not False and tr.name]
    seen, uniq = set(), []
    for n in names:
        if n not in seen:
            seen.add(n)
            uniq.append(n)
    legend_px = _legend_rows(uniq, width_px) * LEGEND_ROW_PX
    bottom = tick_px + (22 if x_title else 0) + (legend_px + 10 if legend_px else 0) + 8
    fig.update_layout(
        height=int(plot_px + bottom + top_px), margin=dict(l=24, r=16, t=top_px, b=bottom),
        showlegend=bool(legend_px),
        legend=dict(orientation="h", yref="container", y=0, yanchor="bottom", x=0, xanchor="left"),
    )
    return fig


def _pct_axis(fig: go.Figure, axis: str = "y", title: str = "", **kwargs) -> None:
    upd = dict(range=[0, 1], tickformat=".0%", tickvals=[0, 0.25, 0.5, 0.75, 1.0], title_text=title)
    (fig.update_yaxes if axis == "y" else fig.update_xaxes)(**upd, **kwargs)


def _hover(sample: pd.DataFrame) -> list:
    rows = []
    for r in sample.itertuples(index=False):
        sede = "Local" if int(getattr(r, "is_home", 0) or 0) == 1 else "Visitante"
        xg_f, xg_a = getattr(r, "xg_for", np.nan), getattr(r, "xg_against", np.nan)
        motivo = getattr(r, "flag_reasons", "") or "ninguno"
        rows.append(
            f"<b>{getattr(r, 'opponent_name', '')}</b> · {_date_text(pd.Timestamp(getattr(r, 'match_date', None)) if pd.notna(getattr(r, 'match_date', None)) else pd.NaT)}<br>"
            f"{getattr(r, 'competition_short', '')} · {sede}<br>"
            f"Resultado {int(r.goals_for)} - {int(r.goals_against)} · xG {theme.fmt_num(xg_f)} - {theme.fmt_num(xg_a)}<br>"
            f"Peso de contexto {theme.fmt_num(getattr(r, 'w_ctx', np.nan))} · Atípico: {motivo}"
        )
    return rows


def _weighted_rolling(values: pd.Series, weights: pd.Series, window: int = 3) -> np.ndarray:
    v = pd.to_numeric(values, errors="coerce").to_numpy(dtype=float)
    w = pd.to_numeric(weights, errors="coerce").fillna(1.0).to_numpy(dtype=float)
    out = np.full(len(v), np.nan)
    for i in range(len(v)):
        lo = max(0, i - window + 1)
        vv, ww = v[lo:i + 1], w[lo:i + 1]
        mask = ~np.isnan(vv)
        if ww[mask].sum() > 0:
            out[i] = np.sum(vv[mask] * ww[mask]) / ww[mask].sum()
    return out


# ----------------------------------------------------------------------------
# Rendimiento
# ----------------------------------------------------------------------------
def fig_timeline(sample: pd.DataFrame, team_name: str, color: str, mode: Optional[str] = None) -> go.Figure:
    """Dos paneles con eje x común: arriba goles (a favor hacia arriba, en contra hacia abajo) y su media móvil;
    abajo xG a favor y en contra. Los atípicos se marcan en el eje (etiqueta en rojo y negrita) y con borde rojo en
    sus barras, no con marcadores encima de los datos."""
    t = _t(mode)
    s = sample.sort_values("match_date", na_position="last").reset_index(drop=True)
    x = list(range(len(s)))
    hover = _hover(s)
    gf = pd.to_numeric(s.get("goals_for", pd.Series(np.nan, index=s.index)), errors="coerce")
    ga = pd.to_numeric(s.get("goals_against", pd.Series(np.nan, index=s.index)), errors="coerce")
    outlier = s.get("is_outlier_match", pd.Series(False, index=s.index)).fillna(False).astype(bool).to_numpy()
    edge_color = [t["outlier"] if o else "rgba(0,0,0,0)" for o in outlier]
    edge_width = [2.5 if o else 0 for o in outlier]

    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.07, row_heights=[0.56, 0.44])
    fig.add_trace(go.Bar(x=x, y=gf, name="Goles a favor", marker=dict(color=color, line=dict(color=edge_color, width=edge_width)),
                         hovertext=hover, hoverinfo="text"), row=1, col=1)
    fig.add_trace(go.Bar(x=x, y=-ga, name="Goles en contra", marker=dict(color=t["neutral"], line=dict(color=edge_color, width=edge_width)),
                         hovertext=hover, hoverinfo="text"), row=1, col=1)
    roll = _weighted_rolling(gf, s.get("w_ctx", pd.Series(1.0, index=s.index)))
    fig.add_trace(go.Scatter(x=x, y=roll, name="Media móvil de goles (3 partidos)", mode="lines", line=dict(color=t["ink"], width=2),
                             hoverinfo="skip"), row=1, col=1)
    if "xg_for" in s.columns:
        fig.add_trace(go.Scatter(x=x, y=pd.to_numeric(s["xg_for"], errors="coerce"), name="xG a favor", mode="lines+markers",
                                 line=dict(color=color, width=2), marker=dict(size=7, color=color),
                                 hovertemplate="xG a favor %{y:.2f}<extra></extra>"), row=2, col=1)
    if "xg_against" in s.columns:
        fig.add_trace(go.Scatter(x=x, y=pd.to_numeric(s["xg_against"], errors="coerce"), name="xG en contra", mode="lines+markers",
                                 line=dict(color=t["ink2"], width=2, dash="dot"), marker=dict(size=7, color=t["ink2"], symbol="square"),
                                 hovertemplate="xG en contra %{y:.2f}<extra></extra>"), row=2, col=1)
    fig.update_layout(barmode="relative", bargap=0.32)
    fig.add_hline(y=0, line_color=t["border"], line_width=1, row=1, col=1)

    labels = _labels(s)
    texts = [f"<span style='color:{t['outlier']}'><b>{lab}</b></span>" if o else lab for lab, o in zip(labels, outlier)]
    fig.update_xaxes(showticklabels=False, row=1, col=1)
    tick_px = _x_ticks(fig, x, texts, row=2, col=1)
    fig.update_xaxes(range=[-0.6, max(len(x) - 0.4, 0.6)])

    top = float(np.nanmax([gf.max(), np.nanmax(roll) if np.isfinite(roll).any() else 0, 1.0]))
    bottom = float(np.nanmax([ga.max(), 1.0]))
    fig.update_yaxes(title_text="Goles", range=[-(bottom + 0.6), top + 0.6], dtick=1 if top + bottom <= 6 else 2, row=1, col=1)
    xg_max = max([float(pd.to_numeric(s[c], errors="coerce").max()) for c in ("xg_for", "xg_against") if c in s.columns and pd.to_numeric(s[c], errors="coerce").notna().any()] or [1.0])
    fig.update_yaxes(title_text="xG", range=[0, xg_max * 1.15 + 0.1], row=2, col=1)
    return _finish(fig, 400, mode, tick_px=tick_px)


def fig_distributions(home: pd.DataFrame, away: pd.DataFrame, home_name: str, away_name: str, mode: Optional[str] = None) -> go.Figure:
    t = _t(mode)
    metrics = [(c, l) for c, l in DIST_METRICS if c in home.columns and c in away.columns]
    fig = make_subplots(rows=1, cols=len(metrics), subplot_titles=[l for _, l in metrics], shared_yaxes=False, horizontal_spacing=0.03)
    for i, (col, _label) in enumerate(metrics, start=1):
        for df, name, color in ((home, home_name, t["home"]), (away, away_name, t["away"])):
            vals = pd.to_numeric(df[col], errors="coerce")
            fig.add_trace(go.Box(y=vals, name=name, marker=dict(color=color, size=6), line=dict(color=color, width=1.5), fillcolor="rgba(0,0,0,0)",
                                 boxpoints="all", jitter=0.4, pointpos=0, showlegend=(i == 1), legendgroup=name,
                                 hovertext=df.get("opponent_name"), hoverinfo="y+text"), row=1, col=i)
            flag = df.get(f"out_{col}", pd.Series(False, index=df.index)).astype(bool) | df.get("is_outlier_match", pd.Series(False, index=df.index)).astype(bool)
            if flag.any():
                fig.add_trace(go.Scatter(y=vals[flag], x=[name] * int(flag.sum()), mode="markers", name="Atípico", legendgroup="Atípico",
                                         showlegend=False, marker=dict(symbol="circle-open", size=14, color=t["outlier"], line=dict(width=2)),
                                         hovertext=df.loc[flag, "flag_reasons"] if "flag_reasons" in df.columns else None, hoverinfo="y+text"), row=1, col=i)
    fig.update_xaxes(showticklabels=False)
    fig.update_annotations(font=dict(size=12, color=t["ink2"]))
    return _finish(fig, 260, mode, tick_px=4, top_px=30)


def fig_radar(home_stats: Dict[str, float], away_stats: Dict[str, float], home_name: str, away_name: str, mode: Optional[str] = None) -> go.Figure:
    t = _t(mode)
    axes = list(home_stats.keys())
    fig = go.Figure()
    for stats, name, color in ((home_stats, home_name, t["home"]), (away_stats, away_name, t["away"])):
        r = [stats.get(a, 0.0) for a in axes] + [stats.get(axes[0], 0.0)]
        fig.add_scatterpolar(r=r, theta=axes + [axes[0]], fill="toself", name=name, line=dict(color=color, width=2), opacity=0.7)
    fig.update_layout(polar=dict(bgcolor="rgba(0,0,0,0)", radialaxis=dict(range=[0, 100], showticklabels=False, gridcolor=t["grid"], linecolor=t["grid"]),
                                 angularaxis=dict(gridcolor=t["grid"], linecolor=t["border"], tickfont=dict(size=11, color=t["ink2"]))))
    return _finish(fig, 320, mode, tick_px=4, width_px=MIN_CHART_PX, top_px=36)


def fig_goal_minutes(events: pd.DataFrame, team_id: int, team_name: str, match_ids: Optional[Iterable[int]] = None,
                     color: Optional[str] = None, mode: Optional[str] = None) -> go.Figure:
    t = _t(mode)
    from analysis.summaries import goal_minutes

    table = goal_minutes(events, team_id, match_ids)        # un gol sin minuto no entra en ningún tramo
    labels, scored, conceded = list(table["Tramo"]), list(table["Marcados"]), list(table["Recibidos"])
    fig = go.Figure()
    fig.add_bar(x=labels, y=scored, name="Marcados", marker_color=color or t["home"], marker_line_width=0)
    fig.add_bar(x=labels, y=conceded, name="Recibidos", marker_color=t["neutral"], marker_line_width=0)
    fig.update_layout(barmode="group", bargap=0.3, bargroupgap=0.08)
    fig.update_xaxes(title_text="Minuto")
    fig.update_yaxes(title_text="Goles", dtick=1)
    return _finish(fig, 200, mode, tick_px=22, x_title=True, width_px=MIN_CHART_PX)


def fig_rest_days(sample: pd.DataFrame, team_name: str, color: str, mode: Optional[str] = None) -> go.Figure:
    t = _t(mode)
    s = sample.sort_values("match_date", na_position="last").reset_index(drop=True)
    rest = pd.to_numeric(s.get("rest_days", pd.Series(np.nan, index=s.index)), errors="coerce")
    x = list(range(len(s)))
    dates = pd.to_datetime(s.get("match_date"), errors="coerce")
    hover = [f"{opp} · {_date_text(d)}<br>{'sin dato' if pd.isna(v) else f'{int(v)} días de descanso'}"
             for opp, d, v in zip(s.get("opponent_name", ""), dates, rest)]
    fig = go.Figure(go.Bar(x=x, y=rest, marker_color=[t["outlier"] if (pd.notna(v) and v <= 3) else color for v in rest],
                           marker_line_width=0, hovertext=hover, hoverinfo="text", showlegend=False))
    fig.add_hline(y=3, line_dash="dot", line_color=t["outlier"], line_width=1)
    tick_px = _x_ticks(fig, x, _labels(s))
    fig.update_xaxes(range=[-0.6, max(len(x) - 0.4, 0.6)])
    top = float(np.nanmax([rest.max(), 7.0])) if rest.notna().any() else 7.0
    fig.update_yaxes(title_text="Días de descanso", range=[0, top * 1.1])
    return _finish(fig, 220, mode, tick_px=tick_px, legend=[])


# ----------------------------------------------------------------------------
# Señales y mercados
# ----------------------------------------------------------------------------
def fig_market_bars(signals: pd.DataFrame, mode: Optional[str] = None, compact: bool = False) -> go.Figure:
    """Barras horizontales de probabilidad con intervalo del 90%; color = nivel (una serie por nivel, ≤ 3).
    El porcentaje va dentro de la barra, al inicio, lejos de la línea del intervalo; sin anotaciones."""
    t = _t(mode)
    if signals is None or signals.empty:
        fig = go.Figure()
        fig.update_xaxes(visible=False)
        fig.update_yaxes(visible=False)
        return _finish(fig, 60, mode, tick_px=0, legend=[])
    s = signals.reset_index(drop=True)
    n = len(s)
    pos = list(range(n - 1, -1, -1))  # el primero arriba
    prob = pd.to_numeric(s["prob"], errors="coerce")
    p05 = pd.to_numeric(s.get("p05", prob), errors="coerce").fillna(prob)
    p95 = pd.to_numeric(s.get("p95", prob), errors="coerce").fillna(prob)
    tiers = s.get("tier", pd.Series("Baja", index=s.index)).fillna("Baja")
    periods = s.get("period", pd.Series("", index=s.index)).fillna("")
    fig = go.Figure()
    for tier in ("Alta", "Media", "Baja"):
        m = (tiers == tier).to_numpy()
        if not m.any():
            continue
        idx = np.flatnonzero(m)
        fig.add_trace(go.Bar(
            x=prob[m], y=[pos[i] for i in idx], orientation="h", name=f"Nivel {tier}", marker_color=t["tier"].get(tier, t["neutral"]),
            marker_line_width=0, width=0.62,
            text=[f"{v * 100:.1f}%" for v in prob[m]], textposition="inside", insidetextanchor="start",
            textfont=dict(color=t["badge_ink"], size=12), cliponaxis=True,
            error_x=dict(type="data", symmetric=False, array=(p95[m] - prob[m]).clip(lower=0), arrayminus=(prob[m] - p05[m]).clip(lower=0),
                         color=t["ink"], thickness=1.5, width=4),
            customdata=np.stack([p05[m], p95[m], s["label"][m], periods[m]], axis=1),
            hovertemplate="<b>%{customdata[2]}</b> (%{customdata[3]})<br>Probabilidad %{x:.1%}<br>Intervalo del 90%: %{customdata[0]:.1%} a %{customdata[1]:.1%}<extra>" + f"Nivel {tier}" + "</extra>",
        ))
    fig.update_yaxes(tickmode="array", tickvals=pos, ticktext=[_wrap(lab) if compact else _short(lab, 44) for lab in s["label"]], tickfont=dict(size=11 if compact else 12, color=t["ink"]), ticklabelstandoff=8,
                     range=[-0.6, n - 0.4], showgrid=False)
    _pct_axis(fig, "x", "Probabilidad (línea: intervalo 90%)" if compact else "Probabilidad del modelo (línea: intervalo del 90%)")
    fig.update_xaxes(showgrid=True, gridcolor=t["grid"])
    fig.update_layout(barmode="overlay")
    return _finish(fig, (38 if compact else 30) * n + 10, mode, tick_px=22, x_title=True)


def fig_ladder(rows: pd.DataFrame, market_points: Optional[pd.DataFrame] = None, mode: Optional[str] = None,
               y_title: str = "Probabilidad de 'más de'", x_title: str = "Línea") -> go.Figure:
    """Escalera: x = línea, y = probabilidad del modelo (línea) con banda del 90% donde hay intervalo, y la
    probabilidad sin margen de la casa como marcadores aparte. Máximo 3 series."""
    t = _t(mode)
    fig = go.Figure()
    r = pd.DataFrame(rows if rows is not None else []).copy()
    if r.empty or "line" not in r.columns:
        fig.update_xaxes(visible=False)
        _pct_axis(fig, "y", y_title)
        return _finish(fig, 240, mode, tick_px=0, legend=[])
    r = r.sort_values("line").reset_index(drop=True)
    for c in ("prob", "p05", "p95"):
        r[c] = pd.to_numeric(r.get(c, np.nan), errors="coerce").clip(0, 1)
    # banda: un polígono por tramo contiguo con intervalo (separados por None). Si ningún tramo tiene dos líneas
    # seguidas (p. ej. hándicap: solo las líneas .5 llevan intervalo), el intervalo se dibuja como bigotes verticales.
    has = r["p05"].notna() & r["p95"].notna()
    seg = (has != has.shift()).cumsum()
    groups = [g for _, g in r[has].groupby(seg[has])]
    band_name = "Intervalo del 90% (modelo)"
    if groups and max(len(g) for g in groups) >= 2:
        bx, by = [], []
        for g in groups:
            if len(g) == 1:
                g = pd.concat([g.assign(line=g["line"] - 0.12), g.assign(line=g["line"] + 0.12)])
            bx += list(g["line"]) + list(g["line"][::-1]) + [None]
            by += list(g["p95"]) + list(g["p05"][::-1]) + [None]
        fig.add_scatter(x=bx, y=by, fill="toself", mode="lines", line=dict(width=0), fillcolor=_rgba(t["home"], 0.30 if _is_dark(mode) else 0.16),
                        name=band_name, hoverinfo="skip")
    elif groups:
        b = r[has]
        fig.add_scatter(x=b["line"], y=b["prob"], mode="markers", marker=dict(symbol="line-ns-open", size=12, line=dict(width=5, color=_rgba(t["home"], 0.45))), name=band_name,
                        error_y=dict(type="data", symmetric=False, array=(b["p95"] - b["prob"]).clip(lower=0),
                                     arrayminus=(b["prob"] - b["p05"]).clip(lower=0), color=_rgba(t["home"], 0.45), thickness=6, width=0),
                        hoverinfo="skip")
    fair = [theme.fmt_odd(p) for p in r["prob"]]
    band = [theme.fmt_band(a, b) for a, b in zip(r["p05"], r["p95"])]
    fig.add_scatter(x=r["line"], y=r["prob"], mode="lines+markers", name="Modelo", line=dict(color=t["home"], width=2.5),
                    marker=dict(size=7, color=t["home"]), customdata=np.stack([fair, band], axis=1),
                    hovertemplate="Línea %{x:g}<br>Modelo %{y:.1%}<br>Intervalo %{customdata[1]}<br>Cuota justa %{customdata[0]}<extra></extra>")
    mp = pd.DataFrame(market_points if market_points is not None else []).copy()
    if not mp.empty and {"line", "prob"} <= set(mp.columns):
        mp["prob"] = pd.to_numeric(mp["prob"], errors="coerce")
        mp = mp[mp["prob"].notna()]
        if not mp.empty:
            house = mp.get("house", pd.Series("", index=mp.index)).fillna("")
            odd = pd.to_numeric(mp.get("odd", pd.Series(np.nan, index=mp.index)), errors="coerce")
            fig.add_scatter(x=mp["line"], y=mp["prob"], mode="markers", name="Casa sin margen",
                            marker=dict(symbol="diamond", size=11, color=t["away"], line=dict(width=1.5, color=t["bg"])),
                            customdata=np.stack([house, odd.map(lambda v: theme.fmt_num(v))], axis=1),
                            hovertemplate="Línea %{x:g}<br>Casa sin margen %{y:.1%}<br>%{customdata[0]} cuota %{customdata[1]}<extra></extra>")
    lines = list(r["line"])
    tick_px = _x_ticks(fig, lines, [f"{v:g}" for v in lines])
    fig.update_xaxes(title_text=x_title, range=[min(lines) - 0.5, max(lines) + 0.5], showgrid=True, gridcolor=t["grid"])
    _pct_axis(fig, "y", y_title)
    return _finish(fig, 300, mode, tick_px=tick_px, x_title=True)


def fig_model_vs_market(value: pd.DataFrame, mode: Optional[str] = None, top: int = 20, compact: bool = False) -> go.Figure:
    """Modelo (punto con intervalo del 90%) frente a la probabilidad sin margen de la casa (rombo), por mercado.
    Ordenado por EV pesimista; máximo `top` filas. Dos series, un eje."""
    t = _t(mode)
    fig = go.Figure()
    v = pd.DataFrame(value if value is not None else []).copy()
    if v.empty:
        fig.update_yaxes(visible=False)
        _pct_axis(fig, "x", "Probabilidad")
        return _finish(fig, 60, mode, tick_px=22, x_title=True, legend=[])
    v = v.sort_values("ev_low", ascending=False, na_position="last").head(top).reset_index(drop=True)
    n = len(v)
    pos = list(range(n - 1, -1, -1))
    prob = pd.to_numeric(v["prob"], errors="coerce")
    p05 = pd.to_numeric(v["p05"], errors="coerce").fillna(prob)
    p95 = pd.to_numeric(v["p95"], errors="coerce").fillna(prob)
    fair = pd.to_numeric(v["fair_market"], errors="coerce")
    market = fair.where(fair.notna(), pd.to_numeric(v["implied"], errors="coerce"))
    labels = [f"{lab} ({per})" if per and per != "FT" and not str(lab).startswith(str(per)) else str(lab) for lab, per in zip(v["label"], v["period"])]
    cd = np.stack([labels, v["odd"].map(theme.fmt_num), v["house"].fillna(""), v["flag"].fillna("")], axis=1)
    fig.add_scatter(x=prob, y=pos, mode="markers", name="Modelo (línea: intervalo del 90%)",
                    marker=dict(size=9, color=t["home"]),
                    error_x=dict(type="data", symmetric=False, array=(p95 - prob).clip(lower=0), arrayminus=(prob - p05).clip(lower=0),
                                 color=t["home"], thickness=1.5, width=3),
                    customdata=cd, hovertemplate="<b>%{customdata[0]}</b><br>Modelo %{x:.1%}<br>%{customdata[3]}<extra></extra>")
    fig.add_scatter(x=market, y=pos, mode="markers", name="Casa sin margen", marker=dict(symbol="diamond", size=10, color=t["away"], line=dict(width=1, color=t["bg"])),
                    customdata=cd, hovertemplate="<b>%{customdata[0]}</b><br>Casa sin margen %{x:.1%}<br>%{customdata[2]} cuota %{customdata[1]}<extra></extra>")
    fig.update_yaxes(tickmode="array", tickvals=pos, ticktext=[_wrap(lab) if compact else _short(lab, 40) for lab in labels], tickfont=dict(size=11 if compact else 12, color=t["ink"]), ticklabelstandoff=8,
                     range=[-0.6, n - 0.4], showgrid=True, gridcolor=t["grid"])
    _pct_axis(fig, "x", "Probabilidad")
    fig.update_xaxes(showgrid=True, gridcolor=t["grid"])
    return _finish(fig, (38 if compact else 28) * n + 10, mode, tick_px=22, x_title=True)


def fig_calibration(bins: pd.DataFrame, mode: Optional[str] = None) -> go.Figure:
    """Calibración: por tramo de probabilidad, lo que el modelo esperaba frente a lo que ocurrió (dos series)."""
    t = _t(mode)
    fig = go.Figure()
    b = pd.DataFrame(bins if bins is not None else []).copy()
    if b.empty:
        fig.update_xaxes(visible=False)
        _pct_axis(fig, "y", "Frecuencia")
        return _finish(fig, 220, mode, tick_px=0, legend=[])
    b = b.reset_index(drop=True)
    labels = [f"{lo * 100:.0f}–{hi * 100:.0f}%" for lo, hi in zip(b["bin_low"], b["bin_high"])]
    x = list(range(len(b)))
    n = [theme.plural(v, "predicción", "predicciones") for v in b["n"].astype(int)]
    fig.add_bar(x=x, y=b["expected"], name="Esperado por el modelo", marker_color=t["neutral"], marker_line_width=0, customdata=n,
                hovertemplate="Esperado %{y:.1%}<br>%{customdata}<extra></extra>")
    fig.add_bar(x=x, y=b["observed"], name="Ocurrió", marker_color=t["home"], marker_line_width=0, customdata=n,
                hovertemplate="Ocurrió %{y:.1%}<br>%{customdata}<extra></extra>")
    fig.update_layout(barmode="group", bargap=0.3, bargroupgap=0.06)
    tick_px = _x_ticks(fig, x, labels)
    fig.update_xaxes(title_text="Probabilidad que dio el modelo")
    _pct_axis(fig, "y", "Frecuencia")
    return _finish(fig, 260, mode, tick_px=tick_px, x_title=True)


def _rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{alpha})"


def fig_score_matrix(mat: np.ndarray, home_name: str, away_name: str, max_show: int = 6, mode: Optional[str] = None) -> go.Figure:
    t = _t(mode)
    sub = np.asarray(mat)[:max_show, :max_show] * 100
    labels = [str(i) for i in range(sub.shape[0])]
    fig = go.Figure(go.Heatmap(z=sub, x=labels, y=labels, colorscale=[[0, t["bg2"]], [1, t["home"]]], xgap=2, ygap=2,
                               texttemplate="%{z:.1f}", textfont=dict(size=12),
                               hovertemplate=f"{home_name} %{{y}} - {away_name} %{{x}}: %{{z:.1f}}%<extra></extra>", showscale=False))
    fig.update_xaxes(title_text=f"Goles de {away_name}", side="top")
    fig.update_yaxes(title_text=f"Goles de {home_name}", autorange="reversed")
    return _finish(fig, 300, mode, tick_px=22, legend=[], top_px=48)


# ----------------------------------------------------------------------------
# Jugadores
# ----------------------------------------------------------------------------
def _pitch_shapes(t: dict) -> list:
    line = dict(color=t["ink2"], width=1.2)
    return [
        dict(type="rect", x0=0, y0=50, x1=100, y1=100, line=line),
        dict(type="rect", x0=21.1, y0=83, x1=78.9, y1=100, line=line),
        dict(type="rect", x0=36.8, y0=94.2, x1=63.2, y1=100, line=line),
        dict(type="rect", x0=45.2, y0=100, x1=54.8, y1=102, line=line, fillcolor=t["border"]),
        dict(type="circle", x0=49.4, y0=87.9, x1=50.6, y1=89.1, line=line, fillcolor=t["ink2"]),
        dict(type="circle", x0=41, y0=41, x1=59, y1=59, line=line),
    ]


def fig_shot_map(shots: pd.DataFrame, mode: Optional[str] = None) -> go.Figure:
    t = _t(mode)
    fig = go.Figure()
    for cat, color in t["shots"].items():
        sub = shots[shots["category"] == cat] if not shots.empty else shots
        if sub.empty:
            continue
        hover = [
            f"<b>{r.player_name}</b> · min {int(r.minute) if pd.notna(r.minute) else '?'} vs {r.opponent_name}<br>"
            f"{cat} · xG {theme.fmt_num(r.xg)} · xGOT {theme.fmt_num(getattr(r, 'xgot', np.nan))} · {getattr(r, 'body_part', '') or ''}"
            for r in sub.itertuples(index=False)
        ]
        # Verificado con datos reales: `side` (position_y) es la profundidad hacia el arco (goles ~80-100, correlaciona
        # con xG) y `line` (position_x) la posición lateral (centrada en ~50). Eje y = profundidad, eje x = lateral.
        fig.add_scatter(x=sub["position_x"], y=sub["position_y"], mode="markers", name=cat,
                        marker=dict(size=sub["size"], color=color, symbol=theme.SHOT_SYMBOLS.get(cat, "circle"), opacity=0.9, line=dict(width=1.5, color=t["bg"])),
                        hovertext=hover, hoverinfo="text")
    fig.update_layout(shapes=_pitch_shapes(t))
    fig.update_xaxes(range=[-2, 102], showgrid=False, showticklabels=False, zeroline=False, showline=False)
    fig.update_yaxes(range=[48, 104], showgrid=False, showticklabels=False, zeroline=False, scaleanchor="x", scaleratio=1)
    return _finish(fig, 460, mode, tick_px=0)


def _hbars(sub: pd.DataFrame, a_col: str, a_name: str, b_col: str, b_name: str, color: str, t: dict, x_title: str, mode: Optional[str], compact: bool = False) -> go.Figure:
    """Barras horizontales agrupadas (nombres en el eje y: nunca se pisan)."""
    names = sub["player_name"].map(lambda n: _short(n, 16 if compact else 22))[::-1]
    fig = go.Figure()
    fig.add_bar(y=names, x=sub[b_col][::-1], name=b_name, orientation="h", marker_color=t["neutral"], marker_line_width=0)
    fig.add_bar(y=names, x=sub[a_col][::-1], name=a_name, orientation="h", marker_color=color, marker_line_width=0)
    fig.update_layout(barmode="group", bargap=0.28, bargroupgap=0.06, legend=dict(traceorder="reversed"))
    fig.update_xaxes(title_text=x_title)
    fig.update_yaxes(tickfont=dict(size=11), automargin=True, ticklabelstandoff=6)
    return _finish(fig, 40 * max(len(sub), 1) + 10, mode, tick_px=22, x_title=True, width_px=MIN_CHART_PX)


def fig_player_rates(p: pd.DataFrame, team_name: str, color: str, mode: Optional[str] = None) -> go.Figure:
    t = _t(mode)
    sub = p[(p["team_name"] == team_name) & (p["apps"] >= 2)].sort_values("shots_on_target_p90", ascending=False).head(8)
    return _hbars(sub, "shots_on_target_p90", "Tiros a puerta / 90", "total_shots_p90", "Remates / 90", color, t, "Cada 90 minutos", mode)


def fig_player_goals_xg(p: pd.DataFrame, team_name: str, color: str, mode: Optional[str] = None) -> go.Figure:
    t = _t(mode)
    sub = p[(p["team_name"] == team_name) & (p["apps"] >= 2)].copy()
    sub["goals_total"] = sub["goals_p90"] * sub["minutes"] / 90.0
    sub["xg_total"] = sub["xg_p90"] * sub["minutes"] / 90.0
    sub = sub.sort_values("xg_total", ascending=False).head(8)
    return _hbars(sub, "goals_total", "Goles", "xg_total", "xG acumulado", color, t, "En la muestra", mode)


# ----------------------------------------------------------------------------
# Contexto
# ----------------------------------------------------------------------------
def fig_opponent_scatter(home: pd.DataFrame, away: pd.DataFrame, strengths: pd.DataFrame, home_name: str, away_name: str, mode: Optional[str] = None) -> go.Figure:
    t = _t(mode)
    fig = go.Figure()
    st_map = strengths.set_index("team_id")["gd_pg"] if strengths is not None and not strengths.empty else pd.Series(dtype=float)
    for df, name, color in ((home, home_name, t["home"]), (away, away_name, t["away"])):
        if df.empty:
            continue
        x = pd.to_numeric(df["opponent_id"], errors="coerce").map(st_map)
        if "strength_skipped" in df.columns:  # copa / otra división: fuerza no comparable
            x = x.where(~df["strength_skipped"].astype(bool))
        y = pd.to_numeric(df["goals_for"], errors="coerce") - pd.to_numeric(df["goals_against"], errors="coerce")
        hover = [f"{name} vs {o}: {int(gf)}-{int(ga)} · fuerza del rival {theme.fmt_num(s)}" for o, gf, ga, s in zip(df["opponent_name"], df["goals_for"], df["goals_against"], x)]
        fig.add_scatter(x=x, y=y, mode="markers", name=name, marker=dict(color=color, size=11, line=dict(width=1.5, color=t["bg"])), hovertext=hover, hoverinfo="text")
        flag = df.get("is_outlier_match", pd.Series(False, index=df.index)).astype(bool)
        if flag.any():
            fig.add_scatter(x=x[flag], y=y[flag], mode="markers", name="Atípico", showlegend=False,
                            marker=dict(symbol="circle-open", size=20, color=t["outlier"], line=dict(width=3)), hoverinfo="skip")
    fig.add_hline(y=0, line_color=t["border"], line_width=1)
    fig.add_vline(x=0, line_color=t["border"], line_width=1)
    fig.update_xaxes(title_text="Fuerza del rival (diferencia de goles por partido en sus últimos 15)")
    fig.update_yaxes(title_text="Diferencia de goles obtenida")
    return _finish(fig, 300, mode, tick_px=22, x_title=True)
