import numpy as np
import pandas as pd

from analysis import observed as OB
from analysis import value as V


def _sample(scores, tiers=None, **extra):
    df = pd.DataFrame({"goals_for": [s[0] for s in scores], "goals_against": [s[1] for s in scores]})
    df["competition_tier"] = tiers or [1] * len(scores)
    for k, v in extra.items():
        df[k] = v
    return df


def test_observed_counts_each_team_in_its_role_and_skips_friendlies():
    home = _sample([(2, 0), (1, 1), (3, 1), (0, 1), (5, 0)], tiers=[1, 1, 1, 1, 4])   # el 5-0 es amistoso: no cuenta
    away = _sample([(0, 2), (1, 1), (2, 0)])                                          # perdió, empató, ganó
    t = OB.observed_frequencies(["ft.1x2.1", "ft.dc.1X", "ft.ou.2.5.over", "ft.home_totals.1.5.over",
                                 "ft.away_totals.0.5.over"], home, away).set_index("market_key")
    # gana el local: victorias del local (2 de 4) y derrotas del visitante (1 de 3)
    assert tuple(t.loc["ft.1x2.1", ["obs_home_hits", "obs_home_n", "obs_away_hits", "obs_away_n"]]) == (2, 4, 1, 3)
    assert abs(t.loc["ft.1x2.1", "obs_rate"] - 3 / 7) < 1e-12
    assert tuple(t.loc["ft.dc.1X", ["obs_home_hits", "obs_away_hits"]]) == (3, 2)
    assert tuple(t.loc["ft.ou.2.5.over", ["obs_home_hits", "obs_away_hits"]]) == (1, 0)
    # local marca 2+: lo marcó el local (2 de 4) / lo recibió el visitante (1 de 3)
    assert tuple(t.loc["ft.home_totals.1.5.over", ["obs_home_hits", "obs_away_hits"]]) == (2, 1)
    # visitante marca: lo recibió el local (3 de 4) / lo marcó el visitante (2 de 3)
    assert tuple(t.loc["ft.away_totals.0.5.over", ["obs_home_hits", "obs_away_hits"]]) == (3, 2)


def test_observed_skips_matches_without_the_stat_and_player_markets():
    home = _sample([(1, 0), (1, 0), (1, 0)], corners_for=[6, 4, np.nan], corners_against=[5, 3, np.nan], stats_missing=[0, 0, 1])
    away = _sample([(0, 0)], corners_for=[2], corners_against=[9], stats_missing=[0])
    t = OB.observed_frequencies(["count.corners_total.9.5.over", "count.corners_home.4.5.over", "player.goal.x.1"],
                                home, away).set_index("market_key")
    assert tuple(t.loc["count.corners_total.9.5.over", ["obs_home_hits", "obs_home_n", "obs_away_hits", "obs_away_n"]]) == (1, 2, 1, 1)
    # córners del local: a favor del local (6 sí, 4 no) / en contra del visitante (9 sí)
    assert tuple(t.loc["count.corners_home.4.5.over", ["obs_home_hits", "obs_home_n", "obs_away_hits"]]) == (1, 2, 1)
    assert t.loc["player.goal.x.1", "obs_home_n"] == 0 and np.isnan(t.loc["player.goal.x.1", "obs_rate"])


def _value(prob, fair, odd):
    markets = pd.DataFrame([{"market_key": "ft.ou.1.5.over", "family": "goles", "period": "FT", "label": "Más de 1.5 goles",
                             "prob": prob, "p05": prob - .04, "p95": prob + .04, "tier": "Media", "variant": "mezcla", "ranked": True}])
    from analysis.odds import ODDS_COLUMNS
    odds = pd.DataFrame([{"house": "Rushbet", "market_key": "ft.ou.1.5.over", "line": 1.5, "odd": odd, "implied": 1 / odd,
                          "fair_market": fair, "overround": .05, "offer_id": 1, "criterion": "c", "mapped": True,
                          "approx": False, "status": "OPEN"}], columns=ODDS_COLUMNS)
    return V.value_table(markets, odds)


def test_agreement_counts_sources_above_required_probability():
    v = _value(prob=.78, fair=.70, odd=1.40)          # exige 71.4%: modelo sí, mercado no
    assert list(v.columns) == V.VALUE_COLUMNS
    assert (v.loc[0, "agreement"], v.loc[0, "agreement_of"]) == (1, 2)   # todavía sin observado
    home = _sample([(2, 1)] * 8 + [(1, 0)] * 2)       # 8 de 10
    away = _sample([(1, 1)] * 7 + [(0, 0)] * 3)       # 7 de 10
    out = V.attach_observed(v, OB.observed_frequencies(v["market_key"], home, away))
    r = out.iloc[0]
    assert (r["obs_home_hits"], r["obs_home_n"], r["obs_away_hits"], r["obs_away_n"]) == (8, 10, 7, 10)
    assert abs(r["obs_rate"] - .75) < 1e-12 and (r["agreement"], r["agreement_of"]) == (2, 3)
    few = V.attach_observed(v, OB.observed_frequencies(v["market_key"], home.head(3), away.head(3))).iloc[0]
    assert few["obs_home_n"] == 3 and few["agreement_of"] == 2   # menos de OBS_MIN_N partidos: no cuenta como fuente


def test_package_shows_observed_and_agreement(fixture_json, fresh_dbs):
    from analysis.dossier import build_markdown
    from tests.test_dossier import _result_odds

    res = _result_odds(fixture_json, fresh_dbs)
    assert {"obs_home_n", "agreement", "agreement_of"} <= set(res.value.columns)
    md = build_markdown(res)
    sec = md[md.find("## Cuotas y valor"):md.find("## Océanos azules")]
    assert "Observado Real Sociedad" in sec and "Observado Real Madrid" in sec and "| Acuerdo |" in sec
    assert " de 1 (" in sec   # la muestra de la prueba tiene un partido oficial por equipo


def test_observed_by_venue_home_at_home_away_away():
    """B3: observado por sede = el local en sus partidos de local y el visitante en sus partidos de visitante."""
    home = _sample([(2, 0), (0, 1), (3, 1)], is_home=[1, 0, 1])                       # en casa: ganó 2 de 2
    away = _sample([(0, 2), (2, 0)], is_home=[0, 1])                                  # fuera: perdió 1 de 1
    t = OB.observed_frequencies(["ft.1x2.1"], home, away).set_index("market_key")
    assert tuple(t.loc["ft.1x2.1", ["obs_venue_hits", "obs_venue_n"]]) == (3, 3)
    assert t.loc["ft.1x2.1", "obs_venue_rate"] == 1.0
