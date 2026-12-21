"""19/12: DIVERSIÓN se muestra una por opinión, máximo 6 por partido, ordenadas por valor y con no más de 2 del mismo
tipo de mercado. El resto queda en el JSON (marcado), no en el resumen."""
from types import SimpleNamespace

from core.selection import limit_diversion

CFG = SimpleNamespace(raw={"selection": {"diversion": {"max_per_match": 6, "max_per_type": 2}}})


def _s(value, family, opinion, column="DIVERSIÓN"):
    return dict(label=f"{family} {opinion} {value}", family=family, opinion=opinion, value=value, column=column)


def test_one_per_opinion_two_per_type_six_per_match_by_value():
    sels = [_s(0.10, "corners", "Menos córners de A"), _s(0.09, "corners", "Menos córners de A"),
            _s(0.08, "corners", "Más córners de B"), _s(0.07, "corners", "Menos córners totales"),
            _s(0.06, "goles", "Menos goles"), _s(0.05, "tiros", "Menos tiros"), _s(0.045, "faltas", "Más faltas"),
            _s(0.04, "jugadores", "X: faltas"), _s(0.03, "tarjetas", "Menos tarjetas"), _s(0.02, "remates", "Menos remates"),
            _s(0.20, "goles", "Menos goles", column="CON VALOR"), _s(0.5, "goles", "Otra", column=None)]
    out = limit_diversion(sels, CFG)
    shown = [s for s in out if s["column"] == "DIVERSIÓN" and s["shown"]]
    assert [s["value"] for s in shown] == [0.10, 0.08, 0.05, 0.045, 0.04, 0.03]
    hidden = {s["value"]: s["hidden_reason"] for s in out if s["column"] == "DIVERSIÓN" and not s["shown"]}
    assert hidden[0.09] == "misma opinión que otra fila mostrada"
    assert hidden[0.07] == "ya hay 2 de corners"
    assert hidden[0.06] == "misma opinión que otra fila mostrada"      # «Menos goles» ya es CON VALOR
    assert hidden[0.02] == "límite de 6 por partido"
    assert all(s["shown"] for s in out if s["column"] != "DIVERSIÓN")
    assert len(out) == len(sels)


def test_team_rows_without_opinion_use_family_and_side():
    sels = [dict(label="a", family="total", side="over", scope="game", value=0.1, column="DIVERSIÓN"),
            dict(label="b", family="total", side="over", scope="1p", value=0.05, column="DIVERSIÓN"),
            dict(label="c", family="total", side="under", scope="game", value=0.04, column="DIVERSIÓN")]
    out = limit_diversion(sels, CFG)
    assert [s["shown"] for s in out] == [True, False, True]


def test_dossier_block_shows_only_shown_rows():
    from sports.dossier import selection_block

    raw = {"selection": {"max_failing_shown": 20, "player_min_minutes": 75,
                         "con_valor": {"min_value": 0.03, "max_cost": 0.08, "max_diff": 0.15, "min_odds": 1.5,
                                       "max_odds": 2.35, "max_odds_main": 3.5, "min_value_main": 0.05},
                         "diversion": {"min_value": 0.0, "max_cost": 0.11, "max_diff": 0.2, "min_odds": 1.5,
                                       "max_odds": 3.5, "max_per_match": 6, "max_per_type": 2}}}
    cfg = SimpleNamespace(raw=raw, label="Fútbol")
    row = lambda lab, shown: dict(label=lab, odds=2.0, house="Rushbet", column="DIVERSIÓN", model=0.5, fair=0.45, w=0.15,
                                  mix=0.475, value=0.01, cost=0.1, failed_value=["x"], failed_fun=[], shown=shown,
                                  hidden_reason=None if shown else "ya hay 2 de corners")
    text = "\n".join(selection_block(cfg, [row("VISIBLE", True), row("OCULTA", False)]))
    assert "VISIBLE" in text and "OCULTA" not in text
    assert "1 DIVERSIÓN más en datos_completos.json" in text
