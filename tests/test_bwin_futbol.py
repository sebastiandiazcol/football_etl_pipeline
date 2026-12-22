"""bwin (Entain) como segunda opinión en fútbol: lectura, consenso por proveedor y aislamiento de las cuotas apostables."""
import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import create_engine, text

from analysis import reference_football as rf

PAYLOAD = json.loads((Path(__file__).parent / "fixtures" / "bwin_futbol.json").read_text(encoding="utf-8"))


def _odd(df, key):
    return df.set_index("market_key").loc[key, "odd"]


def test_parse_real_match():
    d = rf.parse(PAYLOAD)
    assert set(d["house"]) == {"bwin"} and d["market_key"].is_unique
    assert _odd(d, "ft.1x2.1") == 1.9 and _odd(d, "ft.dc.X2") == 1.85 and _odd(d, "ft.dnb.2") == 2.6
    assert _odd(d, "ft.ou.2.5.over") == 1.5 and _odd(d, "ft.ou.2.5.under") == 2.4       # «Menos de» llega primero
    assert _odd(d, "ht.ou.0.5.over") == 1.25 and _odd(d, "count.corners_total.10.5.over") == 1.82
    assert _odd(d, "ft.ah.-0.5.home") == 1.83 and _odd(d, "ft.ah.-0.5.away") == 1.85
    fair = d.set_index("market_key")["fair"]
    assert fair[["ft.1x2.1", "ft.1x2.X", "ft.1x2.2"]].sum() == pytest.approx(1.0)
    assert fair[["ft.dc.1X", "ft.dc.12", "ft.dc.X2"]].sum() == pytest.approx(2.0)      # se cumplen dos de tres
    assert not d["market_key"].str.contains("None|nan").any()


def test_inverted_labels_are_fixed_by_coherence_and_single_line_is_dropped():
    bad = copy.deepcopy(PAYLOAD)
    for ln in bad["lines"]:
        if ln["lineTypeId"] in (3, 9, 137):
            for o in ln["options"]:
                o["name"] = "Más de" if o["name"] == "Menos de" else "Menos de"
    d = rf.parse(bad)
    assert _odd(d, "ft.ou.2.5.over") == 1.5
    assert not d["market_key"].str.startswith("count.corners").any()                     # una sola línea y etiquetas dudosas


def test_missing_price_drops_the_market():
    bad = copy.deepcopy(PAYLOAD)
    bad["lines"][0]["options"][1]["rate"] = None
    assert not rf.parse(bad)["market_key"].str.startswith("ft.1x2").any()
    assert rf.parse(None).empty and rf.parse({"lines": []}).empty


def test_consensus_counts_kambi_once():
    kambi = pd.DataFrame([{"house": h, "market_key": "ft.1x2.1", "odd": o, "fair_market": p, "mapped": True}
                          for h, o, p in (("Rushbet", 2.0, 0.50), ("BetPlay", 2.1, 0.48))])
    ref = pd.DataFrame([{"house": "bwin", "market_key": "ft.1x2.1", "odd": 1.9, "opening": 2.2, "fair": 0.55}])
    row = rf.consensus(kambi, ref).iloc[0]
    assert row["kambi"] == pytest.approx(0.49) and row["consensus"] == pytest.approx(0.52)
    assert row["kambi_odd"] == 2.1 and row["kambi_house"] == "BetPlay" and row["n_providers"] == 2
    alone = rf.consensus(None, ref).iloc[0]
    assert alone["n_providers"] == 1 and pd.isna(alone["kambi"]) and alone["consensus"] == pytest.approx(0.55)


@pytest.fixture
def store(monkeypatch):
    from analysis import tracking
    eng = create_engine("sqlite://", poolclass=__import__("sqlalchemy.pool", fromlist=["StaticPool"]).StaticPool,
                        connect_args={"check_same_thread": False})
    with eng.begin() as c:
        c.execute(text("CREATE TABLE odds_snapshot (id INTEGER PRIMARY KEY, match_id INTEGER, house TEXT, market_key TEXT, "
                       "odd REAL, fetched_at TEXT)"))
    monkeypatch.setattr(tracking, "_tracking_engine", lambda: eng)
    return eng


def test_bwin_is_stored_but_never_used_as_a_bettable_price(store):
    from analysis import selection_log, tracking

    ref = rf.parse(PAYLOAD)
    assert tracking.log_reference(7, ref) == 2 * len(ref) and tracking.log_reference(7, ref) == 0    # apertura una vez, sin repetir
    with store.connect() as c:
        assert set(c.execute(text("SELECT DISTINCT house FROM odds_snapshot")).scalars()) == {"bwin", "bwin:apertura"}
        later = (datetime.now(timezone.utc) + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        assert selection_log._last_odds(c, 7, "ft.1x2.1", None, later) is None
    assert tracking.odds_history(7).empty and tracking.odds_movement(7).empty


def test_dossier_block():
    kambi = pd.DataFrame([{"house": "Rushbet", "market_key": "ft.1x2.1", "odd": 2.0, "fair_market": 0.5, "mapped": True}])
    md = rf.block(rf.consensus(kambi, rf.parse(PAYLOAD)), {"ft.1x2.1": "Gana Athletic Club"})
    assert "comparten proveedor (Kambi)" in md and "Gana Athletic Club" in md and "sin hora" in md
    assert "ft.ah.-0.75" not in md                    # sin nombre legible ni cuota de Kambi: solo en el JSON
    assert "Solo hay un proveedor" in rf.block(rf.consensus(kambi, pd.DataFrame()), {})
    assert "sin cuotas de bwin ni de Kambi" in rf.block(rf.consensus(None, None), {})


def test_bwin_fetch_uses_shared_football_pause():
    import pytest
    from analysis import reference_football
    from extract.api_client import football_pacer
    from sports.http import StopRun

    football_pacer().block("HTTP 429")
    with pytest.raises(StopRun):
        reference_football.fetch(1)
