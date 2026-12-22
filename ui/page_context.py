# ui/page_context.py
"""Contexto: bajas e impacto, árbitro (perfil y factor), liga (prior y corrección entre ligas), cara a cara,
local/visitante, goles frente a xG, rivales y su fuerza, descanso."""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from ui import charts, components, theme

STRENGTH_COL_HELP = ("Diferencia de goles por partido del rival en sus últimos 15. «—» en partidos de copa, "
                     "internacionales o amistosos: la fuerza de un rival de otra división o de otra liga no es comparable, "
                     "así que esos partidos no se ajustan por fuerza.")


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
    strength = pd.to_numeric(s["opponent_id"], errors="coerce").map(st_map)
    if "strength_skipped" in s.columns:  # copa / otra división: su fuerza no es comparable, no se muestra
        strength = strength.where(~s["strength_skipped"].astype(bool))
    return pd.DataFrame(
        {
            "Fecha": dates.dt.strftime("%Y-%m-%d").fillna("sin fecha"),
            "Marcador": s["goals_for"].astype(int).astype(str) + " - " + s["goals_against"].astype(int).astype(str),
            "Rival": s["opponent_name"],
            "Competición": s["competition_short"],
            "Sede": np.where(s["is_home"].astype(int) == 1, "Local", "Visitante"),
            "Fuerza del rival": strength.map(lambda v: theme.fmt_num(v)),
            "Descanso (días)": pd.to_numeric(s.get("rest_days", np.nan), errors="coerce").map(lambda v: "—" if pd.isna(v) else str(int(v))),
            "Peso": s.get("w", pd.Series(np.nan, index=s.index)).map(lambda v: theme.fmt_num(v)),
            "Atípico": s.get("flag_reasons", "").replace("", "—"),
        }
    )


def _referee_block(result) -> None:
    ref = getattr(result, "referee", None) or {}
    info = result.match_info or {}
    name = ref.get("name") or info.get("referee")
    factors = ref.get("factors") or {}
    profile = ref.get("profile")
    reference = ref.get("reference") or {}
    help_txt = ("Perfil del árbitro con todos los partidos de la base (ambos equipos sumados). El factor multiplica las "
                "medias de tarjetas y faltas del modelo; se encoge hacia la referencia con pocos partidos y queda entre "
                "0.75 y 1.35. Una entrada manual en la barra lateral tiene prioridad.")
    components.section("Árbitro", help=help_txt)
    if not name:
        st.caption("Sin árbitro asignado en la API ni ingresado a mano.")
        return
    lines = [f"**{components.esc(name)}**"]
    if profile:
        lines.append(f"{theme.plural(profile['matches'], 'partido', 'partidos')} en la base: {theme.fmt_num(profile['cards_pg'], 1)} amarillas, "
                     f"{theme.fmt_num(profile['fouls_pg'], 1)} faltas y {theme.fmt_num(profile['reds_pg'], 2)} rojas por partido.")
    else:
        lines.append("Sin historial en la base.")
    if reference:
        lines.append(f"Referencia ({reference.get('source', '—')}): {theme.fmt_num(reference.get('cards_pg'), 1)} amarillas y "
                     f"{theme.fmt_num(reference.get('fouls_pg'), 1)} faltas por partido.")
    if factors:
        applied = ref.get("applied", True)
        state = "aplicado" if applied else "calculado pero desactivado en la barra lateral"
        if factors.get("source") == "sin datos":
            lines.append("Factor: 1.00 (sin datos para ajustar).")
        else:
            lines.append(f"Factor {state} ({factors.get('source')}, n = {factors.get('n')}): tarjetas ×{theme.fmt_num(factors.get('cards'))}, "
                         f"faltas ×{theme.fmt_num(factors.get('fouls'))}, expulsión ×{theme.fmt_num(factors.get('reds'))}.")
    st.markdown("  \n".join(lines))


def _league_block(result) -> None:
    lg = getattr(result, "league", None) or {}
    components.section("Liga", help="Goles típicos de la competición del partido (prior del modelo) y corrección cuando los equipos vienen de ligas de distinto nivel.")
    if not lg:
        st.caption("Sin información de liga.")
        return
    prior = lg.get("prior") or {}
    n = theme.plural(prior.get("n", 0), "partido", "partidos")
    source = {"liga completa": f"liga completa ({n})", "base propia": f"base propia ({n})", "tabla": "tabla incluida",
              "por defecto": "valor por defecto (liga no reconocida)"}.get(prior.get("source"), prior.get("source") or "—")
    used = "se usa" if lg.get("used", True) else "desactivado en la barra lateral"
    lines = [f"Competición: **{components.esc(lg.get('prior_competition') or 'sin dato')}**",
             f"Promedio de goles: local {theme.fmt_num(prior.get('home'))} · visitante {theme.fmt_num(prior.get('away'))} — {source}, {used}."]
    cross = lg.get("cross") or {}
    home_l, away_l = lg.get("home_league") or "desconocida", lg.get("away_league") or "desconocida"
    lines.append(f"Liga habitual: {components.esc(result.home.name)} {components.esc(home_l)} · {components.esc(result.away.name)} {components.esc(away_l)}.")
    if cross.get("differs"):
        if cross.get("applied") and result.settings.adjust_cross_league:
            lines.append(f"Ligas distintas: goles corregidos (local ×{theme.fmt_num(cross.get('factor_home'))}, visitante "
                         f"×{theme.fmt_num(cross.get('factor_away'))}); córners, tarjetas y demás conteos sin corregir. "
                         "Confianza de los mercados de goles limitada a Media.")
        else:
            lines.append(f"Ligas distintas: {components.esc(cross.get('note') or 'sin corrección')} Confianza de los mercados de goles limitada a Media.")
    st.markdown("  \n".join(lines))


def _absence_rows(result) -> pd.DataFrame:
    rows = []
    for side, name in (("home", result.home.name), ("away", result.away.name)):
        a = (getattr(result, "absence_impact", None) or {}).get(side) or {}
        rows.append({"Equipo": name, "Bajas en la muestra": ", ".join(a.get("players") or []) or "ninguna",
                     "Goles": (a.get("goals_share") or 0) * 100 if a.get("goals_share") is not None else np.nan,
                     "xG": (a.get("xg_share") or 0) * 100 if a.get("xg_share") is not None else np.nan,
                     "Minutos": (a.get("minutes_share") or 0) * 100 if a.get("minutes_share") is not None else np.nan})
    return pd.DataFrame(rows)


def _splits_block(result) -> None:
    splits = getattr(result, "splits", None) or {}
    if not splits:
        return
    components.section("Local y visitante", help="Medias ponderadas por recencia de cada equipo jugando de local, de visitante y en total; reparto de sus goles entre primer y segundo tiempo.")
    team = st.segmented_control("Equipo", [result.home.name, result.away.name], default=result.home.name, required=True, key="ctx_split_team") or result.home.name
    df = splits.get("home" if team == result.home.name else "away")
    if df is None or df.empty:
        st.caption("Sin datos.")
        return
    view = df.copy()
    for c in ("% goles 1T", "% goles 2T"):
        if c in view.columns:
            view[c] = view[c] * 100
    cfg = {"Condición": components.text_col("Condición"), "Partidos": st.column_config.NumberColumn("Partidos", format="%d")}
    for c in view.columns:
        if c in cfg:
            continue
        cfg[c] = components.pct_col(c) if c.startswith("%") else st.column_config.NumberColumn(c, format="%.2f")
    components.data_table(view, cfg)


def _xg_block(result) -> None:
    perf = getattr(result, "xg_performance", None) or {}
    if not perf:
        return
    components.section("Goles frente a xG", help="Goles marcados menos xG acumulado en la muestra. Una diferencia grande suele corregirse con el tiempo (regresión a la media).")
    lines = []
    for side, name in (("home", result.home.name), ("away", result.away.name)):
        p = perf.get(side) or {}
        if p.get("diff") is None:
            lines.append(f"**{components.esc(name)}**: {p.get('note', 'sin datos')}")
        else:
            lines.append(f"**{components.esc(name)}**: {p.get('goals')} goles con {theme.fmt_num(p.get('xg'), 1)} xG en {theme.plural(p.get('matches') or 0, 'partido', 'partidos')} "
                         f"({p['diff']:+.1f}). {p.get('note', '')}")
    st.markdown("  \n".join(lines))


def render_context(result) -> None:
    mode = theme.current_mode()
    t = theme.tokens(mode)
    info = result.match_info

    components.section("Bajas, dudas y alineación probable", help="Tal como las reporta la API antes del partido. En ligas grandes aparecen entre 1 y 3 días antes.")
    if not info or not info.get("has_lineups"):
        st.info("La API todavía no trae bajas ni alineación para este partido.")
    else:
        with components.pair("lineups"):
            c1, c2 = st.columns(2)
        with c1:
            _lineup_block(info["home"])
        with c2:
            _lineup_block(info["away"])
    components.section("Peso de las bajas", help="Parte de los goles, el xG y los minutos del equipo en la muestra que aportan los jugadores marcados como baja.")
    components.data_table(_absence_rows(result), {
        "Equipo": components.text_col("Equipo"), "Bajas en la muestra": components.text_col("Bajas en la muestra", width="large"),
        "Goles": components.pct_col("% de los goles"), "xG": components.pct_col("% del xG"), "Minutos": components.pct_col("% de los minutos"),
    })

    with components.pair("ref_league"):
        c1, c2 = st.columns(2)
    with c1:
        _referee_block(result)
    with c2:
        _league_block(result)

    components.section("Cara a cara", help="Partidos entre ambos equipos que están en la base (no solo los de la muestra).")
    h2h = getattr(result, "h2h", None)
    if h2h is None or h2h.empty:
        st.caption("Sin partidos entre ambos en la base.")
    else:
        components.data_table(h2h, {
            "Fecha": components.text_col("Fecha"), "Competición": components.text_col("Competición"),
            "Local": components.text_col("Local"), "Marcador": components.text_col("Marcador"), "Visitante": components.text_col("Visitante"),
            "córners": st.column_config.NumberColumn("Córners", format="%d"), "tarjetas": st.column_config.NumberColumn("Amarillas", format="%d"),
        })

    _splits_block(result)
    _xg_block(result)

    status = (f"Ajuste por fuerza del rival aplicado al modelo (cobertura {result.strength_coverage:.0%})." if result.strength_used
              else (f"Ajuste por fuerza del rival no aplicado: cobertura {result.strength_coverage:.0%}, se exige 70%." if result.settings.adjust_strength
                    else "Ajuste por fuerza del rival desactivado en la barra lateral."))
    components.section("Rivales y su fuerza", help="Fuerza = diferencia de goles por partido del rival en sus últimos 15. A la derecha, los partidos contra rivales fuertes; arriba, los que se ganaron por más. "
                       "Los partidos de copa, internacionales o amistosos no se ajustan ni se dibujan: la fuerza de un rival de otra división no es comparable. " + status)
    components.plot(charts.fig_opponent_scatter(result.home.sample, result.away.sample, result.strengths, result.home.name, result.away.name, mode))
    team = st.segmented_control("Partidos de", [result.home.name, result.away.name], default=result.home.name, required=True, key="ctx_rivals_team") or result.home.name
    sample = result.home.sample if team == result.home.name else result.away.sample
    tc = components.text_col
    components.data_table(_rivals_table(sample, result.strengths), {
        "Fecha": tc("Fecha"), "Marcador": tc("Marcador"), "Rival": tc("Rival", width="medium", pinned=True),
        "Competición": tc("Competición", width="medium"), "Sede": tc("Sede"),
        "Fuerza del rival": tc("Fuerza", help=STRENGTH_COL_HELP),
        "Descanso (días)": tc("Descanso", help="Días desde el partido anterior."), "Peso": tc("Peso", help="Peso del partido en el modelo."),
        "Atípico": tc("Atípico", width="large"),
    })

    parts = [f"{n}: {theme.plural(d, 'día', 'días')} desde su último partido" for n, d in (result.days_to_fixture or {}).items() if d is not None]
    components.section("Descanso entre partidos", help="Días entre partidos consecutivos de la muestra. Tres días o menos se marca en rojo (congestión); la línea punteada marca 3 días. " + (" · ".join(parts) if parts else ""))
    with components.pair("rest"):
        c1, c2 = st.columns(2)
    with c1:
        st.caption(result.home.name)
        components.plot(charts.fig_rest_days(result.home.sample, result.home.name, t["home"], mode))
    with c2:
        st.caption(result.away.name)
        components.plot(charts.fig_rest_days(result.away.sample, result.away.name, t["away"], mode))
