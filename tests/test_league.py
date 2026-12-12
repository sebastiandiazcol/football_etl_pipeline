import numpy as np
import pandas as pd
import pytest
from sqlalchemy import text

from analysis import confidence as c
from analysis import league as lg
from config.leagues import DEFAULT_PRIOR
from tests.test_confidence import _full, _weights
from tests.test_models_goals import _teams


def _insert_matches(n, comp_id=900, comp_name="Chile, Primera División", home_goals=2, away_goals=1):
    from db.database import engine_gold

    with engine_gold.begin() as cn:
        cn.execute(text("INSERT INTO dim_competition (competition_id, competition_name, tier) VALUES (:i, :n, 1)"),
                   {"i": comp_id, "n": comp_name})
        for i in range(n):
            cn.execute(text(
                "INSERT INTO fact_team_match (match_id, team_id, opponent_id, competition_id, is_home, goals_for, goals_against) "
                "VALUES (:m, 1, 2, :c, 1, :gf, :ga)"), {"m": 1000 + i, "c": comp_id, "gf": home_goals, "ga": away_goals})
            cn.execute(text(
                "INSERT INTO fact_team_match (match_id, team_id, opponent_id, competition_id, is_home, goals_for, goals_against) "
                "VALUES (:m, 2, 1, :c, 0, :gf, :ga)"), {"m": 1000 + i, "c": comp_id, "gf": away_goals, "ga": home_goals})


def test_league_entry_disambiguates_by_country():
    es = lg.league_entry("España, LaLiga")
    ar = lg.league_entry("Argentina, Primera División")
    cl = lg.league_entry("Chile, Primera División")
    assert es["country"] == "espana"
    assert ar["country"] == "argentina" and cl["country"] == "chile"
    assert ar is not cl
    assert lg.league_entry("Planeta Marte, Liga X") is None
    assert lg.league_entry(None) is None


def test_league_prior_sources(fresh_dbs):
    _insert_matches(40)
    p = lg.league_prior("Chile, Primera División")
    assert p["source"] == "base propia" and p["n"] == 40
    assert p["home"] == pytest.approx(2.0) and p["away"] == pytest.approx(1.0)


def test_league_prior_39_rows_uses_table(fresh_dbs):
    _insert_matches(39)
    p = lg.league_prior("Chile, Primera División")
    entry = lg.league_entry("Chile, Primera División")
    assert p["source"] == "tabla" and p["home"] == entry["home"] and p["away"] == entry["away"]


def test_league_prior_unknown_is_default(fresh_dbs):
    p = lg.league_prior("Planeta Marte, Liga X")
    assert (p["home"], p["away"]) == DEFAULT_PRIOR and p["source"] == "por defecto"
    assert lg.league_prior(None)["source"] == "por defecto"


def test_period_priors_proportions():
    pp = lg.period_priors({"home": 1.5, "away": 1.0})
    assert pp["ft"] == (1.5, 1.0)
    assert pp["ht"] == pytest.approx((0.66, 0.44)) and pp["2h"] == pytest.approx((0.84, 0.56))


def test_cross_league_symmetric_and_clipped(monkeypatch):
    same = lg.cross_league("España, LaLiga", "España, LaLiga")
    assert same["factor_home"] == 1.0 and same["factor_away"] == 1.0 and not same["differs"]
    monkeypatch.setattr(lg, "league_entry", lambda n: {"strength": {"A": 1.0, "B": 0.6, "C": 0.95, "D": 0.85}[n]})
    r = lg.cross_league("A", "B")
    assert r["factor_home"] == 1.25 and r["factor_away"] == 0.80 and r["differs"] and r["applied"]
    r2 = lg.cross_league("C", "D")
    assert r2["factor_home"] * r2["factor_away"] == pytest.approx(1.0)
    assert r2["factor_home"] > 1.0


def test_cross_league_unknown():
    r = lg.cross_league("Planeta Marte, Liga X", "España, LaLiga")
    assert r["applied"] is False and r["differs"] is True
    assert r["factor_home"] == 1.0 and r["factor_away"] == 1.0
    assert lg.cross_league(None, "España, LaLiga")["applied"] is False


def test_dominant_league_ignores_cups():
    s = pd.DataFrame({"competition_name": ["España, LaLiga", "España, Copa del Rey", "Inglaterra, Premier League",
                                           "España, LaLiga", "UEFA Champions League"]})
    w = pd.Series([1.0, 5.0, 1.5, 1.0, 9.0])
    assert lg.dominant_league(s, w) == "España, LaLiga"
    cups = pd.DataFrame({"competition_name": ["España, Copa del Rey"]})
    assert lg.dominant_league(cups, pd.Series([1.0])) is None


def test_estimate_lambdas_uses_given_prior():
    from analysis import models as m

    h, a = _teams()
    r = m.estimate_lambdas(h, a, pd.Series([0.0] * len(h)), pd.Series([0.0] * len(a)), priors=(1.7, 0.9))
    assert (r["lam_home"], r["lam_away"]) == (1.7, 0.9)


def test_lam_factors_scale_ft_and_halves():
    h, a = _teams()
    kw = dict(home_name="H", away_name="A", include_counts=False)
    _, base = c.compute_all_markets(_full(h), _full(a), _weights(4), _weights(4), c.MarketSettings(), **kw)
    _, adj = c.compute_all_markets(_full(h), _full(a), _weights(4), _weights(4), c.MarketSettings(),
                                   lam_factors=(1.2, 0.9), **kw)
    b, d = base["lambdas"], adj["lambdas"]
    assert d["ft"]["mezcla"]["lam_home"] == pytest.approx(b["ft"]["mezcla"]["lam_home"] * 1.2)
    assert d["ft"]["mezcla"]["lam_away"] == pytest.approx(b["ft"]["mezcla"]["lam_away"] * 0.9)
    for side in ("lam_home", "lam_away"):
        assert d["ht"]["mezcla"][side] + d["2h"]["mezcla"][side] == pytest.approx(d["ft"]["mezcla"][side])


def test_settings_feed_compute_and_bootstrap():
    h, a = _teams()
    kw = dict(home_name="H", away_name="A", include_counts=False)
    s = c.MarketSettings(lam_factors=(1.3, 0.8), priors={"ft": (1.6, 1.0), "ht": (0.7, 0.45), "2h": (0.9, 0.55)})
    _, aux = c.compute_all_markets(_full(h), _full(a), _weights(4), _weights(4), s, **kw)
    _, base = c.compute_all_markets(_full(h), _full(a), _weights(4), _weights(4), c.MarketSettings(), **kw)
    assert aux["lambdas"]["ft"]["mezcla"]["lam_home"] != base["lambdas"]["ft"]["mezcla"]["lam_home"]
    # explicit kwargs override the settings
    _, aux2 = c.compute_all_markets(_full(h), _full(a), _weights(4), _weights(4), s, lam_factors=(1.0, 1.0),
                                    priors={}, **kw)
    assert aux2["lambdas"]["ft"]["mezcla"]["lam_home"] != aux["lambdas"]["ft"]["mezcla"]["lam_home"]
    boot = c.bootstrap_markets(_full(h), _full(a), _weights(4), _weights(4),
                               c.MarketSettings(lam_factors=(2.0, 0.5)), B=20, home_name="H", away_name="A")
    boot0 = c.bootstrap_markets(_full(h), _full(a), _weights(4), _weights(4),
                                c.MarketSettings(), B=20, home_name="H", away_name="A")
    k = "ft.1x2.1"
    assert boot[boot.market_key == k].p05.iloc[0] > boot0[boot0.market_key == k].p95.iloc[0]


def test_tier_cap_downgrades_goal_families_only(monkeypatch):
    h, a = _teams()
    df, _ = c.compute_all_markets(_full(h), _full(a), _weights(4), _weights(4), c.MarketSettings(), home_name="H", away_name="A")
    boot = c.bootstrap_markets(_full(h), _full(a), _weights(4), _weights(4), c.MarketSettings(), B=10, home_name="H", away_name="A")
    # fuerza un nivel Alta de base para aislar el efecto del tope
    monkeypatch.setattr(c, "confidence_tier", lambda *a_: "Alta")
    alta = c.attach_confidence(df, boot, 20.0, 20.0)
    cap = c.attach_confidence(df, boot, 20.0, 20.0, tier_cap="Media")
    none = c.attach_confidence(df, boot, 20.0, 20.0, tier_cap=None)
    fam = cap["family"].isin(["resultado", "goles", "equipo", "mitades", "handicap"])
    was_alta = alta["tier"] == "Alta"
    assert (was_alta & fam).any() and (was_alta & ~fam).any()
    assert (none["tier"] == alta["tier"]).all()
    assert (cap.loc[was_alta & fam, "tier"] == "Media").all()
    assert (cap.loc[was_alta & ~fam, "tier"] == "Alta").all()
    assert (cap.loc[~was_alta, "tier"] == alta.loc[~was_alta, "tier"]).all()


def test_second_divisions_do_not_inherit_top_flight():
    laliga = lg.league_entry("España, LaLiga")
    for name in ("España, LaLiga 2", "España, LaLiga2"):
        e = lg.league_entry(name)
        assert e is not laliga and e is not None and e["second"]
    bl2 = lg.league_entry("Alemania, 2. Bundesliga")
    assert bl2 is not lg.league_entry("Alemania, Bundesliga") and bl2["second"]
    assert lg.league_entry("Italia, Serie B")["second"] and lg.league_entry("Italia, Serie B")["country"] == "italia"
    assert lg.league_entry("Argentina, Primera B Metropolitana") is None
    assert lg.league_entry("USA, MLS Next Pro") is None


def test_same_name_different_country_resolves_by_country():
    assert lg.league_entry("Brasil, Serie A")["country"] == "brasil"
    assert lg.league_entry("Italia, Serie A")["country"] == "italia"
    assert lg.league_entry("Bélgica, Pro League")["country"] == "belgica"
    assert lg.league_entry("Arabia Saudita, Pro League")["country"] == "arabia saudita"
    assert lg.league_entry("USA, MLS")["country"] == "estados unidos"
    assert lg.league_entry("Colombia, Liga BetPlay")["country"] == "colombia"
    assert lg.league_entry("Colombia, Torneo BetPlay")["second"]


def test_cross_league_none_note():
    r = lg.cross_league(None, "España, LaLiga")
    assert not r["applied"] and "liga dominante" in r["note"]


def test_competition_tier_second_divisions_are_tier_one():
    from analysis.context import competition_tier

    assert competition_tier("España, LaLiga 2") == 1 and competition_tier("Italia, Serie B") == 1


def test_gold_league_means_ignores_later_matches(fresh_dbs):
    from sqlalchemy import text
    from db.database import engine_gold
    from analysis import league as L

    with engine_gold.begin() as conn:
        conn.execute(text("INSERT INTO dim_competition (competition_id, competition_name) VALUES (9, 'Liga Prueba')"))
        for i in range(50):
            day = 20260101 + i if i < 28 else 20260201 + i - 28
            goals = 1 if day < 20260201 else 5
            conn.execute(text("INSERT INTO fact_team_match (match_id, team_id, opponent_id, is_home, competition_id, date_key, "
                              "goals_for, goals_against) VALUES (:m, 1, 2, 1, 9, :d, :g, 0)"), {"m": 1000 + i, "d": day, "g": goals})
    allm = L.gold_league_means("Liga Prueba")
    assert allm["n"] == 50 and allm["home"] > 2
    assert L.gold_league_means("Liga Prueba", before_date="2026-02-01") is None            # solo 28 anteriores (< 40)
    assert L.gold_league_means("Liga Prueba", min_matches=20, before_date="2026-02-01")["home"] == 1.0
