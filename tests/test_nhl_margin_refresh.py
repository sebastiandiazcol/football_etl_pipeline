"""Valor de liga del hándicap de NHL: cómo se calcula con lo guardado, cómo se escribe en la configuración y cuánto
cambia el hándicap si el valor se queda viejo."""
import dataclasses
import sqlite3
import tomllib

import pandas as pd
import pytest

from tests.test_nhl_team_engine_margins import planted_walk
from tests.test_sports_compare import nhl_synthetic

PARAMS = {"shift_prior_sd": 1.0, "shift_min_games": 60}
TOML = '''key = "nhl"
[dossier]
k = 20.0                     # un comentario que no se toca
# handicap_margins = { shift = 9.0, learned_until = "2000-01-01", games = 1 }   (línea comentada: no cuenta)
handicap_margins = { shift = 0.1000, learned_until = "2026-11-01", games = 100 }
hidden_props = ["player_goal"]

[selection]
same_bias = 0.08
'''


@pytest.fixture(scope="module")
def cfg():
    from sports.config import load_sport

    return load_sport("nhl")


def test_the_value_is_learned_with_the_stored_games_and_says_until_which_day(cfg):
    from sports.hockey.team_margins import learn_shift
    from tools.nhl_margin_refresh import value_at

    walk = planted_walk(0.4, games=300)                       # un partido por hora desde el 2026-10-10 00:00 UTC
    shift, games = learn_shift(walk, 1.0)
    value = value_at(cfg, walk, PARAMS)
    assert value == {"shift": round(shift, 4), "learned_until": "2026-10-22", "games": games}      # el último, 11:00 UTC del 22
    cut = pd.Timestamp("2026-10-20 03:00")                    # antes de las 03:00 UTC del 20: el último es de las 02:00
    earlier = value_at(cfg, walk, PARAMS, before=cut)
    part = walk[walk["start_utc"] < cut]
    assert earlier["games"] == learn_shift(part, 1.0)[1] < games and earlier["shift"] == round(learn_shift(part, 1.0)[0], 4)
    assert earlier["learned_until"] == "2026-10-19"           # las 02:00 UTC del 20 son las 21:00 del 19 en Colombia


def test_with_too_few_decided_games_there_is_no_value(cfg):
    from tools.nhl_margin_refresh import value_at

    assert value_at(cfg, planted_walk(0.4, games=50), PARAMS) is None
    assert value_at(cfg, planted_walk(0.4, games=300), PARAMS, before=pd.Timestamp("2026-10-10")) is None
    assert value_at(cfg, pd.DataFrame(), PARAMS) is None


def test_rewrite_changes_only_the_line_of_the_value():
    from tools.nhl_margin_refresh import config_line, rewrite

    value = {"shift": 0.40801, "learned_until": "2026-12-20", "games": 384}
    assert config_line(value) == 'handicap_margins = { shift = 0.4080, learned_until = "2026-12-20", games = 384 }'
    out = rewrite(TOML, value)
    old, new = TOML.split("\n"), out.split("\n")
    assert len(old) == len(new) and [i for i, (a, b) in enumerate(zip(old, new)) if a != b] == [4]
    assert new[4] == config_line(value) and "\r" not in out
    parsed = tomllib.loads(out)["dossier"]
    assert parsed["handicap_margins"] == {"shift": 0.408, "learned_until": "2026-12-20", "games": 384} and parsed["k"] == 20.0
    assert rewrite(out, value) == out                          # repetirlo no cambia nada


@pytest.mark.parametrize("text", [TOML.replace("handicap_margins = { shift = 0.1000", "otra_cosa = { shift = 0.1000"),
                                  TOML + 'handicap_margins = { shift = 0.2, learned_until = "2026-11-02", games = 120 }\n'])
def test_rewrite_refuses_a_config_without_the_line_or_with_two(text):
    from tools.nhl_margin_refresh import rewrite

    with pytest.raises(ValueError, match="handicap_margins"):
        rewrite(text, {"shift": 0.4, "learned_until": "2026-12-20", "games": 384})


def _season(cfg):
    from sports.compare import walk_simple

    tg = nhl_synthetic(days=70)
    d = cfg.raw["dossier"]
    return tg, walk_simple(cfg, tg, float(d["half_life_games"]), float(d["k"]), features=tuple(d["features"]))


def test_staleness_compares_the_old_value_with_the_new_one_on_the_games_played_since(cfg):
    from sports.simple_model import market_prob, project
    from tools.nhl_margin_refresh import staleness, value_at

    tg, walk = _season(cfg)
    out = staleness(cfg, tg, walk, PARAMS, age_days=30)
    last = pd.Timestamp(walk["start_utc"].max())
    cut = last - pd.Timedelta(days=30)
    assert out["old"] == value_at(cfg, walk, PARAMS, before=cut) and out["new"] == value_at(cfg, walk, PARAMS)
    assert out["old"]["games"] < out["new"]["games"] and out["old"]["shift"] != out["new"]["shift"]
    assert out["cut"] == cut and out["games"] > 20
    table = out["moves"]
    assert list(table["line"]) == [-1.5, 1.5, -2.5, 2.5] and (table["mean"] <= table["max"]).all() and (table["mean"] > 0).all()
    assert (table["rows"] == 2 * out["games"]).all()            # los dos equipos de cada partido
    # un partido, a mano: lo que cambia su −1,5 del local entre los dos valores
    d = cfg.raw["dossier"]
    game = out["detail"].iloc[0]
    p = project(cfg, tg, int(game["home_id"]), int(game["away_id"]), game["start_utc"], float(d["half_life_games"]), float(d["k"]),
                walk=walk[walk["start_utc"] < game["start_utc"]], features=tuple(d["features"]), min_games=15)
    both = [market_prob(dataclasses.replace(p, margin_shift=out[k]["shift"]), "spread", "game", "home", -1.5) for k in ("old", "new")]
    assert game["home_-1.5"] == pytest.approx(abs(both[1] - both[0]) * 100)
    # el +1,5 de un equipo se mueve lo mismo que el −1,5 del otro
    assert out["detail"]["away_1.5"].to_numpy() == pytest.approx(out["detail"]["home_-1.5"].to_numpy())


def test_staleness_without_an_old_value_says_so(cfg):
    from tools.nhl_margin_refresh import staleness

    tg, walk = _season(cfg)
    out = staleness(cfg, tg, walk, PARAMS, age_days=65)        # hace 65 días casi no había partidos
    assert out["old"] is None and out["moves"] is None and out["new"] is not None


def _data_folder(tmp_path, cfg):
    tg, _ = _season(cfg)
    folder = tmp_path / "data"
    (folder / "nhl").mkdir(parents=True)
    con = sqlite3.connect(folder / "nhl" / "gold.db")
    tg.to_sql("team_game", con, index=False)
    con.close()
    return folder


def test_the_command_shows_without_writing_and_writes_only_with_the_flag(tmp_path, capsys, cfg):
    from tools import nhl_margin_refresh as tool

    folder, config = _data_folder(tmp_path, cfg), tmp_path / "nhl.toml"
    config.write_text(TOML, encoding="utf-8", newline="\n")
    assert tool.main(["--data", str(folder), "--config", str(config)]) == 0
    shown = capsys.readouterr().out
    assert config.read_bytes() == TOML.encode("utf-8")                                   # sin --write no se toca
    assert "+0.1000" in shown and "100 partidos" in shown and "2026-11-01" in shown      # el guardado
    assert "--write" in shown
    assert tool.main(["--data", str(folder), "--config", str(config), "--write"]) == 0
    written = capsys.readouterr().out
    value = tomllib.loads(config.read_text(encoding="utf-8"))["dossier"]["handicap_margins"]
    assert value["games"] >= 60 and value["shift"] != 0.1 and b"\r" not in config.read_bytes()
    assert f"{value['shift']:+.4f}" in written and str(value["games"]) in written and "guardado" in written.lower()
    assert tool.main(["--data", str(folder), "--config", str(config), "--write"]) == 0   # ya está al día: no cambia nada
    assert "al día" in capsys.readouterr().out


def test_the_command_does_not_write_a_value_learned_with_too_few_games(tmp_path, capsys, cfg):
    from tools import nhl_margin_refresh as tool

    tg = nhl_synthetic(days=12)
    folder, config = tmp_path / "data", tmp_path / "nhl.toml"
    (folder / "nhl").mkdir(parents=True)
    con = sqlite3.connect(folder / "nhl" / "gold.db")
    tg.to_sql("team_game", con, index=False)
    con.close()
    config.write_text(TOML, encoding="utf-8", newline="\n")
    assert tool.main(["--data", str(folder), "--config", str(config), "--write"]) == 1
    assert config.read_bytes() == TOML.encode("utf-8") and "60" in capsys.readouterr().out


def test_the_command_reports_how_much_the_handicap_moves_with_an_old_value(tmp_path, capsys, cfg):
    from tools import nhl_margin_refresh as tool

    folder, config = _data_folder(tmp_path, cfg), tmp_path / "nhl.toml"
    config.write_text(TOML, encoding="utf-8", newline="\n")
    assert tool.main(["--data", str(folder), "--config", str(config), "--age-days", "30"]) == 0
    out = capsys.readouterr().out
    assert "30 días" in out and "hándicap −1.5" in out and "hándicap +2.5" in out and "puntos" in out
    assert config.read_bytes() == TOML.encode("utf-8")
