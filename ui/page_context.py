# ui/page_context.py
"""Contexto: bajas y alineación probable, árbitro, rivales y su fuerza, descanso."""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from ui import charts, components, theme


def _lineup_block(block: dict) -> None:
    st.markdown(f"**{block.get('name', '')}**")
    if block.get("starting"):
        tag = "probable" if block.get("is_probable") else "confirmada"
        st.caption(f"Alineación {tag} ({block.get('formation') or 'sin formación'}): " + ", ".join(block["starting"]))
    rows = [("Baja", r) for r in block.get("missing", [])] + [("Duda", r) for r in block.get("doubtful", [])]
    if not rows:
        st.caption("Sin bajas ni dudas reportadas.")
        return
    lines = []
    for estado, r in rows:
        detail = " · ".join(x for x in (r.get("reason"), r.get("expected_return")) if x)
        pos = f" ({r['position']})" if r.get("position") else ""
        lines.append(f"- **{estado}** · {r['name']}{pos}" + (f" — {detail}" if detail else ""))
    st.markdown("\n".join(lines))


def _rivals_table(sample: pd.DataFrame, strengths: pd.DataFrame) -> pd.DataFrame:
    st_map = strengths.set_index("team_id")["gd_pg"] if strengths is not None and not strengths.empty else pd.Series(dtype=float)
    s = sample.sort_values("match_date", na_position="last")
    dates = pd.to_datetime(s["match_date"], errors="coerce")
    return pd.DataFrame(
        {
            "Fecha": dates.dt.strftime("%Y-%m-%d").fillna("sin fecha"),
            "Rival": s["opponent_name"],
            "Competición": s["competition_short"],
            "Sede": np.where(s["is_home"].astype(int) == 1, "Local", "Visitante"),
            "Resultado": s["goals_for"].astype(int).astype(str) + " - " + s["goals_against"].astype(int).astype(str),
            "Fuerza del rival": pd.to_numeric(s["opponent_id"], errors="coerce").map(st_map).map(lambda v: theme.fmt_num(v)),
            "Descanso (días)": pd.to_numeric(s.get("rest_days", np.nan), errors="coerce").map(lambda v: "—" if pd.isna(v) else str(int(v))),
            "Peso": s.get("w", pd.Series(np.nan, index=s.index)).map(lambda v: theme.fmt_num(v)),
            "Atípico": s.get("flag_reasons", "").replace("", "—"),
        }
    )


def render_context(result) -> None:
    mode = theme.current_mode()
    t = theme.tokens(mode)
    info = result.match_info

    components.section("Bajas, dudas y alineación probable", help="Tal como las reporta la API antes del partido. En ligas grandes aparecen entre 1 y 3 días antes.")
    if not info or not info.get("has_lineups"):
        st.info("La API todavía no trae bajas ni alineación para este partido.")
    else:
        c1, c2 = st.columns(2)
        with c1:
            _lineup_block(info["home"])
        with c2:
            _lineup_block(info["away"])

    components.section("Árbitro")
    ref = (info or {}).get("referee")
    if not ref:
        st.caption("Sin árbitro asignado en la API.")
    elif result.referee_history:
        h = result.referee_history
        st.write(f"**{ref}** · en la base: {h['matches_refereed']} partidos, {theme.fmt_num(h['avg_yellow_cards'])} amarillas y {theme.fmt_num(h['avg_red_cards'])} rojas por equipo y partido.")
    else:
        st.write(f"**{ref}** · sin historial en la base todavía.")

    status = (f"Ajuste por fuerza del rival aplicado al modelo (cobertura {result.strength_coverage:.0%})." if result.strength_used
              else (f"Ajuste por fuerza del rival no aplicado: cobertura {result.strength_coverage:.0%}, se exige 70%." if result.settings.adjust_strength
                    else "Ajuste por fuerza del rival desactivado en la barra lateral."))
    components.section("Rivales y su fuerza", help="Fuerza = diferencia de goles por partido del rival en sus últimos 15. A la derecha, los partidos contra rivales fuertes; arriba, los que se ganaron por más. " + status)
    st.plotly_chart(charts.fig_opponent_scatter(result.home.sample, result.away.sample, result.strengths, result.home.name, result.away.name, mode), width="stretch")
    c1, c2 = st.columns(2)
    with c1:
        st.caption(result.home.name)
        components.names_table(_rivals_table(result.home.sample, result.strengths))
    with c2:
        st.caption(result.away.name)
        components.names_table(_rivals_table(result.away.sample, result.strengths))

    parts = [f"{n}: {d} días desde su último partido" for n, d in (result.days_to_fixture or {}).items() if d is not None]
    components.section("Descanso entre partidos", help="Días entre partidos consecutivos de la muestra. Tres días o menos se marca en rojo (congestión). " + (" · ".join(parts) if parts else ""))
    c1, c2 = st.columns(2)
    with c1:
        st.plotly_chart(charts.fig_rest_days(result.home.sample, result.home.name, t["home"], mode), width="stretch")
    with c2:
        st.plotly_chart(charts.fig_rest_days(result.away.sample, result.away.name, t["away"], mode), width="stretch")
