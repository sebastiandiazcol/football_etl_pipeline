"""Motor de patinadores NHL (`sports/hockey/skater_engine.py`): tasas contraídas en conjunto, minutos, entorno y probabilidad."""
import json
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from scipy.stats import nbinom, poisson

from sports.hockey import skater_engine as SE

P = SE.load_params()
BOX = ["sog", "goals", "assists", "points", "blocks", "hits", "takeaways"]
PBP = ["missed", "blocked_att", "giveaways_pbp", "pp_attempts"]
TEAMS = 20                                          # equipos de la liga inventada (6 jugadores cada uno)


def league(players=120, games=25, seed=0, pbp=True):
    """Liga inventada: cada jugador tiene un nivel de tiro propio; los intentos siguen al nivel; minutos estables."""
    rng = np.random.default_rng(seed)
    rows = []
    for p in range(players):
        pos, team = ("D" if p % 3 == 0 else "F"), p % TEAMS + 1
        level = rng.gamma(6.0, 1.0 / 6.0)                                   # media 1, distinto en cada jugador
        base_min = 14.0 + 6.0 * rng.random()
        for g in range(games):
            minutes = max(base_min + rng.normal(0, 2.0), 4.0)
            lam = minutes * level
            row = dict(game_id=1000 + g, start_utc=pd.Timestamp("2026-10-01") + pd.Timedelta(days=2 * g), team_id=team,
                       opp_id=team % TEAMS + 1, is_home=g % 2, player_id=p + 1, name=f"J{p + 1}", pos=pos, minutes=minutes,
                       sog=rng.poisson(0.10 * lam), goals=rng.poisson(0.012 * lam), assists=rng.poisson(0.02 * lam),
                       blocks=rng.poisson((0.07 if pos == "D" else 0.03) * minutes), hits=rng.poisson(0.08 * minutes),
                       takeaways=rng.poisson(0.02 * minutes), missed=rng.poisson(0.05 * lam),
                       blocked_att=rng.poisson(0.05 * lam), giveaways_pbp=rng.poisson(0.02 * minutes),
                       pp_attempts=rng.poisson(0.02 * lam))
            row["points"] = row["goals"] + row["assists"]
            rows.append(row)
    d = pd.DataFrame(rows).astype({c: float for c in BOX + PBP})
    return d if pbp else d.drop(columns=PBP)


def player_rows(player_id, sog, minutes, n=None, start="2026-10-01", **cols):
    """Partidos de un jugador añadido a mano (lo que no se diga vale 0)."""
    n = n or len(np.atleast_1d(sog))
    d = pd.DataFrame({"game_id": 5000 + np.arange(n), "start_utc": pd.Timestamp(start) + pd.to_timedelta(2 * np.arange(n), "D"),
                      "team_id": 1, "opp_id": 2, "is_home": 1, "player_id": player_id, "name": f"J{player_id}", "pos": "F",
                      "minutes": np.broadcast_to(np.asarray(minutes, float), n), "sog": np.broadcast_to(np.asarray(sog, float), n)})
    for c in BOX[1:] + PBP:
        d[c] = np.broadcast_to(np.asarray(cols.get(c, 0.0), float), n)
    d["points"] = d["goals"] + d["assists"]
    return d


@pytest.fixture(scope="module")
def table():
    return league()


# ----------------------------------------------------------------------------- contracción

def test_one_statistic_alone_is_the_classic_shrinkage():
    prior = SE.Prior(("sog",), np.array([0.10]), np.array([[0.0004]]), 0.0, False, 50)
    mean, cov = SE.shrink(prior, np.array([30.0]), 200.0, 12)
    k = 0.10 / 0.0004                                                         # minutos que «pesa» la posición
    assert mean[0] == pytest.approx((30.0 + k * 0.10) / (200.0 + k))
    assert cov[0, 0] == pytest.approx(0.0004 * (0.10 / 200.0) / (0.0004 + 0.10 / 200.0))


def test_few_minutes_stay_near_the_position_and_many_minutes_near_the_player():
    prior = SE.Prior(("sog",), np.array([0.10]), np.array([[0.0004]]), 0.0, False, 50)
    rookie, _ = SE.shrink(prior, np.array([4.0]), 20.0, 2)                   # 0,20 por minuto en 20 minutos
    veteran, _ = SE.shrink(prior, np.array([400.0]), 2000.0, 40)             # 0,20 por minuto en 2000 minutos
    assert 0.10 < rookie[0] < 0.11 and 0.18 < veteran[0] < 0.20


def test_a_related_statistic_lends_strength():
    cov = np.array([[0.0004, 0.00036], [0.00036, 0.0004]])                   # tiros a puerta e intentos van juntos (0,9)
    prior = SE.Prior(("sog", "missed"), np.array([0.10, 0.10]), cov, 0.0, False, 50)
    busy, _ = SE.shrink(prior, np.array([20.0, 40.0]), 200.0, 12)            # mismos tiros a puerta, muchos más intentos
    quiet, _ = SE.shrink(prior, np.array([20.0, 10.0]), 200.0, 12)
    alone, _ = SE.shrink(SE.Prior(("sog",), prior.mean[:1], cov[:1, :1], 0.0, False, 50), np.array([20.0]), 200.0, 12)
    assert busy[0] > alone[0] > quiet[0]


def one_trait_population(n=600, seed=3):
    """Jugadores inventados donde UN rasgo mueve dos tasas (0,10 y 0,05 por minuto) y los minutos van por su lado."""
    rng = np.random.default_rng(seed)
    level = rng.gamma(8.0, 1.0 / 8.0, n)
    rates = np.column_stack([0.10 * level, 0.05 * level])
    minutes = rng.uniform(300, 900, n)
    games = np.full(n, 30.0)
    counts = rng.poisson(rates * minutes[:, None]).astype(float)
    per_game = minutes / games
    minutes_sq = games * (per_game ** 2 + 4.0)                               # cada jugador varía 2 minutos de un partido a otro
    return counts, minutes, games, minutes_sq


def test_prior_recovers_the_population_and_low_rank_keeps_each_variance():
    counts, minutes, games, minutes_sq = one_trait_population()
    full = SE.fit_prior(counts, minutes, games, minutes_sq, ("a", "b"), use_minutes=True, rank=None, min_minutes=100, min_players=30)
    assert full.mean[:2] == pytest.approx([0.10, 0.05], rel=0.03) and full.minutes_var == pytest.approx(4.0, rel=0.05)
    true_var = np.array([0.10, 0.05]) ** 2 / 8.0
    assert np.diag(full.cov)[:2] == pytest.approx(true_var, rel=0.25)
    assert full.cov[0, 1] / np.sqrt(full.cov[0, 0] * full.cov[1, 1]) > 0.85
    low = SE.fit_prior(counts, minutes, games, minutes_sq, ("a", "b"), use_minutes=True, rank=1, min_minutes=100, min_players=30)
    assert np.diag(low.cov) == pytest.approx(np.diag(full.cov)) and np.linalg.eigvalsh(low.cov).min() > -1e-12
    assert SE.fit_prior(counts[:20], minutes[:20], games[:20], minutes_sq[:20], ("a", "b"), min_players=30) is None


def test_low_rank_smooths_the_relations_between_statistics_but_keeps_them():
    """Resumir en pocos rasgos no puede borrar lo que une a las estadísticas: sin eso el conjunto no hace nada."""
    counts, minutes, games, minutes_sq = one_trait_population()
    for rank in (1, 2):
        low = SE.fit_prior(counts, minutes, games, minutes_sq, ("a", "b"), use_minutes=True, rank=rank, min_minutes=100, min_players=30)
        assert low.cov[0, 1] / np.sqrt(low.cov[0, 0] * low.cov[1, 1]) > 0.85          # las dos tasas siguen yendo juntas


def test_at_the_configured_rank_a_related_statistic_still_lends_strength(table):
    """Con el rango del archivo de parámetros y por el camino real (tabla -> motor): dos jugadores con los mismos tiros
    a puerta y minutos; el que además intenta muchos tiros (fallados y bloqueados) recibe una media más alta."""
    busy = player_rows(910, 2.0, 18.0, n=20, missed=3.0, blocked_att=3.0)
    quiet = player_rows(911, 2.0, 18.0, n=20)
    e = SE.SkaterEngine(pd.concat([table, busy, quiet], ignore_index=True), P)
    a, b = e.project(910)["sog"], e.project(911)["sog"]
    assert P.rank == 2 and a.model == b.model == f"{P.name}/conjunto-jugadas"
    assert a.expected_minutes == pytest.approx(b.expected_minutes) and a.mean > 1.03 * b.mean


# ----------------------------------------------------------------------------- tabla -> proyección

def test_projection_is_rate_times_minutes_and_says_which_model(table):
    e = SE.SkaterEngine(table, P)
    pr = e.project(5)
    own = table[table["player_id"] == 5]
    assert set(pr) == set(SE.STATS)
    s = pr["sog"]
    assert s.model == f"{P.name}/conjunto-jugadas" and "jugada a jugada" in s.why and s.games_used == 25
    assert s.expected_minutes == pytest.approx(e.expected_minutes(5)) and s.multiplier == 1.0
    raw = own["sog"].sum() / own["minutes"].sum()
    pos_rate = table.loc[table["pos"] == s.position, "sog"].sum() / table.loc[table["pos"] == s.position, "minutes"].sum()
    rate = s.mean / s.expected_minutes
    assert min(raw, pos_rate) - 0.01 < rate < max(raw, pos_rate) + 0.01            # entre lo suyo y lo de su posición
    assert s.mean_interval[0] < s.mean < s.mean_interval[1]
    assert pr["points"].mean == pytest.approx(pr["goals"].mean + pr["assists"].mean)


def test_expected_minutes_weigh_recent_games_more():
    old, new = player_rows(900, 2.0, 10.0, n=10), player_rows(900, 2.0, 20.0, n=5, start="2026-11-15")
    t = pd.concat([league(), old, new.assign(game_id=new["game_id"] + 100)], ignore_index=True)
    e = SE.SkaterEngine(t, P)
    w = 0.5 ** (np.arange(15)[::-1] / P.minutes_half_life)                    # el último partido pesa 1
    minutes = np.r_[np.full(10, 10.0), np.full(5, 20.0)]
    assert e.expected_minutes(900) == pytest.approx((w * minutes).sum() / w.sum())
    assert e.expected_minutes(900) > minutes.mean() + 2.0


def test_under_15_games_there_is_a_mean_but_no_probability(table):
    t = pd.concat([table, player_rows(901, 3.0, 18.0, n=14)], ignore_index=True)
    s = SE.SkaterEngine(t, P).project(901)["sog"]
    assert s.mean > 0 and not s.publishable and s.prob_over(2.5) is None and "15" in s.why
    full = SE.SkaterEngine(pd.concat([table, player_rows(901, 3.0, 18.0, n=15)], ignore_index=True), P).project(901)["sog"]
    assert full.publishable and 0.0 < full.prob_over(2.5) < 1.0


def test_the_reason_reads_well_whatever_the_number_of_games(table):
    """El porqué lo lee el usuario en el dossier: con un solo partido no puede decir «últimos 1 partidos»."""
    one = SE.SkaterEngine(pd.concat([table, player_rows(901, 3.0, 18.0, n=1)], ignore_index=True), P).project(901)["sog"]
    assert one.games_used == 1 and "1 partidos" not in one.why and "su único partido" in one.why
    several = SE.SkaterEngine(pd.concat([table, player_rows(901, 3.0, 18.0, n=14)], ignore_index=True), P).project(901)["sog"]
    assert "últimos 14 partidos" in several.why
    alone = SE.SkaterEngine(pd.concat([table, player_rows(901, 3.0, 18.0, n=1)], ignore_index=True), replace(P, variant="simple"))
    assert "1 partidos" not in alone.project(901)["sog"].why and "su único partido" in alone.project(901)["sog"].why


def test_unknown_player_gets_nothing(table):
    s = SE.SkaterEngine(table, P).project(424242)["sog"]
    assert s.mean is None and s.prob_over(1.5) is None and not s.publishable and "sin partidos" in s.why


def test_without_play_by_play_the_box_vector_is_used_and_said(table):
    e = SE.SkaterEngine(league(pbp=False), P)
    s = e.project(5)["sog"]
    assert s.model == f"{P.name}/conjunto-caja" and "sin jugada a jugada" in s.why and s.mean > 0


def test_small_population_falls_back_to_simple_shrinkage(table):
    few = table[table["player_id"] <= 30]                                      # 10 defensas y 20 delanteros: no da para el conjunto
    e = SE.SkaterEngine(few, P)
    s = e.project(5)["sog"]
    own = few[few["player_id"] == 5]
    pos = few[few["pos"] == s.position]
    k = P.simple_k["sog"]
    rate = (own["sog"].sum() + k * pos["sog"].sum() / pos["minutes"].sum()) / (own["minutes"].sum() + k)
    assert s.model == f"{P.name}/simple" and "pocos jugadores" in s.why
    assert s.mean == pytest.approx(rate * e.expected_minutes(5))
    forced = SE.SkaterEngine(table, replace(P, variant="simple")).project(5)["sog"]
    assert forced.model == f"{P.name}/simple"


def test_missing_values_are_left_out_never_counted_as_zero(table):
    holes = table.copy()
    mine = holes.index[holes["player_id"] == 5][:6]
    holes.loc[mine, "sog"] = np.nan
    with_holes = SE.SkaterEngine(holes, P).project(5)["sog"]
    without = SE.SkaterEngine(holes.drop(index=mine), P)
    assert with_holes.games_used == 19
    assert with_holes.mean / with_holes.expected_minutes == pytest.approx(without.project(5)["sog"].mean / without.expected_minutes(5), rel=1e-3)


def test_only_the_last_40_games_count(table):
    ancient = player_rows(902, 9.0, 18.0, n=20, start="2026-06-01")
    recent = player_rows(902, 1.0, 18.0, n=40, start="2026-09-01")
    recent = recent.assign(game_id=recent["game_id"] + 100)
    both = SE.SkaterEngine(pd.concat([table, ancient, recent], ignore_index=True), P).project(902)["sog"]
    only = SE.SkaterEngine(pd.concat([table, recent], ignore_index=True), P).project(902)["sog"]
    assert both.games_used == 40 and both.mean == pytest.approx(only.mean, rel=1e-3)


def test_probability_is_poisson_or_negative_binomial_by_market_and_position(table):
    e = SE.SkaterEngine(table, replace(P, dispersion={"sog": {"F": 0.0, "D": 0.3}}))
    f, d = e.project(5)["sog"], e.project(4)["sog"]                           # 5 delantero, 4 defensa
    assert (f.position, d.position) == ("F", "D") and f.alpha == 0.0 and d.alpha == 0.3
    assert f.prob_over(2.5) == pytest.approx(poisson.sf(2, f.mean))
    assert d.prob_over(1.5) == pytest.approx(nbinom.sf(1, 1 / 0.3, 1 / (1 + 0.3 * d.mean)))
    assert f.prob_over(0.5) > f.prob_over(1.5) > f.prob_over(2.5)
    assert f.pmf().sum() == pytest.approx(1.0, abs=1e-6) and d.pmf().sum() == pytest.approx(1.0, abs=1e-6)
    assert (f.pmf() * np.arange(len(f.pmf()))).sum() == pytest.approx(f.mean, rel=1e-4)
    lo, hi = f.count_interval()
    assert poisson.cdf(hi, f.mean) - poisson.cdf(lo - 1, f.mean) >= 0.90 and lo <= f.mean <= hi


def test_same_table_gives_the_same_numbers(table):
    a, b = SE.SkaterEngine(table, P).project(7), SE.SkaterEngine(table.sample(frac=1.0, random_state=1), P).project(7)
    assert all(a[s].mean == pytest.approx(b[s].mean, rel=1e-12) for s in SE.STATS)


def test_roster_is_who_played_the_last_games_of_the_team(table):
    gone = player_rows(903, 2.0, 15.0, n=3, start="2026-08-01").assign(team_id=1)
    e = SE.SkaterEngine(pd.concat([table, gone], ignore_index=True), P)
    ids = e.roster(1)
    assert 903 not in ids and set(ids) == set(table.loc[table["team_id"] == 1, "player_id"])


# ----------------------------------------------------------------------------- referencia de la liga

def same_projection(a, b, lines=(0.5, 1.5, 2.5)):
    """Dos proyecciones dicen lo mismo: el modelo usado y cada número, hasta 1e-9."""
    assert (a.model, a.games_used, a.publishable, a.position, a.alpha) == (b.model, b.games_used, b.publishable, b.position, b.alpha)
    numbers = lambda x: [x.mean, x.expected_minutes, x.multiplier, *x.mean_interval, *[x.prob_over(line) for line in lines]]  # noqa: E731
    assert numbers(a) == pytest.approx(numbers(b), abs=1e-9, rel=0)


@pytest.mark.parametrize("pbp", [True, False])
def test_two_teams_plus_the_stored_league_reference_say_the_same_as_the_whole_league(pbp):
    """Lo que la app puede cargar barato: las filas de los jugadores de los dos equipos y la referencia de la liga
    guardada (aquí pasa por JSON, como se guardaría). Tiene que dar lo mismo que cargando la liga entera."""
    whole, cut = league(pbp=pbp), pd.Timestamp("2026-11-08")                  # corte a mitad de la liga: 19 partidos jugados
    before = whole[whole["start_utc"] < cut]
    full = SE.SkaterEngine(before, P)
    stored = json.dumps(SE.league_reference(whole, P, as_of=cut).to_dict(), allow_nan=False)
    two = before[before["team_id"].isin([1, 2])]
    small = SE.SkaterEngine(two, P, league=SE.LeagueReference.from_dict(json.loads(stored)))
    ctx = SE.GameContext(1, 2, True, 20, 20, usual={"goals": 3.0, "blocks": 14.0}, expected={"goals": 3.3, "blocks": 13.0})
    players = sorted(int(x) for x in two["player_id"].unique())
    assert len(players) == 12 and len(stored) < 20000                         # 12 jugadores y una referencia de pocos kB
    for pid in players:
        a, b = full.project(pid, ctx), small.project(pid, ctx)
        for stat in SE.STATS:
            same_projection(a[stat], b[stat])
    s = small.project(players[0])["sog"]
    assert s.publishable and s.model == f"{P.name}/" + ("conjunto-jugadas" if pbp else "conjunto-caja")
    assert "referencia de la liga guardada" in s.why and "2026-11-06" in s.why    # dice hasta qué partido llega
    assert "guardada" not in full.project(players[0])["sog"].why and small.league.as_of == cut.isoformat()


def test_two_teams_without_the_league_reference_use_the_simple_model_and_say_why(table):
    two = table[table["team_id"].isin([1, 2])]
    s = SE.SkaterEngine(two, P).project(int(two["player_id"].iloc[0]))["sog"]
    assert s.model == f"{P.name}/simple" and s.mean > 0
    assert "modelo simple" in s.why and "falta la referencia de la liga" in s.why and "2 equipos" in s.why
    assert "la media de cada posición sale solo de ellos" in s.why            # y avisa de que la referencia es floja
    crowded = table.assign(team_id=table["team_id"] % 2 + 1)                  # los 120 jugadores repartidos en solo dos equipos
    c = SE.SkaterEngine(crowded, P).project(5)["sog"]
    assert c.model == f"{P.name}/simple" and "2 equipos" in c.why              # aunque sobren jugadores: sin liga no hay conjunto


def test_the_league_reference_is_plain_data_that_survives_json(table):
    ref = SE.league_reference(table, P, as_of="2026-11-08")
    data = ref.to_dict()
    back = SE.LeagueReference.from_dict(json.loads(json.dumps(data, allow_nan=False)))     # JSON estricto: sin NaN
    assert back.to_dict() == data
    assert all(np.array_equal(back.priors[pos].cov, ref.priors[pos].cov) for pos in ("F", "D"))    # ni un decimal perdido
    assert (data["model"], data["as_of"], data["vector"]) == (P.name, "2026-11-08T00:00:00", "conjunto-jugadas")
    assert (data["teams"], data["games"], data["rows"], data["last_game"]) == (TEAMS, 19, 120 * 19, "2026-11-06T00:00:00")
    assert data["positions"]["F"]["players"] == 80 and data["positions"]["D"]["players"] == 40
    assert set(data["positions"]["F"]["rates"]) == set(SE.STATS) and len(data["positions"]["F"]["prior"]["mean"]) == 11
    with pytest.raises(ValueError, match="formato"):
        SE.LeagueReference.from_dict({**data, "format": 99})


def test_the_league_reference_is_not_built_from_a_table_that_does_not_cover_the_league(table):
    with pytest.raises(ValueError, match="equipos"):
        SE.league_reference(table[table["team_id"].isin([1, 2])], P)


def test_a_reference_that_does_not_fit_is_not_used_and_it_is_said(table):
    two = table[table["team_id"].isin([1, 2])]
    pid = int(two["player_id"].iloc[0])
    ref = SE.league_reference(table, P)
    other = SE.SkaterEngine(two, P, league=replace(ref, model="nhl-patinadores-v0")).project(pid)["sog"]
    assert other.model == f"{P.name}/simple" and "nhl-patinadores-v0" in other.why and "modelo simple" in other.why
    box_only = SE.SkaterEngine(two.drop(columns=PBP), P, league=ref).project(pid)["sog"]      # referencia con jugada a jugada, tabla sin él
    assert box_only.model == f"{P.name}/simple" and "faltan estadísticas" in box_only.why
    whole_league_rate = table.loc[table["pos"] == box_only.position, "sog"].sum() / table.loc[table["pos"] == box_only.position, "minutes"].sum()
    own = two[two["player_id"] == pid]
    k = P.simple_k["sog"]
    rate = (own["sog"].sum() + k * whole_league_rate) / (own["minutes"].sum() + k)
    assert box_only.mean == pytest.approx(rate * box_only.expected_minutes)      # la media de la posición sigue siendo la de la liga


# ----------------------------------------------------------------------------- entorno del partido

def team_games(n=20):
    """Cuatro equipos; el 2 recibe 4 goles por partido y a sus rivales les bloquean 18 tiros; los demás, 3 y 14."""
    rows = []
    for g in range(n):
        for home, away in ((1, 2), (3, 4)) if g % 2 == 0 else ((2, 3), (4, 1)):
            for team, opp, is_home in ((home, away, 1), (away, home, 0)):
                rows.append(dict(game_id=g * 10 + home, start_utc=pd.Timestamp("2026-10-01") + pd.Timedelta(days=2 * g),
                                 team_id=team, opp_id=opp, is_home=is_home, sog=30.0, hits=20.0, pp_opps=3.0,
                                 goals_final=4.0 if opp == 2 else 3.0,
                                 blocks=(18.0 if opp == 2 else 14.0) + (1.0 if is_home else -1.0)))
    return pd.DataFrame(rows)


def test_default_context_shrinks_the_rival_and_knows_the_venue():
    tg = team_games()
    c = SE.default_context(tg, 1, 2, True, P, rest_days=2, back_to_back=False)
    league_goals = tg["goals_final"].mean()
    against = tg.loc[tg["opp_id"] == 2, "goals_final"]                        # lo que le marcan al 2
    opp_factor = (against.sum() + P.opponent_k * league_goals) / (len(against) + P.opponent_k) / league_goals
    assert c.multiplier("goals") == pytest.approx(opp_factor) and opp_factor > 1.05
    league_blocks = tg["blocks"].mean()
    blocked = tg.loc[tg["opp_id"] == 2, "blocks"]                             # lo que le bloquean al 2
    opp_blocks = (blocked.sum() + P.opponent_k * league_blocks) / (len(blocked) + P.opponent_k) / league_blocks
    home_blocks = tg.loc[tg["is_home"] == 1, "blocks"].mean() / league_blocks
    assert c.multiplier("blocks") == pytest.approx(opp_blocks * home_blocks)
    assert c.multiplier("sog") == 1.0 and c.multiplier("hits") == 1.0         # medido: el rival no ayuda en tiros ni golpes
    assert c.usual["sog"] == pytest.approx(30.0) and c.expected["pp_chances"] == pytest.approx(3.0)
    assert (c.team_games, c.opponent_games, c.rest_days, c.back_to_back) == (20, 20, 2, False)
    away = SE.default_context(tg, 1, 2, False, P)
    assert away.multiplier("blocks") < c.multiplier("blocks")


def not_counted(tg):
    """Partidos que no cuentan, con números exagerados: 6 de pretemporada y 8 de la temporada anterior por equipo."""
    wild = dict(goals_final=9.0, blocks=40.0, sog=60.0)
    pre = team_games(6).assign(in_model=0, season_num=118, **wild)
    old = team_games(8).assign(in_model=1, season_num=117, **wild)
    pre["game_id"], old["game_id"] = pre["game_id"] + 7000, old["game_id"] + 9000
    pre["start_utc"], old["start_utc"] = pre["start_utc"] - pd.Timedelta(days=30), old["start_utc"] - pd.Timedelta(days=200)
    return pd.concat([old, pre, tg.assign(in_model=1, season_num=118)], ignore_index=True)


def test_default_context_leaves_out_preseason_and_older_seasons_by_itself():
    """Gold tal cual (con pretemporada y otra temporada) da el mismo entorno que quitándolas antes."""
    tg = team_games()
    as_it_is = SE.default_context(not_counted(tg), 1, 2, True, P)
    assert as_it_is == SE.default_context(tg.assign(in_model=1, season_num=118), 1, 2, True, P)
    assert as_it_is == SE.default_context(tg, 1, 2, True, P)                  # una tabla sin esas columnas se usa entera
    assert (as_it_is.team_games, as_it_is.opponent_games) == (20, 20) and as_it_is.usual["sog"] == pytest.approx(30.0)


def test_the_15_game_rule_counts_only_games_that_count_for_the_model(table):
    """14 partidos de temporada regular no dan probabilidad aunque haya 6 de pretemporada y 8 del año pasado guardados."""
    e = SE.SkaterEngine(table, P)
    short = SE.default_context(not_counted(team_games(14)), 1, 2, True, P)
    assert (short.team_games, short.opponent_games) == (14, 14)
    s = e.project(5, short)["sog"]
    assert not s.publishable and s.prob_over(2.5) is None and "equipo" in s.why
    enough = SE.default_context(not_counted(team_games(15)), 1, 2, True, P)
    assert enough.team_games == 15 and e.project(5, enough)["sog"].publishable


def test_context_without_history_changes_nothing():
    c = SE.default_context(team_games().iloc[:0], 1, 2, True, P)
    assert c.multiplier("goals") == 1.0 and c.team_games == 0
    assert SE.GameContext(1, 2, True, 20, 20, {"sog": 30.0}, {}).multiplier("sog") == 1.0


def test_team_engine_can_replace_what_is_expected_and_few_team_games_block_the_probability(table):
    e = SE.SkaterEngine(table, P)
    plain = e.project(5)
    ctx = SE.GameContext(1, 2, True, 20, 20, usual={"sog": 30.0, "goals": 3.0}, expected={"sog": 33.0, "goals": 3.0})
    moved = e.project(5, ctx)
    assert moved["sog"].mean == pytest.approx(1.1 * plain["sog"].mean) and moved["sog"].multiplier == pytest.approx(1.1)
    assert moved["points"].mean == pytest.approx(plain["points"].mean) and moved["blocks"].mean == pytest.approx(plain["blocks"].mean)
    young = e.project(5, replace(ctx, opponent_games=14))["sog"]
    assert not young.publishable and young.prob_over(2.5) is None and "equipo" in young.why


def test_a_whole_game_projects_both_rosters_each_with_the_context_of_its_own_team(table):
    """Lo que hará la app con un partido: una sola llamada, que no puede olvidar el entorno ni la regla de los 15."""
    e, tg = SE.SkaterEngine(table, P), team_games()
    game = SE.game_projections(e, tg, 1, 2)
    home, away = set(e.roster(1)), set(e.roster(2))
    assert set(game) == home | away and len(home) == len(away) == 6
    ctx = {1: SE.default_context(tg, 1, 2, True, P), 2: SE.default_context(tg, 2, 1, False, P)}
    for pid, by_stat in game.items():
        assert by_stat == e.project(pid, ctx[1 if pid in home else 2])        # cada uno con el entorno de SU equipo
    someone, rival = min(home), min(away)
    assert game[someone]["points"].multiplier == pytest.approx(ctx[1].multiplier("goals")) and ctx[1].multiplier("goals") > 1.05
    assert game[rival]["points"].multiplier == pytest.approx(ctx[2].multiplier("goals")) and ctx[2].multiplier("goals") < 1.0
    short = SE.game_projections(e, team_games(14), 1, 2)                      # equipos con 14 partidos: nadie lleva probabilidad
    assert set(short) == set(game) and not any(x.publishable for by_stat in short.values() for x in by_stat.values())
    own = {1: replace(ctx[1], expected={**ctx[1].expected, "sog": 1.2 * ctx[1].usual["sog"]}), 2: ctx[2]}
    moved = SE.game_projections(e, tg, 1, 2, contexts=own, stats=["sog"])     # el motor de equipos pone sus entornos
    assert set(moved[someone]) == {"sog"} and moved[someone]["sog"].mean == pytest.approx(1.2 * game[someone]["sog"].mean)
    assert moved[rival]["sog"].mean == pytest.approx(game[rival]["sog"].mean)


def test_a_skater_who_changed_sides_is_projected_once_with_his_last_team(table):
    old = player_rows(900, 3.0, 18.0, n=20, start="2026-10-11").assign(team_id=2, opp_id=1)       # 20 partidos con el equipo 2
    new = player_rows(900, 3.0, 18.0, n=3, start="2026-11-19")                                    # y los 3 últimos con el 1
    new["game_id"] += 500
    e, tg = SE.SkaterEngine(pd.concat([table, old, new], ignore_index=True), P), team_games()
    assert 900 in e.roster(1) and 900 in e.roster(2)                          # jugó hace poco con los dos
    with_the_one, with_the_two = SE.default_context(tg, 1, 2, True, P), SE.default_context(tg, 2, 1, False, P)
    assert with_the_one.multiplier("goals") != pytest.approx(with_the_two.multiplier("goals"))
    for home, away in ((1, 2), (2, 1)):                                       # sea local o visitante su equipo de ahora
        game = SE.game_projections(e, tg, home, away)
        assert game[900]["points"].multiplier == pytest.approx(SE.default_context(tg, 1, 2, home == 1, P).multiplier("goals"))
    assert SE.game_projections(e, tg, 1, 2)[900] == e.project(900, with_the_one)


def test_the_probability_comes_with_the_interval_that_the_interval_of_the_mean_gives(table):
    s = SE.SkaterEngine(table, P).project(5)["sog"]
    low, high = s.prob_interval(1.5)
    assert s.alpha > 0 and low < s.prob_over(1.5) < high
    assert (low, high) == pytest.approx(tuple(float(SE.prob_over(m, 1.5, s.alpha)) for m in s.mean_interval))
    young = SE.SkaterEngine(table[table["start_utc"] < pd.Timestamp("2026-10-11")], P).project(5)["sog"]     # 5 partidos
    assert young.mean > 0 and not young.publishable and young.prob_interval(1.5) is None


# ----------------------------------------------------------------------------- parámetros y dispersión

def test_params_come_from_the_toml_and_cover_every_market():
    assert P.name.startswith("nhl-patinadores") and (P.max_games, P.min_games) == (40, 15)
    assert set(P.components_box) < set(P.components_pbp) and P.rank == 2 and P.use_minutes and P.min_teams == 16
    assert set(SE.STATS) <= set(P.simple_k) and set(SE.STATS) <= set(P.lines) and set(SE.STATS) <= set(P.dispersion)
    assert all(set(v) == {"F", "D"} for v in P.dispersion.values())
    assert set(P.context) >= {"sog", "goals", "blocks", "hits"}


def test_markets_validated_for_display_are_listed_and_the_engine_still_computes_all_six(table):
    assert P.display == ("sog", "points", "assists") and P.held_back == ("blocks", "hits", "goals")
    e = SE.SkaterEngine(table, P)
    pr = e.project(5)
    assert set(pr) == set(SE.STATS) and all(x.mean > 0 and x.publishable for x in pr.values())    # los seis se calculan
    assert {stat for stat, x in pr.items() if x.display} == set(P.display)                         # y cada uno dice si se muestra
    f = e.frame([5, 4])
    assert len(f) == 12 and set(f.loc[f["display"], "stat"]) == set(P.display)


def test_a_market_list_that_does_not_cover_the_six_exactly_once_is_refused(tmp_path):
    text = (SE.CONFIG_DIR / "nhl_players.toml").read_text(encoding="utf-8")
    assert text.count("display = [") == 1
    twice = tmp_path / "twice.toml"
    twice.write_text(text.replace("display = [", 'display = [\n    "hits",'), encoding="utf-8")      # golpes en las dos listas
    with pytest.raises(ValueError, match="hits"):
        SE.load_params(twice)
    missing = tmp_path / "missing.toml"
    missing.write_text(text.replace('"assists",', ""), encoding="utf-8")                              # asistencias en ninguna
    with pytest.raises(ValueError, match="assists"):
        SE.load_params(missing)


def test_dispersion_is_fitted_with_the_whole_sample():
    rng = np.random.default_rng(5)
    mu = rng.uniform(0.5, 4.0, 6000)
    over = rng.negative_binomial(1 / 0.3, 1 / (1 + 0.3 * mu))
    assert SE.fit_dispersion(over, mu) == pytest.approx(0.3, abs=0.06)
    assert SE.fit_dispersion(rng.poisson(mu), mu) < 0.03
