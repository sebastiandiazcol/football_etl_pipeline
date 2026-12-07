# analysis/dossier.py
"""Paquete IA: Markdown completo y legible por una IA, JSON estructurado y ZIP con CSVs.

Reglas: nombres, nunca IDs, en el Markdown y en los CSV; porcentajes con 1 decimal; lambdas con 2.
En el JSON los IDs solo viven dentro de `_ids`. El Markdown trae resumen ejecutivo e índice al inicio.
"""
from __future__ import annotations

import io
import json
import re
import unicodedata
import zipfile
from dataclasses import asdict
from typing import Dict, Iterable, List

import numpy as np
import pandas as pd

from analysis import models as m
from analysis import summaries as sm

SUGGESTED_PROMPT = (
    "Actúa como analista cuantitativo de fútbol. Usa solo los datos de este documento. "
    "Señala la incertidumbre de cada conclusión. No inventes cuotas ni datos externos."
)
FAMILY_ORDER = ["resultado", "goles", "equipo", "mitades", "tiros", "corners", "faltas", "tarjetas"]
FAMILY_LABEL = {
    "resultado": "Resultado", "goles": "Goles", "equipo": "Goles por equipo", "mitades": "Mitades",
    "tiros": "Tiros y remates", "corners": "Córners", "faltas": "Faltas", "tarjetas": "Tarjetas",
}
ID_COLUMN_PATTERN = re.compile(r"(_id$|^id$|^date_key$)")
MAX_PLAYERS_IN_MD = 60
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
    return {"md": f"dossier_{base}.md", "json": f"dossier_{base}.json", "zip": f"datos_{base}.zip"}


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
        lines.append("- **Señales más firmes:** ningún mercado entre 55% y 92% con esta muestra.")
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
        f"- **Fecha y hora:** {info.get('start_time') or 'Desconocida'}",
        f"- **Estadio:** {info.get('venue') or 'Desconocido'}",
    ]
    ref = info.get("referee")
    if ref:
        hist = result.referee_history
        if hist:
            lines.append(f"- **Árbitro:** {ref} (historial en la base: {hist['matches_refereed']} partidos, "
                         f"{_num(hist['avg_yellow_cards'])} amarillas y {_num(hist['avg_red_cards'])} rojas por equipo y partido)")
        else:
            lines.append(f"- **Árbitro:** {ref} (sin historial en la base)")
    else:
        lines.append("- **Árbitro:** sin información")
    if result.days_to_fixture:
        for name, d in result.days_to_fixture.items():
            if d is not None:
                lines.append(f"- **Descanso de {name} hasta el partido:** {d} días")
    s = result.settings
    lines.append(f"- **Ajustes del análisis:** últimos {s.n_matches} partidos, vida media de recencia {s.half_life:g}, atípicos en modo {s.outlier_mode}, "
                 f"ajuste por rival {'activado' if s.adjust_strength else 'desactivado'}, bootstrap de {s.bootstrap_b} remuestreos, rho {s.rho:g}.")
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
        return "_Ningún mercado entra en la ventana de utilidad (55% a 92%) con la muestra actual._\n"
    rows = [[r.label, r.period, _pct(r.prob), f"{_pct(r.p05)} a {_pct(r.p95)}", _odd(r.prob), r.tier, FAMILY_LABEL.get(r.family, r.family)]
            for r in sig.itertuples(index=False)]
    return ("Ordenadas por el límite inferior del intervalo. Solo mercados entre 55% y 92%.\n\n"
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
            f"{_int(r.goals_for)} - {_int(r.goals_against)}", _num(g("xg_for")), _num(g("xg_against")),
            fc("shots_on_target_for", "shots_on_target_against"), fc("total_shots_for", "total_shots_against"),
            fc("corners_for", "corners_against"), fc("fouls_for", "fouls_against"), fc("yellow_cards_for", "yellow_cards_against"),
            _num(g("possession_for"), 0) + "%" if np.isfinite(float(g("possession_for", np.nan) or np.nan)) else "—",
            _int(g("rest_days")), (g("flag_reasons", "") or "—"), _num(g("w")),
        ])
    emp = block.empirical or {}
    head = (f"Partidos usados: {block.n_available}. Peso efectivo: {_num(block.n_eff, 1)} (n efectivo de Kish {_num(block.n_kish, 1)}). "
            f"Frecuencias observadas ponderadas: ambos marcan {_pct(emp.get('btts'))}, más de 1.5 goles {_pct(emp.get('over_1_5'))}, "
            f"más de 2.5 goles {_pct(emp.get('over_2_5'))}, portería a cero {_pct(emp.get('clean_sheet'))}, marcó {_pct(emp.get('scored'))}, "
            f"gol en el primer tiempo {_pct(emp.get('over_0_5_ht'))}.\n\n"
            "Columnas F / C = a favor / en contra. Peso = recencia × sede × competición × atípico.\n\n")
    return head + _md_table(
        ["Fecha", "Rival", "Competición", "Sede", "Resultado", "xG F", "xG C", "Tiros a puerta F / C", "Remates F / C", "Córners F / C",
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
    if st is None or st.empty:
        return status + "\n\n_Sin datos de fuerza de rivales._\n"
    rows = [[r.team_name or "—", _int(r.matches_n), _num(r.ppg), _num(r.gf_pg), _num(r.ga_pg), _num(r.gd_pg)]
            for r in st.sort_values("gd_pg", ascending=False).itertuples(index=False)]
    return status + " Fuerza = últimos 15 resultados de cada rival.\n\n" + _md_table(
        ["Rival", "Partidos", "Puntos/partido", "Goles a favor/partido", "Goles en contra/partido", "Diferencia/partido"], rows)


def _outliers_section(result) -> str:
    mode = result.settings.outlier_mode
    explain = {"marcar": "solo se marcan (peso 1.0)", "atenuar": "se atenúan (peso 0.3)", "excluir": "se excluyen (peso 0)"}[mode]
    parts = [f"Modo aplicado: **{mode}**, los partidos atípicos {explain}. Las estadísticas faltantes siempre pesan 0 en conteos.\n"]
    for name, table in ((result.home.name, result.outliers_home), (result.away.name, result.outliers_away)):
        parts.append(f"**{name}**")
        parts.append(_md_table(["Fecha", "Rival", "Competición", "Sede", "Resultado", "Motivo"],
                               [list(r) for r in table.itertuples(index=False)]) if not table.empty else "_Sin partidos atípicos._\n")
    return "\n".join(parts)


def _methodology_section(result) -> str:
    s = result.settings
    lam = result.aux["lambdas"]
    variants = ", ".join(k for k in lam["ft"].keys())
    return (
        f"- Muestra: últimos {s.n_matches} partidos por equipo (disponibles: {result.home.n_available} y {result.away.n_available}).\n"
        f"- Pesos por partido: recencia exponencial (vida media {s.half_life:g} partidos) × sede (1.0 misma sede, 0.6 la otra) × "
        f"tier de competición (liga 1.0, copa 0.85, internacional 0.9, menor 0.5) × atípico (modo {s.outlier_mode}).\n"
        f"- Goles esperados (lambda): media de ataque propio y defensa rival ponderada, con shrinkage hacia el promedio de liga "
        f"({m.PRIORS['ft'][0]:.2f} local, {m.PRIORS['ft'][1]:.2f} visitante) con k = {m.SHRINK_K:g} partidos ficticios. "
        f"Variantes disponibles: {variants}. Titular: mezcla (50% goles, 50% xG cuando hay xG). 1T y 2T reescaladas para sumar FT.\n"
        f"- Marcadores: Dixon-Coles con rho = {s.rho:g} (FT y 1T); Poisson independiente para el 2T; Descanso/Final desde la conjunta 1T × 2T.\n"
        f"- Conteos (tiros, córners, faltas, tarjetas): Binomial Negativa cuando la varianza supera 1.1 × media, si no Poisson; "
        f"el total del partido es la convolución de ambos equipos.\n"
        f"- Intervalos: bootstrap de {s.bootstrap_b} remuestreos de partidos (los pesos viajan con la fila; las líneas de "
        f"conteo se fijan con el estimador puntual), percentiles 5 y 95. "
        f"Nivel Alta: n efectivo ≥ 8, ancho ≤ 12 puntos y acuerdo entre variantes ≤ 10 puntos; Media: n ≥ 5 y ancho ≤ 20; si no, Baja. "
        f"El n efectivo es el de Kish, (Σw)²/Σw²: {result.home.name} {_num(result.home.n_kish, 1)}, {result.away.name} {_num(result.away.n_kish, 1)}.\n"
        f"- Fuerza de rivales: últimos 15 resultados de cada rival; ajuste multiplicativo acotado a [0.6, 1.6], "
        f"{'aplicado' if result.strength_used else 'no aplicado'}.\n"
        f"- Sin cuotas de casas: las cuotas mostradas son justas (1 / probabilidad), no de mercado.\n"
    )


def _lambdas_section(result) -> str:
    return _df_table(sm.lambda_table(result.aux, result.home.name, result.away.name))


def _markets_section(result) -> str:
    mk = result.markets
    if mk is None or mk.empty:
        return "_Sin mercados._\n"
    mez = mk[mk["variant"] == "mezcla"].copy()
    others = mk[mk["variant"] != "mezcla"]
    pivot = others.pivot_table(index="market_key", columns="variant", values="prob", aggfunc="first") if not others.empty else pd.DataFrame()
    parts = ["Probabilidad = modelo mezcla. Intervalo y nivel solo en los mercados principales. Columnas de variantes: solo goles, solo xG y frecuencia observada en la muestra.\n"]
    for fam in FAMILY_ORDER:
        sub = mez[mez["family"] == fam]
        if sub.empty:
            continue
        parts.append(f"### {FAMILY_LABEL[fam]}")
        rows = []
        for r in sub.sort_values(["period", "label"]).itertuples(index=False):
            extra = pivot.loc[r.market_key] if (not pivot.empty and r.market_key in pivot.index) else {}
            ic = f"{_pct(r.p05)} a {_pct(r.p95)}" if np.isfinite(r.p05) else "—"
            rows.append([
                r.label, r.period, _pct(r.prob), ic, _odd(r.prob), r.tier if np.isfinite(r.p05) else "—",
                _pct(extra.get("goles")) if hasattr(extra, "get") else "—",
                _pct(extra.get("xg")) if hasattr(extra, "get") else "—",
                _pct(extra.get("empirico")) if hasattr(extra, "get") else "—",
            ])
        parts.append(_md_table(["Mercado", "Período", "Probabilidad", "Intervalo 90%", "Cuota justa", "Nivel", "Solo goles", "Solo xG", "Observado"], rows))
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
    return ("Media y cuantiles del total del partido por métrica, y distribución elegida para cada equipo "
            "(Binomial Negativa cuando la varianza supera 1.1 × media). Las líneas más/menos están en Mercados.\n\n" + _df_table(t))


def _players_section(result) -> str:
    p = result.players
    if p is None or p.empty:
        return "_Sin datos de jugadores._\n"
    show = p[p["apps"] >= 2].head(MAX_PLAYERS_IN_MD)
    if show.empty:
        show = p.head(MAX_PLAYERS_IN_MD)
    rows = []
    for r in show.itertuples(index=False):
        estado = "No disponible (baja)" if not r.available else ("Probable titular" if r.probable_starter else ("Ausente reciente" if r.recent_absent else "Disponible"))
        rows.append([
            r.player_name, r.team_name, r.position, _int(r.apps), _int(r.starts), _int(r.minutes), _num(r.expected_minutes, 0),
            _num(r.total_shots_p90), _num(r.shots_on_target_p90), _num(r.goals_p90), _num(r.xg_p90), _num(r.key_passes_p90),
            _num(r.fouls_committed_p90), _num(r.yellow_cards_p90), _num(r.rating_mean, 1),
            _pct(r.p_sot_1), _pct(r.p_sot_2), _pct(r.p_goal), _pct(r.p_foul_1), _pct(r.p_card), estado,
        ])
    return ("Tasas cada 90 minutos ponderadas por recencia; props con Poisson y los minutos esperados de cada jugador "
            "(mínimo 2 apariciones).\n\n" + _md_table(
        ["Jugador", "Equipo", "Pos.", "PJ", "Titular", "Min", "Min esperados", "Remates/90", "Tiros a puerta/90", "Goles/90", "xG/90",
         "Pases clave/90", "Faltas/90", "Amarillas/90", "Valoración", "P(≥1 tiro a puerta)", "P(≥2 tiros a puerta)", "P(gol)",
         "P(≥1 falta)", "P(amarilla)", "Estado"], rows))


def _shots_section(result) -> str:
    t = sm.shots_by_player(result.shots, min_shots=3)
    if t.empty:
        return "_Sin tiros con coordenadas en la muestra._\n"
    t = t.copy()
    t["xG"] = t["xG"].map(_num)
    t["xG por tiro"] = t["xG por tiro"].map(lambda v: _num(v, 3))
    t["Dentro del área (%)"] = t["Dentro del área (%)"].map(lambda v: _num(v, 1))
    return "Jugadores con al menos 3 tiros en la muestra. Dentro del área = profundidad del tiro en el último 17% del campo.\n\n" + _df_table(t)


def _warnings_section(result) -> str:
    if not result.warnings:
        return "_Sin advertencias._\n"
    return "\n".join(f"- {w}" for w in result.warnings) + "\n"


GLOSSARY = (
    "- **1X2**: 1 gana el local, X empate, 2 gana el visitante.\n"
    "- **Doble oportunidad**: cubre dos de los tres resultados.\n"
    "- **Empate anula (DNB)**: si empatan se devuelve la apuesta.\n"
    "- **Ambos marcan**: los dos equipos anotan al menos un gol.\n"
    "- **Más de / Menos de**: total de goles, tiros, córners, faltas o tarjetas por encima o por debajo de la línea.\n"
    "- **Cuota justa**: 1 / probabilidad, sin margen de casa.\n"
    "- **Intervalo 90%**: rango donde cae la probabilidad en el 90% de los remuestreos de la muestra.\n"
    "- **Nivel**: Alta / Media / Baja según tamaño de muestra, ancho del intervalo y acuerdo entre modelos.\n"
    "- **xG**: goles esperados según la calidad de las ocasiones.\n"
    "- **Atípico**: partido con roja temprana, goleada, tiempo extra o competición menor; se marca y, según el modo, se atenúa o excluye.\n"
    "- **n efectivo (Kish)**: cuántos partidos 'plenos' aporta la muestra una vez ponderada.\n"
)


def build_markdown(result, include_json: bool = False) -> str:
    """Paquete IA completo. `include_json=True` añade un apéndice con el JSON del análisis."""
    home, away = result.home.name, result.away.name
    sections = [
        ("Resumen ejecutivo", _exec_summary_section(result)),
        ("Partido y ajustes", _match_section(result)),
        ("Bajas, dudas y alineación probable", _lineups_section(result)),
        ("Resumen de señales", _signals_section(result)),
        (f"Contexto de {home}", _team_context_section(result.home)),
        (f"Contexto de {away}", _team_context_section(result.away)),
        ("Minuto de los goles", _goal_minutes_section(result)),
        ("Fuerza de rivales", _strength_section(result)),
        ("Atípicos detectados", _outliers_section(result)),
        ("Metodología y supuestos", _methodology_section(result)),
        ("Lambdas por período y variante", _lambdas_section(result)),
        ("Mercados", _markets_section(result)),
        ("Marcadores más probables", _scores_section(result)),
        ("Conteos: medias, cuantiles y distribución", _counts_section(result)),
        ("Jugadores", _players_section(result)),
        ("Tiros por jugador", _shots_section(result)),
        ("Advertencias", _warnings_section(result)),
        ("Glosario", GLOSSARY),
    ]
    if include_json:
        payload = json.dumps(build_json(result), ensure_ascii=False, default=str)
        sections.append(("Apéndice: datos en JSON", "Mismo análisis en formato estructurado (claves en inglés; los identificadores solo bajo `_ids`).\n\n```json\n" + payload + "\n```\n"))

    parts = [
        f"# Paquete IA: {home} vs {away}",
        f"> {SUGGESTED_PROMPT}",
        f"_Generado {pd.Timestamp(result.generated_at).strftime('%Y-%m-%d %H:%M')}. Todas las probabilidades son del modelo; no hay cuotas de casas. "
        f"Nombres reales, sin identificadores. {len(sections)} secciones._\n",
    ]
    exec_title, exec_body = sections[0]
    parts += [f"## {exec_title}", exec_body, "## Índice", _index_section([t for t, _ in sections[1:]])]
    for title, body in sections[1:]:
        parts += [f"## {title}", body]
    return "\n".join(parts)


# ----------------------------------------------------------------------------
# JSON
# ----------------------------------------------------------------------------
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
        out[side] = {k: v for k, v in block.items() if not k.startswith("_")}
        out[side]["_ids"] = block.get("_ids", {})
    return out


def _settings_json(settings) -> dict:
    return {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in asdict(settings).items()}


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
            "rho": result.settings.rho, "priors": m.PRIORS, "shrink_k": m.SHRINK_K, "red_card_probability": result.aux.get("red_card"),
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
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for fname, df in files.items():
            z.writestr(fname, _csv_bytes(df if df is not None else pd.DataFrame()))
        z.writestr(names["md"], build_markdown(result).encode("utf-8"))
        z.writestr(names["json"], json.dumps(build_json(result), ensure_ascii=False, indent=2, default=str).encode("utf-8"))
    return buffer.getvalue()
