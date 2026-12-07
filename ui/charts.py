# ui/charts.py
"""Constructores puros de figuras Plotly (sin Streamlit), conscientes del modo claro/oscuro.

Convenciones: el título va en la sección de la página, no en la figura; leyenda horizontal arriba; marcas finas;
texto en tinta (nunca en color de serie); símbolos además de color donde la identidad importa.
"""
from __future__ import annotations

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


def _t(mode: Optional[str]) -> dict:
    return theme.tokens(mode or theme.current_mode())


def _short(name: str, n: int = 16) -> str:
    name = str(name or "")
    return name if len(name) <= n else name[: n - 1].rstrip() + "…"


def _labels(sample: pd.DataFrame) -> list:
    dates = pd.to_datetime(sample["match_date"], errors="coerce")
    out = []
    for d, opp, home in zip(dates, sample.get("opponent_name", ""), sample.get("is_home", 1)):
        day = "s/f" if pd.isna(d) else f"{d.day:02d} {MONTHS[d.month]}"
        prefix = "vs" if int(home or 0) == 1 else "@"  # @ = de visita (el hover lo dice con palabras)
        out.append(f"{day}<br>{prefix} {_short(opp, 13)}")
    return out


def _hover(sample: pd.DataFrame) -> list:
    rows = []
    for r in sample.itertuples(index=False):
        sede = "Local" if int(getattr(r, "is_home", 0) or 0) == 1 else "Visitante"
        xg_f, xg_a = getattr(r, "xg_for", np.nan), getattr(r, "xg_against", np.nan)
        motivo = getattr(r, "flag_reasons", "") or "ninguno"
        rows.append(
            f"<b>{getattr(r, 'opponent_name', '')}</b> · {getattr(r, 'competition_short', '')} · {sede}<br>"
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
    t = _t(mode)
    s = sample.sort_values("match_date", na_position="last").reset_index(drop=True)
    labels, hover = _labels(s), _hover(s)
    fig = go.Figure()
    fig.add_bar(x=labels, y=s["goals_for"], name="Goles a favor", marker_color=color, marker_line_width=0, hovertext=hover, hoverinfo="text")
    fig.add_bar(x=labels, y=-pd.to_numeric(s["goals_against"], errors="coerce"), name="Goles en contra", marker_color=t["neutral"], marker_line_width=0, hovertext=hover, hoverinfo="text")
    if "xg_for" in s.columns:
        fig.add_scatter(x=labels, y=s["xg_for"], name="xG a favor", mode="lines+markers", line=dict(color=color, dash="dot", width=2), marker=dict(size=8, color=color, line=dict(width=2, color=t["bg"])))
    if "xg_against" in s.columns:
        fig.add_scatter(x=labels, y=-pd.to_numeric(s["xg_against"], errors="coerce"), name="xG en contra", mode="lines+markers", line=dict(color=t["ink2"], dash="dot", width=2), marker=dict(size=8, color=t["ink2"], line=dict(width=2, color=t["bg"])))
    roll = _weighted_rolling(s["goals_for"], s.get("w_ctx", pd.Series(1.0, index=s.index)))
    fig.add_scatter(x=labels, y=roll, name="Media móvil ponderada (3 partidos)", mode="lines", line=dict(color=t["ink"], width=2))
    symbols = [theme.TIER_SYMBOLS.get(int(tier) if pd.notna(tier) else 1, "circle") for tier in s.get("competition_tier", pd.Series(1, index=s.index))]
    fig.add_scatter(x=labels, y=s["goals_for"], name="Partido (símbolo = tipo de competición)", mode="markers",
                    marker=dict(symbol=symbols, size=9, color=t["ink2"], line=dict(width=1, color=t["bg"])), hovertext=hover, hoverinfo="text")
    if "is_outlier_match" in s.columns and s["is_outlier_match"].astype(bool).any():
        o = s[s["is_outlier_match"].astype(bool)]
        fig.add_scatter(x=[labels[i] for i in o.index], y=o["goals_for"], name="Atípico", mode="markers",
                        marker=dict(symbol="circle-open", size=20, color=t["outlier"], line=dict(width=3)),
                        hovertext=o["flag_reasons"], hoverinfo="text")
    fig.update_layout(barmode="relative", bargap=0.32)
    fig.add_hline(y=0, line_color=t["border"], line_width=1)
    fig.update_xaxes(tickangle=0, tickfont=dict(size=11))
    # aire arriba y abajo para que los datos no toquen la leyenda ni el borde
    top_vals = [pd.to_numeric(s["goals_for"], errors="coerce").max(), np.nanmax(roll) if np.isfinite(roll).any() else 0]
    bottom_vals = [pd.to_numeric(s["goals_against"], errors="coerce").max()]
    if "xg_for" in s.columns:
        top_vals.append(pd.to_numeric(s["xg_for"], errors="coerce").max())
    if "xg_against" in s.columns:
        bottom_vals.append(pd.to_numeric(s["xg_against"], errors="coerce").max())
    top = float(np.nanmax([v for v in top_vals if pd.notna(v)] or [1.0]))
    bottom = float(np.nanmax([v for v in bottom_vals if pd.notna(v)] or [1.0]))
    fig.update_yaxes(title_text="Goles (abajo: en contra)", range=[-(bottom * 1.15 + 0.4), top * 1.15 + 0.4])
    fig = theme.base_layout(fig, 440, mode)
    fig.update_layout(legend=dict(y=-0.34), margin=dict(b=32))  # las etiquetas del eje x ocupan dos líneas
    return fig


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
    return theme.base_layout(fig, 340, mode)


def fig_radar(home_stats: Dict[str, float], away_stats: Dict[str, float], home_name: str, away_name: str, mode: Optional[str] = None) -> go.Figure:
    t = _t(mode)
    axes = list(home_stats.keys())
    fig = go.Figure()
    for stats, name, color in ((home_stats, home_name, t["home"]), (away_stats, away_name, t["away"])):
        r = [stats.get(a, 0.0) for a in axes] + [stats.get(axes[0], 0.0)]
        fig.add_scatterpolar(r=r, theta=axes + [axes[0]], fill="toself", name=name, line=dict(color=color, width=2), opacity=0.7)
    fig.update_layout(polar=dict(bgcolor="rgba(0,0,0,0)", radialaxis=dict(range=[0, 100], showticklabels=False, gridcolor=t["grid"], linecolor=t["grid"]),
                                 angularaxis=dict(gridcolor=t["grid"], linecolor=t["border"], tickfont=dict(size=11, color=t["ink2"]))))
    return theme.base_layout(fig, 380, mode)


def fig_goal_minutes(events: pd.DataFrame, team_id: int, team_name: str, match_ids: Optional[Iterable[int]] = None,
                     color: Optional[str] = None, mode: Optional[str] = None) -> go.Figure:
    t = _t(mode)
    labels = [b[2] for b in MINUTE_BINS]
    scored, conceded = [0] * len(labels), [0] * len(labels)
    if events is not None and not events.empty and "is_goal" in events.columns:
        ev = events[events["is_goal"].astype(int) == 1]
        if match_ids is not None:
            ev = ev[ev["match_id"].isin(list(match_ids))]
        for r in ev.itertuples(index=False):
            minute = float(r.minute) if pd.notna(r.minute) else 0.0
            for i, (lo, hi, _l) in enumerate(MINUTE_BINS):
                if lo <= minute <= hi:
                    if int(r.team_id) == int(team_id):
                        scored[i] += 1
                    else:
                        conceded[i] += 1
                    break
    fig = go.Figure()
    fig.add_bar(x=labels, y=scored, name="Marcados", marker_color=color or t["home"], marker_line_width=0)
    fig.add_bar(x=labels, y=conceded, name="Recibidos", marker_color=t["neutral"], marker_line_width=0)
    fig.update_layout(barmode="group", bargap=0.3, bargroupgap=0.08)
    fig.update_xaxes(title_text="Minuto")
    fig.update_yaxes(title_text="Goles", dtick=1)
    return theme.base_layout(fig, 280, mode)


def fig_rest_days(sample: pd.DataFrame, team_name: str, color: str, mode: Optional[str] = None) -> go.Figure:
    t = _t(mode)
    s = sample.sort_values("match_date", na_position="last").reset_index(drop=True)
    rest = pd.to_numeric(s.get("rest_days", pd.Series(np.nan, index=s.index)), errors="coerce")
    fig = go.Figure(go.Bar(x=_labels(s), y=rest, marker_color=[t["outlier"] if (pd.notna(v) and v <= 3) else color for v in rest], marker_line_width=0,
                           text=[("" if pd.isna(v) else f"{int(v)}") for v in rest], textposition="outside", textfont=dict(color=t["ink2"], size=11)))
    fig.add_hline(y=3, line_dash="dot", line_color=t["outlier"], line_width=1, annotation_text="3 días", annotation_position="top left",
                  annotation_font=dict(color=t["ink2"], size=11))
    fig.update_xaxes(tickangle=0, tickfont=dict(size=10))
    fig.update_yaxes(title_text="Días de descanso")
    return theme.base_layout(fig, 280, mode)


# ----------------------------------------------------------------------------
# Señales y mercados
# ----------------------------------------------------------------------------
def fig_market_bars(signals: pd.DataFrame, mode: Optional[str] = None) -> go.Figure:
    t = _t(mode)
    s = signals.copy()
    if s.empty:
        fig = go.Figure()
        fig.add_annotation(text="Sin señales en la ventana de utilidad", showarrow=False, font=dict(color=t["ink2"]))
        return theme.base_layout(fig, 200, mode)
    s = s.iloc[::-1]
    prob = pd.to_numeric(s["prob"], errors="coerce")
    p05 = pd.to_numeric(s.get("p05", prob), errors="coerce").fillna(prob)
    p95 = pd.to_numeric(s.get("p95", prob), errors="coerce").fillna(prob)
    tiers = s.get("tier", pd.Series("Baja", index=s.index))
    colors = [t["tier"].get(tier, t["neutral"]) for tier in tiers]
    fig = go.Figure(go.Bar(
        x=prob, y=s["label"], orientation="h", marker_color=colors, marker_line_width=0, width=0.62,
        error_x=dict(type="data", symmetric=False, array=(p95 - prob).clip(lower=0), arrayminus=(prob - p05).clip(lower=0), color=t["ink"], thickness=1.5, width=4),
        customdata=np.stack([p05, p95, tiers, s.get("family", pd.Series("", index=s.index))], axis=1),
        hovertemplate="<b>%{y}</b><br>Probabilidad %{x:.1%}<br>Intervalo 90%: %{customdata[0]:.1%} a %{customdata[1]:.1%}<br>Nivel %{customdata[2]}<extra></extra>",
    ))
    for label, p, hi, tier in zip(s["label"], prob, p95, tiers):
        fig.add_annotation(x=max(hi, p) + 0.015, y=label, text=f"{p * 100:.1f}% · {tier}", showarrow=False, xanchor="left",
                           font=dict(size=12, color=t["ink"]), align="left")
    fig.update_xaxes(range=[0, 1.22], tickformat=".0%", title_text="Probabilidad del modelo (línea: intervalo del 90%; texto: probabilidad y nivel)", tickvals=[0, 0.25, 0.5, 0.75, 1.0])
    fig.update_yaxes(tickfont=dict(size=12, color=t["ink"]), automargin=True)
    fig.update_layout(showlegend=False)
    return theme.base_layout(fig, max(240, 34 * len(s) + 70), mode)


def fig_score_matrix(mat: np.ndarray, home_name: str, away_name: str, max_show: int = 6, mode: Optional[str] = None) -> go.Figure:
    t = _t(mode)
    sub = np.asarray(mat)[:max_show, :max_show] * 100
    labels = [str(i) for i in range(sub.shape[0])]
    fig = go.Figure(go.Heatmap(z=sub, x=labels, y=labels, colorscale=[[0, t["bg2"]], [1, t["home"]]], xgap=2, ygap=2,
                               text=np.round(sub, 1), texttemplate="%{text}", textfont=dict(size=12),
                               hovertemplate=f"{home_name} %{{y}} - {away_name} %{{x}}: %{{z:.1f}}%<extra></extra>", showscale=False))
    fig.update_xaxes(title_text=f"Goles de {away_name}", side="top")
    fig.update_yaxes(title_text=f"Goles de {home_name}", autorange="reversed")
    return theme.base_layout(fig, 360, mode)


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
    return theme.base_layout(fig, 520, mode)


def _hbars(sub: pd.DataFrame, a_col: str, a_name: str, b_col: str, b_name: str, color: str, t: dict, x_title: str, mode: Optional[str]) -> go.Figure:
    """Barras horizontales agrupadas (nombres en el eje y: nunca se pisan)."""
    names = sub["player_name"].map(lambda n: _short(n, 22))[::-1]
    fig = go.Figure()
    fig.add_bar(y=names, x=sub[b_col][::-1], name=b_name, orientation="h", marker_color=t["neutral"], marker_line_width=0)
    fig.add_bar(y=names, x=sub[a_col][::-1], name=a_name, orientation="h", marker_color=color, marker_line_width=0)
    fig.update_layout(barmode="group", bargap=0.28, bargroupgap=0.06, legend=dict(traceorder="reversed"))
    fig.update_xaxes(title_text=x_title)
    fig.update_yaxes(tickfont=dict(size=11), automargin=True)
    return theme.base_layout(fig, 40 * max(len(sub), 1) + 90, mode)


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
    return theme.base_layout(fig, 360, mode)
