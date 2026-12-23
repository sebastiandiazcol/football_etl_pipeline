"""Control común antes de exportar, peso w y plantilla: iguales para fútbol, NBA y NHL."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pandas as pd
import pytest

from core import mixing, quality as Q, template
from core.names import Match

NOW = datetime(2027, 3, 4, 18, 0, tzinfo=timezone.utc)


def _checks(**kw):
    base = dict(start_utc=NOW + timedelta(hours=5), has_odds=True, odds_fetched_at=NOW - timedelta(minutes=10),
                lineup="oficial", providers=2)
    return Q.Checks(**{**base, **kw})


def _row(model=0.55, fair=0.50, odds=2.0, w=0.15, **kw):
    m = mixing.mix(model, fair, w)
    return {**dict(label="fila", model=model, fair=fair, odds=odds, w=w, mix=m, value=m * odds - 1, cost=1 - fair * odds,
                   sample=30, ci90=(0.51, 0.59), column="DIVERSIÓN", failed_value=[], failed_fun=[]), **kw}


def test_clean_match_is_high_quality():
    q, rows = Q.review(_checks(), [_row()], NOW)
    assert q.level == "ALTA" and not q.essential and rows[0]["column"] == "DIVERSIÓN"


@pytest.mark.parametrize("change,text", [
    (dict(start_utc=NOW - timedelta(minutes=1)), "ya empezó"),
    (dict(start_utc=None), "hora de inicio"),
    (dict(odds_fetched_at=NOW - timedelta(hours=7)), "cuotas de hace 7 horas"),
    (dict(odds_fetched_at=None), "hora de las cuotas"),
    (dict(sample_drops=["Equipo X bajó de 31 a 12"]), "bajó de 31 a 12"),
    (dict(small_samples=["Equipo X n=9"]), "muestra insuficiente"),
    (dict(blocking=["portero sin confirmar"]), "portero"),
])
def test_essential_failure_leaves_no_selection_and_goes_first(change, text):
    q, rows = Q.review(_checks(**change), [_row(), _row()], NOW)
    assert q.level == "BAJA" and all(r["column"] is None and text in " ".join(r["failed_fun"]) for r in rows)
    first = template.header(q, True, "A vs B", "v1")[0]
    assert first.startswith("SIN SELECCIONES") and text in first


@pytest.mark.parametrize("row,reason", [
    (_row(model=0.97, ci90=(0.9, 0.99), sample=16), "extrema"),
    (_row(ci90=(0.60, 0.70)), "intervalo"),
    (_row(value=0.30), "cuentas"),
    (_row(cost=0.30), "cuentas"),
])
def test_doubtful_row_is_removed_without_touching_the_rest(row, reason):
    q, rows = Q.review(_checks(), [row, _row()], NOW)
    assert rows[0]["column"] is None and reason in rows[0]["failed_fun"][-1] + " ".join(rows[0]["failed_fun"])
    assert q.excluded and (rows[1]["column"] == "DIVERSIÓN" or reason == "cuentas")


def test_unresolved_name_is_reported_and_never_asks():
    names = [Match("Fulano Raro", reason="varios candidatos posibles"), Match("Bien", 5, "Bien Escrito", 1, 1.0, "igual")]
    q, _ = Q.review(_checks(names=names), [], NOW)
    text = "\n".join(q.lines() + template.names_lines(names))
    assert "Fulano Raro" in text and "confirm" not in text.lower() and "player_aliases" not in text


def test_no_odds_line_and_reason_share_the_first_line():
    q, _ = Q.review(_checks(has_odds=False, odds_fetched_at=None, blocking=["datos desactualizados"]), [], NOW)
    first = template.header(q, False, "A vs B", "v1")[0]
    assert first == "INFORMATIVO, SIN CUOTAS. SIN SELECCIONES: datos desactualizados."


# ------------------------------------------------------------------- w

def _hist(n_days, per_day, w_true, sport="nba", family="total"):
    """El mercado dice 0.5, el modelo 0.6 o 0.4 y la verdad está a `w_true` del camino."""
    rows = []
    for d in range(n_days):
        for i in range(per_day):
            m = 0.6 if i % 2 else 0.4
            rows.append(dict(sport=sport, family=family, day=str(pd.Timestamp("2026-10-01") + pd.Timedelta(days=d))[:10], source="x",
                             n=1, matches=1, sxy=(m - 0.5) * (0.5 + w_true * (m - 0.5) - 0.5), sxx=(m - 0.5) ** 2, se_model=.24, se_market=.25))
    return pd.DataFrame(rows)


def test_w_default_below_200_and_estimated_above():
    few = mixing.weights("nba", "2027-01-01", history=_hist(30, 6, 0.6))["total"]
    many = mixing.weights("nba", "2027-01-01", history=_hist(50, 6, 0.6))["total"]
    assert few.w == 0.15 and few.n == 180 and not few.estimated
    big = mixing.weights("nba", "2027-12-01", history=_hist(400, 60, 0.6))["total"]
    assert 0.15 < many.w < 0.6 and many.estimated and "n=300" in many.text        # contraído hacia 0,15 con poca muestra
    assert big.w == pytest.approx(0.6, abs=0.03)


def test_w_only_uses_days_before_the_match_and_its_own_sport():
    h = _hist(50, 6, 0.6)
    assert mixing.weights("nba", "2026-10-20T20:00:00Z", history=h)["total"].n == 19 * 6
    assert mixing.weights("nhl", "2027-01-01", history=h) == {}
    assert mixing.weight_for({}, "total").w == 0.15


def test_w_never_leaves_zero_one():
    assert mixing.weights("nba", "2027-01-01", history=_hist(50, 60, -2.0))["total"].w == 0.0
    assert mixing.weights("nba", "2027-01-01", history=_hist(50, 60, 4.0))["total"].w == 1.0


@pytest.mark.parametrize("sport,family,key,expected", [
    ("football", "resultado", "ft.dc.X2", "ganador"), ("football", "goles", "ht.ou.0.5.over", "total"),
    ("football", "corners", "count.corners_home.4.5.over", "corners"), ("football", "x", "player.sot.a.1", "jugadores"),
    ("nba", "player_points", None, "jugadores"), ("nhl", "match_3way", None, "ganador"), ("nba", "team_total_away", None, "total por equipo")])
def test_market_groups(sport, family, key, expected):
    assert mixing.group(sport, family, key) == expected


def test_markets_by_half_quarter_or_period_have_their_own_group():
    """Con su propio grupo no usan el peso de la familia del partido entero ni, ya liquidados, lo mueven."""
    assert mixing.PERIOD_GROUP not in {mixing.group("nba", f) for f in ("moneyline", "spread", "total", "team_total_home", "player_points")}
    for sport, family, scope in (("nba", "total", "h1"), ("nba", "spread", "q1"), ("nba", "team_total_home", "h1"),
                                 ("nba", "match_3way", "q1"), ("nhl", "total", "p1"), ("nhl", "moneyline", "p2")):
        assert mixing.group(sport, family, scope=scope) == mixing.PERIOD_GROUP, (sport, family, scope)
    # el partido entero (con prórroga o los 60 minutos) y los jugadores siguen en el grupo de siempre
    for sport, family, scope, expected in (("nba", "total", "game", "total"), ("nhl", "total", "regulation", "total"),
                                           ("nhl", "match_3way", "regulation", "ganador"), ("nba", "spread", None, "hándicap"),
                                           ("nba", "player_points", "q1", "jugadores"), ("nba", "team_total_away", "game", "total por equipo")):
        assert mixing.group(sport, family, scope=scope) == expected, (sport, family, scope)
    assert mixing.group("football", "goles", "ht.ou.0.5.over", scope="h1") == "total"        # fútbol agrupa por su clave, como antes


def test_family_needs_sample_and_a_mixture_that_beats_the_market():
    good = mixing.weights("nba", "2027-01-01", history=_hist(50, 6, 0.6))["total"]
    assert good.beats_market and good.proven
    assert not mixing.weights("nba", "2027-01-01", history=_hist(30, 6, 0.6))["total"].beats_market      # 180 selecciones
    useless = mixing.weights("nba", "2027-01-01", history=_hist(50, 6, 0.0).assign(se_model=.24))["total"]
    assert useless.brier_model < useless.brier_market and not useless.beats_market   # menos error en la tabla no basta: el modelo no añade nada
    season = _hist(92, 6, 0.6)                                                                           # del 1 de octubre al 31 de diciembre
    assert mixing.weights("nba", "2026-12-31", history=season)["total"].beats_market
    assert not mixing.weights("nba", "2026-10-31", history=season)["total"].beats_market                 # la revisión del 1 de octubre no tenía datos
    assert not mixing.weight_for({}, "jugadores").beats_market


def test_insufficient_sample_publishes_no_probability():
    q, rows = Q.review(_checks(), [_row(sample=9), _row()], NOW)                       # poca muestra solo en una fila
    assert rows[0]["model"] is None and rows[0]["ci90"] is None and rows[0]["value"] is None and rows[0]["column"] is None
    assert "muestra menor de 15" in rows[0]["failed_fun"][0] and rows[1]["model"] == 0.55 and rows[1]["column"] == "DIVERSIÓN"
    q, rows = Q.review(_checks(small_samples=["Equipo Y n=4"]), [_row(), _row()], NOW)  # equipo corto: ninguna
    assert q.hide_probabilities and all(r["model"] is None and r["mix"] is None for r in rows)
