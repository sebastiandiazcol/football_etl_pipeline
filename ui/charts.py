# ui/charts.py
"""Constructores puros de figuras Plotly (sin Streamlit)."""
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


def _labels(sample: pd.DataFrame) -> list:
    dates = pd.to_datetime(sample["match_date"], errors="coerce")
    out = []
    for d, opp, home in zip(dates, sample.get("opponent_name", ""), sample.get("is_home", 1)):
        day = "s/f" if pd.isna(d) else d.strftime("%d %b")
        prefix = "vs" if int(home or 0) == 1 else "@"
        out.append(f"{day} {prefix} {opp}")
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
            f"Peso contexto {theme.fmt_num(getattr(r, 'w_ctx', np.nan))} · Atípico: {motivo}"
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


def fig_timeline(sample: pd.DataFrame, team_name: str, color: str) -> go.Figure:
    s = sample.sort_values("match_date", na_position="last").reset_index(drop=True)
    labels, hover = _labels(s), _hover(s)
    fig = go.Figure()
    fig.add_bar(x=labels, y=s["goals_for"], name="Goles a favor", marker_color=color, opacity=0.85, hovertext=hover, hoverinfo="text")
    fig.add_bar(x=labels, y=-pd.to_numeric(s["goals_against"], errors="coerce"), name="Goles en contra", marker_color=theme.NEUTRAL, opacity=0.8, hovertext=hover, hoverinfo="text")
    if "xg_for" in s.columns:
        fig.add_scatter(x=labels, y=s["xg_for"], name="xG a favor", mode="lines+markers", line=dict(color=color, dash="dot", width=2), marker=dict(size=6))
    if "xg_against" in s.columns:
        fig.add_scatter(x=labels, y=-pd.to_numeric(s["xg_against"], errors="coerce"), name="xG en contra", mode="lines+markers", line=dict(color=theme.MUTED, dash="dot", width=2), marker=dict(size=6))
    roll = _weighted_rolling(s["goals_for"], s.get("w_ctx", pd.Series(1.0, index=s.index)))
    fig.add_scatter(x=labels, y=roll, name="Media móvil ponderada (3)", mode="lines", line=dict(color=theme.INK, width=2))
    symbols = [theme.TIER_SYMBOLS.get(int(t) if pd.notna(t) else 1, "circle") for t in s.get("competition_tier", pd.Series(1, index=s.index))]
    fig.add_scatter(x=labels, y=s["goals_for"], name="Partido (símbolo = tipo de competición)", mode="markers",
                    marker=dict(symbol=symbols, size=9, color=theme.INK), hovertext=hover, hoverinfo="text")
    if "is_outlier_match" in s.columns and s["is_outlier_match"].astype(bool).any():
        o = s[s["is_outlier_match"].astype(bool)]
        fig.add_scatter(x=[labels[i] for i in o.index], y=o["goals_for"], name="Atípico", mode="markers",
                        marker=dict(symbol="circle-open", size=18, color=theme.OUTLIER, line=dict(width=3)),
                        hovertext=o["flag_reasons"], hoverinfo="text")
    fig.update_layout(barmode="relative", title=f"{team_name}: goles y xG por partido (abajo, en contra)")
    fig.add_hline(y=0, line_color=theme.GRID)
    return theme.base_layout(fig, 380)


def fig_distributions(home: pd.DataFrame, away: pd.DataFrame, home_name: str, away_name: str) -> go.Figure:
    metrics = [(c, l) for c, l in DIST_METRICS if c in home.columns and c in away.columns]
    fig = make_subplots(rows=1, cols=len(metrics), subplot_titles=[l for _, l in metrics], shared_yaxes=False)
    for i, (col, _label) in enumerate(metrics, start=1):
        for df, name, color in ((home, home_name, theme.HOME), (away, away_name, theme.AWAY)):
            vals = pd.to_numeric(df[col], errors="coerce")
            fig.add_trace(go.Box(y=vals, name=name, marker_color=color, boxpoints="all", jitter=0.4, pointpos=0,
                                 showlegend=(i == 1), legendgroup=name, hovertext=df.get("opponent_name"), hoverinfo="y+text"), row=1, col=i)
            flag = df.get(f"out_{col}", pd.Series(False, index=df.index)).astype(bool) | df.get("is_outlier_match", pd.Series(False, index=df.index)).astype(bool)
            if flag.any():
                fig.add_trace(go.Scatter(y=vals[flag], x=[name] * int(flag.sum()), mode="markers", name="Atípico", legendgroup="Atípico",
                                         showlegend=False, marker=dict(symbol="circle-open", size=14, color=theme.OUTLIER, line=dict(width=2)),
                                         hovertext=df.loc[flag, "flag_reasons"] if "flag_reasons" in df.columns else None, hoverinfo="y+text"), row=1, col=i)
    fig.update_layout(title="Distribución por partido (puntos rojos huecos = atípicos)", showlegend=True)
    fig.update_xaxes(showticklabels=False)
    return theme.base_layout(fig, 360)


def fig_radar(home_stats: Dict[str, float], away_stats: Dict[str, float], home_name: str, away_name: str) -> go.Figure:
    axes = list(home_stats.keys())
    fig = go.Figure()
    for stats, name, color in ((home_stats, home_name, theme.HOME), (away_stats, away_name, theme.AWAY)):
        r = [stats.get(a, 0.0) for a in axes] + [stats.get(axes[0], 0.0)]
        fig.add_scatterpolar(r=r, theta=axes + [axes[0]], fill="toself", name=name, line=dict(color=color), opacity=0.75)
    fig.update_layout(polar=dict(radialaxis=dict(range=[0, 100], showticklabels=False, gridcolor=theme.GRID), angularaxis=dict(gridcolor=theme.GRID)),
                      title="Perfil comparado (0 a 100 relativo entre ambos)")
    return theme.base_layout(fig, 380)


def fig_market_bars(signals: pd.DataFrame) -> go.Figure:
    s = signals.copy()
    if s.empty:
        fig = go.Figure()
        fig.add_annotation(text="Sin señales en la ventana de utilidad", showarrow=False)
        return theme.base_layout(fig, 200)
    s = s.iloc[::-1]
    prob = pd.to_numeric(s["prob"], errors="coerce")
    p05 = pd.to_numeric(s.get("p05", prob), errors="coerce").fillna(prob)
    p95 = pd.to_numeric(s.get("p95", prob), errors="coerce").fillna(prob)
    colors = [theme.TIER_COLORS.get(t, theme.NEUTRAL) for t in s.get("tier", pd.Series("Baja", index=s.index))]
    fig = go.Figure(go.Bar(
        x=prob, y=s["label"], orientation="h", marker_color=colors,
        error_x=dict(type="data", symmetric=False, array=(p95 - prob).clip(lower=0), arrayminus=(prob - p05).clip(lower=0), color=theme.INK, thickness=1.5),
        text=[theme.fmt_pct(p) for p in prob], textposition="outside",
        customdata=np.stack([p05, p95, s.get("tier", pd.Series("", index=s.index)), s.get("family", pd.Series("", index=s.index))], axis=1),
        hovertemplate="<b>%{y}</b><br>Probabilidad %{x:.1%}<br>IC 90%%: %{customdata[0]:.1%} a %{customdata[1]:.1%}<br>Nivel %{customdata[2]} · %{customdata[3]}<extra></extra>",
    ))
    fig.update_xaxes(range=[0, 1.05], tickformat=".0%", title="Probabilidad (barra de error = IC 90%)")
    fig.update_layout(title="Señales ordenadas por el límite inferior del intervalo", showlegend=False)
    return theme.base_layout(fig, max(260, 34 * len(s) + 90))


def fig_score_matrix(mat: np.ndarray, home_name: str, away_name: str, max_show: int = 6) -> go.Figure:
    sub = np.asarray(mat)[:max_show, :max_show] * 100
    labels = [str(i) for i in range(sub.shape[0])]
    fig = go.Figure(go.Heatmap(z=sub, x=labels, y=labels, colorscale="Blues", text=np.round(sub, 1), texttemplate="%{text}",
                               hovertemplate=f"{home_name} %{{y}} - {away_name} %{{x}}: %{{z:.1f}}%<extra></extra>", showscale=False))
    fig.update_layout(title="Probabilidad de cada marcador (%)", xaxis_title=f"Goles {away_name}", yaxis_title=f"Goles {home_name}")
    fig.update_yaxes(autorange="reversed")
    return theme.base_layout(fig, 360)


def fig_goal_minutes(events: pd.DataFrame, team_id: int, team_name: str, match_ids: Optional[Iterable[int]] = None) -> go.Figure:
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
    fig.add_bar(x=labels, y=scored, name="Marcados", marker_color=theme.HOME)
    fig.add_bar(x=labels, y=conceded, name="Recibidos", marker_color=theme.OUTLIER, opacity=0.7)
    fig.update_layout(barmode="group", title=f"{team_name}: minuto de los goles en la muestra", xaxis_title="Tramo (minutos)")
    return theme.base_layout(fig, 300)


def _pitch_shapes() -> list:
    line = dict(color=theme.MUTED, width=1.5)
    return [
        dict(type="rect", x0=0, y0=50, x1=100, y1=100, line=line),                 # media cancha
        dict(type="rect", x0=21.1, y0=83, x1=78.9, y1=100, line=line),             # área grande
        dict(type="rect", x0=36.8, y0=94.2, x1=63.2, y1=100, line=line),           # área chica
        dict(type="rect", x0=45.2, y0=100, x1=54.8, y1=102, line=line, fillcolor="rgba(0,0,0,0.08)"),  # arco
        dict(type="circle", x0=49.4, y0=87.9, x1=50.6, y1=89.1, line=line, fillcolor=theme.MUTED),  # punto penal
        dict(type="circle", x0=41, y0=41, x1=59, y1=59, line=line),               # círculo central (mitad visible)
    ]


def fig_shot_map(shots: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    for cat, color in theme.SHOT_COLORS.items():
        sub = shots[shots["category"] == cat] if not shots.empty else shots
        if sub.empty:
            continue
        hover = [
            f"<b>{r.player_name}</b> · min {int(r.minute) if pd.notna(r.minute) else '?'} vs {r.opponent_name}<br>"
            f"{cat} · xG {theme.fmt_num(r.xg)} · xGOT {theme.fmt_num(getattr(r, 'xgot', np.nan))} · {getattr(r, 'body_part', '') or ''}"
            for r in sub.itertuples(index=False)
        ]
        fig.add_scatter(x=sub["position_y"], y=sub["position_x"], mode="markers", name=cat,
                        marker=dict(size=sub["size"], color=color, opacity=0.8, line=dict(width=1, color="white")),
                        hovertext=hover, hoverinfo="text")
    fig.update_layout(shapes=_pitch_shapes(), title="Mapa de tiros (tamaño = xG)")
    fig.update_xaxes(range=[-2, 102], showgrid=False, showticklabels=False, zeroline=False)
    fig.update_yaxes(range=[48, 104], showgrid=False, showticklabels=False, zeroline=False, scaleanchor="x", scaleratio=1)
    return theme.base_layout(fig, 520)


def fig_opponent_scatter(home: pd.DataFrame, away: pd.DataFrame, strengths: pd.DataFrame, home_name: str, away_name: str) -> go.Figure:
    fig = go.Figure()
    st = strengths.set_index("team_id")["gd_pg"] if strengths is not None and not strengths.empty else pd.Series(dtype=float)
    for df, name, color in ((home, home_name, theme.HOME), (away, away_name, theme.AWAY)):
        if df.empty:
            continue
        x = pd.to_numeric(df["opponent_id"], errors="coerce").map(st)
        y = pd.to_numeric(df["goals_for"], errors="coerce") - pd.to_numeric(df["goals_against"], errors="coerce")
        hover = [f"{name} vs {o}: {int(gf)}-{int(ga)} · fuerza rival {theme.fmt_num(s)}" for o, gf, ga, s in zip(df["opponent_name"], df["goals_for"], df["goals_against"], x)]
        fig.add_scatter(x=x, y=y, mode="markers", name=name, marker=dict(color=color, size=11, opacity=0.85), hovertext=hover, hoverinfo="text")
        flag = df.get("is_outlier_match", pd.Series(False, index=df.index)).astype(bool)
        if flag.any():
            fig.add_scatter(x=x[flag], y=y[flag], mode="markers", name="Atípico", showlegend=False,
                            marker=dict(symbol="circle-open", size=18, color=theme.OUTLIER, line=dict(width=3)), hoverinfo="skip")
    fig.add_hline(y=0, line_color=theme.GRID)
    fig.add_vline(x=0, line_color=theme.GRID)
    fig.update_layout(title="Resultado obtenido según la fuerza del rival", xaxis_title="Fuerza del rival (diferencia de goles por partido)", yaxis_title="Diferencia de goles en el partido")
    return theme.base_layout(fig, 360)


def fig_rest_days(sample: pd.DataFrame, team_name: str, color: str) -> go.Figure:
    s = sample.sort_values("match_date", na_position="last").reset_index(drop=True)
    rest = pd.to_numeric(s.get("rest_days", pd.Series(np.nan, index=s.index)), errors="coerce")
    fig = go.Figure(go.Bar(x=_labels(s), y=rest, marker_color=[theme.OUTLIER if (pd.notna(v) and v <= 3) else color for v in rest],
                           text=[("" if pd.isna(v) else f"{int(v)} d") for v in rest], textposition="outside"))
    fig.add_hline(y=3, line_dash="dot", line_color=theme.OUTLIER, annotation_text="3 días: congestión", annotation_position="top left")
    fig.update_layout(title=f"{team_name}: días de descanso antes de cada partido")
    return theme.base_layout(fig, 280)
