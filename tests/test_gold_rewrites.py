"""Gold se reescribe por tablas enteras: nunca queda vacía a medias y nadie agrega partidos mientras tanto."""
import threading

import pandas as pd
import pytest

from tests.test_silver_to_gold import _gold


@pytest.mark.parametrize("function, table", [("compute_rolling_averages", "fact_team_match"), ("compute_dim_referee", "dim_referee"),
                                             ("generate_dim_date", "dim_date")])
def test_failed_rewrite_keeps_the_table(fixture_json, fresh_dbs, monkeypatch, function, table):
    from transform import silver_to_gold

    eng = _gold(fixture_json, fresh_dbs)
    silver_to_gold.compute_dim_referee()
    silver_to_gold.generate_dim_date()
    before = len(pd.read_sql(f"SELECT * FROM {table}", eng))

    def broken(self, *a, **k):
        raise RuntimeError("disco lleno")

    monkeypatch.setattr(pd.DataFrame, "to_sql", broken)
    with pytest.raises(RuntimeError):
        getattr(silver_to_gold, function)()
    monkeypatch.undo()
    assert before > 0 and len(pd.read_sql(f"SELECT * FROM {table}", eng)) == before


def test_match_waits_while_gold_is_rewritten(fixture_json, fresh_dbs):
    """Un partido agregado entre la lectura y la reescritura se perdería."""
    from db.database import GOLD_WRITE
    from tests.test_download_once import _payload, _store
    from transform.reprocess import reprocess_match

    _store(_payload(fixture_json))
    done = threading.Event()
    worker = threading.Thread(target=lambda: (reprocess_match(4750685), done.set()), daemon=True)
    with GOLD_WRITE:
        worker.start()
        assert not done.wait(1.0)
    worker.join(20)
    assert done.is_set()


def test_new_competition_gets_its_tier_at_once(fixture_json, fresh_dbs):
    eng = _gold(fixture_json, fresh_dbs)
    assert pd.read_sql("SELECT tier FROM dim_competition", eng).tier.tolist() == [1]
