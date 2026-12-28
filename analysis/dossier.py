# analysis/dossier.py
"""Paquete IA: Markdown completo y legible por una IA, JSON estructurado y ZIP con CSVs.

Reglas: nombres, nunca IDs, en el Markdown y en los CSV; porcentajes con 1 decimal; cuotas y lambdas con 2.
En el JSON los IDs solo viven dentro de `_ids`. El Markdown trae resumen ejecutivo e índice al inicio y existe en dos
tamaños: "completo" (escaleras de líneas y otras cuotas de la casa) y "compacto".
"""
from __future__ import annotations

import io
import json
import logging
import re
import unicodedata
import zipfile
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, List, Optional

import numpy as np
import pandas as pd

from analysis import count_engine as ce
from analysis import models as m
from analysis import player_discipline as pdis
from analysis import players as plr
from analysis import summaries as sm
from analysis import tracking
from analysis import value as value_mod
from analysis.confidence import SIGNAL_WINDOW
from analysis.text import plural
from core import mixing
from core.template import PROMPT

log = logging.getLogger(__name__)


def _prompt_block(result) -> str:
    """El prompt como cita Markdown (cada línea con «> »)."""
    return "\n".join(f"> {line}" if line else ">" for line in PROMPT.split("\n")) + "\n"


def _S(fn, *args, **kwargs) -> str:
    """Ejecuta una sección; si falla, el paquete sale igual con un aviso en su lugar (y la traza queda en el log)."""
    try:
        return fn(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001 - una sección rota nunca debe impedir la exportación
        log.exception("Fallo en la sección %s del paquete", getattr(fn, "__name__", fn))
        return (f"_Sección no disponible por un error interno ({type(exc).__name__}: {_cell(str(exc))[:200]}). "
                "El resto del paquete sigue siendo válido._\n")


SIZES = ("completo", "compacto", "candidatas")
MAX_CANDIDATES = 20
MAX_NEAR_CANDIDATES = 6
MAX_TOKENS_FULL = 60000
MAX_TOKENS_COMPACT = 20000
MAX_COMPACT_MARKET_ROWS = 60
LINE_MARKET_RE = re.compile(
    r"^(?:(?:ft|ht|2h)\.(?:ou|home_totals|away_totals)|count\.[a-z]+_(?:total|home|away)(?:_(?:ht|2h))?)\.-?\d+(?:\.\d+)?\.(?:over|under)$")
MAX_OTHER_ODDS = 150
FAMILY_ORDER = ["resultado", "handicap", "goles", "equipo", "mitades", "tiros", "corners", "faltas", "tarjetas"]
FAMILY_LABEL = {
    "resultado": "Resultado", "handicap": "Hándicap", "goles": "Goles", "equipo": "Goles por equipo", "mitades": "Mitades",
    "tiros": "Tiros y remates", "corners": "Córners", "faltas": "Faltas", "tarjetas": "Tarjetas",
    "jugadores": "Jugadores",
}
FLAG_ORDER = {f: i for i, f in enumerate(value_mod.FLAGS)}
PERIOD_NAME = {"FT": "Tiempo completo", "1T": "Primer tiempo", "2T": "Segundo tiempo"}
PERIOD_SEQ = ["FT", "1T", "2T"]
FULL_MARKET_FAMILIES = {"resultado", "handicap", "mitades"}
COUNT_LABEL = {"sot": "Tiros a puerta", "shots": "Remates", "corners": "Córners", "fouls": "Faltas", "cards": "Tarjetas (amarilla 1, roja 2)"}
LADDER_GOALS_RE = re.compile(r"^(ft|ht|2h)\.(ou|home_totals|away_totals)\.(-?\d+(?:\.\d+)?)\.over$")
LADDER_COUNT_RE = re.compile(r"^count\.([a-z]+)_(total|home|away)(?:_(?:ht|2h))?\.(-?\d+(?:\.\d+)?)\.over$")
LADDER_SCOPE = {"ou": "total", "home_totals": "home", "away_totals": "away", "total": "total", "home": "home", "away": "away"}
LADDER_TRIM = (0.10, 0.90)
ID_COLUMN_PATTERN = re.compile(r"(_id$|^id$|^date_key$)")
MAX_PLAYERS_IN_MD = 60
MIN_RATE_MINUTES = 90          # con menos, un solo remate da tasas absurdas
MIN_BENCH = 7
JSON_NAME = "datos_completos.json"
MAX_PLAYERS_COMPACT = 24
TOKENS_PER_CHAR = 0.27  # estimación conservadora para español con tablas


# ----------------------------------------------------------------------------
# Formato
# ----------------------------------------------------------------------------
def sanitize_filename(s: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", ascii_text).strip("_")
    return cleaned[:40] or "equipo"


def _pct(p) -> str:
    if p is None or (isinstance(p, float) and not np.isfinite(p)):
        return "—"
    return f"{float(p) * 100:.1f}%"


def _odd(p) -> str:
    if p is None or (isinstance(p, float) and not np.isfinite(p)) or p <= 0:
        return "—"
    return f"{min(1.0 / float(p), 100.0):.2f}"


def _num(x, nd: int = 2) -> str:
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "—"
    try:
        return f"{float(x):.{nd}f}"
    except (TypeError, ValueError):
        return "—"


def _int(x) -> str:
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "—"
    try:
        return str(int(round(float(x))))
    except (TypeError, ValueError):
        return "—"


def _date(x) -> str:
    try:
        ts = pd.Timestamp(x)
    except Exception:
        return "sin fecha"
    return "sin fecha" if pd.isna(ts) else ts.strftime("%Y-%m-%d")


def _cell(x) -> str:
    return str(x).replace("|", "/").replace("\n", " ")


def _md_table(headers: List[str], rows: Iterable[Iterable]) -> str:
    rows = [list(r) for r in rows]
    if not rows:
        return "_Sin datos._\n"
    out = ["| " + " | ".join(_cell(h) for h in headers) + " |", "|" + "---|" * len(headers)]
    for r in rows:
        out.append("| " + " | ".join(_cell(c) for c in r) + " |")
    return "\n".join(out) + "\n"


def _df_table(df: pd.DataFrame) -> str:
    if df is None or df.empty:
        return "_Sin datos._\n"
    return _md_table(list(df.columns), df.itertuples(index=False))


def _drop_ids(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame() if df is None else df.copy()
    keep = [c for c in df.columns if not ID_COLUMN_PATTERN.search(str(c)) and not str(c).startswith("_")]
    out = df[keep].copy()
    for col in out.columns:
        if out[col].dtype == object and out[col].map(lambda v: isinstance(v, (list, tuple, set))).any():
            out[col] = out[col].map(lambda v: "; ".join(map(str, v)) if isinstance(v, (list, tuple, set)) else v)
    return out


def _records(df: pd.DataFrame) -> list:
    if df is None or df.empty:
        return []
    return json.loads(df.to_json(orient="records", date_format="iso", force_ascii=False))


def package_stats(md: str) -> Dict[str, float]:
    """Tamaño del paquete para que el usuario sepa si cabe en el contexto de su IA."""
    return {"kb": round(len(md.encode("utf-8")) / 1024, 1), "tokens": int(len(md) * TOKENS_PER_CHAR)}


# ----------------------------------------------------------------------------
# Nombres de archivo
# ----------------------------------------------------------------------------
def _dossier_date(result) -> str:
    if result.fixture_date is not None:
        return pd.Timestamp(result.fixture_date).strftime("%Y%m%d")
    if result.match_info and result.match_info.get("start_time"):
        try:
            return pd.Timestamp(result.match_info["start_time"]).strftime("%Y%m%d")
        except Exception:
            pass
    return pd.Timestamp(result.generated_at).strftime("%Y%m%d")


def dossier_filenames(result) -> Dict[str, str]:
    base = f"{sanitize_filename(result.home.name)}_vs_{sanitize_filename(result.away.name)}_{_dossier_date(result)}"
    return {"md": f"dossier_{base}.md", "md_candidatas": f"candidatas_{base}.md", "json": f"dossier_{base}.json",
            "zip": f"datos_{base}.zip"}


# ----------------------------------------------------------------------------
# Secciones Markdown
# ----------------------------------------------------------------------------
def _exec_summary_section(result) -> str:
    e = sm.executive_summary(result)
    home, away = result.home.name, result.away.name
    lines = [
        f"- **Goles esperados (modelo mezcla, tiempo completo):** {home} {_num(e['lam_home'])} · {away} {_num(e['lam_away'])} · total {_num(e['lam_home'] + e['lam_away'])}.",
    ]
    if e["top_signals"]:
        parts = [f"{s['label']} ({s['period']}) {_pct(s['prob'])}, intervalo {_pct(s['p05'])} a {_pct(s['p95'])}, nivel {s['tier']}" for s in e["top_signals"]]
        lines.append("- **Señales más firmes:** " + " · ".join(parts) + ".")
    else:
        lines.append("- **Señales más firmes:** ningún mercado entre 55% y 85% con esta muestra.")
    lines.append(f"- **Cuotas y valor:** {_odds_summary_line(result)}")
    lines.append(f"- **Bajas y dudas:** {home}: {e['bajas_home']} · {away}: {e['bajas_away']}.")
    lines.append(f"- **Muestra:** {e['n_home']} y {e['n_away']} partidos (n efectivo {_num(e['kish_home'], 1)} y {_num(e['kish_away'], 1)}); atípicos en modo {e['outlier_mode']}; "
                 f"ajuste por fuerza del rival {'aplicado' if e['strength_used'] else 'no aplicado'}.")
    lines.append(f"- **Advertencias:** {e['n_warnings']} (ver sección al final).")
    return "\n".join(lines) + "\n"


def _index_section(titles: List[str]) -> str:
    return "\n".join(f"{i}. {t}" for i, t in enumerate(titles, 1)) + "\n"


def _match_section(result) -> str:
    info = result.match_info or {}
    lines = [
        f"- **Local:** {result.home.name}",
        f"- **Visitante:** {result.away.name}",
        f"- **Competición:** {info.get('competition') or 'Desconocida'}",
        f"- **Fecha y hora:** {bogota_text(info['start_time']) if info.get('start_time') else 'Desconocida'}",
        f"- **Estadio:** {info.get('venue') or 'Desconocido'}",
    ]
    ref = info.get("referee")
    if ref:
        hist = result.referee_history
        if hist:
            lines.append(f"- **Árbitro:** {ref} (historial en la base: {plural(hist['matches_refereed'], 'partido', 'partidos')}, "
                         f"{_num(hist['avg_yellow_cards'])} amarillas y {_num(hist['avg_red_cards'])} rojas por partido, ambos equipos sumados)")
        else:
            lines.append(f"- **Árbitro:** {ref} (sin historial en la base)")
    else:
        lines.append("- **Árbitro:** sin información")
    if result.days_to_fixture:
        for name, d in result.days_to_fixture.items():
            if d is not None:
                lines.append(f"- **Descanso de {name} hasta el partido:** {plural(d, 'día', 'días')}")
    s = result.settings
    names = ce.names_text(_engine_names(result))
    own = f" {names[0].upper()}{names[1:]} de equipo no usan esa vida media ni ese modo de atípicos (ver Metodología)." if names else ""
    lines.append(f"- **Ajustes del análisis:** últimos {s.n_matches} partidos, vida media de recencia {s.half_life:g}, atípicos en modo {s.outlier_mode}, "
                 f"ajuste por rival {'activado' if s.adjust_strength else 'desactivado'}, bootstrap de {s.bootstrap_b} remuestreos, rho {s.rho:g}.{own}")
    return "\n".join(lines) + "\n"


def _lineups_section(result) -> str:
    info = result.match_info
    if not info or not info.get("has_lineups"):
        return "_Sin información de bajas ni alineación probable para este partido._\n"
    parts = []
    for side in ("home", "away"):
        block = info[side]
        parts.append(f"### {block['name']}")
        if block.get("starting"):
            tag = "probable" if block.get("is_probable") else "confirmada"
            parts.append(f"Alineación {tag} ({block.get('formation') or 'sin formación'}): " + ", ".join(block["starting"]))
        parts.append("**Bajas**")
        parts.append(_md_table(["Jugador", "Posición", "Motivo", "Retorno esperado"],
                               [[p["name"], p.get("position") or "—", p.get("reason") or "—", p.get("expected_return") or "—"] for p in block["missing"]]))
        parts.append("**Dudas**")
        parts.append(_md_table(["Jugador", "Posición", "Motivo", "Retorno esperado"],
                               [[p["name"], p.get("position") or "—", p.get("reason") or "—", p.get("expected_return") or "—"] for p in block["doubtful"]]))
    return "\n".join(parts) + "\n"


def _signals_section(result) -> str:
    sig = result.signals
    if sig is None or sig.empty:
        return "_Ningún mercado entra en la ventana de utilidad (55% a 85%) con la muestra actual._\n"
    rows = [[r.label, r.period, _pct(r.prob), f"{_pct(r.p05)} a {_pct(r.p95)}", _odd(r.prob), r.tier, FAMILY_LABEL.get(r.family, r.family)]
            for r in sig.itertuples(index=False)]
    return ("Ordenadas por el límite inferior del intervalo. Solo mercados entre 55% y 85%, una línea por mercado y como mucho 3 por familia "
            "(las líneas extremas de cada mercado casi no pagan). Es certeza estadística, no valor frente a la casa.\n\n"
            + _md_table(["Mercado", "Período", "Probabilidad", "Intervalo 90%", "Cuota justa", "Nivel", "Familia"], rows))


def _team_context_section(block) -> str:
    s = block.sample.sort_values("match_date", na_position="last")
    rows = []
    for r in s.itertuples(index=False):
        g = lambda name, default=np.nan: getattr(r, name, default)  # noqa: E731
        fc = lambda a, b: f"{_int(g(a))} / {_int(g(b))}"  # noqa: E731
        rows.append([
            _date(g("match_date", None)), g("opponent_name", "—") or "—", g("competition_short", "—") or "—",
            "Local" if int(g("is_home", 0) or 0) == 1 else "Visitante",
            f"{_int(r.goals_for)} - {_int(r.goals_against)}", fc("goals_ht_for", "goals_ht_against"), fc("goals_2h_for", "goals_2h_against"),
            _num(g("xg_for")), _num(g("xg_against")),
            fc("shots_on_target_for", "shots_on_target_against"), fc("total_shots_for", "total_shots_against"),
            fc("corners_for", "corners_against"), fc("corners_ht_for", "corners_ht_against"), fc("corners_2h_for", "corners_2h_against"),
            fc("fouls_for", "fouls_against"), fc("yellow_cards_for", "yellow_cards_against"),
            _num(g("possession_for"), 0) + "%" if np.isfinite(float(g("possession_for", np.nan) or np.nan)) else "—",
            _int(g("rest_days")), (g("flag_reasons", "") or "—"), _num(g("w")),
        ])
    emp = block.empirical or {}
    head = (f"Partidos usados: {block.n_available}. Peso efectivo: {_num(block.n_eff, 1)} (n efectivo de Kish {_num(block.n_kish, 1)}). "
            f"Frecuencias observadas ponderadas: ambos marcan {_pct(emp.get('btts'))}, más de 1.5 goles {_pct(emp.get('over_1_5'))}, "
            f"más de 2.5 goles {_pct(emp.get('over_2_5'))}, portería a cero {_pct(emp.get('clean_sheet'))}, marcó {_pct(emp.get('scored'))}, "
            f"gol en el primer tiempo {_pct(emp.get('over_0_5_ht'))}.\n\n"
            "Columnas F / C = a favor / en contra; 1T y 2T = primer y segundo tiempo (goles y córners; vacío si la API no trae el dato). "
            "Peso = recencia × sede × competición × atípico; es el del promedio ponderado (la regresión de remates, tiros a puerta y "
            "córners usa sus propios pesos: ver Metodología).\n\n")
    return head + _md_table(
        ["Fecha", "Rival", "Competición", "Sede", "Resultado", "Goles 1T F / C", "Goles 2T F / C", "xG F", "xG C", "Tiros a puerta F / C",
         "Remates F / C", "Córners F / C", "Córners 1T F / C", "Córners 2T F / C",
         "Faltas F / C", "Amarillas F / C", "Posesión", "Descanso (días)", "Atípico", "Peso"], rows)


def _goal_minutes_section(result) -> str:
    parts = []
    for block in (result.home, result.away):
        t = sm.goal_minutes(result.events, block.team_id, block.sample["match_id"].tolist())
        parts.append(f"**{block.name}**")
        parts.append(_df_table(t))
    return "\n".join(parts)


def _strength_section(result) -> str:
    st = result.strengths
    status = ("Ajuste por fuerza del rival **aplicado** al modelo titular." if result.strength_used
              else f"Ajuste por fuerza del rival **no aplicado** (cobertura {result.strength_coverage:.0%}).")
    status += (" Los partidos de copa, internacionales o amistosos no se ajustan: la fuerza de un rival de otra división o "
               "de otra liga no es comparable.")
    if st is None or st.empty:
        return status + "\n\n_Sin datos de fuerza de rivales._\n"
    rows = [[r.team_name or "—", _int(r.matches_n), _num(r.ppg), _num(r.gf_pg), _num(r.ga_pg), _num(r.gd_pg)]
            for r in st.sort_values("gd_pg", ascending=False).itertuples(index=False)]
    return status + " Fuerza = últimos 15 resultados de cada rival.\n\n" + _md_table(
        ["Rival", "Partidos", "Puntos/partido", "Goles a favor/partido", "Goles en contra/partido", "Diferencia/partido"], rows)


def _outliers_section(result) -> str:
    mode = result.settings.outlier_mode
    explain = {"marcar": "solo se marcan (peso 1.0)", "atenuar": "se atenúan (peso 0.3)", "excluir": "se excluyen (peso 0)"}[mode]
    names = ce.names_text(_engine_names(result))
    full = f" En {names} de equipo cuentan completos (salen de la regresión)." if names else ""
    parts = [f"Modo aplicado: **{mode}**, los partidos atípicos {explain}.{full} Las estadísticas faltantes siempre pesan 0 en conteos.\n"]
    for name, table in ((result.home.name, result.outliers_home), (result.away.name, result.outliers_away)):
        parts.append(f"**{name}**")
        parts.append(_md_table(["Fecha", "Rival", "Competición", "Sede", "Resultado", "Motivo"],
                               [list(r) for r in table.itertuples(index=False)]) if not table.empty else "_Sin partidos atípicos._\n")
    return "\n".join(parts)


def _scores_method(result) -> str:
    """Renglón de «Marcadores»: dice de dónde salieron las mitades en este análisis (`aux["halves"]`)."""
    s = result.settings
    if result.aux.get("halves") == "partido":
        return (f"- Marcadores: Dixon-Coles con rho = {s.rho:g} para el partido completo. Las mitades salen de ese mismo marcador: "
                f"cada gol del partido cae en el 1T con la parte de arriba y en el 2T si no. Por eso 1T, 2T, Descanso/Final y «ambas "
                f"mitades» suman siempre lo que dice el partido completo (antes cada mitad tenía su propia tabla y no cuadraban).\n")
    return (f"- Marcadores: Dixon-Coles con rho = {s.rho:g} (FT y 1T); Poisson independiente para el 2T; "
            f"Descanso/Final desde la conjunta 1T × 2T.\n")


def _methodology_section(result) -> str:
    s = result.settings
    lam = result.aux["lambdas"]
    variants = ", ".join(k for k in lam["ft"].keys())
    return (
        f"- Muestra: últimos {s.n_matches} partidos por equipo (disponibles: {result.home.n_available} y {result.away.n_available}).\n"
        f"- Pesos por partido del promedio ponderado (goles, faltas, tarjetas y los conteos que no salgan de la regresión): "
        f"recencia exponencial (vida media {s.half_life:g} partidos) × sede (1.0 misma sede, 0.6 la otra) × "
        f"tier de competición (liga 1.0, copa 0.85, internacional 0.9, menor 0.5) × atípico (modo {s.outlier_mode}).\n"
        f"- Goles esperados (lambda): total del partido = media de ataque propio y defensa rival ponderada; reparto entre los dos equipos = "
        f"ataque × defensa rival / promedio de liga (así un ataque fuerte contra una defensa débil no se diluye). Shrinkage hacia el promedio de liga "
        f"({_prior_text(result)}) con k = {m.GOAL_SHRINK_K:g} partidos ficticios. Ajuste elegido con prueba retrospectiva sobre 181 partidos "
        f"de LaLiga, Premier y copas (error 1X2 de 0.623 a 0.605; el favorito pasó de recibir 42% a 48%, y gana el 48%). "
        f"Variantes disponibles: {variants}. Titular: mezcla (50% goles, 50% xG cuando hay xG). "
        f"Goles por mitad: 1T = {m.first_half_goal_share():.0%} de los goles esperados del partido y 2T = el resto, igual para los dos "
        f"equipos (es la parte de los goles que cae en el 1T en liga; entre equipos no se distingue del azar).\n"
        + _scores_method(result)
        + _count_method(result) +
        f"- Intervalos: bootstrap de {s.bootstrap_b} remuestreos de partidos (los pesos viajan con la fila; las líneas de "
        f"conteo se fijan con el estimador puntual), percentiles 5 y 95. En los goles de 1T y 2T cada remuestreo "
        f"mueve además la parte del 1T de cada equipo (desviación {m.first_half_share_sd():g}); esa banda se mide con una tabla por "
        f"mitad y se coloca, con su mismo ancho, alrededor del número publicado. "
        f"Nivel Alta: n efectivo ≥ 8, ancho ≤ 12 puntos y acuerdo entre variantes ≤ 10 puntos; Media: n ≥ 5 y ancho ≤ 20; si no, Baja. "
        f"El n efectivo es el de Kish, (Σw)²/Σw²: {result.home.name} {_num(result.home.n_kish, 1)}, {result.away.name} {_num(result.away.n_kish, 1)}.\n"
        f"- Fuerza de rivales: últimos 15 resultados de cada rival; ajuste multiplicativo acotado a [0.6, 1.6], solo en partidos "
        f"de liga (copas, internacionales y amistosos quedan con factor 1.0), {'aplicado' if result.strength_used else 'no aplicado'}.\n"
        + _methodology_extra(result)
    )


def _engine_names(result) -> List[str]:
    """Conteos de equipo que hoy salieron de la regresión, con el nombre de las tablas (vacío si ninguno)."""
    engine = (getattr(result, "aux", None) or {}).get("count_engine")
    return [ce.FAMILY_NAMES[f] for f in ce.FAMILIES if engine is not None and f in engine.log_means]


def count_source_rows(result) -> List[tuple]:
    """Filas (dato, fuente, detalle) del archivo corto: con qué cálculo salió cada conteo de equipo y los remates de jugador."""
    engine = (getattr(result, "aux", None) or {}).get("count_engine")
    used, rows = _engine_names(result), []

    def team(names) -> str:
        text = ce.names_text(names)
        return f"{text[0].upper()}{text[1:]} de equipo"

    if used:
        rows.append((team(used), "regresión con los últimos partidos de los dos equipos",
                     f"cada {engine.typical['half_life']:g} partidos el peso baja a la mitad; pesa menos la competición menor; roja temprana, "
                     "tiempo extra y goleadas cuentan completos; no la mueven los ajustes de vida media ni de atípicos"))
    skipped = engine.skipped if engine is not None else dict.fromkeys(ce.FAMILIES, "el cálculo nuevo no se pidió en este análisis")
    for why in dict.fromkeys(skipped.values()):
        rows.append((team(ce.FAMILY_NAMES[f] for f in ce.FAMILIES if skipped.get(f) == why),
                     "promedio ponderado, igual que goles, faltas y tarjetas", why))
    rows.append(("Remates y tiros a puerta de jugadores", "tasa por 90 minutos acercada a la de su posición",
                 f"cada {plr.SHOT_HALF_LIFE:g} partidos el peso baja a la mitad, en cualquier torneo; × minutos esperados"))
    return rows


def _count_method(result) -> str:
    """Cómo salió cada conteo: la regresión (`analysis/count_engine.py`) donde aplica y el promedio ponderado en lo demás."""
    engine = result.aux.get("count_engine")
    average = ("media ponderada de lo que hace un equipo y lo que recibe el otro; Binomial Negativa cuando la varianza supera "
               "1.1 × media, si no Poisson; el total del partido es la convolución de ambos equipos.")
    if engine is None or not engine.log_means:
        note = f" {engine.note()}." if engine is not None and engine.skipped else ""
        return f"- Conteos (remates, córners, faltas, tarjetas): {average}{note}\n"
    text = ce.names_text(_engine_names(result))
    note = f" {engine.note()}." if engine.skipped else ""
    if result.aux.get("runs") is not None:
        note = (" El total del partido, «quién tiene más» y las mitades se leen de 20.000 partidos simulados con los dos equipos "
                "ligados como se midió (quien remata más deja rematar menos al rival), para que el total no contradiga a los dos "
                "equipos; «quién remata más» en el partido completo y la línea de un equipo conservan su cuenta." + note)
    return (f"- {text[0].upper()}{text[1:]}: regresión de conteos con los últimos partidos de los dos equipos (vida media "
            f"{engine.typical['half_life']:g} partidos). Separa el ataque y la defensa de cada equipo y de cada rival que aparece, los "
            f"acerca al promedio cuando hay pocos datos y suma la ventaja típica de local. Cada mitad = total × su parte típica. "
            f"Binomial Negativa o Poisson según lo que mejor predijo partidos no vistos. Los controles de vida media, atípicos y "
            f"fuerza del rival no la cambian.{note}\n- Faltas y tarjetas: {average}\n")


def _prior_text(result) -> str:
    """Promedio de liga que el modelo usó de verdad (el de la competición si el prior de liga está activo)."""
    prior = (getattr(result, "league", None) or {}).get("prior") or {}
    used = bool(getattr(result.settings, "use_league_prior", True)) and prior.get("home") is not None
    h, a = (prior["home"], prior["away"]) if used else m.PRIORS["ft"]
    src = f"fuente: {prior.get('source', 'sin fuente')}" if used else "constantes globales"
    return f"{float(h):.2f} local, {float(a):.2f} visitante; {src}"


def _lambdas_section(result) -> str:
    return _df_table(sm.lambda_table(result.aux, result.home.name, result.away.name))


def _markets_section(result, size: str = "completo", row_cap: int = MAX_COMPACT_MARKET_ROWS) -> str:
    mk = result.markets
    if mk is None or mk.empty:
        return "_Sin mercados._\n"
    compact = size == "compacto"
    mez = mk[mk["variant"] == "mezcla"].copy()
    others = mk[mk["variant"] != "mezcla"]
    pivot = others.pivot_table(index="market_key", columns="variant", values="prob", aggfunc="first") if not others.empty else pd.DataFrame()
    odd_by_key = _odd_by_key(result)
    ranked = mez["ranked"].eq(True) if "ranked" in mez.columns else pd.Series(True, index=mez.index)
    omitted = 0
    if compact:
        lo, hi = SIGNAL_WINDOW
        in_window = mez["prob"].between(lo, hi)
        mez = mez[ranked & (mez["market_key"].isin(odd_by_key) | in_window)].copy()
        ev_low = {}
        v = getattr(result, "value", None)
        if v is not None and not v.empty:
            ev_low = dict(zip(v["market_key"], v["ev_low"]))
        mez["_odd"] = mez["market_key"].isin(odd_by_key)
        mez["_ev"] = mez["market_key"].map(ev_low).astype(float).fillna(-np.inf)
        mez["_dist"] = np.where(mez["prob"] < lo, lo - mez["prob"], np.where(mez["prob"] > hi, mez["prob"] - hi, 0.0))
        mez = mez.sort_values(["_odd", "_ev", "_dist"], ascending=[False, False, True], kind="stable")
        omitted = max(0, len(mez) - row_cap)
        mez = mez.head(row_cap)
        scope = (f"Vista compacta: máximo {row_cap} mercados con intervalo (rankeados) que tienen cuota de la casa o están entre 55% y 85%, "
                 "elegidos por (con cuota, EV pesimista, cercanía a esa ventana). Las cuotas están en «Cuotas y valor».")
        if omitted:
            scope += f" Se omitieron {plural(omitted, 'fila más', 'filas más')}; el tamaño completo las trae."
    else:
        mez = mez[(ranked | mez["family"].isin(FULL_MARKET_FAMILIES)) & ~mez["market_key"].map(lambda k: bool(LINE_MARKET_RE.match(str(k))))]
        scope = ("Mercados con intervalo (rankeados) más todas las filas de resultado, hándicap y mitades, sin los mercados de línea más/menos "
                 "(goles, goles por equipo y conteos), que están completos en «Escaleras por familia y período». Las cuotas de la casa están en «Cuotas y valor» y en las escaleras.")
    if mez.empty:
        return "_Sin mercados en esta vista._\n"
    parts = [scope + " Probabilidad = modelo mezcla; cuota justa = 1 / probabilidad (sin margen)."
             + ("" if compact else " Columnas de variantes: solo goles, solo xG y frecuencia observada en la muestra.")
             + " Intervalo y nivel solo donde hay bootstrap.\n"]
    for fam in FAMILY_ORDER:
        sub = mez[mez["family"] == fam]
        if sub.empty:
            continue
        parts.append(f"### {FAMILY_LABEL[fam]}")
        with_push = fam == "handicap"
        headers = ["Mercado", "Período", "Probabilidad", "Intervalo 90%", "Cuota justa", "Nivel"]
        if with_push:
            headers.append("Nula (push)")
        if not compact:
            headers += ["Solo goles", "Solo xG", "Observado"]
        rows = []
        sub = sub.assign(_p=sub["period"].map({"FT": 0, "1T": 1, "2T": 2}).fillna(3))
        for r in sub.sort_values(["_p", "label"], kind="stable").itertuples(index=False):
            extra = pivot.loc[r.market_key] if (not pivot.empty and r.market_key in pivot.index) else {}
            has_ci = np.isfinite(r.p05)
            row = [r.label, r.period, _pct(r.prob), f"{_pct(r.p05)} a {_pct(r.p95)}" if has_ci else "—", _odd(r.prob), r.tier if has_ci else "—"]
            if with_push:
                row.append(_pct(r.push) if np.isfinite(r.push) and r.push > 0 else "—")
            if not compact:
                row += [_pct(extra.get("goles")) if hasattr(extra, "get") else "—",
                        _pct(extra.get("xg")) if hasattr(extra, "get") else "—",
                        _pct(extra.get("empirico")) if hasattr(extra, "get") else "—"]
            rows.append(row)
        parts.append(_md_table(headers, rows))
    red = result.aux.get("red_card")
    if red is not None:
        parts.append(f"Probabilidad de al menos una expulsión en el partido: {_pct(red)}.\n")
    return "\n".join(parts)


def _scores_section(result) -> str:
    mat = result.aux["mats"]["ft"]
    home, away = result.home.name, result.away.name
    top = sm.top_scores(mat, home, away, n=8)
    top["Probabilidad"] = top["Probabilidad"].map(_pct)
    top["Cuota justa"] = top["Cuota justa"].map(lambda v: _num(v) if v is not None else "—")
    grid = sm.score_matrix_table(mat, home, away, max_goals=4)
    j = result.aux["ht_ft"]
    return ("**Marcadores más probables (tiempo completo)**\n\n" + _df_table(top)
            + f"\n**Matriz de marcadores (filas: goles de {home}; columnas: goles de {away})**\n\n" + _df_table(grid)
            + f"\n{home} gana ambas mitades {_pct(j['home_wins_both_halves'])} · {away} gana ambas mitades {_pct(j['away_wins_both_halves'])} · "
            f"gol en ambas mitades {_pct(j['goal_in_both_halves'])}.\n")


def _counts_section(result) -> str:
    t = sm.count_summary(result.aux, result.home.name, result.away.name)
    engine = result.aux.get("count_engine")
    note = f" {engine.note()}." if engine is not None and engine.skipped else ""
    return ("Media y cuantiles del total del partido por métrica, y distribución elegida para cada equipo. Cálculo: «regresión» usa los "
            "últimos partidos de los dos equipos y descuenta la fuerza de cada rival; «promedio» es la media ponderada de lo que hace "
            f"un equipo y lo que recibe el otro.{note} Las líneas más/menos están en Mercados.\n\n" + _df_table(t))


def _split_unlisted(p: pd.DataFrame, info: Optional[dict]) -> tuple:
    """(jugadores, nombres fuera de la lista del partido). Solo si la fuente ya dio titulares y banquillo de ese equipo."""
    if "player_id" not in p.columns:
        return p, []
    out = pd.Series(False, index=p.index)
    for side in ("home", "away"):
        block = (info or {}).get(side) or {}
        ids = block.get("_ids") or {}
        if len(ids.get("starting") or []) < 11 or len(ids.get("substitute") or []) < MIN_BENCH or block.get("team_id") is None:
            continue
        listed = {int(x) for k in ("starting", "substitute", "missing", "doubtful") for x in ids.get(k) or [] if x is not None}
        out |= (p["team_id"] == block["team_id"]) & ~p["player_id"].isin(listed)
    played = pd.to_numeric(p["minutes"], errors="coerce").fillna(0) > 0            # sin técnicos ni quien no jugó
    return p[~out], p.loc[out & played, "player_name"].tolist()


def _players_section(result, size: str = "completo", cap: Optional[int] = None) -> str:
    p = result.players
    if p is None or p.empty:
        return "_Sin datos de jugadores._\n"
    limit = cap or (MAX_PLAYERS_IN_MD if size != "compacto" else MAX_PLAYERS_COMPACT)
    p, unlisted = _split_unlisted(p, getattr(result, "match_info", None))
    show = p[p["apps"] >= 2]
    show = p if show.empty else show
    total = len(show)
    if total > limit:                       # si no caben todos, los que más minutos se espera que jueguen
        keep = pd.to_numeric(show["expected_minutes"], errors="coerce").fillna(0).sort_values(ascending=False, kind="stable").index[:limit]
        show = show[show.index.isin(keep)]
    notes = f"Se muestran {len(show)} de {total} jugadores" + ("" if total == len(show) else f"; los demás, en `{JSON_NAME}`") + ". "
    if unlisted:
        notes += f"Fuera de la tabla por no figurar en la lista publicada del partido: {', '.join(unlisted)}. "
    rows = []
    for r in show.itertuples(index=False):
        basis = getattr(r, "minutes_basis", "estimado: historial")
        estado = "No disponible (baja, sanción o no convocado)" if not r.available else (
            "Titular" if r.probable_starter else ("Suplente" if "suplente" in basis else
                                                  ("Ausente reciente" if r.recent_absent else "Disponible")))
        if r.available and getattr(r, "doubtful", False):
            estado += " · en duda"
        estado += f" · minutos: {basis}"
        rows.append([
            r.player_name, r.team_name, r.position, _int(r.apps), _int(r.starts), _int(r.minutes), _num(r.expected_minutes, 0),
            *(_num(x) if r.minutes >= MIN_RATE_MINUTES else "pocos min" for x in (
                r.total_shots_p90, r.shots_on_target_p90, r.goals_p90, r.xg_p90, r.key_passes_p90, r.fouls_committed_p90,
                r.yellow_cards_p90)), _num(r.rating_mean, 1),
            _pct(r.p_shot_1), _pct(r.p_shot_2), _pct(r.p_shot_3), _pct(r.p_sot_1), _pct(r.p_sot_2), _goal_text(r), _pct(r.p_foul_1),
            _pct(r.p_card), pdis.fouled_text(r), pdis.model_code(r),
            _factor_text(r), estado,
        ])
    return (notes + f"Con menos de {MIN_RATE_MINUTES} minutos en la muestra no se da tasa. "
            "Tasas cada 90 minutos ponderadas por recencia; gol y falta con Poisson y los minutos esperados de cada jugador "
            f"(mínimo {plr.MIN_APPS_FOR_PROPS} partidos en la muestra). Remates y tiros a puerta: recencia fija de {plr.SHOT_HALF_LIFE:g} partidos "
            "(no la mueve el control de vida media), tasa acercada a la de su posición y todos los casos de minutos de su papel. "
            "Minutos esperados: con alineación oficial o probable, el titular usa sus minutos como titular y el "
            "que no figura sus minutos como suplente; si no es la oficial, los minutos dicen «estimado». Bajas, sancionados y no "
            "convocados (deducidos solo con alineación oficial) quedan en 0 minutos y sin probabilidades. P(gol) mezcla goles y xG y se acerca a la tasa típica de la posición cuando hay pocos minutos "
            "(nadie queda en 0%); entre paréntesis, el intervalo 90% según los minutos jugados. Ajuste rival = factor aplicado a goles / remates / "
            "tiros a puerta / faltas / tarjetas por el rival y la sede de hoy (1.00 = sin cambio); en tarjetas con el modelo J+P, "
            "lo que las amarillas esperadas de su equipo hoy mueven su riesgo. P(tarjeta) = amarilla o roja. "
            + pdis.MD_LEGEND + "\n\n" + _md_table(
        ["Jugador", "Equipo", "Pos.", "PJ", "Titular", "Min", "Min esperados", "Remates/90", "Tiros a puerta/90", "Goles/90", "xG/90",
         "Pases clave/90", "Faltas/90", "Amarillas/90", "Valoración", "P(≥1 remate)", "P(≥2 remates)", "P(≥3 remates)",
         "P(≥1 tiro a puerta)", "P(≥2 tiros a puerta)", "P(gol)", "P(≥1 falta)", "P(tarjeta)", *pdis.MD_COLUMNS,
         "Ajuste rival (gol / remate / tiro a puerta / falta / tarjeta)", "Estado"], rows))


def _goal_text(r) -> str:
    lo, hi = getattr(r, "p_goal_lo", np.nan), getattr(r, "p_goal_hi", np.nan)
    if not (np.isfinite(r.p_goal) and np.isfinite(lo) and np.isfinite(hi)):
        return _pct(r.p_goal)
    return f"{_pct(r.p_goal)} ({_pct(lo)} a {_pct(hi)})"


def _factor_text(r) -> str:
    vals = [getattr(r, f"rival_factor_{k}", np.nan) for k in ("goals", "shots", "sot", "fouls", "cards")]
    own = pd.to_numeric(getattr(r, "card_match_factor", None), errors="coerce")       # la tarjeta con el modelo de jugadores
    vals[-1] = float(own) if pd.notna(own) else vals[-1]
    return "—" if not all(np.isfinite(v) for v in vals) else " / ".join(f"{v:.2f}" for v in vals)


def _shots_section(result) -> str:
    t = sm.shots_by_player(result.shots, min_shots=3)
    if t.empty:
        return "_Sin tiros con coordenadas en la muestra._\n"
    t = t.copy()
    t["xG"] = t["xG"].map(_num)
    t["xG por tiro"] = t["xG por tiro"].map(lambda v: _num(v, 3))
    t["Dentro del área (%)"] = t["Dentro del área (%)"].map(lambda v: _num(v, 1))
    return "Jugadores con al menos 3 tiros en la muestra. Dentro del área = profundidad del tiro en el último 17% del campo.\n\n" + _df_table(t)


def _warnings_section(result, cuts: Optional[List[str]] = None) -> str:
    lines = [f"- {w}" for w in result.warnings]
    if cuts:
        lines.append("- Paquete recortado por tamaño: " + "; ".join(cuts) + ".")
    return "\n".join(lines) + "\n" if lines else "_Sin advertencias._\n"


GLOSSARY = (
    "- **1X2**: 1 gana el local, X empate, 2 gana el visitante.\n"
    "- **Doble oportunidad**: cubre dos de los tres resultados.\n"
    "- **Empate anula (DNB)**: si empatan se devuelve la apuesta.\n"
    "- **Ambos marcan**: los dos equipos anotan al menos un gol.\n"
    "- **Más de / Menos de**: total de goles, tiros, córners, faltas o tarjetas por encima o por debajo de la línea.\n"
    "- **Cuota justa**: 1 / probabilidad, sin margen de casa.\n"
    "- **Intervalo 90%**: rango donde cae la probabilidad en el 90% de los remuestreos de la muestra. Mide solo el ruido de la muestra de partidos, no los errores del modelo ni de sus ajustes.\n"
    "- **Nivel**: Alta / Media / Baja según tamaño de muestra, ancho del intervalo y acuerdo entre modelos.\n"
    "- **xG**: goles esperados según la calidad de las ocasiones.\n"
    "- **Atípico**: partido con roja temprana, tiempo extra o competición menor; se marca y, según el modo, se atenúa o excluye. "
    "Una goleada solo se marca: no baja el peso.\n"
    "- **n efectivo (Kish)**: cuántos partidos 'plenos' aporta la muestra una vez ponderada.\n"
    "- **Cuota**: lo que paga la casa por unidad apostada (decimal: 2.10 devuelve 2.10 por 1 si se gana, incluida la apuesta).\n"
    "- **Probabilidad implícita**: 1 / cuota; incluye el margen de la casa, por eso las de un mercado suman más de 100%.\n"
    "- **Probabilidad de mercado sin margen**: la implícita reescalada para que las opciones de un mismo mercado sumen 100%.\n"
    "- **Margen**: ganancia de la casa incluida en las cuotas (suma de implícitas menos 100%).\n"
    "- **Ventaja (pts)**: probabilidad del modelo menos probabilidad de mercado sin margen, en puntos porcentuales.\n"
    "- **EV**: valor esperado por unidad apostada = probabilidad del modelo × cuota − 1.\n"
    "- **EV pesimista**: el EV usando el extremo inferior (P05) del intervalo del modelo. Si sigue siendo positivo, la ventaja resiste el ruido de la muestra, no el error del modelo.\n"
    "- **Valor firme**: EV pesimista > 0 con nivel distinto de Baja. El intervalo del 90% mide solo el ruido de la muestra de partidos, no los errores del modelo ni de sus ajustes; «firme» significa que la apuesta mantiene EV positivo en el extremo bajo de ese intervalo, no es una garantía.\n"
    "- **Sin prueba**: el cálculo daría valor, pero la familia de ese mercado aún no ha demostrado que acierta más que la casa; no se trata como valor y no lleva monto.\n"
    "- **Sin intervalo**: ventaja aparente en una fila sin intervalo del modelo (hándicap de línea entera, descanso/final, jugadores); no hay con qué confirmarla y no se trata como valor.\n"
    "- **Opinión**: la idea de fondo de una fila (por ejemplo «A favor de Elche», «Más córners»). Filas con la misma opinión son una sola apuesta.\n"
    "- **Cuarto de Kelly (una por opinión)**: fracción de la banca que maximiza el crecimiento, dividida entre 4 y calculada sobre la media entre modelo y mercado; solo la mejor fila de cada opinión lleva monto, con tope de 2% por apuesta y 10% en total.\n"
    "- **Prob. que exige la cuota**: 1 / cuota; si el evento ocurre menos que eso, la apuesta pierde a la larga.\n"
    "- **Observado**: aciertos de partidos oficiales de la muestra de cada equipo en los que la apuesta se habría cumplido (conteo simple, sin amistosos).\n"
    "- **Acuerdo**: cuántas fuentes (modelo, mercado sin margen, observado) superan la probabilidad que exige la cuota.\n"
    "- **Costo frente a la casa**: probabilidad de mercado sin margen × cuota − 1; el precio medio de apostar ese mercado.\n"
    "- **Hándicap asiático**: se suma una ventaja o desventaja de goles a un equipo; con línea entera, si el resultado ajustado empata la apuesta se devuelve.\n"
    "- **Nula (push)**: probabilidad de que el hándicap de línea entera termine empatado y se devuelva la apuesta; el 'Probabilidad' del hándicap ya la excluye.\n"
    "- **Bandera Revisar**: modelo y mercado difieren en más de 15 puntos, o mucho en proporción cuando la probabilidad es baja o alta (diferencia de logit > 0.75); lo probable es un error o falta de información del modelo, nunca se trata como valor.\n"
)


# ----------------------------------------------------------------------------
# Cuotas, valor y variables nuevas
# ----------------------------------------------------------------------------
def _odds_ok(result) -> bool:
    odds = getattr(result, "odds", None)
    return odds is not None and odds.status == "ok"


def _missing(odds) -> str:
    from analysis.odds import missing_text

    detail = missing_text(odds)
    return f" [{detail}]" if detail else ""


def _odds_reason(result) -> str:
    """Una línea que explica por qué no hay cuotas."""
    odds = getattr(result, "odds", None)
    if odds is not None and odds.status == "sin_partido":
        n = len(odds.candidates or [])
        extra = (f" (había {plural(n, 'partido candidato', 'partidos candidatos')} del mismo día, ninguno coincidió lo bastante)"
                 if n else "")
        return f"No se encontró este partido en Rushbet ni BetPlay{extra}{_missing(odds)}: no hay cuotas ni valor; solo probabilidades del modelo."
    if odds is not None and odds.status == "sin_respuesta":
        return f"Rushbet y BetPlay no respondieron al consultar las cuotas{_missing(odds)}: no hay cuotas ni valor; solo probabilidades del modelo."
    if not getattr(result, "is_scheduled", False):
        return "Partido no programado (ya se jugó o no tiene fecha futura): no se consultan cuotas; solo probabilidades del modelo."
    if not getattr(result.settings, "fetch_odds", True):
        return "La búsqueda de cuotas está desactivada en los ajustes: no hay cuotas ni valor; solo probabilidades del modelo."
    return "Las casas no devolvieron información: no hay cuotas ni valor; solo probabilidades del modelo."


def _odds_summary_line(result) -> str:
    if not _odds_ok(result):
        return _odds_reason(result)
    v = result.value
    if v is None or v.empty:
        return "hay cuotas de la casa pero ninguna coincide con un mercado modelado."
    counts = v["flag"].value_counts()
    leads = int(v["opinion_lead"].astype(bool).sum()) if "opinion_lead" in v.columns else 0
    return (f"{plural(len(v), 'mercado con cuota', 'mercados con cuota')}: {int(counts.get('Valor firme', 0))} valor firme, "
            f"{int(counts.get('Valor posible', 0))} valor posible, {int(counts.get('Sin prueba', 0))} sin prueba, {int(counts.get('Sin intervalo', 0))} sin intervalo, "
            f"{int(counts.get('Revisar', 0))} para revisar; {plural(leads, 'opinión distinta', 'opiniones distintas')} con valor "
            "(ver «Cuotas y valor»).")


def _odd_by_key(result) -> Dict[str, float]:
    v = getattr(result, "value", None)
    if v is None or v.empty:
        return {}
    return {str(k): float(o) for k, o in zip(v["market_key"], v["odd"]) if pd.notna(o)}


def _ev(x) -> str:
    return "—" if x is None or not np.isfinite(x) else f"{float(x) * 100:+.1f}%"


def _pts(x) -> str:
    return "—" if x is None or not np.isfinite(x) else f"{float(x) * 100:+.1f}"


def _sorted_value(value: pd.DataFrame) -> pd.DataFrame:
    v = value.copy()
    v["_f"] = v["flag"].map(FLAG_ORDER).fillna(len(FLAG_ORDER))
    return v.sort_values(["_f", "ev_low"], ascending=[True, False], na_position="last", kind="stable").drop(columns="_f")


def _tier_text(r) -> str:
    """Nivel solo si hubo bootstrap (p05 y p95 finitos); si no, «sin intervalo»."""
    return r.tier if np.isfinite(r.p05) and np.isfinite(r.p95) else "sin intervalo"


def _stake_text(r) -> str:
    """Monto solo en la fila líder de cada opinión (una apuesta por opinión); «—» en el resto."""
    stake = getattr(r, "stake_quarter_kelly", np.nan)
    try:
        stake = float(stake)
    except (TypeError, ValueError):
        stake = np.nan
    return _pct(stake) if np.isfinite(stake) and stake > 0 else "—"


def _opinion_text(r) -> str:
    op = getattr(r, "opinion", None)
    return "—" if op is None or (isinstance(op, float) and not np.isfinite(op)) else str(op)


def _obs_text(r, side: str) -> str:
    """«12 de 17 (70.6%)» para el equipo `side` (home / away); «—» sin partidos válidos."""
    n = pd.to_numeric(getattr(r, f"obs_{side}_n", 0), errors="coerce")
    hits = pd.to_numeric(getattr(r, f"obs_{side}_hits", 0), errors="coerce")
    if not np.isfinite(n) or n <= 0 or not np.isfinite(hits):
        return "—"
    return f"{int(hits)} de {int(n)} ({_pct(hits / n)})"


def _agreement_text(r) -> str:
    of = pd.to_numeric(getattr(r, "agreement_of", np.nan), errors="coerce")
    ag = pd.to_numeric(getattr(r, "agreement", np.nan), errors="coerce")
    return "—" if not np.isfinite(of) or of <= 0 or not np.isfinite(ag) else f"{int(ag)} de {int(of)}"


def _fair_text(r) -> str:
    """Probabilidad de mercado sin margen; «≈» y el margen usado cuando es estimada (oferta de un solo lado)."""
    if not np.isfinite(r.fair_market):
        return f"{_pct(r.implied)} (con margen)"
    if getattr(r, "fair_estimated", False) is True or getattr(r, "fair_estimated", False) == 1:
        return f"≈ {_pct(r.fair_market)} (margen estimado {_pct(getattr(r, 'margin_used', np.nan))})"
    return _pct(r.fair_market)


def _value_note(r) -> str:
    notes = []
    if bool(r.approx):
        notes.append("aprox.")
    if bool(r.niche):
        notes.append("nicho")
    eq = getattr(r, "equivalents", "")
    if isinstance(eq, str) and eq:
        notes.append(f"misma apuesta, peor precio: {eq}")
    return ", ".join(notes) if notes else "—"


BOGOTA = timezone(timedelta(hours=-5), "America/Bogota")   # Colombia: UTC−5 todo el año, sin horario de verano


def bogota_text(ts) -> str:
    """Fecha y hora en Bogotá. Una hora sin zona se toma como hora del servidor (así la guarda `datetime.now()`)."""
    t = pd.Timestamp(ts).to_pydatetime()
    return t.astimezone(BOGOTA).strftime("%Y-%m-%d %H:%M") + " (hora de Bogotá)"


def _fetched_text(odds) -> str:
    ts = getattr(odds, "fetched_at", None)
    if ts is None:
        return "hora desconocida"
    try:
        return bogota_text(ts)
    except Exception:
        return "hora desconocida"


def _player_review_lines(result) -> str:
    """Nombres de jugador de la casa: cuántos se resolvieron y cuáles quedaron fuera (nunca se pide confirmar)."""
    from core.template import names_lines

    return "\n".join(names_lines((getattr(getattr(result, "odds", None), "names", None) or {}).values()))


def _odds_section(result) -> str:
    if not _odds_ok(result):
        return _odds_reason(result) + "\n"
    odds = result.odds
    houses = ", ".join(sorted({str(h) for h in odds.odds["house"].dropna().unique()})) or "sin casas"
    head = [
        f"- **Partido emparejado en la casa:** {odds.event_name or 'sin nombre'} (coincidencia de nombres {_num(odds.match_score * 100, 0)}%).",
        f"- **Casas con cuotas:** {houses}. **Cuotas consultadas:** {_fetched_text(odds)} (cuotas prepartido; pueden haber cambiado).",
        "- **Aviso:** las comparaciones de tarjetas son aproximadas (la casa cuenta amarilla 1 y roja 2; el modelo cuenta amarillas) y nunca son valor firme.",
    ]
    v = result.value
    guard = value_mod.value_guard(v)["warnings"]
    if guard:
        head = [f"- **Atención, distancia al mercado:** {w}." for w in guard] + head
    if v is None or v.empty:
        return "\n".join(head) + "\n\n_Hay cuotas de la casa, pero ninguna coincide con un mercado que el modelo calcule._\n" + \
            _player_review_lines(result)
    rows = []
    for r in _sorted_value(v).itertuples(index=False):
        rows.append([
            r.label, r.period, _pct(r.prob), f"{_pct(r.p05)} a {_pct(r.p95)}" if np.isfinite(r.p05) else "—", _tier_text(r),
            _num(r.odd), r.house, _pct(getattr(r, "required_prob", r.implied)), _fair_text(r), _pct(getattr(r, "prob_blend", np.nan)), _ev(getattr(r, "cost", np.nan)),
            _obs_text(r, "home"), _obs_text(r, "away"), _agreement_text(r),
            _pts(r.edge), _ev(r.ev), _ev(r.ev_low), _stake_text(r), _opinion_text(r), r.flag, _value_note(r),
        ])
    guide = (
        "\n\nCómo leerla: Prob. que exige la cuota = 1 / cuota: lo mínimo que debe ocurrir el evento para no perder a la larga. "
        "Prob. mercado sin margen = probabilidad implícita de la cuota tras quitar el margen de la casa; si la oferta es de un solo lado se marca con «≈» y "
        "se estima con el margen típico de esa familia en este mismo partido (jugadores: al menos 10%), y esa fila nunca es Valor firme. "
        "Costo frente a la casa = Prob. mercado × cuota − 1: lo que se pierde en promedio por unidad apostada si el mercado tiene razón "
        "(−3% es barato, −10% es caro). Observado = en cuántos partidos oficiales de la muestra de cada equipo se habría cumplido la apuesta "
        "(aciertos de partidos válidos; sin amistosos ni partidos sin el dato; el visitante se mira desde su papel de visitante del mercado). "
        "Son conteos sin ponderar y sin ajustar por rival: sirven para contrastar al modelo, no para sustituirlo. "
        f"Acuerdo = cuántas de las fuentes disponibles (modelo, mercado sin margen, observado de ambos equipos sumados) superan la probabilidad que exige la cuota; "
        f"lo observado solo cuenta con {value_mod.OBS_MIN_N} partidos o más, y los mercados de jugador no tienen observado. Ventaja = Prob. modelo − Prob. mercado, en puntos. EV = Prob. modelo × cuota − 1. "
        "EV pesimista = lo mismo con el extremo inferior (P05) del intervalo del modelo. Apuestas equivalentes (doble oportunidad y hándicap +0.5, 1X2 y hándicap −0.5, empate anula y hándicap 0) salen en una sola fila: "
        "la del mejor precio, con una única probabilidad de mercado; la Nota indica el otro mercado y su cuota. **Opinión** = la idea de fondo de la fila: varias filas con la "
        "misma opinión (Gana X, X empate anula, X hándicap −0.5, 2T Gana X…) son una sola apuesta, no varias. **Cuarto de Kelly (una por opinión)** = % de la banca "
        "sugerido por la fórmula (sobre la media entre modelo y mercado) solo para la mejor fila de cada opinión; las demás muestran «—» y son alternativas, "
        f"no se suman; cada monto ya está limitado al {value_mod.MAX_STAKE_PER_BET:.0%} de la banca por apuesta y el total al {value_mod.MAX_TOTAL_STAKE:.0%}. "
        "**Valor firme** = EV pesimista > 0, nivel ≠ Baja, comparación no aproximada. El intervalo del 90% mide solo el ruido de la muestra de partidos, "
        "no los errores del modelo ni de sus ajustes: «firme» significa que la apuesta mantiene EV positivo en el extremo bajo de ese intervalo, no es una garantía. "
        "**Valor posible** = EV de la media modelo-mercado > 2%; **Sin prueba** = la fila sería Valor firme o Valor posible, pero la familia de ese mercado no ha "
        "pasado la prueba frente al mercado: no se trata como valor y no lleva monto; **Sin intervalo** = ventaja aparente, sin intervalo para confirmarla (no se trata como valor); "
        "**Revisar** = modelo y mercado difieren en más de 15 puntos o mucho en proporción (probable falta de información del modelo, no se trata como valor); "
        "**Sin valor** = el resto. Si el modelo se separa más de 8 puntos del mercado en el 1X2 o en el más/menos 2.5, todas las filas que dependen de esa "
        "opinión quedan como mucho en Valor posible. Normalmente el mercado es más preciso que el modelo: una ventaja grande suele ser un error del modelo. "
        "Las filas sin intervalo del modelo (Nivel «sin intervalo») no tienen EV pesimista y por eso nunca pueden ser Valor firme. "
        "Ordenada por bandera y EV pesimista.\n\n"
        + mixing.rule_text((getattr(result, "aux", None) or {}).get("weights")) + "\n"
    )
    return "\n".join(head) + guide + "\n" + _md_table(
        ["Mercado", "Período", "Prob. modelo", "Intervalo 90%", "Nivel", "Cuota", "Casa", "Prob. que exige la cuota", "Prob. mercado sin margen", "Prob. modelo + mercado",
         "Costo frente a la casa", f"Observado {result.home.name}", f"Observado {result.away.name}", "Acuerdo", "Ventaja (pts)", "EV",
         "EV pesimista", "Cuarto de Kelly (una por opinión)", "Opinión", "Bandera", "Nota"], rows) + (
        "\n" + _player_review_lines(result) if _player_review_lines(result) else "")


def _freshness(result) -> str:
    try:
        from analysis import freshness

        return freshness.check_result(result)["message"]
    except Exception:  # noqa: BLE001 - un aviso nunca rompe el paquete
        return ""


def _thresholds(result) -> dict:
    st = result.settings
    return {"min_prob": float(getattr(st, "target_min_prob", value_mod.TARGET_MIN_PROB)),
            "odd_min": float(getattr(st, "target_odd_min", value_mod.TARGET_ODD_MIN)),
            "odd_max": float(getattr(st, "target_odd_max", value_mod.TARGET_ODD_MAX)),
            "odd_floor": float(getattr(st, "target_odd_floor", value_mod.TARGET_ODD_FLOOR))}


def _player_note(result, market_key: str) -> str:
    """Minutos esperados y si es titular probable, para filas de jugador."""
    if not str(market_key).startswith("player."):
        return ""
    p = getattr(result, "players", None)
    parts = str(market_key).split(".")
    if p is None or p.empty or len(parts) < 4:
        return "jugador: confirmar alineación"
    from analysis.odds import normalize_player

    hit = p[p["player_name"].map(lambda n: normalize_player(n) if isinstance(n, str) else "") == parts[2]]
    if hit.empty:
        return "jugador: confirmar alineación"
    r = hit.iloc[0]
    starter = "titular probable" if bool(r["probable_starter"]) else "no figura como titular probable"
    return f"jugador: {_num(r['expected_minutes'], 0)} min esperados, {starter}"


def _candidate_rows(result, df: pd.DataFrame) -> list:
    rows = []
    for r in df.itertuples(index=False):
        notes = [n for n in (_player_note(result, r.market_key), _value_note(r) if _value_note(r) != "—" else "") if n]
        rows.append([r.label, r.period, _num(r.odd), r.house, _pct(r.required_prob), _pct(r.prob), _fair_text(r), _pct(getattr(r, "prob_blend", np.nan)),
                     _obs_text(r, "home"), _obs_text(r, "away"), _agreement_text(r), _ev(r.cost), _ev(r.ev), _tier_text(r),
                     r.flag, _opinion_text(r), "; ".join(notes) or "—"])
    return rows


def _candidates_no_odds(result, th: dict) -> str:
    """Sin cuotas: mercados con probabilidad del modelo en el rango útil y la cuota mínima a la que valdrían."""
    from analysis import observed as obs_mod
    from analysis.confidence import rank_signals

    mk = result.markets
    if mk is None or mk.empty:
        return "_Sin cuotas y sin mercados: no hay candidatas._\n"
    pool = rank_signals(mk, lower=th["min_prob"], upper=min(1.0 / th["odd_floor"], 0.99), top=MAX_CANDIDATES,
                        max_per_group=1, max_per_family=4)
    if pool.empty:
        return f"_Sin cuotas, y ningún mercado del modelo queda entre {_pct(th['min_prob'])} y {_pct(1.0 / th['odd_floor'])}._\n"
    obs = obs_mod.observed_frequencies(pool["market_key"], result.home.sample, result.away.sample).set_index("market_key")
    rows = []
    for r in pool.itertuples(index=False):
        o = obs.loc[r.market_key]
        rows.append([r.label, r.period, _pct(r.prob), f"{_pct(r.p05)} a {_pct(r.p95)}" if np.isfinite(r.p05) else "—", r.tier,
                     _obs_text(o, "home"), _obs_text(o, "away"), _odd(r.prob)])
    return ("Sin cuotas de la casa no hay costo ni acuerdo con el mercado. Se listan los mercados cuya probabilidad del modelo queda entre "
            f"{_pct(th['min_prob'])} y {_pct(1.0 / th['odd_floor'])} (uno por mercado), con lo observado y la **cuota mínima** a la que el modelo "
            "dejaría de perder (1 / probabilidad): por debajo de esa cuota no vale la pena.\n\n"
            + _md_table(["Selección", "Período", "Prob. modelo", "Intervalo 90%", "Nivel", f"Observado {result.home.name}",
                         f"Observado {result.away.name}", "Cuota mínima a tomar"], rows))


def _candidates_section(result) -> str:
    th = _thresholds(result)
    if not _odds_ok(result):
        return f"**Sin cuotas:** {_odds_reason(result)}\n\n" + _candidates_no_odds(result, th)
    v = result.value
    head = [f"- **Atención, distancia al mercado:** {w}." for w in value_mod.value_guard(v)["warnings"]]
    fresh = _freshness(result)
    if fresh:
        head.insert(0, f"- **Atención, datos por refrescar:** {fresh}")
    odds = result.odds
    head.append(f"- **Cuotas consultadas:** {_fetched_text(odds)}; partido en la casa: {odds.event_name or 'sin nombre'}.")
    cand = value_mod.candidates(v, th["min_prob"], th["odd_min"], th["odd_max"])
    near = value_mod.near_candidates(v, th["min_prob"], th["odd_min"], th["odd_max"], th["odd_floor"])
    head.append(f"- **Filtro:** probabilidad del modelo ≥ {_pct(th['min_prob'])} y cuota entre {_num(th['odd_min'])} y {_num(th['odd_max'])}. "
                f"Cumplen {len(cand)} de {0 if v is None else len(v)} filas con cuota. Orden: menor costo frente a la casa "
                "(costo más cercano a cero primero), luego más acuerdo.")
    guide = ("\nExige = 1 / cuota. Mercado = probabilidad de la casa sin margen («≈» = estimada, oferta de un solo lado). Modelo + mercado = promedio de las dos: "
             "es la estimación más prudente cuando el modelo y la casa no coinciden; si esa mezcla no supera lo que exige la cuota, la ventaja depende solo del modelo. Observado = aciertos de "
             "partidos oficiales de cada equipo. Acuerdo = cuántas fuentes (modelo, mercado, observado) superan lo que exige la cuota. "
             "Costo = prob. mercado × cuota − 1 (lo que cuesta apostar si el mercado tiene razón). Ventaja según modelo = prob. modelo × cuota − 1. "
             "Filas con la misma Opinión son una sola apuesta. Apuestas equivalentes ya vienen fusionadas con su mejor precio.\n")
    headers = ["Selección", "Período", "Cuota", "Casa", "Exige", "Modelo", "Mercado", "Modelo + mercado", f"Observado {result.home.name}",
               f"Observado {result.away.name}", "Acuerdo", "Costo", "Ventaja según modelo", "Nivel", "Bandera", "Opinión", "Nota"]
    parts = ["\n".join(head) + "\n" + guide]
    if cand.empty:
        parts.append("_Ninguna fila con cuota cumple el filtro en este partido._\n")
    else:
        if len(cand) > MAX_CANDIDATES:
            parts.append(f"Se muestran las {MAX_CANDIDATES} de menor costo.\n")
        parts.append(_md_table(headers, _candidate_rows(result, cand.head(MAX_CANDIDATES))))
    if not near.empty:
        parts.append(f"**Cerca del rango** (misma probabilidad mínima; cuota de {_num(th['odd_floor'])} a {_num(th['odd_min'])} o hasta "
                     f"{_num(th['odd_max'] + value_mod.NEAR_ODD_ABOVE)}):\n")
        parts.append(_md_table(headers, _candidate_rows(result, near.head(MAX_NEAR_CANDIDATES))))
    return "\n".join(parts)


def _blue_oceans_section(result) -> str:
    if not _odds_ok(result):
        return "Sin cuotas no hay océanos azules. " + _odds_reason(result) + "\n"
    b = result.blue_oceans
    if b is None or b.empty:
        return ("_Ningún mercado de nicho (córners, tarjetas, faltas, tiros, mitades, goles por equipo, hándicap, jugadores) muestra valor firme o posible "
                "con las cuotas actuales._\n")
    rows = [[r.label, r.period, FAMILY_LABEL.get(r.family, r.family), _opinion_text(r), _pct(r.prob), _tier_text(r), _num(r.odd), r.house,
             _pts(r.edge), _ev(r.ev_low), _stake_text(r), r.flag, _value_note(r)]
            for r in b.itertuples(index=False)]
    return ("Océanos azules = mercados menos vigilados donde modelo y casa discrepan a favor del modelo, con valor firme o posible; una fila por opinión "
            "(la mejor de cada idea), ordenadas por EV pesimista. Son los candidatos más frágiles: confirma muestra y nivel antes de usarlos. "
            "«Firme» solo dice que el EV resiste el ruido de la muestra, no el error del modelo.\n\n"
            + _md_table(["Mercado", "Período", "Familia", "Opinión", "Prob. modelo", "Nivel", "Cuota", "Casa", "Ventaja (pts)", "EV pesimista",
                         "Cuarto de Kelly (una por opinión)", "Bandera", "Nota"], rows))


def _h2h_section(result) -> str:
    h = result.h2h
    if h is None or h.empty:
        return "_Sin enfrentamientos previos entre ambos equipos en la base._\n"
    shown = h.copy()
    shown["córners"] = shown["córners"].map(_int)
    shown["tarjetas"] = shown["tarjetas"].map(_int)
    return ("Enfrentamientos directos presentes en la base, del más reciente al más antiguo. córners y tarjetas (amarillas) son el total de ambos equipos. "
            "Muestra pequeña: úsalo solo como contexto.\n\n" + _df_table(shown))


def _splits_section(result) -> str:
    sp = result.splits or {}
    parts = ["Medias ponderadas por equipo según jugara de local, de visitante o en total (goles, xG, córners y tarjetas amarillas propias). "
             "% goles 1T / 2T = reparto de los goles a favor entre mitades. Cada fila usa pocos partidos: lee la columna Partidos.\n"]
    any_rows = False
    for key, name in (("home", result.home.name), ("away", result.away.name)):
        df = sp.get(key)
        if df is None or df.empty:
            continue
        any_rows = True
        rows = []
        for r in df.to_dict("records"):
            rows.append([r["Condición"], _int(r["Partidos"]), _num(r["Goles a favor"]), _num(r["Goles en contra"]), _num(r["xG a favor"]),
                         _num(r["xG en contra"]), _num(r["Córners a favor"]), _num(r["Córners en contra"]), _num(r["Tarjetas"]),
                         _pct(r["% goles 1T"]), _pct(r["% goles 2T"])])
        parts.append(f"**{name}**")
        parts.append(_md_table(["Condición", "Partidos", "Goles a favor", "Goles en contra", "xG a favor", "xG en contra", "Córners a favor",
                                "Córners en contra", "Tarjetas", "% goles 1T", "% goles 2T"], rows))
    return "\n".join(parts) if any_rows else "_Sin datos para separar local y visitante._\n"


def _absence_section(result) -> str:
    ab = result.absence_impact or {}
    applied = any((ab.get(k) or {}).get("applied") for k in ("home", "away"))
    rows = []
    for key, name in (("home", result.home.name), ("away", result.away.name)):
        d = ab.get(key) or {}
        players = d.get("players") or []
        cut = d.get("lam_factor")
        rows.append([name, ", ".join(players) if players else "ninguno marcado como baja", _pct(d.get("goals_share")), _pct(d.get("xg_share")), _pct(d.get("minutes_share")),
                     f"×{_num(cut)}" if applied and cut is not None else "no aplicado"])
    note = ("El modelo **ya descontó** estas bajas de los goles esperados (mitad de lo que aportaban, con tope del 20%): no las descuentes otra vez."
            if applied else "El modelo **no** descuenta estas bajas de los goles esperados (ajuste apagado): tenlo en cuenta a criterio.")
    return ("Parte de los goles, xG y minutos de la muestra que aportaron los jugadores marcados como baja. Un porcentaje alto significa que el equipo "
            f"pierde producción reciente. {note}\n\n"
            + _md_table(["Equipo", "Bajas consideradas", "% de los goles", "% del xG", "% de los minutos", "Ajuste a sus goles esperados"], rows))


def _xg_section(result) -> str:
    xp = result.xg_performance or {}
    rows = []
    for key, name in (("home", result.home.name), ("away", result.away.name)):
        d = xp.get(key) or {}
        rows.append([name, _num(d.get("goals"), 0) if d.get("goals") is not None else "—", _num(d.get("xg")), _num(d.get("diff")) if d.get("diff") is not None else "—",
                     _int(d.get("matches")), d.get("note") or "—"])
    return ("Goles marcados menos xG acumulado en los partidos con ambos datos. Muy positivo = rinde por encima de las ocasiones (riesgo de regresión a la baja); "
            "muy negativo = rinde por debajo (puede mejorar). Con pocos partidos es ruido.\n\n"
            + _md_table(["Equipo", "Goles", "xG", "Diferencia", "Partidos con xG", "Lectura"], rows))


def _referee_section(result) -> str:
    r = result.referee or {}
    name = r.get("name") or (result.match_info or {}).get("referee")
    f = r.get("factors") or {}
    if not name and not f:
        return "_Sin información de árbitro para este partido; no se aplica factor._\n"
    prof, ref = r.get("profile"), r.get("reference") or {}
    lines = [f"- **Árbitro:** {name or 'manual, sin nombre'}."]
    if prof:
        lines.append(f"- **Perfil en la base ({plural(prof['matches'], 'partido', 'partidos')}, ambos equipos sumados por partido):** {_num(prof['cards_pg'])} amarillas, "
                     f"{_num(prof['fouls_pg'])} faltas y {_num(prof['reds_pg'])} rojas por partido.")
    else:
        lines.append("- **Perfil en la base:** sin historial de este árbitro.")
    if ref:
        lines.append(f"- **Referencia usada ({ref.get('source', 'sin fuente')}):** {_num(ref.get('cards_pg'))} amarillas, {_num(ref.get('fouls_pg'))} faltas y "
                     f"{_num(ref.get('reds_pg'))} rojas por partido.")
    applied = "aplicado a las medias del modelo" if r.get("applied", True) else "calculado pero desactivado en los ajustes (no altera el modelo)"
    lines.append(f"- **Factor (fuente: {f.get('source', 'sin datos')}, n = {_int(f.get('n'))}):** tarjetas ×{_num(f.get('cards', 1.0))}, "
                 f"faltas ×{_num(f.get('fouls', 1.0))}, rojas ×{_num(f.get('reds', 1.0))}; {applied}.")
    lines.append("- **Cómo se calcula:** (n × media del árbitro + 8 × referencia) / (n + 8) / referencia, acotado a [0.75, 1.35]; 1.00 es neutro. "
                 "Una entrada manual cuenta como n = 20 y tiene prioridad sobre el historial.")
    return "\n".join(lines) + "\n"


def _league_section(result) -> str:
    lg = result.league or {}
    if not lg:
        return "_Sin información de liga._\n"
    prior, cross = lg.get("prior") or {}, lg.get("cross") or {}
    n = prior.get("n")
    src = prior.get("source", "sin fuente")
    src_txt = {"liga completa": f"liga completa ({plural(n or 0, 'partido', 'partidos')} anteriores a este, de la temporada en curso y la anterior)",
               "base propia": f"base propia ({plural(n or 0, 'partido', 'partidos')} de esa competición)", "tabla": "tabla incluida con valores aproximados editables",
               "por defecto": "valores por defecto (competición desconocida)"}.get(src, src)
    lines = [
        f"- **Competición del partido:** {lg.get('prior_competition') or 'desconocida'}.",
        f"- **Promedio de goles de la liga usado como prior ({'activado' if lg.get('used', True) else 'desactivado: se usan constantes globales'}):** "
        f"{_num(prior.get('home'))} local y {_num(prior.get('away'))} visitante por partido; fuente: {src_txt}.",
        f"- **Liga dominante de cada equipo en su muestra:** {result.home.name}: {lg.get('home_league') or 'no determinada'} · {result.away.name}: {lg.get('away_league') or 'no determinada'}.",
    ]
    if cross.get("applied"):
        lines.append(f"- **Corrección entre ligas:** fuerza de liga {_num(cross.get('strength_home'))} vs {_num(cross.get('strength_away'))}; "
                     f"λ de {result.home.name} ×{_num(cross.get('factor_home'))} y de {result.away.name} ×{_num(cross.get('factor_away'))} "
                     f"({'aplicada' if getattr(result.settings, 'adjust_cross_league', True) else 'calculada pero desactivada en los ajustes'}).")
    else:
        lines.append(f"- **Corrección entre ligas:** no aplicada. {cross.get('note') or ''}".rstrip())
    lines.append("- **Límites:** la fuerza de liga es una tabla aproximada, no medida; la corrección está acotada a [0.80, 1.25], no toca los conteos "
                 "(tiros, córners, faltas, tarjetas) y, cuando las ligas difieren, la confianza de los mercados de goles se limita a Media.")
    return "\n".join(lines) + "\n"


def _methodology_extra(result) -> str:
    lg = result.league or {}
    prior = lg.get("prior") or {}
    f = (result.referee or {}).get("factors") or {}
    cross = lg.get("cross") or {}
    return (
        f"- Prior de liga: el promedio de goles al que se encoge cada lambda sale de la competición del partido "
        f"({_num(prior.get('home'))} local, {_num(prior.get('away'))} visitante; fuente: {prior.get('source', 'sin fuente')}); orden de preferencia: liga completa, base propia, tabla incluida y valores por defecto.\n"
        f"- Corrección entre ligas: {'aplicada' if cross.get('applied') else 'no aplicada'}. Usa una tabla aproximada de fuerza de liga, factor acotado a [0.80, 1.25], "
        f"no corrige los conteos y limita a Media la confianza de los mercados de goles cuando las ligas difieren.\n"
        f"- Árbitro: factor sobre tarjetas, faltas y probabilidad de roja (tarjetas ×{_num(f.get('cards', 1.0))}, faltas ×{_num(f.get('fouls', 1.0))}; fuente {f.get('source', 'sin datos')}), "
        f"encogido hacia la referencia y acotado a [0.75, 1.35].\n"
        f"- Valor: la cuota de la casa se limpia de margen cuando la oferta tiene todos sus lados; EV = probabilidad × cuota − 1; EV pesimista usa el P05 del intervalo, "
        f"que mide solo el ruido de la muestra (no el error del modelo ni de sus ajustes); 'Valor firme' exige EV pesimista > 0 y nivel ≠ Baja y no es una garantía; "
        f"'Revisar' marca diferencias de más de 15 puntos o de logit > 0.75 entre modelo y mercado; sin intervalo no hay valor confirmable ('Sin intervalo'). "
        f"Las filas se agrupan por opinión y solo la mejor de cada una lleva monto (cuarto de Kelly sobre la media entre modelo y mercado, total acotado al "
        f"{value_mod.MAX_TOTAL_STAKE:.0%}); si el 1X2 o el más/menos 2.5 del modelo se separan más de 8 puntos del mercado, esas filas quedan como mucho en Valor posible. "
        f"Valor firme, Valor posible y el monto solo se dan en familias de mercado que han pasado la prueba frente al mercado; en las demás la fila queda en 'Sin prueba'.\n"
        f"- Honestidad: el mercado suele ser más preciso que este modelo, que usa pocos partidos; una ventaja grande es más probable error del modelo que dinero fácil. "
        f"Mira la calibración histórica al final.\n"
        f"- Límites de mercados: hándicap de 1T y 2T solo hasta ±1.5; las escaleras de líneas se cortan donde la probabilidad de superar la línea sale del rango 3% a 97%; "
        f"hándicap asiático solo líneas .0 y .5 (la línea entera devuelve la apuesta si empata; 'Probabilidad' ya excluye la nula).\n"
    )


def _ladder_data(result) -> dict:
    """{(periodo, familia): {línea: {ámbito: (prob, clave)}}} desde la variante mezcla."""
    mk = result.markets
    out: dict = {}
    if mk is None or mk.empty:
        return out
    mez = mk[mk["variant"] == "mezcla"]
    for key, period, prob in zip(mez["market_key"], mez["period"], mez["prob"]):
        mg = LADDER_GOALS_RE.match(key)
        if mg:
            name, scope, line = "Goles", LADDER_SCOPE[mg.group(2)], float(mg.group(3))
        else:
            mc = LADDER_COUNT_RE.match(key)
            if not mc or mc.group(1) not in COUNT_LABEL:
                continue
            name, scope, line = COUNT_LABEL[mc.group(1)], LADDER_SCOPE[mc.group(2)], float(mc.group(3))
        out.setdefault((period, name), {}).setdefault(line, {})[scope] = (float(prob), key)
    return out


def _ladders_section(result, trim: bool = False, drop_periods=(), odd_only: bool = False) -> str:
    data = _ladder_data(result)
    if not data:
        return "_Sin escaleras de líneas._\n"
    odd_by_key = _odd_by_key(result)
    name_order = ["Goles"] + list(COUNT_LABEL.values())
    parts = ["Probabilidad de superar cada línea (más de) según el modelo; la de menos de es 1 − esa cifra. Entre paréntesis, la mejor cuota de la casa por «más de» "
             "cuando existe (c. = cuota). Solo líneas donde la probabilidad queda entre 3% y 97%."
             + (" Para no exceder el contexto se omiten las líneas sin cuota fuera del rango 10% a 90%." if trim and not odd_only else "")
             + (" Para no exceder el contexto solo se muestran las líneas con cuota de la casa." if odd_only else "")
             + (f" Se omiten las escaleras de: {', '.join(PERIOD_NAME[q] for q in PERIOD_SEQ if q in drop_periods)}." if drop_periods else "") + "\n"]
    home, away = result.home.name, result.away.name
    for period in PERIOD_SEQ:
        if period in drop_periods:
            continue
        for name in name_order:
            ladder = data.get((period, name))
            if not ladder:
                continue
            rows = []
            for line in sorted(ladder):
                cells, keep = [], False
                for scope in ("total", "home", "away"):
                    item = ladder[line].get(scope)
                    if item is None:
                        cells.append("—")
                        continue
                    p, key = item
                    odd = odd_by_key.get(key)
                    keep = keep or odd is not None or (not odd_only and LADDER_TRIM[0] <= p <= LADDER_TRIM[1])
                    cells.append(f"{_pct(p)} (c. {odd:.2f})" if odd is not None else _pct(p))
                if keep or not trim:
                    rows.append([f"{line:g}"] + cells)
            if rows:
                parts.append(f"### {name} — {PERIOD_NAME[period]}")
                parts.append(_md_table(["Línea", "Total", home, away], rows))
    return "\n".join(parts)


def _other_odds_section(result) -> str:
    if not _odds_ok(result):
        return "_Sin cuotas de la casa._ " + _odds_reason(result) + "\n"
    other = value_mod.unmapped_offers(result.odds.odds).drop_duplicates()
    if other.empty:
        return "_La casa no ofrece cuotas fuera de los mercados que el modelo calcula._\n"
    other = other.sort_values(["house", "criterion"], kind="stable")
    total = len(other)
    rows = [[r.house, r.criterion, _num(r.odd)] for r in other.head(MAX_OTHER_ODDS).itertuples(index=False)]
    note = f" Se muestran {MAX_OTHER_ODDS} de {total}." if total > MAX_OTHER_ODDS else ""
    return ("Ofertas de la casa que el modelo no calcula (no se comparan ni tienen valor asignado); solo informativas, sin probabilidad propia."
            + note + "\n\n" + _md_table(["Casa", "Oferta", "Cuota"], rows))


def _movement_section(result) -> str:
    mv = result.odds_movement
    if mv is None or mv.empty:
        return "_Sin historial de cuotas para este partido (hace falta analizarlo más de una vez antes del inicio)._\n"
    labels = {}
    if result.markets is not None and not result.markets.empty:
        labels = dict(zip(result.markets["market_key"], result.markets["label"]))
    moved = mv[(mv["last_odd"] - mv["first_odd"]).abs() > 1e-9].copy()
    if moved.empty:
        return "_Las cuotas guardadas no han cambiado entre análisis._\n"
    moved["_a"] = moved["change_pct"].abs()
    moved = moved.sort_values("_a", ascending=False).head(40)
    rows = [[labels.get(r.market_key, r.market_key), r.house, _num(r.first_odd), _num(r.last_odd), f"{float(r.change_pct):+.1f}%"] for r in moved.itertuples(index=False)]
    return ("Primera y última cuota guardada entre análisis de este partido; una cuota que baja suele indicar dinero entrante o noticias. "
            "Se muestran los 40 mercados con mayor cambio.\n\n" + _md_table(["Mercado", "Casa", "Primera cuota", "Última cuota", "Cambio"], rows))


def _calibration_data():
    """(calibración, filas del registro, pendientes) o (None, 0, 0) si el registro no se puede leer."""
    try:
        log = tracking.load_log()
        cal = tracking.calibration(log)
    except Exception:  # noqa: BLE001 - un registro ausente o roto nunca rompe el paquete
        return None, 0, 0
    pending = int(pd.to_numeric(log["outcome"], errors="coerce").isna().sum()) if log is not None and not log.empty and "outcome" in log.columns else 0
    return cal, 0 if log is None else len(log), pending


def _closing_block() -> str:
    try:
        cl = tracking.closing_line(tracking.load_log())
    except Exception:  # noqa: BLE001
        cl = None
    if cl is None or cl.empty:
        return ("**Frente a la cuota de cierre:** sin datos todavía. Hace falta volver a consultar las cuotas de un partido ya registrado "
                "(idealmente cerca del inicio) para comparar la cuota tomada con la última.\n")
    return ("**Frente a la cuota de cierre** (primera cuota consultada contra la última guardada del mismo mercado y casa; "
            "positivo = el primer precio era mejor que el cierre, que es la mejor señal de que una apuesta tenía valor):\n\n"
            + _md_table(["Familia", "Filas", "Primera cuota media", "Cuota de cierre media", "Diferencia media", "Mejor que el cierre"],
                        [[FAMILY_LABEL.get(r.family, r.family), _int(r.n), _num(r.avg_taken), _num(r.avg_close), _ev(r.avg_clv), _pct(r.beat_close)]
                         for r in cl.itertuples(index=False)]))


def _beats_closing_block() -> str:
    """Selecciones publicadas frente al cierre de bwin (otro proveedor), por familia y columna."""
    from core.settle import beats_closing

    try:
        t = beats_closing()
    except Exception:  # noqa: BLE001
        t = None
    if t is None or t.empty:
        return "**Selecciones publicadas frente al cierre de bwin:** sin datos todavía.\n"
    return ("**Selecciones publicadas frente al cierre de bwin** (cuota publicada × probabilidad de cierre sin margen − 1; "
            "positivo = mejor que el cierre):\n\n"
            + _md_table(["Familia", "Columna", "Selecciones", "Partidos", "Diferencia media"],
                        [[FAMILY_LABEL.get(r.family, r.family), r.column, _int(r.n), _int(r.matches), _ev(r.clv)] for r in t.itertuples(index=False)]))


def _versions_block() -> str:
    """La versión actual y, aparte, las anteriores: un cambio de versión nunca parece un historial vacío."""
    from analysis.pipeline import model_version

    try:
        t = tracking.by_version(tracking.load_log(), model_version())
    except Exception:  # noqa: BLE001
        return ""
    return "**Historial por versión del modelo**\n" + _md_table(
        ["Versión", "Partidos", "Predicciones", "Liquidadas", "Liquidadas con cuota", "Brier modelo", "Brier mercado"],
        [[r.version + (" (actual)" if r.current else ""), _int(r.matches), _int(r.n), _int(r.settled), _int(r.priced),
          _num(r.brier_model, 3), _num(r.brier_market, 3)] for r in t.itertuples(index=False)])


def _calibration_section(result) -> str:
    cal, total, pending = _calibration_data()
    if cal is not None:
        return _versions_block() + "\n" + _calibration_body(cal, total, pending)
    return _calibration_body(cal, total, pending)


def _calibration_body(cal, total: int, pending: int) -> str:
    if cal is None:
        return "sin dato: no se pudo leer el registro de predicciones (no significa que esté vacío).\n"
    if not cal.get("n"):
        return (f"Todavía no hay predicciones liquidadas ({total} registradas, {pending} pendientes): no se puede medir qué tanto acierta el "
                "modelo. Trátalo con cautela.\n")
    parts = [
        f"{plural(cal['n'], 'predicción liquidada', 'predicciones liquidadas')} en {plural(cal.get('n_matches', 0), 'partido', 'partidos')} "
        f"({plural(total, 'registrada', 'registradas')}, {plural(pending, 'pendiente', 'pendientes')}; un lado por mercado). "
        "Las predicciones de un mismo partido no son independientes: el tamaño real de la muestra se parece más al número de partidos. "
        f"**Brier {_num(cal['brier'], 3)}** (menor es mejor; "
        f"decir siempre 50% da 0.250) y log loss {_num(cal['log_loss'], 3)}. Si la probabilidad esperada y la observada difieren mucho en un tramo, "
        "no te fíes de las probabilidades de ese tramo. ROI = retorno medio por unidad apostando a la cuota registrada (solo filas con cuota).\n",
        "**Calibración por tramo de probabilidad**",
        _md_table(["Tramo", "Predicciones", "Esperada", "Observada"],
                  [[f"{_pct(r.bin_low)} a {_pct(r.bin_high)}", _int(r.n), _pct(r.expected), _pct(r.observed)] for r in cal["bins"].itertuples(index=False)]),
        "**Acierto por familia**",
        "Diferencia = acierto − probabilidad media (positiva: el modelo se queda corto en esa familia; negativa: promete de más). "
        "Brier del modelo frente al Brier del mercado sin margen, medidos sobre las mismas filas con cuota: si el del mercado es menor, "
        "en esa familia la casa predice mejor que el modelo.\n",
        _md_table(["Familia", "Predicciones", "Acierto", "Prob. media", "Diferencia", "Brier", "Filas con cuota", "Brier modelo (con cuota)",
                   "Brier mercado", "ROI"],
                  [[FAMILY_LABEL.get(r.family, r.family), _int(r.n), _pct(r.hit_rate), _pct(r.avg_prob), _pts(r.gap),
                    _num(r.brier, 3), _int(r.n_market), _num(r.brier_model_priced, 3), _num(r.brier_market, 3), _ev(r.roi)]
                   for r in cal["by_family"].itertuples(index=False)]),
        _closing_block(),
        _beats_closing_block(),
        "**Rendimiento por bandera**",
        _md_table(["Bandera", "Predicciones", "Acierto", "ROI"],
                  [[r.flag, _int(r.n), _pct(r.hit_rate), _ev(r.roi)] for r in cal["by_flag"].itertuples(index=False)]),
    ]
    return "\n".join(parts)


def build_markdown(result, include_json: bool = False, size: str = "completo") -> str:
    """Paquete IA. `size`: "completo" (anexo con todo), "compacto" (vista intermedia) o "candidatas" (resumen, bajas,
    candidatas filtradas por el perfil del apostador y contexto). `include_json=True` añade el JSON del análisis."""
    if size not in SIZES:
        raise ValueError(f"size debe ser uno de {SIZES}, no {size!r}")
    full = size == "completo"
    home, away = result.home.name, result.away.name

    payload = json.dumps(build_json(result), ensure_ascii=False, default=str) if include_json else None
    short = size == "candidatas"
    steps = (["trim", "otras", "2T", "1T", "odd_only"] if full else [] if short else ["jugadores", "mercados"])
    step_text = {
        "trim": "escaleras sin cuota fuera del rango 10% a 90%", "otras": "sección «Otras cuotas de la casa»",
        "2T": "escaleras del segundo tiempo", "1T": "escaleras del primer tiempo",
        "odd_only": "líneas de las escaleras sin cuota de la casa", "jugadores": "jugadores (solo los 10 primeros)",
        "mercados": "mercados principales (solo los 30 mejores)",
    }

    def compose(cuts: tuple) -> str:
        sections = [
            ("Resumen ejecutivo", _S(_exec_summary_section, result)),
            ("Partido y ajustes", _S(_match_section, result)),
            ("Bajas, dudas y alineación probable", _S(_lineups_section, result)),
            ("Candidatas", _S(_candidates_section, result)),
            ("Cuotas y valor", _S(_odds_section, result)),
            ("Océanos azules", _S(_blue_oceans_section, result)),
            ("Resumen de señales", _S(_signals_section, result)),
            (f"Contexto de {home}", _S(_team_context_section, result.home)),
            (f"Contexto de {away}", _S(_team_context_section, result.away)),
            ("Minuto de los goles", _S(_goal_minutes_section, result)),
            ("H2H", _S(_h2h_section, result)),
            ("Splits local/visitante y por mitad", _S(_splits_section, result)),
            ("Impacto de bajas", _S(_absence_section, result)),
            ("Rendimiento vs xG", _S(_xg_section, result)),
            ("Árbitro", _S(_referee_section, result)),
            ("Liga y corrección entre ligas", _S(_league_section, result)),
            ("Fuerza de rivales", _S(_strength_section, result)),
            ("Atípicos detectados", _S(_outliers_section, result)),
            ("Metodología y supuestos", _S(_methodology_section, result)),
            ("Lambdas por período y variante", _S(_lambdas_section, result)),
            ("Mercados completos" if full else "Mercados principales", _S(_markets_section, result, size, 30 if "mercados" in cuts else MAX_COMPACT_MARKET_ROWS)),
        ]
        if full:
            sections.append(("Escaleras por familia y período", _S(_ladders_section, 
                result, "trim" in cuts or "odd_only" in cuts,
                tuple(q for q, c in (("2T", "2T"), ("1T", "1T")) if c in cuts), "odd_only" in cuts)))
        sections += [
            ("Marcadores más probables", _S(_scores_section, result)),
            ("Conteos: medias, cuantiles y distribución", _S(_counts_section, result)),
            ("Jugadores", _S(_players_section, result, size, 10 if "jugadores" in cuts else None)),
            ("Tiros por jugador", _S(_shots_section, result)),
        ]
        if full and "otras" not in cuts:
            sections.append(("Otras cuotas de la casa", _S(_other_odds_section, result)))
        sections += [
            ("Movimiento de cuota", _S(_movement_section, result)),
            ("Calibración histórica del modelo", _S(_calibration_section, result)),
            ("Advertencias", _S(_warnings_section, result, [step_text[c] for c in steps if c in cuts])),
            ("Glosario", GLOSSARY),
        ]
        if short:
            keep = {"Resumen ejecutivo", "Partido y ajustes", "Bajas, dudas y alineación probable", "Candidatas", f"Contexto de {home}",
                    f"Contexto de {away}", "Impacto de bajas", "Calibración histórica del modelo", "Advertencias", "Glosario"}
            sections = [(t, b) for t, b in sections if t in keep]
        if payload is not None:
            sections.append(("Apéndice: datos en JSON", "Mismo análisis en formato estructurado (claves en inglés; los identificadores solo bajo `_ids`).\n\n```json\n" + payload + "\n```\n"))
        odds_note = ("las cuotas son las de Rushbet / BetPlay indicadas en «Cuotas y valor»" if _odds_ok(result)
                     else "no hay cuotas de casas para este partido")
        parts = [
            f"# Paquete IA: {home} vs {away}",
            _prompt_block(result),
            f"_Generado {bogota_text(result.generated_at)}. Tamaño {size}. Las probabilidades son del modelo; {odds_note}. "
            f"Nombres reales, sin identificadores. {len(sections)} secciones._\n",
        ]
        exec_title, exec_body = sections[0]
        parts += [f"## {exec_title}", exec_body, "## Índice", _S(_index_section, [t for t, _ in sections[1:]])]
        for title, body in sections[1:]:
            parts += [f"## {title}", body]
        return "\n".join(parts)

    limit = MAX_TOKENS_FULL if full else MAX_TOKENS_COMPACT
    if short:
        return compose(())
    cuts: tuple = ()
    md = compose(cuts)
    for step in steps:  # recorta de a un paso hasta caber
        if package_stats(md)["tokens"] <= limit:
            break
        cuts += (step,)
        md = compose(cuts)
    return md


# ----------------------------------------------------------------------------
# JSON
# ----------------------------------------------------------------------------
H2H_KEYS = {"Fecha": "date", "Competición": "competition", "Local": "home", "Marcador": "score", "Visitante": "away",
            "córners": "corners_total", "tarjetas": "yellow_cards_total"}
SPLIT_KEYS = {"Condición": "condition", "Partidos": "matches", "Goles a favor": "goals_for", "Goles en contra": "goals_against",
              "xG a favor": "xg_for", "xG en contra": "xg_against", "Córners a favor": "corners_for", "Córners en contra": "corners_against",
              "Tarjetas": "yellow_cards", "% goles 1T": "goals_share_1h", "% goles 2T": "goals_share_2h"}


def _jsonable(o):
    """Convierte DataFrames, numpy y fechas a tipos nativos de JSON (NaN -> null)."""
    if o is pd.NaT:
        return None
    if isinstance(o, pd.DataFrame):
        return _records(o)
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set)):
        return [_jsonable(v) for v in o]
    if isinstance(o, np.ndarray):
        return [_jsonable(v) for v in o.tolist()]
    if isinstance(o, (bool, np.bool_)):
        return bool(o)
    if isinstance(o, (int, np.integer)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        v = float(o)
        return v if np.isfinite(v) else None
    if isinstance(o, (pd.Timestamp, datetime)):
        return o.isoformat()
    return o


def _renamed_records(df, mapping: dict) -> list:
    if df is None or df.empty:
        return []
    return _records(df.rename(columns=mapping))


def _odds_json(result) -> dict:
    odds = getattr(result, "odds", None)
    out = {"status": "not_requested", "reason": None, "event_name": None, "match_score": None, "fetched_at": None, "houses": [],
           "candidates": [], "offers": [], "unmapped_offers": [], "_ids": {"event_id": None}}
    if odds is None:
        out["reason"] = _odds_reason(result)
        return out
    table = odds.odds if odds.odds is not None else pd.DataFrame()
    mapped = table[table["mapped"].eq(True)] if not table.empty else pd.DataFrame()
    out.update({
        "status": odds.status,
        "reason": None if odds.status == "ok" else _odds_reason(result),
        "event_name": odds.event_name,
        "match_score": _jsonable(odds.match_score),
        "fetched_at": _jsonable(odds.fetched_at),
        "houses": sorted({str(h) for h in table["house"].dropna().unique()}) if not table.empty else [],
        "candidates": [c.get("name") for c in (odds.candidates or []) if isinstance(c, dict) and c.get("name")],
        "offers": _records(_drop_ids(mapped)),
        "unmapped_offers": _records(value_mod.unmapped_offers(table).drop_duplicates()),
        "_ids": {"event_id": odds.event_id},
    })
    return out


def _calibration_json() -> dict:
    cal, total, pending = _calibration_data()
    if cal is None:
        return {"n": 0, "brier": None, "log_loss": None, "bins": [], "by_family": [], "by_flag": [], "logged": 0, "pending": 0}
    out = _jsonable(cal)
    out.update({"logged": int(total), "pending": int(pending)})
    return out


def _team_json(block, outliers: pd.DataFrame) -> dict:
    sample = _drop_ids(block.sample)
    return {
        "name": block.name,
        "n_available": int(block.n_available),
        "n_effective": float(block.n_eff),
        "n_kish": float(block.n_kish),
        "empirical_rates": {k: (None if v is None or not np.isfinite(v) else float(v)) for k, v in (block.empirical or {}).items()},
        "matches": _records(sample),
        "outliers": _records(outliers),
        "_ids": {"team_id": int(block.team_id)},
    }


def _lineups_json(result) -> dict:
    info = result.match_info
    if not info:
        return {"available": False}
    out = {"available": bool(info.get("has_lineups"))}
    for side in ("home", "away"):
        block = info.get(side) or {}
        out[side] = {k: v for k, v in block.items() if not k.startswith("_") and not k.endswith("_id")}
        out[side]["_ids"] = {**block.get("_ids", {}), **{k: v for k, v in block.items() if k.endswith("_id")}}
    return out


def _settings_json(settings) -> dict:
    raw = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in asdict(settings).items()}
    out = {k: v for k, v in raw.items() if not k.endswith("_id")}
    out["_ids"] = {k: v for k, v in raw.items() if k.endswith("_id")}
    return out


def build_json(result) -> dict:
    from db.migrations import SCHEMA_VERSION

    info = result.match_info or {}
    lam = result.aux["lambdas"]
    home, away = result.home.name, result.away.name
    return {
        "match": {
            "home": home, "away": away,
            "competition": info.get("competition"), "start_time": info.get("start_time"), "venue": info.get("venue"),
            "referee": info.get("referee"), "referee_history": result.referee_history,
            "days_to_fixture": result.days_to_fixture,
            "executive_summary": sm.executive_summary(result),
            "_ids": {"home_team_id": int(result.home.team_id), "away_team_id": int(result.away.team_id), "game_id": info.get("game_id")},
        },
        "lineups": _lineups_json(result),
        "signals": _records(_drop_ids(result.signals)),
        "teams": {"home": _team_json(result.home, result.outliers_home), "away": _team_json(result.away, result.outliers_away)},
        "goal_minutes": {home: _records(sm.goal_minutes(result.events, result.home.team_id, result.home.sample["match_id"].tolist())),
                         away: _records(sm.goal_minutes(result.events, result.away.team_id, result.away.sample["match_id"].tolist()))},
        "opponent_strength": {
            "used_in_model": bool(result.strength_used),
            "coverage": float(result.strength_coverage),
            "rivals": _records(_drop_ids(result.strengths)) if result.strengths is not None else [],
        },
        "outliers": {"mode": result.settings.outlier_mode, "home": _records(result.outliers_home), "away": _records(result.outliers_away)},
        "methodology": {
            "text": _methodology_section(result),
            "lambdas": {p: {v: {"lam_home": d["lam_home"], "lam_away": d["lam_away"], "n_eff_home": d["n_eff_home"], "n_eff_away": d["n_eff_away"], "available": d.get("available", True)}
                            for v, d in lam[p].items()} for p in lam},
            "rho": result.settings.rho, "priors": m.PRIORS, "shrink_k": m.GOAL_SHRINK_K, "goal_combine": m.GOAL_COMBINE, "red_card_probability": result.aux.get("red_card"),
        },
        "markets": _records(_drop_ids(result.markets)),
        "scores": {"top": _records(sm.top_scores(result.aux["mats"]["ft"], home, away, n=10)),
                   "matrix_pct": (np.round(result.aux["mats"]["ft"][:6, :6] * 100, 2)).tolist(),
                   "ht_ft": result.aux["ht_ft"]["ht_ft"],
                   "home_wins_both_halves": result.aux["ht_ft"]["home_wins_both_halves"],
                   "away_wins_both_halves": result.aux["ht_ft"]["away_wins_both_halves"],
                   "goal_in_both_halves": result.aux["ht_ft"]["goal_in_both_halves"]},
        "counts": _records(sm.count_summary(result.aux, home, away)),
        "players": _records(_drop_ids(result.players)),
        "shots_by_player": _records(sm.shots_by_player(result.shots, min_shots=1)),
        "warnings": list(result.warnings),
        "odds": _odds_json(result),
        "value": _records(_drop_ids(result.value)),
        "blue_oceans": _records(_drop_ids(result.blue_oceans)),
        "value_guard": _jsonable(value_mod.value_guard(result.value)),
        "league": _jsonable(result.league),
        "referee": _jsonable(result.referee),
        "h2h": _renamed_records(result.h2h, H2H_KEYS),
        "splits": {k: _renamed_records(v, SPLIT_KEYS) for k, v in (result.splits or {}).items()},
        "absence_impact": _jsonable(result.absence_impact),
        "xg_performance": _jsonable(result.xg_performance),
        "odds_movement": _records(result.odds_movement),
        "calibration": _calibration_json(),
        "_meta": {
            "generated_at": pd.Timestamp(result.generated_at).isoformat(),
            "settings": _settings_json(result.settings),
            "schema_version": SCHEMA_VERSION,
            "parlays": result.parlays,
        },
    }


# ----------------------------------------------------------------------------
# ZIP
# ----------------------------------------------------------------------------
def _csv_bytes(df: pd.DataFrame) -> bytes:
    return _drop_ids(df).to_csv(index=False).encode("utf-8-sig")


def _history_frame() -> pd.DataFrame:
    try:
        return tracking.load_log()
    except Exception:  # noqa: BLE001
        return pd.DataFrame(columns=tracking.LOG_COLUMNS)


def build_zip(result) -> bytes:
    names = dossier_filenames(result)
    partidos = pd.concat([result.home.sample, result.away.sample], ignore_index=True) if not result.home.sample.empty else result.away.sample
    files = {
        "partidos_equipo.csv": partidos,
        "jugadores.csv": result.players,
        "tiros.csv": result.shots,
        "eventos.csv": result.events,
        "mercados.csv": result.markets,
        "senales.csv": result.signals,
        "fuerza_rivales.csv": result.strengths,
        "cuotas.csv": result.odds.odds if getattr(result, "odds", None) is not None else None,
        "valor.csv": result.value,
        "historial.csv": _history_frame(),
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for fname, df in files.items():
            z.writestr(fname, _csv_bytes(df if df is not None else pd.DataFrame()))
        z.writestr(names["md"], build_markdown(result).encode("utf-8"))
        z.writestr(names["md_candidatas"], build_markdown(result, size="candidatas").encode("utf-8"))
        z.writestr(names["json"], json.dumps(build_json(result), ensure_ascii=False, indent=2, default=str).encode("utf-8"))
    return buffer.getvalue()
