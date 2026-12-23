"""Goles por mitad: cada mitad es lo esperado del partido por su parte típica (`[goals] first_half_share`)."""
import numpy as np
import pandas as pd
import pytest

from analysis import confidence as c
from analysis import league as lg
from analysis import models as m
from analysis.selection_football import football_cfg
from tests.test_confidence import _synthetic_team, _weights

HALVES = ("ht", "2h")
SIDES = ("lam_home", "lam_away")


def _markets(home, away, settings=None):
    return c.compute_all_markets(home, away, _weights(len(home)), _weights(len(away)), settings or c.MarketSettings(),
                                 home_name="Local", away_name="Visita")


def _all_goals_before_the_break(team):
    """Los mismos marcadores finales, con todos los goles en el primer tiempo."""
    return team.assign(goals_ht_for=team.goals_for, goals_ht_against=team.goals_against, goals_2h_for=0, goals_2h_against=0)


def _half_goal_probs(markets):
    rows = markets[markets.variant.isin(["mezcla", "goles"]) & markets.market_key.str.startswith(("ht.", "2h.", "htft."))]
    return rows.set_index(["market_key", "variant"]).prob.sort_index()


def test_the_share_is_one_number_in_the_config():
    share = football_cfg().raw["goals"]["first_half_share"]
    assert m.first_half_goal_share() == share
    assert 0.416 <= share <= 0.459                  # lo medido: 43,7 % [41,6 %, 45,9 %] de 1.493 goles; fuera de ahí, volver a medir


def test_the_doubt_about_the_share_stays_inside_what_the_data_leave_open():
    """Ni menos que el error con que se midió la parte típica (0,013), ni más que lo más que los equipos pueden diferir sin que los
    datos lo descarten: 0,025 con los goles a favor, 0,035 con todos, 0,060 con los goles en contra (0,061 con el error de medición)."""
    sd = football_cfg().raw["goals"]["first_half_share_sd"]
    assert m.first_half_share_sd() == sd
    assert 0.013 <= sd <= 0.062


def test_each_half_is_the_full_match_times_its_share():
    _table, aux = _markets(_synthetic_team(1), _synthetic_team(2))
    share, lam = m.first_half_goal_share(), aux["lambdas"]
    assert list(lam) == ["ft", "ht", "2h"] and all(list(lam[p]) == ["goles", "mezcla"] for p in HALVES)
    for variant in ("goles", "mezcla"):
        for who in SIDES:
            full = lam["ft"][variant][who]
            assert lam["ht"][variant][who] == pytest.approx(share * full)
            assert lam["2h"][variant][who] == pytest.approx((1 - share) * full)


def test_how_the_sample_split_its_goals_does_not_move_the_halves():
    """Entre equipos la parte del 1T no se distingue del azar: los mismos marcadores finales dan las mismas mitades."""
    home, away = _synthetic_team(1), _synthetic_team(2)
    usual, _aux = _markets(home, away)
    early, _aux = _markets(_all_goals_before_the_break(home), _all_goals_before_the_break(away))
    assert len(_half_goal_probs(usual)) > 100
    pd.testing.assert_series_equal(_half_goal_probs(usual), _half_goal_probs(early))


def test_halves_do_not_need_matches_with_half_data():
    home, away = _synthetic_team(1), _synthetic_team(2)
    _table, known = _markets(home, away)
    _table, unknown = _markets(home.assign(ht_available=0), away.assign(ht_available=0))
    for period in HALVES:
        for who in SIDES:
            assert unknown["lambdas"][period]["mezcla"][who] == pytest.approx(known["lambdas"][period]["mezcla"][who])
        assert unknown["lambdas"][period]["mezcla"]["available"]


def test_league_averages_and_fallbacks_read_the_same_share(monkeypatch):
    monkeypatch.setitem(football_cfg().raw["goals"], "first_half_share", 0.40)
    priors = lg.period_priors({"home": 1.5, "away": 1.0})
    assert priors["ht"] == pytest.approx((0.60, 0.40)) and priors["2h"] == pytest.approx((0.90, 0.60))
    first, second = m.rescale_halves((1.0, 2.0), (0.0, 0.0), (0.0, 0.0))        # sin goles por mitad en que apoyarse
    assert first == pytest.approx((0.40, 0.80)) and second == pytest.approx((0.60, 1.20))
    nothing = pd.DataFrame()
    assert m.first_half_share(nothing, [], nothing, []) == pytest.approx(0.40)
    _table, aux = _markets(_synthetic_team(1), _synthetic_team(2))
    assert aux["lambdas"]["ht"]["mezcla"]["lam_home"] == pytest.approx(0.40 * aux["lambdas"]["ft"]["mezcla"]["lam_home"])


def test_a_share_per_team_can_be_given(monkeypatch):
    """El remuestreo lo usa para mover la parte del 1T; el análisis normal no la pasa."""
    _table, aux = _markets(_synthetic_team(1), _synthetic_team(2), c.MarketSettings(first_half_share=(0.50, 0.30)))
    lam = aux["lambdas"]
    for period, who, part in (("ht", "lam_home", 0.50), ("ht", "lam_away", 0.30), ("2h", "lam_home", 0.50), ("2h", "lam_away", 0.70)):
        assert lam[period]["mezcla"][who] == pytest.approx(part * lam["ft"]["mezcla"][who]), (period, who)


def test_the_old_split_can_still_be_measured(monkeypatch):
    """«model» sigue estimando cada mitad con sus propios goles, para poder repetir la comparación."""
    monkeypatch.setattr(m, "HALF_SPLIT", "model")
    home, away = _synthetic_team(1), _synthetic_team(2)
    _table, usual = _markets(home, away)
    _table, early = _markets(_all_goals_before_the_break(home), _all_goals_before_the_break(away))
    lam = usual["lambdas"]
    assert early["lambdas"]["ht"]["mezcla"]["lam_home"] > lam["ht"]["mezcla"]["lam_home"]
    assert lam["ht"]["mezcla"]["lam_home"] + lam["2h"]["mezcla"]["lam_home"] == pytest.approx(lam["ft"]["mezcla"]["lam_home"])
    assert lam["ht"]["mezcla"]["lam_home"] != pytest.approx(m.first_half_goal_share() * lam["ft"]["mezcla"]["lam_home"])


def _bands(B=80, settings=None):
    home, away, w = _synthetic_team(1), _synthetic_team(2), _weights(10)
    settings = settings or c.MarketSettings()
    return c.bootstrap_markets(home, away, w, w, settings, B=B, home_name="Local", away_name="Visita").set_index("market_key")


def _shares_seen(monkeypatch, settings=None, B=200):
    """La parte del 1T con la que se calculó cada vez: primero el valor que se muestra, después cada vuelta del remuestreo."""
    seen, real = [], c.compute_all_markets

    def spy(*args, **kw):
        seen.append(args[4].first_half_share)
        return real(*args, **kw)

    monkeypatch.setattr(c, "compute_all_markets", spy)
    _bands(B, settings)
    return seen[0], np.array(seen[1:])


def test_the_band_of_half_markets_carries_what_is_not_known_about_the_share(monkeypatch):
    """Fijar la parte del 1T no debe estrechar la banda: cada vuelta del remuestreo mueve la parte de cada equipo."""
    moved = _bands()
    monkeypatch.setitem(football_cfg().raw["goals"], "first_half_share_sd", 0.0)
    fixed = _bands()
    halves = fixed.index.str.startswith(("ht.", "2h."))
    assert halves.sum() > 50 and (~halves).sum() > 50
    assert (moved.p95 - moved.p05)[halves].mean() > 1.05 * (fixed.p95 - fixed.p05)[halves].mean()
    pd.testing.assert_frame_equal(moved[~halves], fixed[~halves])            # partido completo y conteos: ni un decimal


def test_each_replicate_draws_a_share_for_each_team(monkeypatch):
    shown, draws = _shares_seen(monkeypatch)
    assert shown is None                                                    # el valor que se muestra usa la parte típica
    share, spread = m.first_half_goal_share(), football_cfg().raw["goals"]["first_half_share_sd"]
    assert draws.shape == (200, 2) and abs(draws.mean() - share) < 0.005
    assert 0.8 * spread < draws.std(axis=0).min() and draws.std(axis=0).max() < 1.2 * spread
    assert abs(np.corrcoef(draws.T)[0, 1]) < 0.2                            # una por equipo, no la misma para los dos


def test_the_band_moves_around_the_share_the_caller_gave(monkeypatch):
    shown, draws = _shares_seen(monkeypatch, c.MarketSettings(first_half_share=(0.50, 0.30)))
    assert shown == (0.50, 0.30)
    assert np.allclose(draws.mean(axis=0), (0.50, 0.30), atol=0.01)


def test_the_dossier_says_how_halves_are_computed(fixture_json, fresh_dbs):
    from analysis.dossier import _methodology_section
    from tests.test_dossier import _result

    text = _methodology_section(_result(fixture_json, fresh_dbs))
    goals = football_cfg().raw["goals"]
    assert "reescaladas" not in text
    assert f"1T = {goals['first_half_share']:.0%} de los goles esperados del partido" in text
    assert f"mueve además la parte del 1T de cada equipo (desviación {goals['first_half_share_sd']:g})" in text


def test_the_new_halves_have_their_own_model_version():
    """Lo registrado con la versión anterior se puede separar de lo calculado con las mitades nuevas."""
    from analysis.pipeline import model_version
    from analysis.tracking import version_number

    assert version_number(model_version()) >= 8


def test_markets_made_only_of_halves_do_not_inherit_evidence_of_the_old_halves():
    """Descanso/final y los dos «ambas mitades» salen solo de las mitades: lo registrado antes de su último cambio de cálculo
    (v8 primero; v10 después, cuando pasaron a salir del marcador del partido completo) no decide su peso w.
    Los goles de 1T y 2T comparten grupo con los del partido (`core.mixing.group`), así que su historial no se puede separar."""
    from analysis import tracking as T

    row = dict(match_id=1, outcome=1, prob=0.3, fair_market=0.25, odd=3.8, fixture_date="2026-12-20", family="mitades")
    keys = [("htft.ht_ft.1/1", "futbol-v8"), ("htft.ht_ft.1/1", "futbol-v10"), ("htft.both_halves.home", "futbol-v9"),
            ("htft.goal_both_halves.yes", None), ("ht.ou.0.5.over", "futbol-v7"), ("ft.1x2.1", "futbol-v7")]
    log = pd.DataFrame([{**row, "market_key": k, "model_version": v} for k, v in keys])
    assert list(T.evidence_rows(log)["family"]) == ["ht_ft", "total", "ganador"]
