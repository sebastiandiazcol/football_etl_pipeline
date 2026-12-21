# tools/auto_export.py
"""Recalcula y exporta de nuevo un partido ya analizado: alineación oficial, bajas y cuotas del momento, sin abrir la app."""
from __future__ import annotations

from datetime import datetime
from typing import Callable, Optional, Tuple

N_MATCHES = 20                     # los mismos partidos por equipo que la app por defecto


def football(match_id: int, detail: dict, now: Callable[[], datetime]) -> Tuple[Optional[dict], Optional[str]]:
    from sqlalchemy import text

    from analysis import match_info, odds, reference_football
    from analysis.export_md import build_export
    from analysis.pipeline import AnalysisSettings, kickoff_to_utc, run_analysis
    from analysis.strength import fetch_team_results
    from core.squads import fetch_squads
    from db.database import engine_gold
    from main import process_team_matches

    game = detail["game"]
    teams = [(int(game[s]["id"]), game[s]["name"]) for s in ("homeCompetitor", "awayCompetitor")]
    for team_id, _ in teams:                                       # en Actions la base local empieza vacía
        with engine_gold.connect() as conn:
            have = set(conn.execute(text("SELECT match_id FROM fact_team_match WHERE team_id = :t"), {"t": team_id}).scalars())
        process_team_matches(team_id, N_MATCHES, skip_match_ids=have)
    kick = kickoff_to_utc(game["startTime"])
    result = run_analysis(*[t for t, _ in teams], *[n for _, n in teams], AnalysisSettings(n_matches=N_MATCHES), game_json=detail,
                          strength_fetcher=fetch_team_results, odds_fetcher=odds.get_odds, reference_fetcher=reference_football.fetch,
                          squad_fetcher=fetch_squads, competition_name=game.get("competitionDisplayName"), is_scheduled=True,
                          match_id=match_id, kickoff_utc=kick, now=now())
    states = [match_info.lineup_status(result.match_info, t) for t, _ in teams]
    return build_export(result), "oficial" if states == ["oficial", "oficial"] else "probable" if all(states) else None


def us_sport(sport: str, detail: dict, now: Callable[[], datetime]) -> Tuple[Optional[dict], Optional[str]]:
    from sports.config import load_sport
    from sports.service import export_dossier, match_view

    cfg = load_sport(sport)
    view = match_view(cfg, detail, now().replace(tzinfo=None))
    res = export_dossier(cfg, view, now=now())
    return res.get("dossier"), view.get("lineup")


def run(sport: str, match_id: int, detail: dict, kick: datetime, now: Callable[[], datetime]) -> Tuple[str, Optional[str]]:
    """(texto para el registro, estado de la alineación)."""
    from core import exports

    out, lineup = football(match_id, detail, now) if sport == "football" else us_sport(sport, detail, now)
    if out is None:
        return "sin archivo nuevo", lineup
    if now() >= kick:
        return "sin archivo nuevo: el partido empezó durante el cálculo", lineup
    saved = exports.save(sport, match_id, kick, lineup, out, now=now())
    return f"archivo {'recalculado' if saved else 'recalculado, pero no se guardó'}; alineación {lineup or 'sin publicar'}", lineup
