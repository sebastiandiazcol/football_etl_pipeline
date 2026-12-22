"""El motor de conteos dentro de los mercados: cambia tiros, tiros a puerta y córners, y nada más."""
import numpy as np
import pytest

from analysis import confidence as c
from analysis import count_engine as CE
from analysis.models import count_pmf
from tests.test_confidence import _synthetic_team, _weights

ENGINE_KEYS = tuple(f"count.{f}_" for f in CE.FAMILIES)
N = 12
NAMES = dict(home_name="Local FC", away_name="Visita FC")


@pytest.fixture(scope="module")
def match():
    teams = []
    for team, rivals in ((1, 10), (2, 40)):
        teams.append(_synthetic_team(team, N).assign(team_id=team, opponent_id=np.arange(N) + rivals, match_id=np.arange(N) + 100 * team,
                                                     rank_recent=np.arange(N), competition_tier=1))
    engine = CE.build(*teams, tier=1)
    assert not engine.skipped
    return teams, engine


def _probs(teams, engine):
    df, aux = c.compute_all_markets(*teams, _weights(N), _weights(N), c.MarketSettings(count_engine=engine), **NAMES)
    return df[df["variant"] == "mezcla"].set_index("market_key")["prob"], aux


def test_only_the_engine_families_change(match):
    teams, engine = match
    (before, _), (after, _) = _probs(teams, None), _probs(teams, engine)
    others = [k for k in before.index if not k.startswith(ENGINE_KEYS)]
    assert len(others) > 200 and [k for k in after.index if not k.startswith(ENGINE_KEYS)] == others
    assert (before[others] == after[others]).all()
    for family in CE.FAMILIES:
        keys = [k for k in before.index.intersection(after.index) if k.startswith(f"count.{family}_")]
        assert (before[keys] - after[keys]).abs().max() > 0.005


def test_blocks_carry_the_engine_numbers(match):
    teams, engine = match
    _, aux = _probs(teams, engine)
    for period in ("ft", "ht", "2h"):
        block, wanted = aux["counts"][period]["corners"], engine.moments("corners", period)
        assert block["source"] == "regresión" and block["home"]["mean"] == pytest.approx(wanted["home"][0])
        assert block["total"]["mean"] == pytest.approx(wanted["total"][0])
        assert block["total"]["pmf"] == pytest.approx(count_pmf(*wanted["total"])[0])
        assert aux["counts"][period]["fouls"]["source"] == "promedio"
    assert aux["counts"]["ft"]["sot"]["home"]["for_mean"] == engine.own_mean["sot"][0]
    assert aux["counts"]["ft"]["sot"]["away"]["for_mean"] == engine.own_mean["sot"][1]


def test_skipped_family_keeps_the_average(match):
    teams, engine = match
    _, plain = _probs(teams, None)
    _, aux = _probs(teams, CE.CountEngine(skipped=dict.fromkeys(CE.FAMILIES, "motivo")))
    assert aux["counts"]["ft"]["shots"]["source"] == "promedio"
    assert aux["counts"]["ft"]["shots"]["home"]["mean"] == plain["counts"]["ft"]["shots"]["home"]["mean"]


def test_referee_factor_would_also_scale_the_engine(match):
    teams, engine = match
    settings = c.MarketSettings(count_engine=engine, mean_factors={"shots": 1.1})
    _, aux = c.compute_all_markets(*teams, _weights(N), _weights(N), settings, **NAMES)
    shots, plain = aux["counts"]["ft"]["shots"], engine.moments("shots")
    assert shots["home"]["mean"] == pytest.approx(1.1 * plain["home"][0]) and shots["total"]["mean"] == pytest.approx(1.1 * plain["total"][0])


def test_intervals_of_the_other_families_do_not_move_and_the_engine_ones_have_width(match):
    teams, engine = match
    bands = {}
    for name, e in (("antes", None), ("motor", engine)):
        boot = c.bootstrap_markets(*teams, _weights(N), _weights(N), c.MarketSettings(count_engine=e), B=40, **NAMES)
        bands[name] = boot.set_index("market_key")[["p05", "p95"]]
    others = [k for k in bands["antes"].index if not k.startswith(ENGINE_KEYS)]
    assert len(others) > 100 and bands["motor"].loc[others].equals(bands["antes"].loc[others])
    df, _ = c.compute_all_markets(*teams, _weights(N), _weights(N), c.MarketSettings(count_engine=engine), **NAMES)
    out = c.attach_confidence(df, bands["motor"].reset_index(), 8.0, 8.0).set_index("market_key")
    ours = out[out.index.str.startswith(ENGINE_KEYS) & out["prob"].between(0.3, 0.7)]
    assert len(ours) > 20 and ours["width"].between(0.02, 0.6).all()
