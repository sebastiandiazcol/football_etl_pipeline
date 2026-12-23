# analysis/export_md.py
"""B4: exportación de fútbol para la IA externa. Un `.md` de máximo 72 KB en el orden pedido y `datos_completos.json`
con todo lo demás. Sin instrucciones viejas, «Otras cuotas», escaleras ni glosario."""
from __future__ import annotations

from dataclasses import replace
from typing import Dict

import numpy as np
import pandas as pd

from analysis import dossier as D
from analysis import match_context as MC
from analysis import player_games as PG
from analysis import player_scenarios as PS
from analysis import shot_profile as SP
from analysis.selection_football import confirm_facts, football_cfg
from core import absences, template
from core.quality import Quality
from sports.dossier import annotate, confirm_items, selection_block

MAX_BYTES = 72_000      # 60 KB hasta plantilla-6. Los datos por selección de plantilla-7 (unos 5,5 KB), los textos de la regla
                        # de valor de plantilla-8 (1,7 KB) y las columnas de faltas y tarjetas dejaban la sección 9 en 25-35
                        # jugadores de 40: el tope sube para que quepan los 40
PLAYER_CAPS = (40, 35, 30, 25, 20, 15, 12, 10, 8)      # jugadores de la sección 9: el tope más alto que quepa en MAX_BYTES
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


def match_context_of(result) -> dict:
    """Tabla y próximo partido (B2, informativo); una consulta por resultado. Sin tabla en la competición: sin dato."""
    cached = getattr(result, "_match_context", None)
    if cached is not None:
        return cached
    info = dict(result.match_info or {})
    if info.get("has_standings") is False:
        info["competition_id"] = None
    try:
        ctx = MC.match_context(info)
    except Exception:  # noqa: BLE001 - informativo: nunca rompe la exportación
        ctx = {"table": {}, "next": {}, "names": {s: (info.get(s) or {}).get("name") for s in ("home", "away")}}
    try:
        result._match_context = ctx
    except Exception:  # noqa: BLE001
        pass
    return ctx


def _times_section(result) -> str:
    info = result.match_info or {}
    odds = result.odds
    fetched = D._fetched_text(odds) if odds is not None and getattr(odds, "status", None) == "ok" else "sin cuotas"
    lines = [D._S(D._match_section, result).rstrip(),
             f"- **Generado:** {D.bogota_text(result.generated_at)}",
             f"- **Cuotas consultadas:** {fetched}"] + MC.context_lines(match_context_of(result))
    for side in ("home", "away"):
        block = info.get(side) or {}
        if block.get("starting"):
            tag = "probable" if block.get("is_probable") else "oficial"
            lines.append(f"- **Alineación {tag} de {block['name']}** ({block.get('formation') or 'sin formación'}): "
                         + ", ".join(block["starting"]))
        elif block:
            lines.append(f"- **Alineación de {block.get('name')}:** sin publicar")
    return "\n".join(lines) + "\n"


def _source_rows(result) -> List[tuple]:
    info, s, h, a = result.match_info or {}, result.settings, result.home, result.away
    sides = [info.get(x) or {} for x in ("home", "away")]
    lineup = ("sin publicar" if not all(b.get("starting") for b in sides)
              else "probable" if any(b.get("is_probable") for b in sides) else "oficial")
    ok = D._odds_ok(result)
    ref = getattr(result, "reference", None)
    recent = f"lo más reciente pesa más (cada {s.half_life:g} partidos el peso baja a la mitad)"
    odd = {"atenuar": "pesan menos los partidos con roja temprana, tiempo extra o de competición menor; las goleadas cuentan completas",
           "excluir": "se excluyen los partidos con roja temprana, tiempo extra o de competición menor; las goleadas cuentan completas"}.get(
        s.outlier_mode, "los partidos atípicos cuentan completo")
    return [("Resultados, estadísticas y jugadores", "365Scores", f"últimos {s.n_matches} partidos por equipo"),
            ("Probabilidad del modelo", "cálculo propio con esos partidos", "no usa noticias ni cuotas"),
            ("Goles, faltas y tarjetas", "promedio ponderado de esos partidos", f"{recent}; {odd}"),
            *D.count_source_rows(result),
            ("Cuotas", "Rushbet y BetPlay (mismo proveedor, Kambi)", D._fetched_text(result.odds) if ok else "sin cuotas"),
            ("Cuotas de contraste", "bwin, por 365Scores", "misma consulta" if ref is not None and len(ref) else "sin dato"),
            ("Alineaciones, bajas y dudas", "365Scores", f"alineación: {lineup}"),
            ("Árbitro", "365Scores; su historial, base propia", "sección 10")]


def _alerts_section(result) -> str:
    parts = [D._S(D._warnings_section, result).rstrip()]
    review = D._player_review_lines(result)
    if review:
        parts.append(review.rstrip())
    return "\n\n".join(p for p in parts if p) + "\n"


def _absences_section(result) -> str:
    info = result.match_info
    parts = [absences.note("football")]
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
           "halves": {"home": SP.profile_cells(_official(result.home.sample), True, SP.HALF_METRICS),
                      "away": SP.profile_cells(_official(result.away.sample), False, SP.HALF_METRICS)},
           "state": {"home": SP.state_rows_for(_official(result.home.sample)),
                     "away": SP.state_rows_for(_official(result.away.sample))}}
    try:
        result._shot_profiles = out
    except Exception:  # noqa: BLE001 - resultado inmutable: se recalcula
        pass
    return out


MD_PLAYER_GAMES = 8


def player_game_logs(result) -> list:
    """Últimos 10 partidos (B2, informativo) de titulares y jugadores con cuota; se calcula una vez por resultado."""
    cached = getattr(result, "_player_game_logs", None)
    if cached is not None:
        return cached
    from analysis.loaders import load_players

    players = getattr(result, "players", None)
    value = getattr(result, "value", None)
    keys = [] if value is None or value.empty else value["market_key"].astype(str).tolist()
    ids = PG.selected_ids(players, keys)
    out = []
    if ids:
        raw = load_players([result.home.team_id, result.away.team_id])
        if not raw.empty:
            raw = raw[raw["player_id"].isin(list(ids))]
            flanks = PG.load_flanks(raw["match_id"].dropna().astype(int), ids)
            logs = PG.player_games(raw, ids, flanks)
            obs = (getattr(result, "aux", None) or {}).get("player_obs") or {}
            with_odds = {".".join(k.split(".")[2:-1]) for k in keys if k.startswith("player.")}
            info = players.set_index("player_id")
            for pid, games in logs.items():
                if pid not in info.index:
                    continue
                r = info.loc[pid]
                r = r.iloc[0] if isinstance(r, pd.DataFrame) else r
                out.append({"player": r["player_name"], "team": r.get("team_name"),
                            "starter": bool(r.get("probable_starter", False)),
                            "with_odds": PG.normalize_player(str(r["player_name"])) in with_odds,
                            "expected_minutes": float(pd.to_numeric(r.get("expected_minutes"), errors="coerce") or 0),
                            "hits": PG.hits_text(r["player_name"], obs), "games": games})
    out.sort(key=lambda p: (not p["with_odds"], -p["expected_minutes"]))
    try:
        result._player_game_logs = out
    except Exception:  # noqa: BLE001
        pass
    return out


def _player_games_md(result) -> str:
    logs = [p for p in player_game_logs(result) if p["with_odds"]][:MD_PLAYER_GAMES]
    head = "### Últimos 10 partidos por jugador (informativo: no entra al modelo)"
    if not logs:
        return f"{head}\n\nNingún jugador con cuota hoy. Titulares: en `{JSON_NAME}` (player_games).\n"
    parts = [head, f"Jugadores con cuota hoy (hasta {MD_PLAYER_GAMES}); titulares y el resto en `{JSON_NAME}` "
                   "(player_games). Solo partidos con minutos; banda = posición en la alineación de 365Scores."]
    for p in logs:
        cols = list(p["games"][0].keys())
        parts += [f"**{p['player']}** ({p['team']}). Aciertos: {p['hits']}.",
                  D._md_table(cols, [[g[c] for c in cols] for g in p["games"]])]
    return "\n\n".join(parts) + "\n"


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
    half_rows = [[m] + [prof["halves"]["home"][m][w] for w in SP.WINDOWS]
                 + [prof["halves"]["away"][m][w] for w in SP.WINDOWS] for m in prof["halves"]["home"]]
    state_head = ["Equipo"] + list(prof["state"]["home"][0].keys())
    state_rows = [[team] + list(r.values()) for team, key in ((home, "home"), (away, "away"))
                  for r in prof["state"][key]]
    shots = D._md_table(["Métrica (media por partido)"] + [f"{home} {w}" for w in SP.WINDOWS]
                        + [f"{away} {w}" for w in SP.WINDOWS], shot_rows)
    return "\n\n".join([
        "Partidos oficiales (sin amistosos). «en casa» / «fuera» = dentro de esos 10.", table,
        "**Remates y xG (informativo: no entra al modelo)**",
        "Del mapa de tiros de 365Scores (solo los 90 minutos; su suma puede diferir un poco del xG oficial de la tabla de arriba): sin penaltis (subtipo 9) ni goles en propia puerta; xG por remate = suma de xG / "
        "remates; % en el área y ocasiones claras de las estadísticas del partido. «en su sede» = dentro de los últimos "
        "10. n = partidos con el dato.", shots,
        "**Por mitad, faltas y tarjetas (informativo: no entra al modelo)**",
        D._md_table(["Métrica (media por partido)"] + [f"{home} {w}" for w in SP.WINDOWS]
                    + [f"{away} {w}" for w in SP.WINDOWS], half_rows),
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


def player_scenarios(result) -> list:
    """Sección 10, «titular, suplente»: los jugadores con cuota hoy (los de una selección impresa, primero) con sus minutos
    y probabilidades como titular, como suplente y sin alineación publicada."""
    value = getattr(result, "value", None)
    keys = [] if value is None or value.empty else value["market_key"].astype(str).tolist()
    printed = annotate(football_cfg(), getattr(result, "selections", None) or [])
    return PS.rows(getattr(result, "players", None), keys, [s["player"] for s in printed if s.get("ref") and s.get("player")])


def _player_scenarios_md(result) -> str:
    return PS.markdown(player_scenarios(result))


def _facts(result):
    """Lo que hay que confirmar fuera del archivo, con los jugadores que tienen su escenario impreso."""
    facts = confirm_facts(result)
    facts.minutes_scenarios = tuple(r["player"] for r in player_scenarios(result)[:PS.LIMIT] if not r["official"])
    return facts


def build_markdown(result, player_cap: int = PLAYER_CAPS[0]) -> str:
    cfg = football_cfg()
    home, away = result.home.name, result.away.name
    version = cfg.raw.get("dossier", {}).get("model_version", "sin versión")
    sels = getattr(result, "selections", None) or []
    if D._odds_ok(result):
        sel_body = "\n".join(selection_block(cfg, sels, "## 5. Selecciones que PASAN", "## 6. Fallan un solo filtro",
                                             (getattr(result, "aux", None) or {}).get("weights"), _facts(result)))
    else:
        sel_body = ("## 5. Selecciones que PASAN\n\nSin cuotas de Rushbet / BetPlay para este partido: no hay selecciones "
                    "que evaluar.\n\n## 6. Fallan un solo filtro\n\nNinguna (sin cuotas).")
    parts = [
        *template.header(getattr(result, "quality", None) or Quality(), D._odds_ok(result), f"Fútbol: {home} vs {away}", version),
        "## 2. Partido, horarios y alineaciones", _times_section(result), *template.sources(_source_rows(result)),
        "## 3. Alertas", _alerts_section(result),
        "## 4. Bajas", _absences_section(result),
        sel_body, "",
        _consensus_section(result),
        "## 7. Comparación de equipos", _compare_section(result),
        "## 8. Últimos 10 partidos", _last_games_section(result),
        "## 9. Jugadores", D._S(D._players_section, result, "completo", player_cap),
        *filter(None, [D._S(_player_scenarios_md, result)]), _player_games_md(result),
        "## 10. Árbitro y calibración", _referee_calibration_section(result),
        f"_Todo lo demás (mercados completos, cuotas sin mapear, escaleras, conteos) está en `{JSON_NAME}`._",
    ]
    return "\n".join(parts) + "\n"


def _consensus_table(result):
    from analysis import reference_football as rf

    return rf.consensus(result.odds.odds if D._odds_ok(result) else None, getattr(result, "reference", None))


def _consensus_section(result) -> str:
    from analysis import reference_football as rf

    labels = result.markets.drop_duplicates("market_key").set_index("market_key")["label"].to_dict()
    return rf.block(_consensus_table(result), labels)


def build_json(result) -> dict:
    data = D.build_json(result)
    sels = getattr(result, "selections", None) or []
    data["selections"] = D._jsonable(annotate(football_cfg(), sels))
    data["confirm"] = confirm_items(football_cfg(), sels, _facts(result)) if D._odds_ok(result) else []
    data["scenarios"] = {"players": D._jsonable(player_scenarios(result))}
    data["shot_profile"] = shot_profiles(result)
    data["match_context"] = D._jsonable(match_context_of(result))
    data["consensus"] = D._records(_consensus_table(result))
    data["player_games"] = D._jsonable(player_game_logs(result))
    data.setdefault("meta", {})["model_version"] = football_cfg().raw.get("dossier", {}).get("model_version")
    data["meta"]["template_version"] = template.VERSION
    q = getattr(result, "quality", None)
    data["quality"] = q.as_dict() if q is not None else None
    if q is not None and q.hide_probabilities:              # muestra insuficiente: tampoco en el JSON
        for key in ("signals", "markets", "scores", "value", "blue_oceans"):
            data[key] = None
    data["player_names"] = [m.as_dict() for m in (getattr(result.odds, "names", None) or {}).values()]
    data["weights"] = {k: w._asdict() for k, w in ((getattr(result, "aux", None) or {}).get("weights") or {}).items()}
    return data


def build_export(result) -> Dict[str, object]:
    """`md` (≤ 72 KB: recorta jugadores si hace falta), `json` (dict) y nombres de archivo."""
    md = ""
    for cap in PLAYER_CAPS:
        md = build_markdown(result, cap)
        if len(md.encode("utf-8")) <= MAX_BYTES:
            break
    if len(md.encode("utf-8")) > MAX_BYTES:
        cut = md.encode("utf-8")[:MAX_BYTES - 200].decode("utf-8", errors="ignore")
        md = cut + f"\n\n_Recortado a {MAX_BYTES // 1000} KB: el resto está en `{JSON_NAME}`._\n"
    names = D.dossier_filenames(result)
    return {"md": md, "json": build_json(result), "filenames": {"md": names["md"], "json": JSON_NAME}}
