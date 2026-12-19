# analysis/export_md.py
"""B4: exportación de fútbol para la IA externa. Un `.md` de máximo 60 KB en el orden pedido y `datos_completos.json`
con todo lo demás. Sin instrucciones viejas, «Otras cuotas», escaleras ni glosario."""
from __future__ import annotations

from dataclasses import replace
from typing import Dict

import numpy as np
import pandas as pd

from analysis import dossier as D
from analysis import shot_profile as SP
from analysis.selection_football import football_cfg
from sports.dossier import PROMPT, selection_block

MAX_BYTES = 60_000
PLAYER_CAPS = (40, 25, 15, 8)
LAST_GAMES = 10
JSON_NAME = "datos_completos.json"

COMPARE = [("Goles", "goals_for", "goals_against", 2), ("xG", "xg_for", "xg_against", 2),
           ("Tiros a puerta", "shots_on_target_for", "shots_on_target_against", 1),
           ("Remates", "total_shots_for", "total_shots_against", 1), ("Córners", "corners_for", "corners_against", 1),
           ("Faltas", "fouls_for", "fouls_against", 1), ("Amarillas", "yellow_cards_for", "yellow_cards_against", 2),
           ("Posesión %", "possession_for", None, 0)]


def _official(sample: pd.DataFrame) -> pd.DataFrame:
    tier = pd.to_numeric(sample.get("competition_tier", pd.Series(np.nan, index=sample.index)), errors="coerce")
    return sample[tier != 4].sort_values("match_date", na_position="first")


def _cell(df: pd.DataFrame, col, nd: int) -> str:
    if col is None or col not in df.columns:
        return "—"
    v = pd.to_numeric(df[col], errors="coerce").dropna()
    return "sin dato" if v.empty else f"{v.mean():.{nd}f} (n={len(v)})"


def _times_section(result) -> str:
    info = result.match_info or {}
    odds = result.odds
    fetched = D._fetched_text(odds) if odds is not None and getattr(odds, "status", None) == "ok" else "sin cuotas"
    lines = [D._S(D._match_section, result).rstrip(),
             f"- **Generado:** {pd.Timestamp(result.generated_at):%Y-%m-%d %H:%M}",
             f"- **Cuotas consultadas:** {fetched}"]
    for side in ("home", "away"):
        block = info.get(side) or {}
        if block.get("starting"):
            tag = "probable" if block.get("is_probable") else "oficial"
            lines.append(f"- **Alineación {tag} de {block['name']}** ({block.get('formation') or 'sin formación'}): "
                         + ", ".join(block["starting"]))
        elif block:
            lines.append(f"- **Alineación de {block.get('name')}:** sin publicar")
    return "\n".join(lines) + "\n"


def _alerts_section(result) -> str:
    parts = [D._S(D._warnings_section, result).rstrip()]
    review = D._player_review_lines(result)
    if review:
        parts.append(review.rstrip())
    return "\n\n".join(p for p in parts if p) + "\n"


def _absences_section(result) -> str:
    info = result.match_info
    parts = []
    if not info or not info.get("has_lineups"):
        parts.append("_La API no informa bajas ni dudas para este partido._")
    else:
        for side in ("home", "away"):
            block = info[side]
            rows = [[p["name"], p.get("position") or "—", "Baja", p.get("reason") or "—", p.get("expected_return") or "—"]
                    for p in block["missing"]]
            rows += [[p["name"], p.get("position") or "—", "Duda", p.get("reason") or "—",
                      p.get("expected_return") or "—"] for p in block["doubtful"]]
            parts += [f"### {block['name']}",
                      D._md_table(["Jugador", "Posición", "Estado", "Motivo", "Retorno esperado"], rows) if rows
                      else "Sin bajas ni dudas informadas."]
    parts.append("**Peso de las bajas en la producción reciente**\n\n" + D._S(D._absence_section, result).rstrip())
    return "\n\n".join(parts) + "\n"


def shot_profiles(result) -> Dict[str, dict]:
    """Perfil de remates (B2, informativo) de los dos equipos; se calcula una vez por resultado."""
    cached = getattr(result, "_shot_profiles", None)
    if cached is not None:
        return cached
    out = {"home": SP.profile_cells(SP.add_shot_stats(_official(result.home.sample)), venue_is_home=True),
           "away": SP.profile_cells(SP.add_shot_stats(_official(result.away.sample)), venue_is_home=False),
           "state": {"home": SP.state_rows_for(_official(result.home.sample)),
                     "away": SP.state_rows_for(_official(result.away.sample))}}
    try:
        result._shot_profiles = out
    except Exception:  # noqa: BLE001 - resultado inmutable: se recalcula
        pass
    return out


def _compare_section(result) -> str:
    h, a = _official(result.home.sample), _official(result.away.sample)
    h10, a10 = h.tail(LAST_GAMES), a.tail(LAST_GAMES)
    hv = h10[pd.to_numeric(h10.get("is_home"), errors="coerce") == 1]
    av = a10[pd.to_numeric(a10.get("is_home"), errors="coerce") == 0]
    rows = []
    for label, fc, ac, nd in COMPARE:
        own, opp = (("del equipo", "del rival") if label in ("Faltas", "Amarillas") else ("a favor", "en contra"))
        rows.append([f"{label} {own}" if ac else label, _cell(h10, fc, nd), _cell(hv, fc, nd), _cell(a10, fc, nd),
                     _cell(av, fc, nd)])
        if ac:
            rows.append([f"{label} {opp}", _cell(h10, ac, nd), _cell(hv, ac, nd), _cell(a10, ac, nd),
                         _cell(av, ac, nd)])
    home, away = result.home.name, result.away.name
    table = D._md_table(["Métrica (media por partido)", f"{home} últimos 10", f"{home} en casa", f"{away} últimos 10",
                         f"{away} fuera"], rows)
    prof = shot_profiles(result)
    shot_rows = [[m] + [prof["home"][m][w] for w in SP.WINDOWS] + [prof["away"][m][w] for w in SP.WINDOWS]
                 for m in prof["home"]]
    state_head = ["Equipo"] + list(prof["state"]["home"][0].keys())
    state_rows = [[team] + list(r.values()) for team, key in ((home, "home"), (away, "away"))
                  for r in prof["state"][key]]
    shots = D._md_table(["Métrica (media por partido)"] + [f"{home} {w}" for w in SP.WINDOWS]
                        + [f"{away} {w}" for w in SP.WINDOWS], shot_rows)
    return "\n\n".join([
        "Partidos oficiales (sin amistosos). «en casa» / «fuera» = dentro de esos 10.", table,
        "**Remates y xG (informativo: no entra al modelo)**",
        "Del mapa de tiros de 365Scores: sin penaltis (subtipo 9) ni goles en propia puerta; xG por remate = suma de xG / "
        "remates; % en el área y ocasiones claras de las estadísticas del partido. «en su sede» = dentro de los últimos "
        "10. n = partidos con el dato.", shots,
        "**Según el marcador (últimos 10, informativo: no entra al modelo)**",
        "Por 90 minutos en cada estado; estado de cada remate o gol = marcador justo antes. xG con penaltis. Partidos "
        "cuyos goles no reproducen el marcador final quedan fuera. Córners: no, la API no da el minuto de cada córner.",
        D._md_table(state_head, state_rows),
        "**Goles esperados por el modelo**", D._S(D._lambdas_section, result).rstrip(),
        "**Rendimiento frente al xG**", D._S(D._xg_section, result).rstrip()]) + "\n"


def _last_games_section(result) -> str:
    parts = []
    for block in (result.home, result.away):
        last = replace(block, sample=block.sample.sort_values("match_date", na_position="first").tail(LAST_GAMES))
        parts += [f"### {block.name}", D._S(D._team_context_section, last).rstrip()]
    return "\n\n".join(parts) + "\n"


def _referee_calibration_section(result) -> str:
    return "\n\n".join(["### Árbitro", D._S(D._referee_section, result).rstrip(),
                        "### Calibración histórica del modelo", D._S(D._calibration_section, result).rstrip()]) + "\n"


def build_markdown(result, player_cap: int = PLAYER_CAPS[0]) -> str:
    cfg = football_cfg()
    home, away = result.home.name, result.away.name
    version = cfg.raw.get("dossier", {}).get("model_version", "sin versión")
    sels = getattr(result, "selections", None) or []
    if D._odds_ok(result):
        sel_body = "\n".join(selection_block(cfg, sels, "## 5. Selecciones que PASAN", "## 6. Fallan un solo filtro"))
    else:
        sel_body = ("## 5. Selecciones que PASAN\n\nSin cuotas de Rushbet / BetPlay para este partido: no hay selecciones "
                    "que evaluar.\n\n## 6. Fallan un solo filtro\n\nNinguna (sin cuotas).")
    parts = [
        "## PROMPT PARA LA IA", "", "```", PROMPT, "```", "",
        f"# Fútbol: {home} vs {away}", "", f"Versión del modelo: {version}.", "",
        "## 2. Partido, horarios y alineaciones", _times_section(result),
        "## 3. Alertas", _alerts_section(result),
        "## 4. Bajas", _absences_section(result),
        sel_body, "",
        "## 7. Comparación de equipos", _compare_section(result),
        "## 8. Últimos 10 partidos", _last_games_section(result),
        "## 9. Jugadores", D._S(D._players_section, result, "completo", player_cap),
        "## 10. Árbitro y calibración", _referee_calibration_section(result),
        f"_Todo lo demás (mercados completos, cuotas sin mapear, escaleras, conteos) está en `{JSON_NAME}`._",
    ]
    return "\n".join(parts) + "\n"


def build_json(result) -> dict:
    data = D.build_json(result)
    data["selections"] = D._jsonable(getattr(result, "selections", None) or [])
    data["shot_profile"] = shot_profiles(result)
    data.setdefault("meta", {})["model_version"] = football_cfg().raw.get("dossier", {}).get("model_version")
    return data


def build_export(result) -> Dict[str, object]:
    """`md` (≤ 60 KB: recorta jugadores si hace falta), `json` (dict) y nombres de archivo."""
    md = ""
    for cap in PLAYER_CAPS:
        md = build_markdown(result, cap)
        if len(md.encode("utf-8")) <= MAX_BYTES:
            break
    if len(md.encode("utf-8")) > MAX_BYTES:
        cut = md.encode("utf-8")[:MAX_BYTES - 200].decode("utf-8", errors="ignore")
        md = cut + f"\n\n_Recortado a 60 KB: el resto está en `{JSON_NAME}`._\n"
    names = D.dossier_filenames(result)
    return {"md": md, "json": build_json(result), "filenames": {"md": names["md"], "json": JSON_NAME}}
