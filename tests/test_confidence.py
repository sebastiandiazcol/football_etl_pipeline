import numpy as np
import pandas as pd

from analysis import confidence as c
from tests.test_models_goals import _teams


def _weights(n):
    return pd.DataFrame({col: [1.0] * n for col in c.WEIGHT_COLUMNS})


def _full(h):
    return h.assign(
        shots_on_target_for=[5, 4, 6, 5], shots_on_target_against=[3, 4, 2, 3],
        total_shots_for=[14, 12, 15, 13], total_shots_against=[9, 10, 8, 9],
        corners_for=[6, 5, 7, 6], corners_against=[4, 5, 3, 4],
        fouls_for=[11, 12, 10, 13], fouls_against=[12, 11, 13, 10],
        yellow_cards_for=[2, 1, 2, 3], yellow_cards_against=[2, 2, 1, 2],
        red_cards_for=[0, 0, 0, 0], red_cards_against=[0, 0, 1, 0],
        stats_missing=[0] * 4,
    )


def test_compute_all_markets_shape():
    h, a = _teams()
    df, aux = c.compute_all_markets(
        _full(h), _full(a), _weights(4), _weights(4), c.MarketSettings(), home_name="Local FC", away_name="Visita FC"
    )
    assert {"ft.1x2.1", "ft.btts.yes", "ht.ou.0.5.over", "2h.1x2.X"} <= set(df.market_key)
    assert df[df.market_key == "ft.1x2.1"].label.iloc[0] == "Gana Local FC"
    assert set(df.variant) >= {"mezcla", "goles", "xg", "empirico"}
    assert any(k.startswith("count.sot_total.") for k in df.market_key)
    assert 0 < aux["red_card"] < 1


def test_tiers():
    assert c.confidence_tier(9, 0.10, 0.05) == "Alta"
    assert c.confidence_tier(6, 0.15, 0.30) == "Media"
    assert c.confidence_tier(4, 0.05, 0.0) == "Baja"


def test_bootstrap_and_rank():
    h, a = _teams()
    df, aux = c.compute_all_markets(_full(h), _full(a), _weights(4), _weights(4), c.MarketSettings(), home_name="H", away_name="A")
    boot = c.bootstrap_markets(_full(h), _full(a), _weights(4), _weights(4), c.MarketSettings(), B=50, home_name="H", away_name="A")
    out = c.attach_confidence(df, boot, 4.0, 4.0)
    row = out[(out.market_key == "ft.1x2.1")].iloc[0]
    assert row.p05 <= row.prob <= row.p95 and row.tier == "Baja"
    sig = c.rank_signals(out)
    assert (sig.prob.between(0.55, 0.85)).all()
    assert not {"ft.ou.0.5.over", "ft.ou.0.5.under"} <= set(sig.market_key)
    assert sig.p05.is_monotonic_decreasing


# ----------------------------------------------------------------------------
# Task 2: mercados ampliados
# ----------------------------------------------------------------------------
import time  # noqa: E402


def _synthetic_team(seed: int, n: int = 10) -> pd.DataFrame:
    """Muestra sintética de `n` partidos con conteos FT/1T/2T completos."""
    r = np.random.default_rng(seed)
    d = pd.DataFrame({
        "goals_for": r.poisson(1.5, n), "goals_against": r.poisson(1.1, n),
        "xg_for": r.uniform(0.5, 2.5, n), "xg_against": r.uniform(0.5, 2.0, n),
        "is_home": [1, 0] * (n // 2) + [1] * (n % 2), "ht_available": [1] * n,
    })
    d["goals_ht_for"] = np.minimum(r.poisson(0.7, n), d.goals_for)
    d["goals_ht_against"] = np.minimum(r.poisson(0.5, n), d.goals_against)
    d["goals_2h_for"] = d.goals_for - d.goals_ht_for
    d["goals_2h_against"] = d.goals_against - d.goals_ht_against
    for base, mu in (("shots_on_target", 4.5), ("total_shots", 12), ("corners", 5), ("fouls", 12), ("yellow_cards", 2)):
        for side in ("for", "against"):
            tot = r.poisson(mu, n)
            ht = np.minimum(r.poisson(mu * 0.45, n), tot)
            d[f"{base}_{side}"], d[f"{base}_ht_{side}"], d[f"{base}_2h_{side}"] = tot, ht, tot - ht
    d["red_cards_for"], d["red_cards_against"] = 0, 0
    d["stats_missing"], d["stats_missing_ht"], d["stats_missing_2h"] = 0, 0, 0
    return d


def _compute(n=10, **kw):
    return c.compute_all_markets(_synthetic_team(1, n), _synthetic_team(2, n), _weights(n), _weights(n), c.MarketSettings(),
                                 home_name="Local FC", away_name="Visita FC", **kw)


def test_market_keys_unique_within_mezcla():
    df, aux = _compute()
    mez = df[df.variant == "mezcla"]
    assert mez.market_key.is_unique
    keys = set(mez.market_key)
    assert {"ft.ou.5.5.over", "ft.ou.0.5.under", "ht.ou.3.5.over", "2h.ou.3.5.under", "ft.home_totals.3.5.over",
            "ft.ah.-1.5.home", "ft.ah.0.away", "ft.ah.1.home", "ft.h3w.-1.X", "ht.ah.-0.5.home"} <= keys
    assert any(k.startswith("count.corners_total_2h.") for k in keys)
    assert {"count.corners_1x2.1", "count.corners_1x2.X", "count.corners_1x2_ht.2", "count.cards_1x2_2h.1"} <= keys
    assert "2h" in aux["counts"] and aux["counts"]["2h"]


def test_handicap_rows_labels_and_push():
    df, _ = _compute()
    mez = df[df.variant == "mezcla"].set_index("market_key")
    assert mez.loc["ft.ah.-1.5.home", "label"] == "Local FC hándicap -1.5"
    assert mez.loc["ft.ah.-1.5.away", "label"] == "Visita FC hándicap +1.5"
    assert mez.loc["ft.ah.-1.5.home", "family"] == "handicap" and mez.loc["ft.h3w.-1.1", "family"] == "handicap"
    assert mez.loc["ft.ah.-1.home", "push"] > 0 and mez.loc["ft.ah.-1.5.home", "push"] == 0
    assert abs(mez.loc["ft.ah.-1.home", "prob"] + mez.loc["ft.ah.-1.away", "prob"] - 1) < 1e-9
    assert mez.loc["count.corners_1x2.1", "label"] == "Más córners: Local FC"
    assert mez.loc["count.corners_1x2.X", "label"] == "Más córners: empate"
    assert mez.loc["count.corners_1x2_2h.2", "period"] == "2T"
    s = sum(mez.loc[f"count.corners_1x2.{x}", "prob"] for x in "1X2")
    assert abs(s - 1) < 1e-9


def test_2h_lines_sum_to_ft_via_lambdas_and_lam_factors():
    base, aux0 = _compute()
    scaled, aux1 = _compute(lam_factors=(1.2, 0.9))
    for variant in ("goles", "mezcla"):
        for who, f in (("lam_home", 1.2), ("lam_away", 0.9)):
            ft0, ft1 = aux0["lambdas"]["ft"][variant][who], aux1["lambdas"]["ft"][variant][who]
            assert abs(ft1 - ft0 * f) < 1e-9
            half = aux1["lambdas"]["ht"][variant][who] + aux1["lambdas"]["2h"][variant][who]
            assert abs(half - ft1) < 1e-9


def test_priors_pass_through():
    _, aux0 = _compute(n=3)
    _, aux1 = _compute(n=3, priors={"ft": (2.5, 2.0), "ht": (1.1, 0.9), "2h": (1.4, 1.1)})
    assert aux1["lambdas"]["ft"]["goles"]["lam_home"] > aux0["lambdas"]["ft"]["goles"]["lam_home"]


def test_mean_factors_scale_cards_only_in_markets():
    base, a0 = _compute()
    f, a1 = _compute(mean_factors={"cards": 1.1})
    assert abs(a1["counts"]["ft"]["cards"]["total"]["mean"] - a0["counts"]["ft"]["cards"]["total"]["mean"] * 1.1) < 1e-9
    assert a1["counts"]["ft"]["corners"]["total"]["mean"] == a0["counts"]["ft"]["corners"]["total"]["mean"]


def test_small_sample_three_matches_does_not_raise():
    df, aux = _compute(n=3)
    assert len(df) > 100 and not aux["counts"]["2h"]
    assert not any("_2h." in k for k in df.market_key if k.startswith("count."))


def test_is_ranked_new_families():
    for key in ("ft.ou.0.5.over", "ft.ou.5.5.under", "ht.ou.2.5.over", "2h.btts.yes", "2h.dnb.1", "ht.1x2.X", "2h.dc.12",
                "ft.home_totals.3.5.under", "2h.away_totals.0.5.over", "ft.ah.-1.5.home", "ft.ah.0.5.away", "ht.ah.-0.5.home",
                "count.corners_total_2h.9.5.over", "count.fouls_home_ht.10.5.under", "count.cards_1x2.X", "count.sot_1x2_ht.1",
                "count.shots_1x2_2h.2"):
        assert c.is_ranked(key), key
    for key in ("ft.h3w.-1.X", "ft.ah.-1.home", "ft.ah.0.home", "ft.clean_sheet.home", "ht.win_to_nil.away", "htft.ht_ft.1/1",
                "htft.goal_both_halves.yes", "count.red_card.yes"):
        assert not c.is_ranked(key), key
    assert "handicap" in c.RANKED_FAMILIES


def test_only_ranked_subset_matches_full(monkeypatch):
    full, _ = _compute()
    part, aux = _compute(only_ranked=True)
    assert set(part.variant) == {"mezcla"} and part.market_key.is_unique
    mez = full[full.variant == "mezcla"].set_index("market_key")
    ranked_keys = {k for k in mez.index if c.is_ranked(k)}
    assert set(part.market_key) == ranked_keys
    # futbol-v10: en el análisis los goles de 1T y 2T salen del reparto del partido completo; el camino del remuestreo
    # (only_ranked) conserva la tabla propia de cada mitad, que es el centro de su banda. El resto coincide al decimal.
    halves = sorted(k for k in ranked_keys if k.startswith(("ht.", "2h.")))
    rest = sorted(ranked_keys - set(halves))
    by_key = part.set_index("market_key").prob
    assert len(halves) > 30 and len(rest) > 100
    assert np.allclose(by_key[rest], mez.loc[rest, "prob"], atol=1e-12)
    assert not np.allclose(by_key[halves], mez.loc[halves, "prob"], atol=1e-4)
    monkeypatch.setattr(c, "HALVES_FROM_MATCH", False)
    tables = _compute()[0]
    tables = tables[tables.variant == "mezcla"].set_index("market_key").prob
    assert np.allclose(by_key[halves], tables[halves], atol=1e-12)
    assert part.prob.between(0, 1).all()


def test_rank_signals_dedupes_handicap_and_most():
    df, _ = _compute()
    boot = c.bootstrap_markets(_synthetic_team(1), _synthetic_team(2), _weights(10), _weights(10), c.MarketSettings(), B=10,
                               home_name="H", away_name="A")
    out = c.attach_confidence(df, boot, 8.0, 8.0)
    sig = c.rank_signals(out, lower=0.0, upper=1.0, top=1000)
    bases = [c._base_key(k) for k in sig.market_key]
    assert len(bases) == len(set(bases))


def test_bootstrap_time_budget():
    """B=100 sobre 10 partidos sintéticos. Medido: ~1.9 s antes del cambio, ~1.2 s después; cota 4 s."""
    h, a = _synthetic_team(1), _synthetic_team(2)
    t = time.perf_counter()
    boot = c.bootstrap_markets(h, a, _weights(10), _weights(10), c.MarketSettings(), B=100, home_name="H", away_name="A")
    elapsed = time.perf_counter() - t
    assert elapsed < 4.0, elapsed
    assert (boot.n_samples == 100).mean() > 0.9


def test_half_handicap_ranking_consistent_with_rows():
    df, _ = _compute()
    keys = set(df[df.variant == "mezcla"].market_key)
    for period in ("ht", "2h"):
        for line in __import__("analysis.models", fromlist=["AH_LINES"]).AH_LINES:
            for side in ("home", "away"):
                key = f"{period}.ah.{line:g}.{side}"
                if c.is_ranked(key):
                    assert key in keys and abs(line) <= c.HALF_AH_MAX, key
    assert not c.is_ranked("ht.ah.-2.5.home") and not c.is_ranked("2h.ah.2.5.away")
    assert c.is_ranked("ht.ah.-1.5.home") and c.is_ranked("ft.ah.-2.5.home")


def test_rank_signals_max_per_group():
    keys = [f"ft.ou.{l}.over" for l in (0.5, 1.5, 2.5, 3.5)] + ["ft.btts.yes", "count.corners_total.8.5.over", "count.corners_total.9.5.over",
                                                              "count.corners_total.10.5.over"]
    probs = [0.9, 0.85, 0.8, 0.75, 0.7, 0.88, 0.84, 0.8]
    mk = pd.DataFrame({"market_key": keys, "prob": probs, "variant": "mezcla", "ranked": True, "p05": [p - 0.05 for p in probs]})
    out = c.rank_signals(mk)
    groups = out.market_key.map(c._group_key)
    assert groups.value_counts().max() == 1 and len(out) == 3
    assert list(out.market_key) == ["ft.ou.1.5.over", "count.corners_total.9.5.over", "ft.btts.yes"]
    assert len(c.rank_signals(mk, max_per_group=10)) == 6  # 0.90 y 0.88 quedan fuera de la ventana 55-85%


def test_rank_signals_window_family_cap_on_ten_matches():
    """Sobre 10 partidos sintéticos: nada por encima de 85%, un mercado por grupo y como mucho 3 por familia."""
    df, _ = _compute()
    boot = c.bootstrap_markets(_synthetic_team(1), _synthetic_team(2), _weights(10), _weights(10), c.MarketSettings(), B=20,
                               home_name="Local FC", away_name="Visita FC")
    out = c.attach_confidence(df, boot, 8.0, 8.0)
    sig = c.rank_signals(out)
    assert not sig.empty and len(sig) <= 15
    assert sig.prob.between(0.55, 0.85).all()
    assert sig.market_key.map(c._group_key).is_unique
    assert sig.family.value_counts().max() <= 3
    assert sig.p05.is_monotonic_decreasing
    wide = c.rank_signals(out, top=10_000, max_per_family=None)
    assert len(wide) >= len(sig) and wide.family.value_counts().max() >= sig.family.value_counts().max()


def test_goal_both_halves_no_row_is_complement():
    df, aux = _compute()
    mez = df[df.variant == "mezcla"].set_index("market_key")
    yes, no = mez.loc["htft.goal_both_halves.yes", "prob"], mez.loc["htft.goal_both_halves.no", "prob"]
    assert abs(yes + no - 1) < 1e-12 and mez.loc["htft.goal_both_halves.no", "family"] == "mitades"
