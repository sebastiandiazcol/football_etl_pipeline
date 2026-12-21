"""19/12 MISMA IDEA: goles, remates, tiros a puerta y córners de un equipo en una dirección, y los córners del rival en
la contraria, son una sola idea. Se muestra como mucho una por idea, contando CON VALOR y CANDIDATA juntas."""
from types import SimpleNamespace

from analysis.selection_football import ideas_of
from core.selection import limit_candidates

CFG = SimpleNamespace(raw={"selection": {"diversion": {"ranges": [[1.3, 1.6], [1.65, 2.35]], "max_per_range": 6, "max_per_type": 2}}})
H, A = "AC Milan", "Como"


def test_ideas_by_team_and_direction():
    assert ideas_of("ft.home_totals.1.5.over", H, A) == ["más ataque de AC Milan"]
    assert ideas_of("2h.home_totals.0.5.under", H, A) == ["menos ataque de AC Milan"]
    assert ideas_of("count.shots_home.13.5.under", H, A) == ["menos ataque de AC Milan"]
    assert ideas_of("count.sot_away.3.5.over", H, A) == ["más ataque de Como"]
    assert ideas_of("count.corners_away_2h.2.5.over", H, A) == ["más ataque de Como", "menos ataque de AC Milan"]
    assert ideas_of("count.corners_home.3.5.under", H, A) == ["menos ataque de AC Milan", "más ataque de Como"]
    for other in ("ft.ou.2.5.over", "count.corners_total.9.5.over", "count.fouls_home.10.5.over", "ft.1x2.1",
                  "player.sot.x.1.over", "count.corners_1x2.1"):
        assert ideas_of(other, H, A) == []


def _s(value, label, ideas, column="CANDIDATA", family=None):
    return dict(label=label, family=family or label, opinion=label, value=value, column=column, ideas=ideas)


def test_one_per_idea_counting_con_valor_and_diversion():
    sels = [_s(0.05, "2T Milan menos 0.5", ["menos ataque de AC Milan"], column="CON VALOR"),
            _s(0.04, "Milan menos remates", ["menos ataque de AC Milan"], column="CON VALOR"),
            _s(0.14, "Milan menos córners", ["menos ataque de AC Milan", "más ataque de Como"]),
            _s(0.07, "Como más córners 2T", ["más ataque de Como", "menos ataque de AC Milan"]),
            _s(0.13, "Da Cunha tiros", [], family="jugador"),
            _s(0.06, "Como más tiros a puerta", ["más ataque de Como"])]
    out = {s["label"]: s for s in limit_candidates(sels, CFG)}
    assert out["2T Milan menos 0.5"]["shown"]
    assert not out["Milan menos remates"]["shown"]
    assert out["Milan menos remates"]["hidden_reason"] == "misma idea que otra fila mostrada (menos ataque de AC Milan)"
    assert not out["Milan menos córners"]["shown"] and not out["Como más córners 2T"]["shown"]
    assert out["Como más tiros a puerta"]["shown"] and out["Da Cunha tiros"]["shown"]


def test_rows_without_ideas_unchanged():
    sels = [dict(label="a", family="total", side="over", value=0.1, column="CON VALOR"),
            dict(label="b", family="total", side="over", value=0.05, column="CON VALOR")]
    assert all(s["shown"] for s in limit_candidates(sels, CFG))
