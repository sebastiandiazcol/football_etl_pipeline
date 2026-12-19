# analysis/card_check.py
"""Tarjetas: aviso cuando los eventos del partido no coinciden con las estadísticas de 365Scores.

Las tarjetas se liquidan SIEMPRE con las estadísticas ("Tarjetas Amarillas" / "Tarjetas Rojas" por equipo). Los eventos
solo sirven de aviso: si no coinciden, la selección muestra «revisar». No cuentan las tarjetas a entrenadores (alineación
"Management"), ausentes ni suplentes que no entraron. La segunda amarilla (roja, subtipo 21) cuenta solo como roja,
que es como lo cuentan las estadísticas (coinciden así en 487 de 530 partidos guardados al 19/12/2026).
"""
from __future__ import annotations

import json
from typing import Optional

YELLOW, RED, SUBSTITUTION = 2, 3, 1000
STARTING, SUBSTITUTE = 1, 2


def is_card_market(market_key: str, family: Optional[str]) -> bool:
    parts = str(market_key).split(".")
    return family == "tarjetas" or (len(parts) > 1 and parts[0] == "player" and parts[1] == "card")


def _int(v) -> Optional[int]:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def card_check(raw: dict) -> dict:
    """`raw`: el JSON de 365Scores del partido ({"general": {"game"}, "stats": {"Partido_Completo"}}).
    {"status": "ok" | "revisar" | None (sin datos), "detail": texto, "excluded": tarjetas no contadas}."""
    try:
        game = raw["general"]["game"]
        stats = raw["stats"]["Partido_Completo"]["statistics"]
        sides = {"local": game["homeCompetitor"], "visitante": game["awayCompetitor"]}
    except (KeyError, TypeError):
        return {"status": None, "detail": "sin datos del partido", "excluded": 0}
    events = game.get("events") or []
    stat = {(s.get("competitorId"), s.get("name")): _int(s.get("value")) for s in stats or []}
    if not events or not any(n in ("Tarjetas Amarillas", "Tarjetas Rojas") for _, n in stat):
        return {"status": None, "detail": "sin eventos o sin estadísticas de tarjetas", "excluded": 0}

    lineup = {m.get("id"): m for c in sides.values() for m in (c.get("lineups") or {}).get("members", [])}
    came_on = {e.get("playerId") for e in events if (e.get("eventType") or {}).get("id") == SUBSTITUTION}

    def counts(pid) -> bool:
        if not lineup:
            return True                       # sin alineación no se puede excluir a nadie
        m = lineup.get(pid)
        if m is None:
            return False
        return m.get("status") == STARTING or (m.get("status") == SUBSTITUTE and pid in came_on)

    got, excluded = {}, 0
    for e in events:
        kind = (e.get("eventType") or {}).get("id")
        if kind not in (YELLOW, RED):
            continue
        if not counts(e.get("playerId")):
            excluded += 1
            continue
        key = (e.get("competitorId"), "Tarjetas Amarillas" if kind == YELLOW else "Tarjetas Rojas")
        got[key] = got.get(key, 0) + 1

    diffs = []
    for side, comp in sides.items():
        for name, short in (("Tarjetas Amarillas", "amarillas"), ("Tarjetas Rojas", "rojas")):
            s = stat.get((comp.get("id"), name))
            e = got.get((comp.get("id"), name), 0)
            if s is not None and s != e:
                diffs.append(f"{short} del {side}: estadísticas {s}, eventos {e}")
    if diffs:
        return {"status": "revisar", "detail": "; ".join(diffs), "excluded": excluded}
    return {"status": "ok", "detail": "eventos y estadísticas coinciden", "excluded": excluded}


def card_check_from_bronze(match_id: int) -> dict:
    """El mismo aviso leyendo el JSON guardado en Bronze. Sin el partido guardado: status None."""
    from sqlalchemy import text

    from db.database import engine_bronze

    try:
        with engine_bronze.connect() as conn:
            row = conn.execute(text("SELECT raw_json FROM raw_match_data WHERE match_id = :m "
                                    "AND endpoint_source = 'general_and_stats_all_periods' ORDER BY id DESC LIMIT 1"),
                               {"m": int(match_id)}).fetchone()
        return card_check(json.loads(row[0])) if row else {"status": None, "detail": "partido no guardado", "excluded": 0}
    except Exception:  # noqa: BLE001 - el aviso nunca rompe la liquidación
        return {"status": None, "detail": "no se pudo leer el partido", "excluded": 0}
