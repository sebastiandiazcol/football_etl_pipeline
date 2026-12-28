"""Tarjeta y faltas recibidas por jugador dentro del análisis completo: que llegue lo del partido, que se pueda apagar,
que un fallo no rompa nada y que un partido pasado solo vea árbitros anteriores."""
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from tests.test_pipeline import _gold, _run

LEAGUE_NAME = "España, LaLiga"
HOME, AWAY = 154, 131
MATCHES = 16


@pytest.fixture
def match(fixture_json, fresh_dbs, monkeypatch):
    """16 partidos por equipo (la base de prueba trae uno; los demás son copias con otros datos) y sus jugadores en todos."""
    _gold(fixture_json, fresh_dbs)
    from analysis import loaders

    real_sample, real_players = loaders.load_team_sample, loaders.load_players

    def many(team_id, n, exclude_match_id=None, before_date=None):
        one, rng = real_sample(team_id, n, exclude_match_id).iloc[:1], np.random.default_rng(int(team_id))
        df = pd.concat([one] * MATCHES, ignore_index=True)
        df["rank_recent"], df["opponent_id"] = np.arange(MATCHES)[::-1], np.arange(MATCHES) + 9000 + 100 * (team_id % 7)
        df["match_id"], df["is_home"] = np.arange(MATCHES) + 1000 * team_id, np.arange(MATCHES) % 2
        for col, mean in (("fouls", 15 if team_id == HOME else 9), ("yellow_cards", 3.2 if team_id == HOME else 1.2)):
            for side in ("for", "against"):
                df[f"{col}_{side}"] = rng.poisson(mean, MATCHES).astype(float)
        df["stats_missing"] = 0
        return df

    def players(team_ids):
        rows = real_players(team_ids).drop_duplicates(["team_id", "player_id"])
        return pd.concat([rows.assign(match_id=1000 * rows["team_id"].astype(int) + i) for i in range(MATCHES)], ignore_index=True)

    monkeypatch.setattr(loaders, "load_team_sample", many)
    monkeypatch.setattr(loaders, "load_players", players)
    return fixture_json


def _settings(**kw):
    from analysis.pipeline import AnalysisSettings

    return AnalysisSettings(bootstrap_b=10, log_prediction=False, fetch_odds=False, **kw)


def _priced(res):
    return res.players[res.players["p_card"].notna()]


def test_what_is_expected_of_each_team_today_reaches_its_players(match, monkeypatch):
    from analysis import player_discipline as PD

    seen = {}
    real = PD.for_match

    def spy(players, players_raw, context=None, settings=None):
        seen["context"] = context
        return real(players, players_raw, context, settings)

    monkeypatch.setattr(PD, "for_match", spy)
    res = _run(match, _settings(), competition_name=LEAGUE_NAME)
    priced = _priced(res)
    assert len(priced) >= 10 and set(priced["team_id"]) == {HOME, AWAY}
    assert set(seen["context"]) == {HOME, AWAY}                        # por equipo, que es como lo busca el modelo de jugadores
    assert seen["context"][HOME]["yellow_today"] > seen["context"][AWAY]["yellow_today"] > 0
    assert (priced["card_model"] == "jugador + partido").all() and (priced["fouled_model"] == "jugador + partido").all()
    assert priced["p_fouled_1"].between(0, 1).all() and (priced["p_fouled_2"] < priced["p_fouled_1"]).all()
    assert (priced["p_card"] != priced["p_card_simple"]).any() and priced["discipline_played"].notna().all()
    alone = PD.for_match(res.players.drop(columns=["card_model", "fouled_model"]), _raw(), None).set_index("player_id")["p_card"]
    with_match = priced.set_index("player_id")["p_card"]
    home_ids = priced.loc[priced["team_id"] == HOME, "player_id"]
    assert (with_match[home_ids] > alone[home_ids]).all()              # al local se le esperan más amarillas que las típicas
    cards = res.markets[res.markets["market_key"].str.startswith("player.card.")].set_index("label")["prob"]
    assert len(cards) and set(np.round(cards, 9)) <= set(np.round(priced["p_card"], 9))      # el mercado lleva el número nuevo
    assert not any("tarjeta" in w.lower() and "jugador" in w.lower() for w in res.warnings)


def _raw():
    from analysis import loaders

    return loaders.load_players([HOME, AWAY])


def test_it_can_be_turned_off_and_then_players_are_those_of_before(match):
    on, off = (_run(match, _settings(player_discipline=flag), competition_name=LEAGUE_NAME) for flag in (True, False))
    assert "p_fouled_1" not in off.players.columns and "p_card_simple" not in off.players.columns
    a, b = on.players.set_index("player_id"), off.players.set_index("player_id")
    assert (a["p_card_simple"].dropna() == b["p_card"].dropna()).all() and a["p_card"].notna().sum() == b["p_card"].notna().sum()
    same = [c for c in b.columns if not c.startswith("p_card")]
    pd.testing.assert_frame_equal(a[same], b[same])


def test_a_broken_model_keeps_the_old_formula_and_says_it(match, monkeypatch):
    from analysis import player_discipline as PD

    def boom(*a, **k):
        raise RuntimeError("roto")

    monkeypatch.setattr(PD, "for_match", boom)
    res, off = (_run(match, _settings(player_discipline=flag), competition_name=LEAGUE_NAME) for flag in (True, False))
    pd.testing.assert_frame_equal(res.players, off.players)
    assert [w for w in res.warnings if w.startswith("Tarjeta por jugador con la fórmula anterior")]
    assert not [w for w in off.warnings if "fórmula anterior" in w]


def test_without_the_team_numbers_the_simpler_model_is_used_and_said(match, monkeypatch):
    from analysis import discipline_engine as DE

    def boom(*a, **k):
        raise RuntimeError("sin motor de equipos")

    monkeypatch.setattr(DE, "build", boom)
    res = _run(match, _settings(), competition_name=LEAGUE_NAME)
    priced = _priced(res)
    assert len(priced) and (priced["card_model"] == "jugador").all() and (priced["fouled_model"] == "jugador").all()
    assert [w for w in res.warnings if w.startswith("Tarjeta y faltas recibidas por jugador sin el ajuste del partido")]


def test_a_past_match_only_sees_earlier_referee_matches(match, monkeypatch):
    from analysis import discipline_engine as DE
    from analysis import referee as rf
    from analysis import referee_store

    rows = pd.DataFrame({"match_id": [1, 2, 3], "referee_id": 5, "referee_name": "Juez", "competition_name": LEAGUE_NAME,
                         "date_key": [20260901, 20261001, 20261101], "yellows": 4.0, "fouls": 24.0, "reds": 0.0})[referee_store.COLUMNS]
    monkeypatch.setattr(rf, "_rows", lambda: rows)
    seen, real = {}, DE.build

    def spy(home, away, tier, referee=None, referee_rows=None, settings=None):
        seen["rows"], seen["tier"] = referee_rows, tier
        return real(home, away, tier, referee, referee_rows, settings)

    monkeypatch.setattr(DE, "build", spy)
    _run(match, _settings(before_date=datetime(2026, 10, 1), exclude_match_id=1), competition_name=LEAGUE_NAME)
    assert seen["rows"]["match_id"].tolist() == []                     # el 1 se excluye y el 2 es de ese mismo día
    _run(match, _settings(before_date=datetime(2026, 10, 2)), competition_name=LEAGUE_NAME)
    assert seen["rows"]["match_id"].tolist() == [1, 2] and seen["tier"] == 1
    _run(match, _settings(), competition_name=LEAGUE_NAME)
    assert seen["rows"]["match_id"].tolist() == [1, 2, 3]


def test_player_evidence_restarts_with_this_calculation():
    """La tarjeta por jugador cambió de cálculo después de futbol-v7: lo registrado de jugadores con versiones anteriores a ese
    cambio no cuenta para su peso ni para decir que supera al mercado. Las demás familias conservan lo suyo."""
    from analysis import tracking as T
    from analysis.selection_football import football_cfg

    d = football_cfg().raw["dossier"]
    start = T.version_number(d["evidence_since"]["jugadores"])
    assert 7 < start <= T.version_number(d["model_version"])
    row = dict(outcome=1, prob=0.6, fair_market=0.5, odd=1.9, fixture_date="2026-12-20")
    keys = [("jugadores", "player.card.ana.1", f"futbol-v{start - 1}"), ("jugadores", "player.card.luis.1", f"futbol-v{start}"),
            ("jugadores", "player.shots.ana.2", "futbol-v7"), ("corners", "count.corners_total.8.5.over", d["evidence_since"]["corners"])]
    log = pd.DataFrame([{**row, "match_id": i, "family": f, "market_key": k, "model_version": v} for i, (f, k, v) in enumerate(keys)])
    kept = T.evidence_rows(log)
    assert list(kept["match_id"]) == [1, 3] and list(kept["family"]) == ["jugadores", "corners"]      # la de la versión nueva y los córners


def test_the_referee_switch_also_rules_what_reaches_the_players(match, monkeypatch):
    """«Ajustar por árbitro» apagado es apagado en todas partes: tampoco entra en lo que se espera de cada equipo hoy."""
    from analysis import discipline_engine as DE

    seen, real = [], DE.build

    def spy(home, away, tier, referee=None, referee_rows=None, settings=None):
        seen.append(referee)
        return real(home, away, tier, referee, referee_rows, settings)

    monkeypatch.setattr(DE, "build", spy)
    for flag in (True, False):
        _run(match, _settings(manual_referee="Juez", adjust_referee=flag), competition_name=LEAGUE_NAME)
    assert seen == ["Juez", None]


def test_shots_come_from_their_model_and_can_be_turned_off(match):
    on, off = (_run(match, _settings(player_shots=flag), competition_name=LEAGUE_NAME) for flag in (True, False))
    a, b = on.players.set_index("player_id"), off.players.set_index("player_id")
    assert "shot_model" not in b.columns and a["shot_model"].notna().sum() >= 10
    assert (a["p_shot_1"].notna() == b["p_shot_1"].notna()).all() and (a["p_shot_1"].dropna() != b["p_shot_1"].dropna()).any()
    same = [c for c in b.columns if not c.startswith(("p_shot_", "p_sot_"))]
    pd.testing.assert_frame_equal(a[same], b[same])
    prices = on.markets[on.markets["market_key"].str.startswith("player.shots.")]["prob"]
    assert len(prices) and set(np.round(prices, 9)) <= set(np.round(a[["p_shot_1", "p_shot_2", "p_shot_3"]].stack(), 9))


def test_broken_shots_model_keeps_the_old_formula_and_says_it(match, monkeypatch):
    from analysis import player_shots as PS

    def boom(*a, **k):
        raise RuntimeError("roto")

    monkeypatch.setattr(PS, "for_match", boom)
    res, off = (_run(match, _settings(player_shots=flag), competition_name=LEAGUE_NAME) for flag in (True, False))
    pd.testing.assert_frame_equal(res.players, off.players)
    assert [w for w in res.warnings if w.startswith("Remates y tiros a puerta por jugador con la fórmula anterior")]
