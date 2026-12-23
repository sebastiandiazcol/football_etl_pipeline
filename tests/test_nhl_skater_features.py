"""Tabla de patinadores del motor de jugadores NHL (`sports/hockey/skater_features.py`): caja de Gold + jugada a jugada."""
import json

import numpy as np
import pandas as pd
import pytest

from sports.config import load_sport
from sports.hockey import skater_features as SF

HOME, AWAY = 10, 20
SHOOTER, MATE, HOME_GOALIE = 101, 102, 109          # locales
BLOCKER, RIVAL, AWAY_GOALIE = 201, 202, 209         # visitantes


def box(game_id=1, start="2026-11-01T00:00:00", over=None, in_model=1):
    """Caja de un partido como la de Gold `player_game`: tres por equipo, el último es el portero."""
    rows = []
    for team, ids in ((HOME, (SHOOTER, MATE, HOME_GOALIE)), (AWAY, (BLOCKER, RIVAL, AWAY_GOALIE))):
        for pid in ids:
            goalie = pid % 100 == 9
            rows.append(dict(game_id=game_id, team_id=team, player_id=pid, name=f"J{pid}", start_utc=start, in_model=in_model,
                             position="Goalie" if goalie else ("Defenseman" if pid % 100 == 2 else "Center"),
                             is_goalie=int(goalie), toi_s=3600.0 if goalie else 900.0, goals=0.0, assists=0.0, points=np.nan,
                             sog=np.nan, hits=np.nan, blocks=np.nan, takeaways=np.nan, giveaways=np.nan))
    d = pd.DataFrame(rows)
    for (pid, col), value in (over or {}).items():
        d.loc[d["player_id"] == pid, col] = value
    return d


def teams(game_id=1, start="2026-11-01T00:00:00", totals=None, in_model=1, season=118):
    """Totales por equipo como los de Gold `team_game` (0 en lo que no se diga)."""
    base = dict(sog=0.0, hits=0.0, blocks=0.0, takeaways=0.0, in_model=in_model, season_num=season)
    rows = [dict(game_id=game_id, team_id=HOME, opp_id=AWAY, is_home=1, start_utc=start, **base),
            dict(game_id=game_id, team_id=AWAY, opp_id=HOME, is_home=0, start_utc=start, **base)]
    d = pd.DataFrame(rows)
    for (team, col), value in (totals or {}).items():
        d.loc[d["team_id"] == team, col] = value
    return d


def plays(*events, game_id=1):
    """Jugada a jugada como en Silver `pbp_event`: (tipo, equipo que actúa 1=local 2=visitante, ids, comentario)."""
    return pd.DataFrame([dict(game_id=game_id, type_name=t, competitor_num=side, player_ids=json.dumps(ids), comment=text)
                         for t, side, ids, text in events])


def counts_of(table, player_id):
    row = table[table["player_id"] == player_id].iloc[0]
    return {c: row[c] for c in SF.PBP_COUNTS}


def test_strength_is_read_from_the_comment_whatever_the_wording():
    assert SF.strength("Tiro de X detenido en superioridad numérica") == "pp"
    assert SF.strength("Disparo de X en juego de poder") == "pp"
    assert SF.strength("Shot by X on the Power Play") == "pp"
    assert SF.strength("Tiro de X en inferioridad numérica") == "sh"
    assert SF.strength("Tiro de X con desventaja ante la superioridad rival") == "sh"      # inferioridad manda
    assert SF.strength("Tiro de X detenido por Y") == "ev" and SF.strength(None) == "ev"


def test_roles_come_from_team_membership_not_from_the_order_of_ids():
    pb = plays(("Shot", 1, [AWAY_GOALIE, SHOOTER], "Tiro de J101 detenido por J209"),
               ("Miss", 1, [BLOCKER, SHOOTER], "Tiro de J101 bloqueado por J201"),
               ("Miss", 1, [SHOOTER], "Tiro fallado por J101"),
               ("Miss", 2, [RIVAL], "Disparo fallado por J202 en superioridad numérica"),
               ("Giveaway", 1, [MATE], "Pérdida de J102"))
    c = SF.pbp_counts(pb, box(), teams())
    assert counts_of(c, SHOOTER) == dict(missed=1, blocked_att=1, giveaways_pbp=0, pp_attempts=0)
    assert counts_of(c, RIVAL) == dict(missed=1, blocked_att=0, giveaways_pbp=0, pp_attempts=1)
    assert counts_of(c, MATE) == dict(missed=0, blocked_att=0, giveaways_pbp=1, pp_attempts=0)
    assert counts_of(c, BLOCKER) == dict(missed=0, blocked_att=0, giveaways_pbp=0, pp_attempts=0)   # bloquear no es intentar
    assert set(c["player_id"]) == {SHOOTER, MATE, BLOCKER, RIVAL}                                   # los porteros no entran


def test_power_play_attempts_count_saved_shots_misses_blocks_and_goals():
    pb = plays(("Shot", 1, [SHOOTER, AWAY_GOALIE], "Tiro de J101 detenido en ventaja numérica"),
               ("Miss", 1, [SHOOTER, BLOCKER], "Tiro de J101 bloqueado en superioridad"),
               ("Shot", 1, [SHOOTER, AWAY_GOALIE], "Tiro de J101 detenido"),
               ("Shot", 1, [SHOOTER, AWAY_GOALIE], "Tiro de J101 detenido en inferioridad numérica"))
    goals = pd.DataFrame([dict(game_id=1, player_id=SHOOTER, event_name="Gol", sub_type_name="Gol de poder"),
                          dict(game_id=1, player_id=SHOOTER, event_name="Gol", sub_type_name="Gol de campo"),
                          dict(game_id=1, player_id=MATE, event_name="Penalti", sub_type_name="Gol de poder")])
    assert counts_of(SF.pbp_counts(pb, box(), teams()), SHOOTER)["pp_attempts"] == 2
    assert counts_of(SF.pbp_counts(pb, box(), teams(), goals), SHOOTER)["pp_attempts"] == 3
    assert counts_of(SF.pbp_counts(pb, box(), teams(), goals), MATE)["pp_attempts"] == 0


def test_a_game_without_play_by_play_has_no_counts_and_a_quiet_skater_has_zeros():
    pg = pd.concat([box(1), box(2, "2026-11-03T00:00:00")])
    tg = pd.concat([teams(1), teams(2, "2026-11-03T00:00:00")])
    c = SF.pbp_counts(plays(("Miss", 1, [SHOOTER], "Tiro fallado por J101")), pg, tg)
    assert set(c["game_id"]) == {1} and counts_of(c, MATE)["missed"] == 0
    table = SF.skater_table(load_sport("nhl"), pg, tg, c)
    second = table[table["game_id"] == 2]
    assert second[list(SF.PBP_COUNTS)].isna().all().all()                       # sin jugada a jugada: nulo, nunca 0
    assert table.loc[(table["game_id"] == 1) & (table["player_id"] == SHOOTER), "missed"].iloc[0] == 1


def test_table_keeps_skaters_who_played_and_deduces_zeros_like_production():
    pg = box(over={(SHOOTER, "sog"): 3.0, (SHOOTER, "goals"): 1.0, (MATE, "toi_s"): 0.0, (BLOCKER, "hits"): 2.0})
    tg = teams(totals={(HOME, "sog"): 3.0, (AWAY, "hits"): 2.0, (AWAY, "sog"): 5.0})     # el tiro visitante no cuadra con la caja
    t = SF.skater_table(load_sport("nhl"), pg, tg)
    assert list(t["player_id"]) == [SHOOTER, BLOCKER, RIVAL]                    # ni porteros ni quien no jugó
    row = t.set_index("player_id")
    assert row.loc[SHOOTER, "sog"] == 3 and row.loc[SHOOTER, "points"] == 1 and row.loc[SHOOTER, "hits"] == 0
    assert row.loc[RIVAL, "hits"] == 0 and row.loc[BLOCKER, "hits"] == 2
    assert np.isnan(row.loc[RIVAL, "sog"])                                      # la suma no cuadra: se queda sin dato
    assert row.loc[SHOOTER, "pos"] == "F" and row.loc[SHOOTER, "minutes"] == pytest.approx(15.0)
    assert row.loc[SHOOTER, "opp_id"] == AWAY and row.loc[SHOOTER, "is_home"] == 1 and row.loc[BLOCKER, "is_home"] == 0
    assert not set(SF.PBP_COUNTS) & set(t.columns)                              # sin conteos del jugada a jugada no se inventan


def test_preseason_and_older_seasons_are_left_out_by_the_table_itself():
    """Quien pasa Gold tal cual recibe lo mismo que quien quita antes lo que no cuenta: la pretemporada (`in_model` = 0)
    y las temporadas anteriores. Es la regla del dossier de hoy y la de la medición."""
    shot = {(SHOOTER, "sog"): 4.0}
    total = {(HOME, "sog"): 4.0}
    pg = pd.concat([box(1, "2026-04-10T00:00:00", shot), box(2, "2026-09-25T00:00:00", shot, in_model=0),
                    box(3, "2026-10-10T00:00:00", shot), box(4, "2026-10-12T00:00:00")], ignore_index=True)
    tg = pd.concat([teams(1, "2026-04-10T00:00:00", total, season=117), teams(2, "2026-09-25T00:00:00", total, in_model=0),
                    teams(3, "2026-10-10T00:00:00", total), teams(4, "2026-10-12T00:00:00")], ignore_index=True)
    pb = pd.concat([plays(("Miss", 1, [SHOOTER], "Tiro fallado por J101"), game_id=g) for g in (1, 2, 3, 4)], ignore_index=True)
    counts = SF.pbp_counts(pb, pg, tg)
    cfg, counted = load_sport("nhl"), [3, 4]
    as_it_is = SF.skater_table(cfg, pg, tg, counts)
    filtered = SF.skater_table(cfg, pg[pg["game_id"].isin(counted)], tg[tg["game_id"].isin(counted)],
                               counts[counts["game_id"].isin(counted)])
    pd.testing.assert_frame_equal(as_it_is, filtered)
    assert set(as_it_is["game_id"]) == set(counted) and len(as_it_is) == 8
    no_counts = SF.skater_table(cfg, pg, tg)
    assert set(no_counts["game_id"]) == set(counted)
    assert no_counts.loc[no_counts["player_id"] == SHOOTER, "sog"].sum() == 4.0     # los 4 tiros de pretemporada no entran


def test_defensemen_are_their_own_group():
    pg = box(over={(MATE, "position"): "Defenseman"})
    t = SF.skater_table(load_sport("nhl"), pg, teams()).set_index("player_id")
    assert t.loc[MATE, "pos"] == "D" and t.loc[SHOOTER, "pos"] == "F"
