import numpy as np
import pandas as pd

from analysis import odds as O
from analysis import value as V


def _markets(rows):
    base = {"family": "resultado", "period": "Final", "label": "x", "p05": np.nan, "p95": np.nan, "tier": "Media",
            "variant": "mezcla", "ranked": True}
    return pd.DataFrame([dict(base, **r) for r in rows])


def _odds(rows):
    base = {"house": "Rushbet", "line": np.nan, "fair_market": np.nan, "overround": np.nan, "offer_id": 1,
            "criterion": "c", "mapped": True, "approx": False, "status": "OPEN"}
    out = pd.DataFrame([dict(base, **r) for r in rows], columns=O.ODDS_COLUMNS)
    out["implied"] = 1.0 / out["odd"]
    return out


class _Half(dict):
    """w = 0.5 en todas las familias, todas con la prueba contra el mercado superada: estas pruebas miden banderas y
    topes, no el peso ni la prueba."""
    def get(self, key, default=None):
        from core.mixing import Weight

        return Weight(0.5, 400, 60, True, proven=True)


class _Unproven(dict):
    """400 selecciones y menos error que el mercado en la tabla, pero SIN la prueba superada."""
    def get(self, key, default=None):
        from core.mixing import Weight

        return Weight(0.5, 400, 60, True, 0.20, 0.25)


class _Proven(dict):
    """El peso por defecto (0.15) con la prueba superada: para las pruebas de banderas que no pasan pesos."""
    def get(self, key, default=None):
        from core.mixing import DEFAULT_W, Weight

        return Weight(DEFAULT_W, proven=True)


PROVEN = _Proven(a=1)


def test_value_flags():
    markets = _markets([
        {"market_key": "ft.1x2.1", "prob": .60, "p05": .55},
        {"market_key": "ft.1x2.2", "prob": .60, "p05": .45},
        {"market_key": "ft.1x2.X", "prob": .70, "p05": .60},
        {"market_key": "ft.btts.yes", "prob": .60, "p05": .55, "tier": "Baja"},
        {"market_key": "count.cards_total.4.5.over", "prob": .60, "p05": .55, "family": "tarjetas"},
    ])
    odds = _odds([
        {"market_key": "ft.1x2.1", "odd": 2.0, "fair_market": .48},
        {"market_key": "ft.1x2.2", "odd": 1.8, "fair_market": .55},
        {"market_key": "ft.1x2.X", "odd": 2.0, "fair_market": .50},
        {"market_key": "ft.btts.yes", "odd": 2.0, "fair_market": .50},
        {"market_key": "count.cards_total.4.5.over", "odd": 2.0, "fair_market": .50, "approx": True},
    ])
    t = V.value_table(markets, odds, weights=_Half(a=1)).set_index("market_key")
    assert list(V.value_table(markets, odds).columns) == V.VALUE_COLUMNS
    # 12 puntos sobre el mercado en el 1X2: la guardia de mercado deja la fila en Valor posible
    assert t.loc["ft.1x2.1", "flag"] == "Valor posible"
    assert V.value_guard(V.value_table(markets, odds, weights=PROVEN))["result"]["gap"] > V.GAP_LIMIT
    assert abs(t.loc["ft.1x2.1", "ev"] - 0.20) < 1e-9 and abs(t.loc["ft.1x2.1", "ev_low"] - 0.10) < 1e-9
    assert abs(t.loc["ft.1x2.1", "edge"] - 0.12) < 1e-9
    assert t.loc["ft.1x2.2", "flag"] == "Valor posible"
    assert t.loc["ft.1x2.X", "flag"] == "Revisar"
    assert t.loc["ft.btts.yes", "flag"] == "Sin valor"
    assert t.loc["count.cards_total.4.5.over", "flag"] == "Valor posible"
    assert t.loc["ft.1x2.1", "kelly_quarter"] > 0
    assert (t["kelly_quarter"] >= 0).all()


def test_nan_p05_never_firm_and_missing_columns_tolerated():
    markets = _markets([{"market_key": "ft.1x2.1", "prob": .60, "p05": np.nan}])
    odds = _odds([{"market_key": "ft.1x2.1", "odd": 2.0, "fair_market": .55}])
    assert V.value_table(markets, odds, weights=PROVEN).iloc[0]["flag"] != "Valor firme"
    bare = markets.drop(columns=["p05", "tier"])
    r = V.value_table(bare, odds, weights=PROVEN).iloc[0]
    # sin intervalo y con ventaja aparente: "Sin intervalo", no "Sin valor"
    assert r["flag"] == "Sin intervalo" and np.isnan(r["p05"]) and r["tier"] == "Baja"


def test_tied_best_odd_deterministic_and_duplicates_collapse():
    markets = _markets([{"market_key": "ft.1x2.1", "prob": .55, "p05": .5}])
    rows = [{"market_key": "ft.1x2.1", "odd": 2.0, "house": "Rushbet"},
            {"market_key": "ft.1x2.1", "odd": 2.0, "house": "BetPlay", "offer_id": 2}]
    for order in (rows, rows[::-1]):
        assert V.value_table(markets, _odds(order), weights=PROVEN).iloc[0]["house"] == "BetPlay"
    dup = _odds([{"market_key": "ft.1x2.1", "odd": 1.8, "house": "Rushbet"},
                 {"market_key": "ft.1x2.1", "odd": 1.95, "house": "Rushbet", "offer_id": 3}])
    t = V.value_table(markets, dup, weights=PROVEN)
    assert len(t) == 1 and t.iloc[0]["odd"] == 1.95 and t.iloc[0]["odd_rushbet"] == 1.95


def test_blend_uses_implied_when_no_fair_market():
    markets = _markets([{"market_key": "ft.1x2.1", "prob": .60, "p05": .45}])
    odds = _odds([{"market_key": "ft.1x2.1", "odd": 2.0}])
    row = V.value_table(markets, odds, weights=PROVEN).iloc[0]
    # oferta de un solo lado: la justa se estima con el margen por defecto y la fila queda marcada
    fair = 0.5 / (1 + V.DEFAULT_MARGIN)
    assert row["fair_estimated"] and abs(row["fair_market"] - fair) < 1e-12 and row["margin_used"] == V.DEFAULT_MARGIN
    assert row["w"] == 0.15 and not row["w_estimated"]        # sin 200 selecciones liquidadas
    assert abs(row["prob_blend"] - (0.15 * 0.60 + 0.85 * fair)) < 1e-9
    assert row["flag"] != "Valor firme"


def test_one_sided_offer_uses_family_margin_of_the_match():
    markets = _markets([{"market_key": k, "prob": .5, "p05": .45, "family": "goles"}
                        for k in ("ft.ou.2.5.over", "ft.ou.2.5.under", "ft.ou.5.5.over", "player.goal.x.1")])
    odds = _odds([
        {"market_key": "ft.ou.2.5.over", "odd": 1.90, "fair_market": .5, "overround": .06, "offer_id": 1},
        {"market_key": "ft.ou.2.5.under", "odd": 1.90, "fair_market": .5, "overround": .06, "offer_id": 1},
        {"market_key": "ft.ou.5.5.over", "odd": 10.0, "offer_id": 2},
        {"market_key": "player.goal.x.1", "odd": 3.0, "offer_id": 3},
    ])
    t = V.value_table(markets, odds, weights=PROVEN).set_index("market_key")
    assert not t.loc["ft.ou.2.5.over", "fair_estimated"] and t.loc["ft.ou.2.5.over", "margin_used"] == .06
    assert t.loc["ft.ou.5.5.over", "fair_estimated"] and abs(t.loc["ft.ou.5.5.over", "margin_used"] - .06) < 1e-12
    assert abs(t.loc["ft.ou.5.5.over", "fair_market"] - 0.1 / 1.06) < 1e-12
    assert t.loc["player.goal.x.1", "margin_used"] == V.DEFAULT_MARGIN_PLAYER


def test_cost_required_prob_and_stake_cap():
    markets = _markets([{"market_key": "ft.ou.1.5.over", "prob": .80, "p05": .76, "family": "goles"}])
    odds = _odds([{"market_key": "ft.ou.1.5.over", "odd": 1.40, "fair_market": .69, "overround": .05}])
    r = V.value_table(markets, odds, weights=_Half(a=1)).iloc[0]
    assert abs(r["required_prob"] - 1 / 1.40) < 1e-12 and abs(r["cost"] - (.69 * 1.40 - 1)) < 1e-12
    assert r["kelly_quarter"] > V.MAX_STAKE_PER_BET          # la fórmula pide más del tope
    assert r["stake_quarter_kelly"] == V.MAX_STAKE_PER_BET   # la columna ya trae el tope aplicado
    assert V.value_table(markets, odds, max_stake=0.01, weights=_Half(a=1)).iloc[0]["stake_quarter_kelly"] == 0.01


def test_best_odd_across_houses():
    markets = _markets([{"market_key": "ft.1x2.1", "prob": .55, "p05": .5}])
    odds = _odds([{"market_key": "ft.1x2.1", "odd": 1.9, "house": "Rushbet"},
                  {"market_key": "ft.1x2.1", "odd": 2.1, "house": "BetPlay", "offer_id": 2}])
    t = V.value_table(markets, odds, weights=PROVEN)
    assert len(t) == 1
    r = t.iloc[0]
    assert r["odd"] == 2.1 and r["house"] == "BetPlay" and r["odd_rushbet"] == 1.9 and r["odd_betplay"] == 2.1


def test_odds_without_model_row_ignored_and_model_without_odds_absent():
    markets = _markets([{"market_key": "ft.1x2.1", "prob": .5}, {"market_key": "ft.1x2.2", "prob": .3}])
    odds = _odds([{"market_key": "ft.1x2.1", "odd": 2.0}, {"market_key": "ft.btts.yes", "odd": 1.8}])
    assert list(V.value_table(markets, odds, weights=PROVEN)["market_key"]) == ["ft.1x2.1"]
    assert V.value_table(markets, None).empty
    assert list(V.value_table(markets, None).columns) == V.VALUE_COLUMNS


def test_non_mezcla_rows_ignored():
    markets = _markets([{"market_key": "ft.1x2.1", "prob": .5, "variant": "goles"}])
    assert V.value_table(markets, _odds([{"market_key": "ft.1x2.1", "odd": 2.0}])).empty


def test_blue_oceans_only_niche():
    markets = _markets([
        {"market_key": "ft.1x2.1", "prob": .60, "p05": .55},
        {"market_key": "count.corners_total.9.5.over", "prob": .60, "p05": .55, "family": "corners"},
        {"market_key": "count.corners_total.8.5.over", "prob": .65, "p05": .62, "family": "corners"},
        {"market_key": "count.shots_total.20.5.over", "prob": .65, "family": "tiros"},
    ])
    odds = _odds([{"market_key": "ft.1x2.1", "odd": 2.0, "fair_market": .5},
                  {"market_key": "count.corners_total.9.5.over", "odd": 2.0, "fair_market": .5},
                  {"market_key": "count.corners_total.8.5.over", "odd": 2.0, "fair_market": .55},
                  {"market_key": "count.shots_total.20.5.over", "odd": 2.0, "fair_market": .55}])
    t = V.value_table(markets, odds, weights=PROVEN)
    b = V.blue_oceans(t)
    # 8.5 y 9.5 son la misma opinión (más córners): solo la líder; los remates sin intervalo no son valor
    assert list(b["market_key"]) == ["count.corners_total.8.5.over"]
    assert set(b["flag"]) <= {"Valor firme", "Valor posible"}
    assert len(V.blue_oceans(t, top=1)) == 1


def test_unmapped_offers():
    odds = _odds([{"market_key": "ft.1x2.1", "odd": 2.0},
                  {"market_key": None, "odd": 3.0, "mapped": False, "criterion": "Mercado raro | A"}])
    u = V.unmapped_offers(odds)
    assert list(u.columns) == ["house", "criterion", "odd"] and list(u["criterion"]) == ["Mercado raro | A"]
    assert V.unmapped_offers(None).empty


def test_player_keys_family():
    markets = _markets([{"market_key": "player.goal.messi.1", "prob": .4, "p05": .3}])
    odds = _odds([{"market_key": "player.goal.messi.1", "odd": 3.0, "fair_market": .3}])
    r = V.value_table(markets, odds, weights=PROVEN).iloc[0]
    assert r["family"] == "jugadores" and r["niche"]


# ----------------------------------------------------------------------------- fix wave: opiniones, guardia, banderas

def _elche_markets():
    """Una sola opinión (Elche mejor que el mercado) repartida en muchas filas, más filas de otras opiniones."""
    return _markets([
        {"market_key": "ft.1x2.1", "label": "Gana Elche", "prob": .45, "p05": .40},
        {"market_key": "ft.1x2.2", "label": "Gana Sevilla", "prob": .28, "p05": .22},
        {"market_key": "ft.dnb.1", "label": "Elche (empate anula)", "prob": .62, "p05": .56},
        {"market_key": "ft.ah.-0.5.home", "label": "Elche hándicap -0.5", "prob": .45, "p05": .40, "family": "handicap"},
        {"market_key": "2h.1x2.1", "label": "2T: Gana Elche", "prob": .40, "p05": .35, "family": "mitades", "period": "2T"},
        {"market_key": "ft.home_totals.1.5.over", "label": "Elche más de 1.5 goles", "prob": .50, "p05": .45, "family": "equipo"},
        {"market_key": "ft.away_totals.0.5.under", "label": "Sevilla menos de 0.5 goles", "prob": .35, "p05": .30, "family": "equipo"},
        {"market_key": "ft.ou.2.5.over", "label": "Más de 2.5 goles", "prob": .52, "p05": .47, "family": "goles"},
        {"market_key": "ft.btts.no", "label": "Ambos marcan: no", "prob": .50, "p05": .44, "family": "goles"},
        {"market_key": "count.corners_total.9.5.over", "label": "Córners totales más de 9.5", "prob": .55, "p05": .50, "family": "corners"},
        {"market_key": "count.corners_home_ht.2.5.under", "label": "1T: Córners de Elche menos de 2.5", "prob": .55, "p05": .50,
         "family": "corners", "period": "1T"},
        {"market_key": "count.cards_1x2.2", "label": "Más tarjetas: Sevilla", "prob": .45, "p05": .40, "family": "tarjetas"},
        {"market_key": "htft.ht_ft.X/1", "label": "Descanso Empate / Final Elche", "prob": .15, "family": "mitades"},
        {"market_key": "htft.goal_both_halves.no", "label": "Gol en ambas mitades: no", "prob": .40, "family": "mitades"},
        {"market_key": "player.sot.juan_perez.1", "label": "Juan Pérez: 1+ tiros a puerta", "prob": .5, "family": "jugadores"},
    ])


def _elche_odds():
    return _odds([
        {"market_key": "ft.1x2.1", "odd": 2.80, "fair_market": .34},
        {"market_key": "ft.1x2.2", "odd": 2.60, "fair_market": .37},
        {"market_key": "ft.dnb.1", "odd": 2.00, "fair_market": .48},
        {"market_key": "ft.ah.-0.5.home", "odd": 2.80, "fair_market": .34},
        {"market_key": "2h.1x2.1", "odd": 3.40, "fair_market": .28},
        {"market_key": "ft.home_totals.1.5.over", "odd": 2.40, "fair_market": .40},
        {"market_key": "ft.away_totals.0.5.under", "odd": 3.50, "fair_market": .27},
        {"market_key": "ft.ou.2.5.over", "odd": 2.05, "fair_market": .47},
        {"market_key": "ft.btts.no", "odd": 2.10, "fair_market": .46},
        {"market_key": "count.corners_total.9.5.over", "odd": 2.10, "fair_market": .46},
        {"market_key": "count.corners_home_ht.2.5.under", "odd": 2.00, "fair_market": .48},
        {"market_key": "count.cards_1x2.2", "odd": 2.60, "fair_market": .37},
        {"market_key": "htft.ht_ft.X/1", "odd": 8.00, "fair_market": .12},
        {"market_key": "htft.goal_both_halves.no", "odd": 3.00, "fair_market": .30},
        {"market_key": "player.sot.juan_perez.1", "odd": 2.30, "fair_market": .42},
    ])


def test_opinion_labels():
    t = V.value_table(_elche_markets(), _elche_odds(), home_name="Elche", away_name="Sevilla", weights=PROVEN).set_index("market_key")
    op = t["opinion"]
    assert "ft.ah.-0.5.home" not in t.index  # misma apuesta que ft.1x2.1: una sola fila
    for k in ("ft.1x2.1", "ft.dnb.1", "2h.1x2.1", "ft.home_totals.1.5.over",
              "ft.away_totals.0.5.under", "htft.ht_ft.X/1"):
        assert op[k] == "A favor de Elche", k
    assert op["ft.1x2.2"] == "A favor de Sevilla"
    assert op["ft.ou.2.5.over"] == "Más goles" and op["ft.btts.no"] == "Menos goles"
    assert op["htft.goal_both_halves.no"] == "Menos goles"
    assert op["count.corners_total.9.5.over"] == "Más córners"
    assert op["count.corners_home_ht.2.5.under"] == "Menos córners: Elche"
    assert op["count.cards_1x2.2"] == "Más tarjetas: Sevilla"
    assert op["player.sot.juan_perez.1"] == "Juan Pérez: tiros a puerta"


def test_team_names_inferred_from_labels():
    t = V.value_table(_elche_markets(), _elche_odds(), weights=PROVEN).set_index("market_key")
    assert t.loc["ft.dnb.1", "opinion"] == "A favor de Elche"
    assert t.loc["ft.1x2.2", "opinion"] == "A favor de Sevilla"


def test_one_stake_per_opinion_and_lead():
    t = V.value_table(_elche_markets(), _elche_odds(), home_name="Elche", away_name="Sevilla", weights=_Half(a=1))
    flagged = t[t["flag"].isin(["Valor firme", "Valor posible"])]
    leads = t[t["opinion_lead"]]
    assert leads["opinion"].is_unique
    assert set(leads["opinion"]) == set(flagged["opinion"])
    assert (t.loc[~t["opinion_lead"], "stake_quarter_kelly"] == 0).all()
    assert (t.loc[t["opinion_lead"], "stake_quarter_kelly"] > 0).all()
    elche = t[(t["opinion"] == "A favor de Elche") & t["flag"].isin(["Valor firme", "Valor posible"])]
    assert len(elche) > 3
    lead = elche[elche["opinion_lead"]].iloc[0]
    assert lead["ev_low"] == elche["ev_low"].max()
    assert t["stake_quarter_kelly"].sum() <= V.MAX_TOTAL_STAKE + 1e-12


def test_total_stake_capped_proportionally():
    rows, odds = [], []
    for i, fam in enumerate(["corners", "tiros", "faltas", "tarjetas", "goles"]):
        key = {"corners": "count.corners_total.9.5.over", "tiros": "count.sot_total.8.5.over",
               "faltas": "count.fouls_total.22.5.over", "tarjetas": "count.cards_total.4.5.under",
               "goles": "ft.ou.2.5.over"}[fam]
        rows.append({"market_key": key, "prob": .62, "p05": .58, "family": fam})
        odds.append({"market_key": key, "odd": 2.10, "fair_market": .55})
    t = V.value_table(_markets(rows), _odds(odds), weights=PROVEN)
    raw = t["kelly_quarter"][t["opinion_lead"]].sum()
    assert raw > V.MAX_TOTAL_STAKE
    assert abs(t["stake_quarter_kelly"].sum() - V.MAX_TOTAL_STAKE) < 1e-9
    ratio = t.loc[t["opinion_lead"], "stake_quarter_kelly"] / t.loc[t["opinion_lead"], "kelly_quarter"]
    assert np.allclose(ratio, ratio.iloc[0])


def test_market_gap_guard_caps_result_rows():
    t = V.value_table(_elche_markets(), _elche_odds(), home_name="Elche", away_name="Sevilla", weights=_Half(a=1))
    g = V.value_guard(t)
    assert g["result"] is not None and g["result"]["team"] == "Elche"
    assert abs(g["result"]["gap"] - 0.11) < 1e-9
    assert any(w.startswith("El modelo ve a Elche 11 puntos por encima del mercado en el resultado") for w in g["warnings"])
    capped = t["family"].isin(["resultado", "handicap", "equipo"]) | (
        (t["family"] == "mitades") & ~t["opinion"].isin(["Más goles", "Menos goles"]))
    assert not (t.loc[capped, "flag"] == "Valor firme").any()
    assert (t.loc[capped, "flag"] == "Valor posible").any()
    # la guardia de goles no salta: 2.5 a +5 puntos
    assert g["total"] is None
    assert (t.set_index("market_key").loc["count.corners_total.9.5.over", "flag"]) == "Valor firme"


def test_goal_guard_caps_goal_rows():
    markets = _markets([
        {"market_key": "ft.ou.2.5.over", "prob": .62, "p05": .58, "family": "goles"},
        {"market_key": "ft.btts.yes", "prob": .62, "p05": .58, "family": "goles"},
    ])
    odds = _odds([{"market_key": "ft.ou.2.5.over", "odd": 2.10, "fair_market": .52},
                  {"market_key": "ft.btts.yes", "odd": 2.10, "fair_market": .55}])
    t = V.value_table(markets, odds, weights=PROVEN)
    g = V.value_guard(t)
    assert g["total"] is not None and g["result"] is None
    assert len(g["warnings"]) == 1 and "2.5" in g["warnings"][0]
    assert set(t["flag"]) == {"Valor posible"}


def test_guard_absent_without_reference_odds():
    g = V.value_guard(V.value_table(_markets([{"market_key": "ft.btts.yes", "prob": .6, "p05": .55, "family": "goles"}]),
                                    _odds([{"market_key": "ft.btts.yes", "odd": 2.0, "fair_market": .5}]), weights=PROVEN))
    assert g == {"result": None, "total": None, "warnings": []}
    assert V.value_guard(V.value_table(None, None))["warnings"] == []


def test_revisar_relative_logit():
    # 8 vs 20 puntos: solo 12 de diferencia absoluta pero logit muy distinto -> Revisar
    markets = _markets([{"market_key": "ft.ou.4.5.over", "prob": .20, "p05": .15, "family": "goles"},
                        {"market_key": "ft.ou.1.5.over", "prob": .80, "p05": .75, "family": "goles"}])
    odds = _odds([{"market_key": "ft.ou.4.5.over", "odd": 10.0, "fair_market": .08},
                  {"market_key": "ft.ou.1.5.over", "odd": 1.40, "fair_market": .70}])
    t = V.value_table(markets, odds, weights=PROVEN).set_index("market_key")
    assert t.loc["ft.ou.4.5.over", "flag"] == "Revisar"
    assert t.loc["ft.ou.1.5.over", "flag"] != "Revisar"
    assert V._is_contradiction(0.5, 0.34) and not V._is_contradiction(0.5, 0.40)


def test_value_labels_and_stake_need_a_family_that_passed_the_test():
    args = dict(home_name="Elche", away_name="Sevilla")
    proven = V.value_table(_elche_markets(), _elche_odds(), weights=_Half(a=1), **args).set_index("market_key")
    unproven = V.value_table(_elche_markets(), _elche_odds(), weights=_Unproven(a=1), **args).set_index("market_key")
    value = proven["flag"].isin(V.VALUE_FLAGS)
    assert {"Valor firme", "Valor posible"} <= set(proven["flag"]) and proven["family_ok"].all()
    assert (unproven.loc[value, "flag"] == "Sin prueba").all() and not unproven["family_ok"].any()
    assert (unproven.loc[~value, "flag"] == proven.loc[~value, "flag"]).all()                 # las demás banderas no cambian
    assert (unproven["stake_quarter_kelly"] == 0).all() and (unproven["kelly_quarter"] == 0).all()   # sin prueba no hay monto
    assert not unproven["opinion_lead"].any() and (proven["stake_quarter_kelly"] > 0).any()
    for col in ("prob", "fair_market", "prob_blend", "ev", "ev_low", "ev_blend"):            # los números son los mismos
        pd.testing.assert_series_equal(proven[col], unproven[col])
    without = V.value_table(_elche_markets(), _elche_odds(), **args)                           # sin evidencia: nada demostrado
    assert not without["flag"].isin(V.VALUE_FLAGS).any() and (without["stake_quarter_kelly"] == 0).all()
    assert V.blue_oceans(unproven.reset_index()).empty


def test_one_family_that_passed_does_not_open_the_others():
    class OnlyCorners(dict):
        def get(self, key, default=None):
            from core.mixing import Weight

            return Weight(0.5, 400, 60, True, proven=key == "corners")

    t = V.value_table(_elche_markets(), _elche_odds(), home_name="Elche", away_name="Sevilla", weights=OnlyCorners(a=1)).set_index("market_key")
    assert t.loc["count.corners_total.9.5.over", "flag"] == "Valor firme" and t.loc["count.corners_total.9.5.over", "stake_quarter_kelly"] > 0
    assert t.loc["ft.dnb.1", "flag"] == "Sin prueba" and t.loc["ft.dnb.1", "stake_quarter_kelly"] == 0
    assert set(t.loc[t["flag"].isin(V.VALUE_FLAGS), "family"]) == {"corners"}


def test_sin_intervalo_flag_and_order():
    assert V.FLAGS == ("Valor firme", "Valor posible", "Sin prueba", "Sin intervalo", "Revisar", "Sin valor")
    assert V.VALUE_FLAGS == ("Valor firme", "Valor posible") and V.SIN_PRUEBA == "Sin prueba"
    markets = _markets([{"market_key": "ft.ah.1.home", "prob": .70, "family": "handicap", "tier": "Baja"},
                        {"market_key": "ft.ah.2.home", "prob": .50, "family": "handicap", "tier": "Baja"}])
    odds = _odds([{"market_key": "ft.ah.1.home", "odd": 1.80, "fair_market": .58},
                  {"market_key": "ft.ah.2.home", "odd": 1.80, "fair_market": .55}])
    t = V.value_table(markets, odds, weights=PROVEN).set_index("market_key")
    assert t.loc["ft.ah.1.home", "flag"] == "Sin intervalo"
    assert t.loc["ft.ah.2.home", "flag"] == "Sin valor"
    assert not t["opinion_lead"].any()


def test_blue_oceans_one_row_per_opinion():
    t = V.value_table(_elche_markets(), _elche_odds(), home_name="Elche", away_name="Sevilla", weights=_Half(a=1))
    b = V.blue_oceans(t)
    assert not b.empty and b["opinion"].is_unique and b["opinion_lead"].all() and b["niche"].all()


def test_fair_market_is_mean_of_houses():
    """M-10: la probabilidad sin margen es la media de las casas; la cuota para el EV sigue siendo la mejor."""
    markets = _markets([{"market_key": "ft.1x2.1", "prob": .50, "p05": .45}])
    odds = _odds([{"market_key": "ft.1x2.1", "odd": 2.10, "house": "BetPlay", "fair_market": .44, "offer_id": 2},
                  {"market_key": "ft.1x2.1", "odd": 1.95, "house": "Rushbet", "fair_market": .48},
                  ])
    r = V.value_table(markets, odds, weights=PROVEN).iloc[0]
    assert r["odd"] == 2.10 and r["house"] == "BetPlay"
    assert abs(r["fair_market"] - 0.46) < 1e-12
    one = V.value_table(markets, _odds([{"market_key": "ft.1x2.1", "odd": 2.10, "fair_market": np.nan},
                                        {"market_key": "ft.1x2.1", "odd": 1.95, "house": "BetPlay", "fair_market": .48,
                                         "offer_id": 2}]), weights=PROVEN).iloc[0]
    assert abs(one["fair_market"] - 0.48) < 1e-12  # la casa sin oferta completa no cuenta


# ----------------------------------------------------------------------------- apuestas equivalentes (punto 12)

def test_canonical_key_equivalences():
    c = V.canonical_key
    assert c("ft.ah.0.5.home") == "ft.dc.1X" and c("ft.ah.-0.5.away") == "ft.dc.X2"
    assert c("ft.ah.-0.5.home") == "ft.1x2.1" and c("ft.ah.0.5.away") == "ft.1x2.2"
    assert c("ft.ah.0.home") == "ft.dnb.1" and c("ht.ah.0.away") == "ht.dnb.2"
    assert c("ft.h3w.-1.1") == c("ft.ah.-1.5.home") == "ft.ah.-1.5.home"
    assert c("ft.h3w.1.1") == "ft.dc.1X" and c("ft.h3w.-1.2") == "ft.dc.X2"
    assert c("ft.h3w.-1.X") == "ft.h3w.-1.X" and c("ft.ou.2.5.over") == "ft.ou.2.5.over"
    assert c("player.goal.juan perez.1") == "player.goal.juan perez.1"


def test_equivalent_bets_merge_to_best_price_and_one_market_prob():
    markets = _markets([
        {"market_key": "ft.dc.1X", "label": "Elche o empate", "prob": .74, "p05": .70},
        {"market_key": "ft.ah.0.5.home", "label": "Elche hándicap +0.5", "prob": .74, "p05": .70, "family": "handicap"},
        {"market_key": "ft.ou.2.5.over", "label": "Más de 2.5 goles", "prob": .50, "p05": .45, "family": "goles"},
    ])
    odds = _odds([
        {"market_key": "ft.dc.1X", "odd": 1.30, "fair_market": .72, "offer_id": 1},
        {"market_key": "ft.ah.0.5.home", "odd": 1.36, "fair_market": .70, "offer_id": 2, "house": "BetPlay"},
        {"market_key": "ft.ou.2.5.over", "odd": 1.95, "fair_market": .49, "offer_id": 3},
    ])
    t = V.value_table(markets, odds, weights=PROVEN)
    assert sorted(t["market_key"]) == ["ft.ah.0.5.home", "ft.ou.2.5.over"]
    r = t.set_index("market_key").loc["ft.ah.0.5.home"]
    assert r["odd"] == 1.36 and r["house"] == "BetPlay"
    assert abs(r["fair_market"] - 0.71) < 1e-12          # una sola probabilidad de mercado
    assert r["odd_rushbet"] == 1.30 and r["odd_betplay"] == 1.36
    assert r["equivalents"] == "Elche o empate (1.30 Rushbet)"
    assert t.set_index("market_key").loc["ft.ou.2.5.over", "equivalents"] == ""


def test_equal_price_prefers_plain_market_and_borrows_interval():
    markets = _markets([
        {"market_key": "ft.dc.X2", "label": "Empate o Sevilla", "prob": .60, "p05": .55},
        {"market_key": "ft.h3w.-1.2", "label": "Sevilla gana con hándicap +1 (3 vías)", "prob": .60, "family": "handicap"},
    ])
    same = _odds([{"market_key": "ft.dc.X2", "odd": 1.60, "fair_market": .60},
                  {"market_key": "ft.h3w.-1.2", "odd": 1.60, "fair_market": .58, "offer_id": 2}])
    assert list(V.value_table(markets, same, weights=PROVEN)["market_key"]) == ["ft.dc.X2"]
    better = _odds([{"market_key": "ft.dc.X2", "odd": 1.60, "fair_market": .60},
                    {"market_key": "ft.h3w.-1.2", "odd": 1.70, "fair_market": .58, "offer_id": 2}])
    r = V.value_table(markets, better, weights=PROVEN).iloc[0]
    assert r["market_key"] == "ft.h3w.-1.2" and r["odd"] == 1.70
    assert r["p05"] == .55 and abs(r["ev_low"] - (.55 * 1.70 - 1)) < 1e-12  # intervalo del mercado equivalente


def test_guard_finds_result_row_under_equivalent_key():
    markets = _markets([
        {"market_key": "ft.1x2.1", "label": "Gana Elche", "prob": .60, "p05": .55},
        {"market_key": "ft.ah.-0.5.home", "label": "Elche hándicap -0.5", "prob": .60, "p05": .55, "family": "handicap"},
    ])
    odds = _odds([{"market_key": "ft.1x2.1", "odd": 2.00, "fair_market": .48},
                  {"market_key": "ft.ah.-0.5.home", "odd": 2.05, "fair_market": .48, "offer_id": 2}])
    t = V.value_table(markets, odds, weights=PROVEN)
    assert list(t["market_key"]) == ["ft.ah.-0.5.home"]
    g = V.value_guard(t)
    assert g["result"] is not None and abs(g["result"]["gap"] - 0.12) < 1e-9
