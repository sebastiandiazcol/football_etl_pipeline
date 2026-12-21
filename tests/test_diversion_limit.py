"""CANDIDATA (antes DIVERSIÓN): por tramo de cuota, las de mejor resultado medio, una por mercado y por opinión y no más de 2 del mismo
tipo. El resto queda en el JSON (marcado), no en el resumen."""
from types import SimpleNamespace

from core.selection import classify, limit_candidates

DV = {"ranges": [[1.30, 1.60], [1.65, 2.35]], "max_cost": 0.08, "max_diff": 0.2, "max_per_range": 3, "max_per_type": 2}
CV = {"min_value": 0.03, "max_cost": 0.08, "max_diff": 0.15, "min_odds": 1.5, "max_odds": 2.35, "max_odds_main": 3.5, "min_value_main": 0.05,
      "min_simple_value": 0.0}
CFG = SimpleNamespace(raw={"selection": {"diversion": DV, "con_valor": CV, "main_families": [], "player_min_minutes": 75, "max_failing_shown": 20}},
                      label="Fútbol")


def _s(value, family, opinion, column="CANDIDATA", odds=2.0, **kw):
    return dict(label=f"{family} {opinion} {value}", market_key=f"{family}.{opinion}.{value}.x", family=family, opinion=opinion, value=value,
                column=column, odds=odds, **kw)


def test_best_three_per_range_one_per_opinion_two_per_type():
    sels = [_s(-0.02, "corners", "Menos córners de A"), _s(-0.03, "corners", "Menos córners de A"), _s(-0.04, "corners", "Más córners de B"),
            _s(-0.05, "corners", "Menos córners totales"), _s(-0.06, "goles", "Menos goles"), _s(-0.07, "tiros", "Menos tiros"),
            _s(-0.08, "faltas", "Más faltas"), _s(-0.09, "tarjetas", "Menos tarjetas", odds=1.45),
            _s(0.20, "goles", "Menos goles", column="CON VALOR"), _s(0.5, "goles", "Otra", column=None)]
    out = {s["value"]: s for s in limit_candidates(sels, CFG)}
    assert [v for v, s in out.items() if s["column"] == "CANDIDATA" and s["shown"]] == [-0.02, -0.04, -0.07, -0.09]   # el otro tramo cuenta aparte
    assert out[-0.03]["hidden_reason"] == "misma opinión que otra fila mostrada" == out[-0.06]["hidden_reason"]
    assert out[-0.05]["hidden_reason"] == "ya hay 2 de corners"
    assert out[-0.08]["hidden_reason"] == "ya hay 3 mejores en ese tramo de cuota"
    assert len(out) == len(sels) and out[0.5]["shown"]


def test_two_sides_of_one_market_never_appear_together():
    foot = [dict(market_key=f"ft.ou.2.5.{s}", label=s, family="goles", opinion=s, value=v, column="CANDIDATA", odds=1.9) for s, v in (("over", -.05), ("under", -.04))]
    assert [s["shown"] for s in limit_candidates(foot, CFG)] == [False, True]
    us = [dict(label=s, family="spread", side=s, scope="game", line=x, value=v, column="CANDIDATA", odds=1.9) for s, x, v in (("home", -3.5, -.04), ("away", 3.5, -.05))]
    assert [s["shown"] for s in limit_candidates(us, CFG)] == [True, False]


def test_one_candidate_per_player():
    us = [dict(label=f"Ana Ruiz (Norte) · {k} más de 9.5", kind="player", family=k, line=9.5, value=v, column="CANDIDATA", odds=1.9)
          for k, v in (("puntos", -.05), ("puntos + rebotes", -.04))] + [dict(label="Eva Gil (Norte) · puntos más de 9.5", kind="player", family="puntos",
                                                                              line=9.5, value=-.06, column="CANDIDATA", odds=1.9)]
    out = limit_candidates(us, CFG)
    assert [s["shown"] for s in out] == [False, True, True] and out[0]["hidden_reason"] == "ya hay una de ese jugador"
    foot = [dict(market_key=f"player.{k}.ana ruiz.1", label=k, kind="player", family="jugador", opinion=k, value=v, column="CANDIDATA", odds=1.9)
            for k, v in (("sot", -.04), ("fouls", -.05))]
    assert [s["shown"] for s in limit_candidates(foot, CFG)] == [True, False]


def _c(**kw):
    return classify(CFG, {**dict(kind="team", family="total", side="over", model=0.55, fair=0.54, odds=1.75, w=0.15), **kw})


def test_candidate_needs_no_value_but_keeps_the_other_filters():
    ok = _c()
    assert ok["column"] == "CANDIDATA" and ok["value"] < 0 and ok["failed_value"]            # nunca pasa por CON VALOR
    assert _c(odds=1.62)["column"] is None and _c(odds=2.6, fair=.37, model=.37)["column"] is None and _c(odds=1.25, fair=.77, model=.77)["column"] is None
    assert _c(fair=0.50)["failed_fun"] == ["costo > 8 %"]
    assert _c(model=0.80)["failed_fun"] == ["diferencia > 20 puntos"]
    assert "MISMO SESGO" in _c(same_bias=True)["failed_fun"]
    assert _c(fair_estimated=True)["column"] is None                                         # margen supuesto: su probabilidad no está medida
    assert _c(model=None)["column"] is None


def test_history_table_is_consistent_with_its_own_odds():
    from core.odds_history import BANDS, COMBOS

    for a, b, n, hit, need, result, best in BANDS:
        assert n > 10_000 and 100 / b <= need <= 100 / a and result < 0 and best > result
        assert abs((hit / need - 1) * 100 - result) < 0.6
    for _, odds, win, result in COMBOS:
        assert abs(win * odds - 100 - result) < 0.8 and result < 0


def test_dossier_block_shows_only_shown_rows():
    from sports.dossier import selection_block

    row = lambda lab, shown: dict(label=lab, odds=2.0, house="Rushbet", column="CANDIDATA", model=0.5, fair=0.47, w=0.15,  # noqa: E731
                                  mix=0.4745, value=-0.051, cost=0.06, failed_value=["x"], failed_fun=[], shown=shown,
                                  hidden_reason=None if shown else "ya hay 2 de corners")
    text = "\n".join(selection_block(CFG, [row("VISIBLE", True), row("OCULTA", False)]))
    assert "VISIBLE" in text and "OCULTA" not in text and "CON VALOR: ninguna. Candidatas: 1." in text
    assert "1 CANDIDATA más en datos_completos.json" in text
    line = next(x for x in text.splitlines() if "VISIBLE" in x)
    assert "| -5.1 |" in line and "| 2.11 |" in line and "| 50.0 % |" in line                 # resultado medio, cuota mínima y acierto necesario
    empty = "\n".join(selection_block(CFG, [{**row("NADA", True), "column": None, "failed_fun": ["a", "b"]}]))
    assert "CON VALOR: ninguna. Candidatas: ninguna." in empty and "Antecedentes" not in empty
