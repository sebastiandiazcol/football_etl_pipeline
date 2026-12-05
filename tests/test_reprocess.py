import json

import pandas as pd


def test_reprocess_rebuilds_gold_and_sets_version(fixture_json, fresh_dbs):
    from db.database import SessionBronze, engine_gold
    from db.models.bronze_models import RawMatchData
    from db import migrations
    from transform.reprocess import reprocess_all_from_bronze, needs_reprocess

    b = SessionBronze()
    b.add(
        RawMatchData(
            match_id="4750685",
            endpoint_source="general_and_stats_all_periods",
            raw_json=json.dumps(
                {
                    "general": fixture_json("game_4750685_general.json"),
                    "stats": {
                        "Partido_Completo": fixture_json("game_4750685_stats_ft.json"),
                        "Primer_Tiempo": fixture_json("game_4750685_stats_ht.json"),
                        "Segundo_Tiempo": fixture_json("game_4750685_stats_2h.json"),
                    },
                }
            ),
        )
    )
    b.commit()
    assert needs_reprocess() is True
    seen = []
    n = reprocess_all_from_bronze(lambda i, t, d: seen.append((i, t)))
    assert n == 1 and seen == [(1, 1)]
    assert len(pd.read_sql("SELECT * FROM fact_shot", engine_gold)) == 24
    assert migrations.get_meta("schema_version") == str(migrations.SCHEMA_VERSION)
    assert needs_reprocess() is False
