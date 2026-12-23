"""Margen de las escaleras «N o más», medido con sus precios (`sports/ladder_margin.py`): el ancla es la línea normal de
dos lados del mismo jugador; la distribución (binomial negativa) y el margen (nivel y reparto) se ajustan juntos."""
import numpy as np
import pandas as pd
import pytest
from scipy.stats import nbinom

HOUSES = ("rsico", "betplay")
FAST = dict(t_grid=np.round(np.arange(-0.4, 1.81, 0.2), 2), c_grid=np.round(np.arange(0.06, 0.0851, 0.0025), 4),
            r_grid=np.append(np.geomspace(1.0, 200.0, 24), 1e6))


def _rows(sport_json, fetched="2026-12-23T16:15:00Z"):
    """Filas de las dos casas como las guarda la app (mercados de hoy + escalones), con el partido y la hora."""
    from sports import ladders
    from sports.config import load_sport
    from sports.odds import devig, parse_event

    cfg = load_sport("nba")
    frames = []
    for h in HOUSES:
        payload = sport_json(f"kambi_nba_ladders_{h}.json")
        frames += [parse_event(cfg, payload, h), ladders.read(cfg, payload, h)[0]]
    return cfg, devig(pd.concat(frames, ignore_index=True)).assign(fetched_at=fetched)


def synthetic(c, t, seed=1, players=14, scale=1.0, family="player_rebounds", stat="reb", mean=(4.0, 11.0), event=1):
    """Escaleras con precios hechos con una binomial negativa conocida y un margen conocido, redondeados a la rejilla."""
    from sports import ladder_margin as lm

    rng = np.random.default_rng(seed)
    rows = []
    for i in range(players):
        mu, r = rng.uniform(*mean), rng.uniform(8.0, 40.0)
        sf = lambda n: float(nbinom.sf(n / scale - 1, r, r / (r + mu / scale)))             # noqa: E731  P(X >= n)
        step = int(scale)                                    # la línea normal cae en un múltiplo de la escala
        line = float(max(step * round(mu / step), step)) - 0.5
        a = sf(line + 0.5)
        over, under = (float(lm.to_grid(1 / lm.implied(p, c, t))) for p in (a, 1 - a))
        for n in range(max(step, int(line + 0.5) - 5 * step), int(line + 0.5) + 6 * step, step):
            odds = float(lm.to_grid(1 / lm.implied(sf(n), c, t)))
            if 1.06 <= odds <= 9.0:
                rows.append(dict(event_id=event, fetched_at="2026-12-23T16:00:00Z", scope="game", house="rsico",
                                 participant=f"Jugador {i}", stat=stat, family=family, line=n - 0.5, kind="ladder", rung=n,
                                 odds=odds, anchor_house="rsico", anchor_line=line, anchor_over=over, anchor_under=under,
                                 overround=1 / over + 1 / under - 1, anchor_fair=(1 / over) / (1 / over + 1 / under),
                                 true_p=sf(n)))
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------- precios y margen

def test_price_grid_of_the_house():
    from sports.ladder_margin import tick, to_grid

    assert list(tick([1.06, 1.99, 2.2, 3.0, 5.0, 6.5, 9.0, 20.0])) == [0.01, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0]
    assert list(to_grid([1.3049, 2.212, 3.52, 4.96, 6.4, 8.8])) == pytest.approx([1.30, 2.2, 3.5, 5.0, 6.5, 9.0])


def test_margin_has_a_level_and_a_split():
    """Nivel c: lo que suman de más los dos lados de una línea. Reparto t: 0 = proporcional (costo parejo), 1 = el mismo
    corte en cada precio (más caro cuanto más larga la cuota). Con cualquier reparto los dos lados suman 1 + c."""
    from sports.ladder_margin import anchor_fair, cost, fair, implied

    p = np.array([0.1, 0.38, 0.5, 0.9])
    for t in (0.0, 0.6, 1.0, 1.4):
        q = implied(p, 0.074, t)
        assert implied(p, 0.074, t) + implied(1 - p, 0.074, t) == pytest.approx(1.074)
        assert fair(q, 0.074, t) == pytest.approx(p)
        assert anchor_fair(implied(0.38, 0.074, t), implied(0.62, 0.074, t), t) == pytest.approx(0.38)
    assert cost(np.array([0.2, 0.5, 0.8]), 0.074, 0.0) == pytest.approx(0.074 / 1.074)          # parejo
    fixed = cost(np.array([0.2, 0.5, 0.8]), 0.074, 1.0)
    assert fixed == pytest.approx(0.037 / np.array([0.2, 0.5, 0.8])) and fixed[0] > fixed[1] > fixed[2]
    assert anchor_fair(1 / 2.28, 1 / 1.57, 0.0) == pytest.approx((1 / 2.28) / (1 / 2.28 + 1 / 1.57))   # el de la app


# ----------------------------------------------------------------------------- tabla de escalones con su ancla

def test_each_rung_gets_the_two_sided_line_of_its_player(sport_json):
    from sports.ladder_margin import rung_table

    cfg, rows = _rows(sport_json)
    t = rung_table(rows, cfg)
    assert len(t) == 32 and set(t["kind"]) == {"ladder"} and set(t["scope"]) == {"game"}
    three = t[(t.participant == "Corey Kispert") & (t.family == "player_threes") & (t.house == "rsico")].sort_values("rung")
    assert list(three["rung"]) == [1, 2, 3, 4, 5] and list(three["line"]) == [0.5, 1.5, 2.5, 3.5, 4.5] and set(three["stat"]) == {"fg3m"}
    assert set(three["anchor_line"]) == {2.5} and set(three["anchor_over"]) == {2.28} and set(three["anchor_under"]) == {1.57}
    assert set(three["anchor_house"]) == {"rsico"}
    assert three["anchor_fair"].iloc[0] == pytest.approx((1 / 2.28) / (1 / 2.28 + 1 / 1.57))
    assert three["overround"].iloc[0] == pytest.approx(1 / 2.28 + 1 / 1.57 - 1)
    reb = t[(t.participant == "Dyson Daniels") & (t.house == "betplay")]
    assert set(reb["family"]) == {"player_rebounds"} and set(reb["stat"]) == {"reb"} and set(reb["anchor_line"]) == {8.5}


def test_one_sided_line_borrows_the_anchor_of_the_other_house(sport_json):
    """Rushbet vende puntos + rebotes solo con «más de»; BetPlay, mismo proveedor y mismo precio, da los dos lados."""
    from sports.ladder_margin import rung_table

    cfg, rows = _rows(sport_json)
    t = rung_table(rows, cfg)
    pr = t[t.family == "player_pr"]
    assert len(pr) == 4 and set(pr["stat"]) == {"pr"} and set(pr["anchor_house"]) == {"betplay"} and set(pr["anchor_line"]) == {16.5}
    alone = rung_table(rows[rows.house == "rsico"], cfg)                          # sin la otra casa no hay ancla
    assert alone[alone.family == "player_pr"]["anchor_line"].isna().all() and len(alone) == 16
    assert alone[alone.family == "player_threes"]["anchor_line"].notna().all()


def test_same_key_as_the_player_engine_check():
    """Misma clave de estadística y escalón que `tools/nba_player_check.py` (rama nba-jugadores): las dos tablas se
    juntan por `stat`, `family`, `line`, `kind` y `rung` sin tabla de traducción."""
    from sports.config import load_sport
    from sports.ladders import stat_key

    cfg = load_sport("nba")
    theirs = {"player_rebounds": "reb", "player_assists": "ast", "player_threes": "fg3m", "player_points": "pts",
              "player_pra": "pra", "player_pr": "pr", "player_pa": "pa", "player_ra": "ra"}
    assert {f: stat_key(cfg, f) for f in theirs} == theirs
    assert stat_key(cfg, "player_points_ladder") == "pts" and stat_key(load_sport("nhl"), "player_sog") == "sog"
    assert stat_key(cfg, "desconocida") == "desconocida"


def test_rungs_on_the_main_line_measure_the_margin_without_any_model(sport_json):
    """«3+ triples» y «más de 2,5 triples» son la misma apuesta: comparar sus precios no necesita suponer nada."""
    from sports.ladder_margin import on_main_line, rung_table

    cfg, rows = _rows(sport_json)
    same = on_main_line(rung_table(rows, cfg))
    assert set(zip(same["participant"], same["family"], same["rung"])) == {("Corey Kispert", "player_threes", 3),
                                                                            ("Dyson Daniels", "player_rebounds", 9)}
    assert len(same) == 2 and (same["steps"] == 0).all()                           # una fila por apuesta, no por casa
    k = same[same.family == "player_threes"].iloc[0]
    assert k["cost"] == pytest.approx(1 - k["anchor_fair"] * 2.28) and 0.065 < k["cost"] < 0.075
    rows.loc[(rows.family == "player_threes_ladder") & (rows.line == 2.5), "odds"] = 2.25      # un paso más bajo
    lower = on_main_line(rung_table(rows, cfg))
    assert lower[lower.family == "player_threes"]["steps"].iloc[0] == -1


def test_houses_with_the_same_prices_count_once(sport_json):
    from sports.ladder_margin import rung_table, unique_ladders

    cfg, rows = _rows(sport_json)
    t = rung_table(rows, cfg)
    u = unique_ladders(t)
    assert len(t) == 32 and len(u) == 16 and u["ladder"].nunique() == 3
    rows.loc[(rows.house == "betplay") & (rows.family == "player_threes_ladder") & (rows.line == 0.5), "odds"] += 0.01
    u = unique_ladders(rung_table(rows, cfg))                                      # una casa cambia un precio: cuentan las dos
    assert len(u) == 21 and u["ladder"].nunique() == 4
    no_anchor = unique_ladders(rung_table(rows[rows.house == "rsico"], cfg))
    assert set(no_anchor["family"]) == {"player_threes", "player_rebounds"}       # solo escaleras con ancla


def test_every_stored_row_knows_its_ladder(sport_json):
    """Las filas de las dos casas llevan el número de su escalera: lo medido en una vale para la otra."""
    from sports.ladder_margin import rung_table, with_ladder

    cfg, rows = _rows(sport_json)
    d = with_ladder(rung_table(rows, cfg))
    assert len(d) == 32 and d["ladder"].nunique() == 3
    assert d.groupby("ladder")["house"].nunique().eq(2).all() and d.groupby(["ladder", "rung"])["odds"].nunique().eq(1).all()


# ----------------------------------------------------------------------------- distribución y ajuste

def test_survival_is_a_negative_binomial_through_the_anchor():
    from sports.ladder_margin import survival

    n, line, a = np.array([5.0, 8.0, 9.0, 12.0]), np.array([8.5] * 4), np.array([0.47] * 4)
    for r in (6.0, 30.0):
        s = survival(n, line, a, r)
        assert s[2] == pytest.approx(0.47, abs=1e-6) and (np.diff(s) < 0).all()
        grid = np.arange(4, 14, 0.0005)
        mu = grid[np.argmax(nbinom.sf(8, r, r / (r + grid)) >= 0.47)]
        assert s == pytest.approx(nbinom.sf(n - 1, r, r / (r + mu)), abs=2e-4)
    wide, narrow = survival(n, line, a, 3.0), survival(n, line, a, 1e6)            # menos r = más dispersión
    assert wide[3] > narrow[3] and wide[0] < narrow[0]
    half = survival(np.array([20.0]), np.array([19.5]), np.array([0.5]), 12.0, scale=2.0)
    assert half[0] == pytest.approx(0.5, abs=1e-6)                                 # de a dos: X/2 es la binomial negativa


@pytest.mark.parametrize("c,t", [(0.074, 1.0), (0.074, 0.0), (0.068, 1.4)])
def test_fit_recovers_the_margin_used_to_make_the_prices(c, t):
    from sports.ladder_margin import best, profile, unique_ladders

    rungs = unique_ladders(synthetic(c, t, seed=3))
    prof = profile(rungs, **FAST)
    found = best(prof)
    assert found["t"] == pytest.approx(t, abs=0.21) and found["c"] == pytest.approx(c, abs=0.003)
    assert found["rms"] < 0.45 and found["rungs"] == len(rungs) and found["ladders"] == 14       # suelo de redondeo: 0,29
    wrong = best(prof, t=1.0 if t < 0.5 else 0.0)
    assert wrong["rms"] > found["rms"] + 0.1 and wrong["t"] == (1.0 if t < 0.5 else 0.0)


def test_fitted_probability_is_close_to_the_true_one():
    from sports.ladder_margin import fitted, unique_ladders

    rungs = unique_ladders(synthetic(0.074, 1.0, seed=5))
    out = fitted(rungs, 0.074, 1.0, r_grid=FAST["r_grid"])
    assert {"p_fit", "r_fit", "mean_fit", "steps_off"} <= set(out.columns) and len(out) == len(rungs)
    assert (out["p_fit"] - out["true_p"]).abs().max() < 0.02 and float(np.sqrt((out["steps_off"] ** 2).mean())) < 0.45
    assert out.groupby("ladder")["r_fit"].nunique().eq(1).all()


def test_interval_comes_from_resampling_whole_players():
    from sports.ladder_margin import bootstrap, profile, unique_ladders

    rungs = unique_ladders(synthetic(0.074, 1.0, seed=7))
    prof = profile(rungs, **FAST)
    draws = bootstrap(prof, resamples=400, seed=11)
    again = bootstrap(prof, resamples=400, seed=11)
    assert len(draws) == 400 and list(draws.columns) == ["t", "c"] and draws.equals(again)
    assert draws["t"].quantile(0.05) <= 1.0 <= draws["t"].quantile(0.95) + 0.2 and draws["t"].min() > 0.3
    one = prof.ladders["participant"] == "Jugador 0"                               # un solo jugador: siempre la misma muestra
    alone = bootstrap(prof, mask=one.to_numpy(), resamples=50, seed=1)
    assert alone["t"].nunique() == 1 and alone["c"].nunique() == 1


def test_scale_is_chosen_by_fit_error_for_statistics_that_come_in_twos_and_threes():
    """Los puntos llegan de a 1, 2 y 3: la familia es la binomial negativa sobre X / escala; la escala la elige el error."""
    from sports.ladder_margin import choose_scale, unique_ladders

    pts = synthetic(0.074, 1.0, seed=9, scale=2.0, family="player_points", stat="pts", mean=(12.0, 26.0))
    reb = synthetic(0.074, 1.0, seed=9)
    chosen = choose_scale(unique_ladders(pd.concat([pts, reb], ignore_index=True)), 0.074, 1.0, r_grid=FAST["r_grid"])
    assert chosen["player_points"]["scale"] == 2.0 and chosen["player_rebounds"]["scale"] == 1.0
    assert chosen["player_points"]["rms"] < 0.5 and chosen["player_points"]["tried"][1.0] > chosen["player_points"]["rms"]


# ----------------------------------------------------------------------------- lo que se informa

def test_families_counted_one_by_one_are_those_whose_ladder_has_every_number():
    """Rebotes, asistencias y triples llegan de a uno y su escalera trae 3+, 4+, 5+…; los puntos van de dos en dos."""
    from sports.ladder_margin import one_by_one

    reb = synthetic(0.074, 1.0, seed=2)
    pts = synthetic(0.074, 1.0, seed=2, scale=2.0, family="player_points", stat="pts", mean=(12.0, 26.0))
    assert one_by_one(pd.concat([reb, pts], ignore_index=True)) == ["player_rebounds"]
    assert one_by_one(pts) == []


def test_three_readings_of_what_each_rung_costs():
    """Parejo (reparto 0: lo que hace hoy la app con dos lados) y corte fijo (reparto 1), con el nivel de la línea de
    dos lados de ese jugador (sin ella, el general); y medido, con el nivel y el reparto ajustados a las escaleras."""
    from sports.ladder_margin import cost, readings

    rungs = pd.DataFrame({"odds": [1.25, 1.87, 4.0, 4.0], "overround": [0.074, 0.074, 0.074, np.nan]})
    r = readings(rungs, c=0.0745, t=1.3, level=0.08)
    q = (1 / rungs["odds"]).to_numpy()
    assert r["fair_flat"].to_numpy()[:3] == pytest.approx(q[:3] / 1.074)
    assert r["cost_flat"].to_numpy()[:3] == pytest.approx(0.074 / 1.074)
    assert r["cost_cut"].to_numpy()[:3] == pytest.approx(0.037 * rungs["odds"].to_numpy()[:3])
    assert r["cost_measured"].to_numpy() == pytest.approx(cost(q, 0.0745, 1.3))                 # una sola fórmula del precio
    assert r["cost_measured"].iloc[0] < r["cost_cut"].iloc[0] < r["cost_flat"].iloc[0]          # precio corto: más barato
    assert r["cost_measured"].iloc[2] > r["cost_cut"].iloc[2] > r["cost_flat"].iloc[2]          # precio largo: más caro
    assert r["cost_flat"].iloc[3] == pytest.approx(0.08 / 1.08) and r["level"].tolist() == [0.074, 0.074, 0.074, 0.08]
    assert (r["fair_measured"] * rungs["odds"]).to_numpy() == pytest.approx(1 - r["cost_measured"].to_numpy()) and len(r) == 4
    far = readings(pd.DataFrame({"odds": [40.0], "overround": [0.074]}), c=0.0745, t=1.3)       # fuera de lo medido
    assert far["fair_measured"].isna().all() and far["cost_measured"].isna().all() and far["fair_flat"].notna().all()
    none = readings(rungs, c=np.nan, t=np.nan, level=0.08)                                      # sin ajuste: solo lo que no lo necesita
    assert none["cost_measured"].isna().all() and none["cost_flat"].notna().all()


def test_cost_at_a_price_comes_with_the_interval_of_the_resamples():
    from sports.ladder_margin import cost, cost_at

    draws = pd.DataFrame({"t": [1.0, 1.2, 1.4] * 100, "c": [0.074] * 300})
    table = cost_at([1.30, 1.87, 4.0], t=1.2, c=0.074, draws=draws)
    assert list(table.columns) == ["odds", "flat", "cut", "measured", "low", "high"] and list(table["odds"]) == [1.30, 1.87, 4.0]
    assert table["flat"].to_numpy() == pytest.approx(0.074 / 1.074)
    assert table["measured"].to_numpy() == pytest.approx(cost(1 / np.array([1.30, 1.87, 4.0]), 0.074, 1.2))
    assert table["low"].iloc[2] == pytest.approx(cost(0.25, 0.074, 1.0)) and table["high"].iloc[2] == pytest.approx(cost(0.25, 0.074, 1.4))
    assert table["low"].iloc[0] == pytest.approx(cost(1 / 1.30, 0.074, 1.4))        # corto: más reparto = más barato
    other = cost_at([1.30], t=1.2, c=0.074, level=0.07)                             # parejo y corte fijo: con el nivel de las líneas normales
    assert other["flat"].iloc[0] == pytest.approx(0.07 / 1.07) and other["cut"].iloc[0] == pytest.approx(0.035 * 1.30)
    assert other["measured"].iloc[0] == table["measured"].iloc[0] and other["low"].isna().all()


def test_real_dispersion_of_regular_players():
    """Varianza / media de lo que hace de verdad un jugador habitual alrededor de la media de sus partidos ANTERIORES
    (como quien pronostica sin saber más): 1 = Poisson."""
    from sports.ladder_margin import real_dispersion

    rng = np.random.default_rng(4)
    games = pd.DataFrame({"player_id": np.repeat(np.arange(60), 30), "seconds": 1800.0,
                          "start_utc": np.tile(pd.date_range("2026-10-20", periods=30, freq="2D").strftime("%Y-%m-%dT%H:%M:%SZ"), 60)})
    mean = np.repeat(rng.uniform(3, 9, 60), 30)
    games["reb"] = rng.poisson(mean)
    games["ast"] = rng.negative_binomial(4, 4 / (4 + mean))                 # varianza / media = 1 + media / 4
    games.loc[games.player_id == 0, "seconds"] = 300.0                      # suplente: fuera
    stats = {"player_rebounds": ["reb"], "player_assists": ["ast"], "player_ra": ["reb", "ast"]}
    out = real_dispersion(games.sample(frac=1.0, random_state=1), stats)    # el orden de las filas no importa: va por fecha
    assert out["player_rebounds"]["players"] == 59 and out["player_rebounds"]["games"] == 59 * 20       # desde el 11.º partido
    assert out["player_rebounds"]["ratio"] == pytest.approx(1.07, abs=0.1) and out["player_assists"]["ratio"] > 2
    assert out["player_assists"]["r"] == pytest.approx(4.0, abs=1.2) and out["player_rebounds"]["r"] > 40   # 4 = la usada
    assert out["player_ra"]["ratio"] > out["player_rebounds"]["ratio"]
    assert real_dispersion(games[games.groupby("player_id").cumcount() < 12], stats) == {}              # menos de 15 partidos: no se mide
    leak = games.copy()
    leak.loc[leak.groupby("player_id").cumcount() >= 29, "reb"] = 400       # el último partido no entra en la media de ninguno anterior
    assert real_dispersion(leak, stats)["player_rebounds"]["ratio"] > 50
    late = leak[leak.groupby("player_id").cumcount() < 29]
    assert real_dispersion(late, stats)["player_rebounds"]["ratio"] == pytest.approx(out["player_rebounds"]["ratio"], abs=0.1)
