import numpy as np
import pandas as pd

from analysis import jornada as J
from analysis import value as V


def _value_rows(rows):
    base = {c: np.nan for c in V.VALUE_COLUMNS}
    base.update({"period": "FT", "house": "Rushbet", "family": "goles", "flag": "Sin valor", "tier": "Media", "equivalents": "",
                 "fair_estimated": False, "approx": False, "niche": False, "opinion_lead": False,
                 "obs_home_hits": 0, "obs_home_n": 0, "obs_away_hits": 0, "obs_away_n": 0, "agreement": 2, "agreement_of": 3})
    out = []
    for r in rows:
        d = dict(base, **r)
        d.setdefault("market_key", d["label"])
        d["required_prob"] = 1 / d["odd"]
        d["cost"] = d["fair_market"] * d["odd"] - 1
        d["ev"] = d["prob"] * d["odd"] - 1
        d.setdefault("opinion", d["label"])
        out.append(d)
    return pd.DataFrame(out, columns=V.VALUE_COLUMNS)


def test_candidates_filter_and_order_by_lowest_cost():
    v = _value_rows([
        {"label": "cara", "prob": .80, "odd": 1.40, "fair_market": .66},        # costo -7.6%
        {"label": "barata", "prob": .75, "odd": 1.50, "fair_market": .65},      # costo -2.5%
        {"label": "prob baja", "prob": .65, "odd": 1.50, "fair_market": .65},   # no llega a 70%
        {"label": "cuota baja", "prob": .90, "odd": 1.22, "fair_market": .79},  # fuera de rango, cerca
        {"label": "cuota alta", "prob": .72, "odd": 1.75, "fair_market": .55},  # fuera de rango, cerca
        {"label": "muy alta", "prob": .72, "odd": 2.40, "fair_market": .40},    # lejos
    ])
    c = V.candidates(v)
    assert list(c["label"]) == ["barata", "cara"]
    assert list(V.candidates(v, min_prob=.60, odd_min=1.45, odd_max=1.80)["label"]) == ["barata", "prob baja", "cuota alta"]
    assert set(V.near_candidates(v)["label"]) == {"cuota baja", "cuota alta"}
    assert V.candidates(None).empty and list(V.candidates(None).columns) == V.VALUE_COLUMNS


def _entry(match, rows, has_odds=True):
    c = V.candidates(_value_rows(rows))
    return {"key": match, "match": match, "start": "2026-12-12T15:00:00-05:00", "competition": "Liga", "has_odds": has_odds,
            "n_candidates": len(c), "candidates": c[[x for x in J.ENTRY_COLUMNS if x in c.columns]], "guard": [],
            "thresholds": {"min_prob": .70, "odd_min": 1.30, "odd_max": 1.60, "odd_floor": 1.20}}


def test_doubles_multiply_odds_probs_and_accumulate_cost():
    a = _entry("A vs B", [{"label": "Más de 1.5", "prob": .80, "odd": 1.40, "fair_market": .70}])
    b = _entry("C vs D", [{"label": "C o empate", "prob": .75, "odd": 1.50, "fair_market": .64},
                          {"label": "Menos de 3.5", "prob": .78, "odd": 1.35, "fair_market": .71}])
    d = J.doubles([a, b])
    assert len(d) == 2                               # nunca dos patas del mismo partido
    r = d[d["leg_b"] == "C o empate"].iloc[0]
    assert abs(r["odd"] - 2.10) < 1e-9 and abs(r["required_prob"] - 1 / 2.10) < 1e-9
    assert abs(r["prob_model"] - .60) < 1e-9 and abs(r["prob_market"] - .448) < 1e-9
    assert abs(r["cost"] - (.448 * 2.10 - 1)) < 1e-9
    # el costo de la doble es peor que el de cualquiera de sus patas
    assert r["cost"] < min(.70 * 1.40 - 1, .64 * 1.50 - 1)
    assert list(d["cost"]) == sorted(d["cost"], reverse=True)
    assert J.doubles([a]).empty


def test_jornada_markdown_lists_matches_warns_missing_odds_and_shows_doubles():
    a = _entry("A vs B", [{"label": "Más de 1.5", "prob": .80, "odd": 1.40, "fair_market": .70}])
    b = _entry("C vs D", [{"label": "C o empate", "prob": .75, "odd": 1.50, "fair_market": .64}])
    c = _entry("E vs F", [], has_odds=False)
    md = J.build_jornada_markdown([a, b, c], prompt="línea 1\nlínea 2")
    assert md.startswith("# Jornada") and "> línea 1\n> línea 2" in md
    assert md.index("Atención: sin cuotas en la casa para E vs F") < md.index("## Candidatas por partido")  # aviso arriba del todo
    assert "### A vs B" in md and "### C vs D" in md and "_Sin cuotas para este partido._" in md
    assert "## Dobles entre partidos" in md and "| 2.10 |" in md and "Costo acumulado" in md
    assert J.jornada_filename([a]) == "jornada_20261212.md"


def test_entry_from_result_and_candidates_file(fixture_json, fresh_dbs):
    from analysis import dossier as D
    from tests.test_dossier import _result, _result_odds

    res = _result_odds(fixture_json, fresh_dbs)
    res.settings.target_min_prob, res.settings.target_odd_min, res.settings.target_odd_max = 0.0, 1.01, 5.0  # que entren filas
    e = J.entry_from_result(res)
    assert e["match"] == "Real Sociedad vs Real Madrid" and e["has_odds"] and e["n_candidates"] >= 1
    assert e["candidates"]["opinion"].is_unique
    md = D.build_markdown(res, size="candidatas")
    titles = [l[3:] for l in md.split("\n") if l.startswith("## ")]
    assert titles == ["Resumen ejecutivo", "Índice", "Partido y ajustes", "Bajas, dudas y alineación probable", "Candidatas",
                      "Contexto de Real Sociedad", "Contexto de Real Madrid", "Impacto de bajas", "Calibración histórica del modelo",
                      "Advertencias", "Glosario"]
    sec = md[md.find("## Candidatas"):md.find("## Contexto de Real Sociedad")]
    assert "Cumplen" in sec and "| Costo |" in sec and "Observado Real Madrid" in sec
    full = D.build_markdown(res)
    assert "## Candidatas" in full and "## Cuotas y valor" in full and "## Escaleras por familia y período" in full
    assert D.package_stats(md)["tokens"] < D.package_stats(full)["tokens"]
    assert D.dossier_filenames(res)["md_candidatas"].startswith("candidatas_Real_Sociedad_vs_Real_Madrid")
    # sin cuotas: aviso arriba de la sección y cuota mínima a tomar
    no = D.build_markdown(_result(fixture_json, fresh_dbs), size="candidatas")
    sec = no[no.find("## Candidatas"):no.find("## Contexto de Real Sociedad")]
    assert sec.split("\n")[1].startswith("**Sin cuotas:**")
