# ui/components.py
"""Componentes Streamlit: CSS por modo, tiles con jerarquía, cabecera de partido, secciones, tablas con nombres.

Reglas de acabado: sin degradados ni brillos, neutros afinados, espaciado en múltiplos de 4 px, bordes finos para
estructura, 4 tamaños tipográficos, números tabulares solo en columnas.
"""
from __future__ import annotations

import html as html_lib
import re
from typing import Dict, List, Optional

import pandas as pd
import streamlit as st

from analysis import value as value_mod
from ui import theme

_ID_PATTERN = re.compile(r"(_id$|^id$|^date_key$)")

FAMILY_LABEL = {
    "resultado": "Resultado", "goles": "Goles", "equipo": "Goles por equipo", "mitades": "Mitades", "handicap": "Hándicap",
    "tiros": "Tiros", "corners": "Córners", "faltas": "Faltas", "tarjetas": "Tarjetas", "jugadores": "Jugadores",
}
PERIOD_LABEL = {"FT": "Completo", "1T": "1T", "2T": "2T"}
FLAGS = list(value_mod.FLAGS)
FLAG_SHORT = {"Valor firme": "Firme", "Valor posible": "Posible", "Sin prueba": "Sin prueba", "Sin intervalo": "Sin intervalo",
              "Revisar": "Revisar", "Sin valor": "Sin valor"}
REVISAR_NOTE = ("Revisar: el modelo contradice al mercado (más de 15 puntos, o una diferencia grande en proporción cuando la "
                "probabilidad es muy baja o muy alta). Lo más probable es que al modelo le falte información (bajas, rotaciones, "
                "motivación); no se trata como valor.")
FIRM_NOTE = ("El intervalo del 90% mide solo el ruido de la muestra de partidos, no los errores del modelo ni de sus ajustes "
             "(fuerza del rival, liga, árbitro). «Valor firme» significa que la apuesta mantiene EV positivo en el extremo bajo "
             "de ese intervalo: no es una garantía.")
SIN_PRUEBA_NOTE = ("Sin prueba: el cálculo daría valor, pero la familia de ese mercado aún no ha demostrado que acierta más que la "
                   "casa (200+ selecciones, 30+ partidos y una prueba que se revisa el día 1 de cada mes). No se trata como valor y "
                   "no lleva monto.")
SIN_INTERVALO_NOTE = ("Sin intervalo: ventaja aparente, sin intervalo para confirmarla (hándicap de línea entera, descanso/final, "
                      "jugadores…). No se trata como valor.")
STAKE_LABEL = "Cuarto de Kelly (una por opinión)"
STAKE_NOTE = ("Varias filas pueden expresar la misma opinión (por ejemplo Gana Elche, Elche empate anula y Elche hándicap −0.5): "
              "son una sola apuesta. Solo la mejor fila de cada opinión lleva monto (cuarto de Kelly sobre la media entre modelo "
              f"y mercado); las demás son alternativas, no se suman. El total se limita al {value_mod.MAX_TOTAL_STAKE:.0%} de la banca.")
APPROX_NOTE = ("Tarjetas: la casa cuenta tarjetas (la roja suele valer 2) y el modelo cuenta amarillas; la comparación es "
               "aproximada y nunca se marca como valor firme.")


# ----------------------------------------------------------------------------
# CSS
# ----------------------------------------------------------------------------
def css(mode: Optional[str] = None) -> str:
    t = theme.tokens(mode or theme.current_mode())
    # Fondos y tinta siguen las variables que Streamlit expone para el tema activo (cambian al vuelo si el usuario
    # alterna claro/oscuro sin rerun); los tokens del modo detectado quedan como respaldo.
    return f"""<style>
:root {{
  --bg: var(--background-color, {t['bg']});
  --bg2: var(--secondary-background-color, {t['bg2']});
  --ink: var(--text-color, {t['ink']});
  --ink2: color-mix(in srgb, var(--text-color, {t['ink']}) 62%, var(--background-color, {t['bg']}));
  --border: color-mix(in srgb, var(--text-color, {t['ink']}) 14%, var(--background-color, {t['bg']}));
  --home: {t['home']}; --away: {t['away']}; --neutral: {t['neutral']}; --outlier: {t['outlier']};
  --alta: {t['tier']['Alta']}; --media: {t['tier']['Media']}; --baja: {t['tier']['Baja']}; --badge-ink: {t['badge_ink']};
}}
.block-container {{ padding-top: 3.25rem; padding-bottom: 4rem; max-width: 1320px; }}
.brand {{ font-size: 0.875rem; font-weight: 700; color: var(--ink2); letter-spacing: 0.02em; margin-top: 8px; }}
.brand b {{ color: var(--ink); }}

/* Tiles: un héroe + cuatro secundarios */
.tiles {{ display: grid; grid-template-columns: 2fr repeat(4, minmax(0, 1fr)); gap: 12px; margin: 4px 0 20px 0; }}
.tile {{ background: var(--bg2); border: 1px solid var(--border); border-radius: 12px; padding: 16px 18px; min-height: 116px; min-width: 0; }}
.tile.hero {{ padding: 20px 22px; border-left: 4px solid var(--accent, var(--home)); }}
.tile .label {{ font-size: 0.75rem; font-weight: 600; letter-spacing: 0.04em; text-transform: uppercase; color: var(--ink2); margin-bottom: 6px; }}
.tile .value {{ font-size: 1.5rem; font-weight: 700; color: var(--ink); line-height: 1.1; overflow-wrap: anywhere; }}
.tile.hero .value {{ font-size: 2.5rem; font-weight: 800; letter-spacing: -0.02em; }}
.tile .value.empty {{ font-size: 1rem; font-weight: 600; color: var(--ink2); }}
.tile .sub {{ font-size: 0.85rem; color: var(--ink2); margin-top: 8px; line-height: 1.45; }}
.tile.hero .sub {{ font-size: 0.95rem; color: var(--ink); }}
.tier {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 0.72rem; font-weight: 700; letter-spacing: 0.02em; color: var(--badge-ink); vertical-align: middle; }}

/* Tarjeta de validación (paso 2) */
.match-card {{ background: var(--bg2); border: 1px solid var(--border); border-radius: 14px; padding: 16px 20px; margin: 8px 0 16px 0; }}
.match-card .meta {{ display: flex; justify-content: space-between; color: var(--ink2); font-size: 0.85rem; }}
.match-card .vs {{ text-align: center; margin-top: 12px; }}
.team-title {{ font-size: 1.35rem; font-weight: 800; color: var(--ink); }}

/* Cabecera de partido */
/* Los equipos tienen un ancho mínimo para que "Sevilla FC" no se parta a 1024 px; el centro se ajusta y envuelve. */
.mh {{ display: grid; grid-template-columns: minmax(180px, 1fr) minmax(0, 2fr) minmax(180px, 1fr); gap: 16px; align-items: center;
       background: var(--bg2); border: 1px solid var(--border); border-radius: 14px; padding: 18px 22px; margin: 4px 0 16px 0; }}
.mh .team {{ display: flex; align-items: center; gap: 14px; min-width: 0; }}
.mh .team.away {{ flex-direction: row-reverse; text-align: right; }}
.mh .crest {{ width: 44px; height: 44px; border-radius: 12px; flex: 0 0 44px; display: flex; align-items: center; justify-content: center;
             color: #FFFFFF; font-weight: 800; font-size: 1rem; letter-spacing: 0.02em; }}
.mh .name {{ font-size: 1.35rem; font-weight: 800; color: var(--ink); line-height: 1.15; overflow-wrap: break-word; }}
.mh .role {{ font-size: 0.72rem; color: var(--ink2); text-transform: uppercase; letter-spacing: 0.04em; margin-top: 2px; }}
.mh .center {{ text-align: center; color: var(--ink2); font-size: 0.85rem; line-height: 1.5; padding: 0 12px; }}
.mh .center .vs {{ font-size: 1rem; font-weight: 800; color: var(--ink); }}
.mh .foot {{ grid-column: 1 / -1; border-top: 1px solid var(--border); padding-top: 10px; font-size: 0.85rem; color: var(--ink2);
            display: flex; gap: 20px; flex-wrap: wrap; }}
.mh .foot b {{ color: var(--ink); font-weight: 600; }}

/* Login */
.login {{ background: var(--bg2); border: 1px solid var(--border); border-radius: 14px; padding: 24px 24px 4px; text-align: center; margin-top: 48px; }}
.login h3 {{ margin: 4px 0 0 0; font-size: 1.25rem; }}
.login p {{ color: var(--ink2); font-size: 0.9rem; margin: 4px 0 12px 0; }}

/* Números alineados en tablas HTML propias */
.num {{ font-variant-numeric: tabular-nums; }}

/* Parejas de gráficos: dos columnas solo si cada una tiene al menos 480 px; si no, se apilan */
[class*="st-key-pair_"] [data-testid="stHorizontalBlock"] {{ flex-wrap: wrap; row-gap: 16px; }}
[class*="st-key-pair_"] [data-testid="stColumn"] {{ flex: 1 1 480px !important; min-width: min(480px, 100%) !important; }}

/* Cartelera: cada partido es un botón a todo el ancho con su etiqueta en rejilla (hora · local · marcador · visitante · estado) */
.fx-head {{ margin: 18px 0 6px 0; }}
.fx-head h2 {{ font-size: 1.5rem; font-weight: 800; letter-spacing: -0.01em; color: var(--ink); margin: 0; padding: 0; }}
.fx-head p {{ color: var(--ink2); font-size: 0.9rem; margin: 2px 0 0 0; }}
.fx-league {{ display: flex; align-items: baseline; gap: 10px; margin: 18px 0 4px 0; padding: 0 14px 6px 14px; border-bottom: 1px solid var(--border);
              font-size: 0.8rem; font-weight: 700; letter-spacing: 0.04em; text-transform: uppercase; color: var(--ink2); }}
.fx-league .n {{ font-weight: 600; font-variant-numeric: tabular-nums; opacity: 0.75; }}
.st-key-fx_list, .st-key-fx_list [class*="st-key-fxg_"], .st-key-fx_list [data-testid="stVerticalBlock"] {{ gap: 2px !important; }}
.st-key-fx_list .stButton button {{ justify-content: stretch; text-align: left; min-height: 46px; padding: 8px 14px; border-radius: 10px;
              border: 1px solid transparent; background: transparent; color: var(--ink); transition: background-color 120ms ease-out, border-color 120ms ease-out; }}
.st-key-fx_list .stButton button:hover {{ background: var(--bg2); border-color: var(--border); color: var(--ink); }}
.st-key-fx_list .stButton button:active {{ background: var(--border); color: var(--ink); }}
.st-key-fx_list .stButton button:focus-visible {{ outline: 2px solid var(--home); outline-offset: 1px; }}
.st-key-fx_list .stButton button :not(p):not(p *) {{ width: 100%; max-width: 100%; flex: 1 1 auto; }}
.st-key-fx_list .stButton button p {{ display: grid; grid-template-columns: 52px minmax(0, 1fr) 64px minmax(0, 1fr) 200px; align-items: center;
              column-gap: 12px; margin: 0; font-size: 0.95rem; line-height: 1.3; }}
.st-key-fx_list .stButton button p code {{ background: none; padding: 0; font-family: inherit; font-size: 0.85rem; color: var(--ink2); font-variant-numeric: tabular-nums; }}
.st-key-fx_list .stButton button p strong {{ font-weight: 600; overflow-wrap: anywhere; }}
.st-key-fx_list .stButton button p strong:first-of-type {{ text-align: right; }}
.st-key-fx_list .stButton button p em {{ font-style: normal; font-weight: 700; text-align: center; font-variant-numeric: tabular-nums;
              background: var(--bg2); border: 1px solid var(--border); border-radius: 6px; padding: 2px 0; white-space: nowrap; }}
.st-key-fx_list .stButton button p span {{ text-align: right; font-size: 0.8rem; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
::selection {{ background: color-mix(in srgb, var(--home) 28%, transparent); }}

/* Celular y tableta estrecha: las rejillas propias pasan a dos columnas y la cabecera se apila */
@media (max-width: 760px) {{
  .block-container {{ padding-left: 0.85rem; padding-right: 0.85rem; padding-top: 3rem; }}
  .tiles {{ grid-template-columns: repeat(2, minmax(0, 1fr)) !important; gap: 8px; }}
  .tile {{ padding: 12px 12px; min-height: 0; }}
  .tile.hero {{ grid-column: 1 / -1; padding: 14px 16px; }}
  .tile .value {{ font-size: 1.25rem; }}
  .tile.hero .value {{ font-size: 2rem; }}
  .tile .sub, .tile.hero .sub {{ font-size: 0.82rem; }}
  .mh {{ grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 10px 8px; padding: 14px 14px; }}
  .mh .team {{ order: 1; gap: 8px; }}
  .mh .center {{ order: 2; grid-column: 1 / -1; padding: 0; }}
  .mh .foot {{ order: 3; gap: 6px 14px; }}
  .mh .crest {{ width: 34px; height: 34px; flex: 0 0 34px; border-radius: 10px; font-size: 0.82rem; }}
  .mh .name {{ font-size: 1.02rem; }}
  .match-card {{ padding: 12px 14px; }}
  .match-card .meta {{ flex-wrap: wrap; gap: 4px 12px; }}
  .team-title {{ font-size: 1.1rem; }}
  .brand {{ margin-top: 0; }}
  .fx-head h2 {{ font-size: 1.25rem; }}
  .fx-league {{ padding: 0 6px 6px 6px; }}
  .st-key-fx_list .stButton button {{ padding: 10px 6px; min-height: 56px; }}
  .st-key-fx_list .stButton button p {{ grid-template-columns: 44px minmax(0, 1fr) 54px; grid-template-areas: "time home score" "time away score" ". state state";
              column-gap: 10px; row-gap: 2px; }}
  .st-key-fx_list .stButton button p code {{ grid-area: time; }}
  .st-key-fx_list .stButton button p strong:first-of-type {{ grid-area: home; text-align: left; }}
  .st-key-fx_list .stButton button p strong:last-of-type {{ grid-area: away; }}
  .st-key-fx_list .stButton button p em {{ grid-area: score; }}
  .st-key-fx_list .stButton button p span {{ grid-area: state; text-align: left; font-size: 0.75rem; }}
}}
</style>"""


def inject_css(mode: Optional[str] = None) -> None:
    st.markdown(css(mode), unsafe_allow_html=True)


# ----------------------------------------------------------------------------
# Tiles
# ----------------------------------------------------------------------------
def tier_badge(tier: Optional[str], mode: Optional[str] = None) -> str:
    t = theme.tokens(mode or theme.current_mode())
    label = tier if tier in t["tier"] else "—"
    color = t["tier"].get(label, t["neutral"])
    return f"<span class='tier' style='background:{color}'>{label}</span>"


def hero_tile(label: str, value: Optional[str], sub: str = "", accent: Optional[str] = None) -> str:
    accent_css = f" style='--accent:{accent}'" if accent else ""
    if value is None:
        return f"<div class='tile hero'{accent_css}><div class='label'>{label}</div><div class='value empty'>Sin datos suficientes</div><div class='sub'>{sub}</div></div>"
    return f"<div class='tile hero'{accent_css}><div class='label'>{label}</div><div class='value'>{value}</div><div class='sub'>{sub}</div></div>"


def mini_tile(label: str, value: Optional[str], sub: str = "") -> str:
    if value is None:
        return f"<div class='tile'><div class='label'>{label}</div><div class='value empty'>Sin datos suficientes</div><div class='sub'>{sub}</div></div>"
    return f"<div class='tile'><div class='label'>{label}</div><div class='value'>{value}</div><div class='sub'>{sub}</div></div>"


def tiles_row(hero_html: str, minis: List[str]) -> None:
    st.markdown("<div class='tiles'>" + hero_html + "".join(minis) + "</div>", unsafe_allow_html=True)


# Compatibilidad con código previo
def kpi_tile(label: str, value: Optional[str], sub: str = "", accent: str = theme.NEUTRAL) -> str:
    return mini_tile(label, value, sub)


def kpi_grid(tiles: List[str]) -> None:
    st.markdown("<div class='tiles' style='grid-template-columns: repeat(5, minmax(0, 1fr))'>" + "".join(tiles) + "</div>", unsafe_allow_html=True)


# ----------------------------------------------------------------------------
# Secciones y textos
# ----------------------------------------------------------------------------
def section(title: str, help: Optional[str] = None) -> None:
    """Título de sección (h4 del tema) con la explicación en un tooltip, no en pantalla."""
    st.markdown(f"#### {title}", help=help)


def warning_list(warnings: List[str]) -> None:
    if not warnings:
        return
    with st.expander(f"Advertencias de la muestra ({len(warnings)})", expanded=False):
        st.markdown("\n".join(f"- {w}" for w in warnings))


def section_note(text: str) -> None:
    st.caption(text)


# ----------------------------------------------------------------------------
# Cabecera de partido
# ----------------------------------------------------------------------------
def _initials(name: str) -> str:
    words = [w for w in re.split(r"\s+", (name or "").strip()) if w]
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:3].upper()
    return (words[0][0] + words[-1][0]).upper()


_MONTHS = {1: "ene", 2: "feb", 3: "mar", 4: "abr", 5: "may", 6: "jun", 7: "jul", 8: "ago", 9: "sep", 10: "oct", 11: "nov", 12: "dic"}
_DAYS = {0: "lunes", 1: "martes", 2: "miércoles", 3: "jueves", 4: "viernes", 5: "sábado", 6: "domingo"}


def _fmt_start(start_time: Optional[str]) -> str:
    if not start_time:
        return "Fecha por confirmar"
    try:
        ts = pd.Timestamp(start_time)
        return f"{_DAYS[ts.day_of_week].capitalize()} {ts.day} de {_MONTHS[ts.month]} de {ts.year} · {ts.strftime('%H:%M')}"
    except Exception:
        return str(start_time)


def esc(value) -> str:
    """Escapa texto externo (nombres de la API) antes de interpolarlo en HTML."""
    return html_lib.escape(str(value if value is not None else ""), quote=True)


def match_header_html(result, mode: Optional[str] = None) -> str:
    """HTML de la tarjeta tipo marcador: equipos con color, competición, fecha, estadio, árbitro y bajas resumidas."""
    t = theme.tokens(mode or theme.current_mode())
    info = result.match_info or {}
    home, away = esc(result.home.name), esc(result.away.name)
    competition = info.get("competition") or ""
    try:
        from analysis.context import short_competition_name

        competition = short_competition_name(competition) if competition else ""
    except Exception:
        pass
    competition = esc(competition)
    referee = esc(info.get("referee")) if info.get("referee") else ""
    ref_txt = f"Árbitro <b>{referee}</b>" if referee else "Árbitro sin confirmar"
    if referee and result.referee_history:
        h = result.referee_history
        # misma definición que el panel de Contexto: amarillas de ambos equipos sumadas, por partido
        ref_txt += (f" · {theme.plural(h['matches_refereed'], 'partido', 'partidos')} en la base, "
                    f"{theme.fmt_num(h['avg_yellow_cards'], 1)} amarillas por partido (ambos equipos)")

    def _bajas(side: str) -> str:
        block = info.get(side) or {}
        n_m, n_d = len(block.get("missing", [])), len(block.get("doubtful", []))
        if not info.get("has_lineups"):
            return "sin información de bajas"
        return f"{theme.plural(n_m, 'baja', 'bajas')} · {theme.plural(n_d, 'duda', 'dudas')}"

    foot = [
        f"<span><b>{home}</b>: {_bajas('home')}</span>",
        f"<span><b>{away}</b>: {_bajas('away')}</span>",
        f"<span>Muestra <b>{result.home.n_available}</b> y <b>{result.away.n_available}</b> partidos · atípicos: <b>{result.settings.outlier_mode}</b></span>",
    ]
    html = f"""
<div class='mh'>
  <div class='team home'>
    <div class='crest' style='background:{t['home']}'>{esc(_initials(result.home.name))}</div>
    <div><div class='name'>{home}</div><div class='role'>Local</div></div>
  </div>
  <div class='center'>
    <div class='vs'>{competition or 'Partido'}</div>
    <div>{_fmt_start(info.get('start_time'))}</div>
    <div>{esc(info.get('venue') or '')}</div>
    <div>{ref_txt}</div>
  </div>
  <div class='team away'>
    <div class='crest' style='background:{t['away']}'>{esc(_initials(result.away.name))}</div>
    <div><div class='name'>{away}</div><div class='role'>Visitante</div></div>
  </div>
  <div class='foot'>{''.join(foot)}</div>
</div>"""
    return html


def match_header(result, mode: Optional[str] = None) -> None:
    st.markdown(match_header_html(result, mode), unsafe_allow_html=True)


# ----------------------------------------------------------------------------
# Tablas
# ----------------------------------------------------------------------------
def names_table(df: pd.DataFrame, columns: Optional[Dict[str, str]] = None, height: Optional[int] = None) -> None:
    """Muestra un DataFrame ocultando columnas de IDs y renombrando las que se indiquen."""
    if df is None or df.empty:
        st.caption("Sin datos para mostrar.")
        return
    view = df[[c for c in df.columns if not _ID_PATTERN.search(str(c)) and not str(c).startswith("_")]].copy()
    if columns:
        view = view[[c for c in columns if c in view.columns]].rename(columns=columns)
    for col in view.columns:
        if view[col].dtype == object and view[col].map(lambda v: isinstance(v, (list, tuple, set))).any():
            view[col] = view[col].map(lambda v: "; ".join(map(str, v)) if isinstance(v, (list, tuple, set)) else v)
    kwargs = {"height": int(height)} if height else {}
    st.dataframe(view, hide_index=True, width="stretch", **kwargs)


# ----------------------------------------------------------------------------
# Gráficos
# ----------------------------------------------------------------------------
def plot(fig, height: Optional[int] = None) -> None:
    """Dibuja una figura con nuestro layout como autoridad (theme=None) y sin barra de herramientas."""
    kwargs = {"height": int(height)} if height else {}
    st.plotly_chart(fig, width="stretch", theme=None, config={"displayModeBar": False, "responsive": True}, **kwargs)


def is_compact() -> bool:
    """Vista para celular: la elige el usuario en la barra lateral; por defecto se activa si el navegador es móvil."""
    if "sb_compact" in st.session_state:
        return bool(st.session_state["sb_compact"])
    try:
        agent = str(st.context.headers.get("User-Agent", ""))
    except Exception:  # sin contexto de petición (pruebas)
        return False
    return any(k in agent for k in ("Mobi", "Android", "iPhone"))


def pair(key: str):
    """Contenedor para dos columnas que se apilan solas cuando cada una quedaría por debajo de 480 px."""
    return st.container(key=f"pair_{key}")


# ----------------------------------------------------------------------------
# Tablas con column_config (porcentajes guardados × 100 para controlar decimales)
# ----------------------------------------------------------------------------
def pct_col(label: str, help: Optional[str] = None, width=None):
    kwargs = {"width": width} if width else {}
    return st.column_config.NumberColumn(label, format="%.1f%%", help=help, **kwargs)


def points_col(label: str, help: Optional[str] = None):
    return st.column_config.NumberColumn(label, format="%+.1f pts", help=help)


def signed_pct_col(label: str, help: Optional[str] = None):
    return st.column_config.NumberColumn(label, format="%+.1f%%", help=help)


def odd_col(label: str, help: Optional[str] = None):
    return st.column_config.NumberColumn(label, format="%.2f", help=help)


def text_col(label: str, width=None, help: Optional[str] = None, pinned: bool = False):
    kwargs = {"width": width} if width else {}
    if pinned:
        kwargs["pinned"] = True
    return st.column_config.TextColumn(label, help=help, **kwargs)


def data_table(df: pd.DataFrame, config: dict, height: Optional[int] = None, empty: str = "Sin datos para mostrar.") -> None:
    """`st.dataframe` con solo las columnas configuradas, en ese orden, sin índice."""
    if df is None or df.empty:
        st.caption(empty)
        return
    cols = [c for c in config if c in df.columns]
    kwargs = {"height": int(height)} if height else {}
    view = df[cols].reset_index(drop=True)
    # Streamlit muestra "None" en las celdas vacías. Una columna numérica con vacíos se pasa a texto ya formateado
    # (con "—" y alineada a la derecha); sin vacíos queda numérica con su formato printf (orden numérico correcto).
    cfg = {}
    for c in cols:
        conf = dict(config[c])
        tc = dict(conf.get("type_config") or {})
        if tc.get("type") == "number":
            values = pd.to_numeric(view[c], errors="coerce")
            digits = re.search(r"\.(\d+)f", tc.get("format") or "")
            if digits:  # evita "-0.0" al redondear valores casi nulos
                values = values.round(int(digits.group(1))) + 0.0
            if values.isna().any():
                fmt = tc.get("format") or "%g"
                view[c] = values.map(lambda v, f=fmt: "—" if pd.isna(v) else f % v)
                conf = dict(st.column_config.TextColumn(conf.get("label"), help=conf.get("help"), width=conf.get("width")))
                conf["alignment"] = "right"
            else:
                view[c] = values
        elif tc.get("type") == "text":
            view[c] = view[c].map(lambda v: "—" if v is None or (isinstance(v, float) and pd.isna(v)) else v)
        cfg[c] = conf
    st.dataframe(view, column_config=cfg, hide_index=True, width="stretch", **kwargs)


def x100(series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce") * 100.0


def band_text(p05, p95) -> str:
    return theme.fmt_band(p05, p95)


# ----------------------------------------------------------------------------
# Estado de cuotas
# ----------------------------------------------------------------------------
def _local_time(value) -> str:
    if value is None or value == "":
        return "hora sin dato"
    try:
        ts = pd.Timestamp(value)
        if ts.tzinfo is None:
            ts = ts.tz_localize("UTC")
        return ts.tz_convert("America/Bogota").strftime("%d/%m %H:%M")
    except Exception:
        return str(value)


def candidate_label(c: dict) -> str:
    """Partido de la casa para el selector manual: "nombre · día hora" (sin ids)."""
    return f"{c.get('name') or 'Partido sin nombre'} · {_local_time(c.get('start'))}"


def odds_status_text(result) -> str:
    """Una línea: de dónde salen las cuotas o por qué no hay."""
    from analysis.odds import missing_text

    odds = getattr(result, "odds", None)
    if odds is None:
        if not getattr(result, "is_scheduled", False):
            return "Cuotas: solo se buscan para partidos programados; este ya empezó o terminó."
        if not getattr(result.settings, "fetch_odds", True):
            return "Cuotas: la búsqueda está desactivada en la barra lateral."
        return "Cuotas: Rushbet y BetPlay no respondieron."
    if odds.status == "sin_partido":
        return "Cuotas: no se encontró el partido en Rushbet ni en BetPlay; se puede elegir a mano en 'Cuotas y valor'."
    detail = missing_text(odds)
    if odds.status != "ok":
        return "Cuotas: Rushbet y BetPlay no respondieron" + (f" ({detail})." if detail else ".")
    houses = sorted(set(odds.odds["house"].dropna())) if odds.odds is not None and not odds.odds.empty else []
    manual = getattr(result.settings, "odds_event_id", None) is not None
    how = "elegido a mano" if manual else "emparejado automáticamente"
    when = _local_time(odds.fetched_at) if odds.fetched_at is not None else "hora sin dato"
    if getattr(odds, "saved", False):
        return (f"Cuotas de {' y '.join(houses) or 'la casa'} · última cuota guardada el {when} (hora de Colombia): la consulta "
                "de ahora falló" + (f" ({detail})" if detail else "") + ". Confírmala en la casa.")
    return (f"Cuotas de {' y '.join(houses) or 'la casa'} · partido {how}: {odds.event_name or 'sin nombre'} · "
            f"consultadas el {when} (hora de Colombia)." + (f" Falta {detail}." if detail else ""))
