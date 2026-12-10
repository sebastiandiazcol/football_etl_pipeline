# Océanos azules Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Real bookmaker odds (Rushbet/BetPlay), full line ladders in FT/1T/2T, value vs market, referee and league corrections, prediction tracking, decluttered UI and a richer AI export.

**Architecture:** New pure modules in `analysis/` (`odds`, `league`, `referee`, `value`, `tracking`) feed `pipeline.run_analysis`, which returns an extended `AnalysisResult`. `ui/` gets three new pages and loses two. Gold gets two additive tables.

**Tech Stack:** Python 3.12, Streamlit ≥ 1.49, pandas, numpy, scipy, plotly, SQLAlchemy/SQLite, requests, pytest. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-10-oceanos-azules-design.md` (read it first; section numbers below refer to it).

## Global Constraints

- Run tests with `.venv\Scripts\python -m pytest -q` (Git Bash: `.venv/Scripts/python -m pytest -q`). Baseline: 105 passed. Never leave the suite red.
- `analysis/` never imports Streamlit. No network in tests: inject fetchers, use fixtures in `tests/fixtures/`.
- UI text in Spanish; code identifiers in English. No numeric IDs on screen or in the dossier.
- Gold changes additive only, through `db/migrations.py` (bump `schema_version` only if a reprocess is needed; new empty tables do not need it).
- Probabilities in [0, 1] everywhere inside `analysis/`.
- Market key grammar (existing, extended): `<period>.<family>[.<line>].<side>`; period ∈ `ft|ht|2h|count|htft|player`. Lines formatted with `f"{line:g}"` (negative allowed: `ft.ah.-1.5.home`).
- Network calls: timeout 10 s, browser `User-Agent`, any failure returns an empty result, never raises.
- Commit after each task with only that task's files (`git add <paths>`; if `index.lock` exists wait and retry). Branch `oceanos-azules`. Never push.
- Streamlit API: `width="stretch"` (not `use_container_width`), as the existing code does.

## Review Focus

1. Bookmaker has the fixture under a very different name (e.g. "Inter" vs "Internazionale", women's/U20 side of the same club the same day) → must not auto-match the wrong event; user gets candidates. Test in Task 1.
2. An offer has a suspended outcome without `odds` → row dropped, de-vig not computed for that offer, no exception. Test in Task 1.
3. Team with fewer than 4 matches with 2nd-half stats, or a sample of 3 matches → 2T count markets absent, ladders still valid, nothing raises. Test in Task 2.
4. Odds exist for a line the model did not compute (ladder cut at 3%/97%) → value table simply has no row; model line present without odds → row with NaN odds, never flagged. Test in Task 4.
5. Re-analysing an already finished match, or a match with no `game_id` → nothing is logged in `prediction_log`; settling a match whose stats are missing gives `outcome = None` for count markets, not 0. Test in Task 4.

---

## File map

| File | Responsibility |
|---|---|
| `analysis/odds.py` (new) | fetch Kambi feeds, match event, parse offers → market keys, de-vig |
| `analysis/models.py` | lines, Asian/3-way handicap, 2H counts, ladders, "most X", prior parameter |
| `analysis/confidence.py` | rows for new markets, `only_ranked`, cross-league tier cap, referee/league factors applied |
| `analysis/parlays.py` | `parse_key`/`leg_mask` for `ah`, `h3w` |
| `config/leagues.py` (new) | league table: keywords → home/away goals, strength |
| `analysis/league.py` (new) | league prior, dominant league, cross-league factor |
| `analysis/referee.py` (new) | referee profile from Gold, factor |
| `analysis/value.py` (new) | model vs odds: EV, flags, niche |
| `analysis/tracking.py` (new) | prediction log, odds snapshots, settle, calibration |
| `db/models/gold_models.py`, `db/migrations.py` | `prediction_log`, `odds_snapshot` |
| `analysis/pipeline.py`, `analysis/extras.py` (new) | orchestration; h2h, splits, absence impact |
| `app.py` | sidebar settings, odds cache, tabs |
| `ui/page_value.py`, `ui/page_ladders.py`, `ui/page_history.py` (new) | new tabs |
| `ui/page_markets.py`, `ui/page_props.py` | removed (content moves to `page_ladders.py`) |
| `ui/charts.py`, `ui/page_overview.py`, `ui/page_form.py`, `ui/page_context.py` | anti-overlap rules, blue-ocean block |
| `analysis/dossier.py`, `ui/page_export.py` | new sections, compact/full |

Execution order: Tasks 1 and 2 in parallel → Tasks 3 and 4 in parallel → 5 → 6 → 7.

---

### Task 1: Odds module

**Files:** Create `analysis/odds.py`, `tests/test_odds.py`. Fixtures exist: `tests/fixtures/kambi_listview_rsico.json`, `tests/fixtures/kambi_event_1028946550.json` (inspect them first: `criterion.englishLabel`, `betOfferType.englishName`, `criterion.lifetime`, outcome `type/odds/line/participant/status`).

**Interfaces (produces):**

```python
HOUSES = {"rsico": "Rushbet", "betplay": "BetPlay"}
ODDS_COLUMNS = ["house", "market_key", "line", "odd", "implied", "fair_market", "overround",
                "offer_id", "criterion", "mapped", "approx", "status"]

@dataclass
class OddsResult:
    status: str                     # "ok" | "sin_partido" | "sin_respuesta"
    event_id: Optional[int]
    event_name: Optional[str]
    match_score: float
    candidates: list                # [{"event_id", "name", "start", "score"}], max 8, same calendar day (UTC±12h window)
    odds: pd.DataFrame              # ODDS_COLUMNS; empty when status != "ok"
    fetched_at: Optional[datetime]

def normalize_team(name: str) -> str
def match_event(events: list, home: str, away: str, start_utc: datetime) -> tuple[Optional[dict], float, list]
def parse_offers(offers: list, home_kambi: str, away_kambi: str, house: str,
                 player_names: Optional[list[str]] = None) -> pd.DataFrame
def devig(df: pd.DataFrame) -> pd.DataFrame          # fills implied, fair_market, overround per (house, offer_id)
def fetch_event_list(op: str, timeout: float = 10.0) -> list
def fetch_event_offers(op: str, event_id: int, timeout: float = 10.0) -> list
def get_odds(home: str, away: str, start_utc: Optional[datetime], ops=("rsico", "betplay"),
             event_id: Optional[int] = None, player_names: Optional[list[str]] = None,
             list_fetcher=fetch_event_list, offers_fetcher=fetch_event_offers) -> OddsResult
```

Rules (spec 7.1): match thresholds average ≥ 0.72, each team ≥ 0.55, kickoff within ±3 h; events with `state != "NOT_STARTED"` are skipped; when `start_utc` is None only name similarity ≥ 0.85 average auto-matches. `listView` items are `{"event": {...}, "betOffers": [...]}`; `betoffer/event` response is `{"betOffers": [...], "events": [...]}`. `odd = odds/1000`, `line = line/1000`. Rows with status ≠ `OPEN` or missing `odds` are dropped before de-vig; an offer missing any outcome after that gets `fair_market = NaN`.

Market key mapping (lifetime `FULL_TIME` → `ft`, first half → `ht`, second half → `2h`; determine the exact `lifetime`/label values from the fixture):

| House market | Key |
|---|---|
| Full Time / Half Time / 2nd Half result | `<p>.1x2.1|X|2` |
| Double Chance | `<p>.dc.1X|12|X2` |
| Draw No Bet | `<p>.dnb.1|2` |
| Both Teams To Score | `<p>.btts.yes|no` |
| Total Goals | `<p>.ou.<line>.over|under` |
| Total Goals by {home}/{away} | `<p>.home_totals|away_totals.<line>.over|under` |
| Asian Handicap (line from the home outcome; skip lines not multiple of 0.5) | `<p>.ah.<line>.home|away` |
| 3-Way Handicap (goals) | `ft.h3w.<line>.1|X|2` |
| Half Time/Full Time | `htft.ht_ft.<1|X|2>/<1|X|2>` |
| Goal in both halves | `htft.goal_both_halves.yes` |
| {team} to win to nil | `ft.win_to_nil.home|away` |
| Total Corners (and by team, halves) | `count.corners_<total|home|away>[_ht|_2h].<line>.over|under` |
| Most Corners (halves) | `count.corners_1x2[_ht|_2h].1|X|2` |
| Total Cards (and by team) — `approx=True` | `count.cards_<scope>.<line>.over|under` |
| Most Cards — `approx=True` | `count.cards_1x2[_ht|_2h].1|X|2` |
| Red card in match | `count.red_card.yes|no` |
| Total Shots (by team) | `count.shots_<scope>.<line>.over|under` |
| Total Shots on Target (by team), Most Shots on Target | `count.sot_<scope>...`, `count.sot_1x2.1|X|2` |
| Total Fouls Committed (by team) | `count.fouls_<scope>.<line>.over|under` |
| Player: To Score / shots on target / shots / fouls committed / to be carded | `player.<goal|sot|shots|fouls|card>.<normalized name>.<n>` where n = minimum count (line 0.5 → 1); only when the participant fuzzy-matches (≥ 0.85) a name in `player_names` |

Anything else, interval markets ("0:00-14:59"), and ambiguous labels: `mapped=False`, `market_key=None`, `criterion` = Spanish label (+ outcome label and line).

- [ ] **Step 1: tests** in `tests/test_odds.py` (load fixtures with `json.load`):
  - `test_parse_real_event_core_markets`: parse the event fixture with home `"Bayer Leverkusen"`, away `"Beşiktaş"`; keys `ft.1x2.1`, `ft.1x2.X`, `ft.1x2.2`, `ft.btts.yes`, at least 5 distinct `ft.ou.*.over`, `ht.ou.*`, `2h.ou.*`, `ft.home_totals.*`, `ft.ah.*`, `ft.h3w.*`, `count.corners_total.*`, `count.corners_home.*`, `count.corners_total_ht.*`, `count.cards_total.4.5.over` with `odd == 2.15` and `approx`, `count.fouls_total.*`, `count.sot_total.*`, `count.shots_total.*`, `count.red_card.yes` all present; every mapped odd > 1.0.
  - `test_unmapped_kept`: at least one row `mapped == False` with non-empty `criterion`; no interval market is mapped.
  - `test_devig_sums_to_one`: for every complete two/three-way offer, `fair_market` sums to 1 ± 1e-9 and `overround > 0`.
  - `test_suspended_outcome_dropped`: the fixture's suspended "Total de goles de Bayer Leverkusen 5.5 under" produces no row and the surviving over row has `fair_market` NaN.
  - `test_match_event_accents_and_suffixes`: list fixture; `("Bayer 04 Leverkusen", "Besiktas JK", 2026-12-10T20:00Z)` matches event 1028946550; `("AC Milan", "Sunderland AFC", same)` matches 1028946547.
  - `test_match_rejects_other_day_and_low_similarity`: same names with start 2026-12-12 → `None` with candidates `[]`; `("Real Madrid", "Getafe", 2026-12-10T20:00Z)` → `None`, candidates non-empty.
  - `test_match_does_not_pick_lookalike`: synthetic events `"Barcelona (F) - Madrid CFF"` and `"Barcelona U19 - Madrid U19"` same kickoff; query `("Barcelona", "Real Madrid")` → `None`.
  - `test_get_odds_network_failure`: fetchers returning `[]` → `status == "sin_respuesta"`, empty odds; a fetcher that raises is also swallowed.
  - `test_get_odds_ok_two_houses`: injected fetchers serving the fixtures → `status == "ok"`, `set(odds.house) == {"Rushbet", "BetPlay"}`.
- [ ] **Step 2:** run, see them fail. **Step 3:** implement. **Step 4:** full suite green. **Step 5:** commit `feat(odds): Rushbet/BetPlay odds via public Kambi feed`.

---

### Task 2: Expanded markets

**Files:** Modify `analysis/models.py`, `analysis/confidence.py`, `analysis/parlays.py`; tests in `tests/test_models_goals.py`, `tests/test_models_counts.py`, `tests/test_confidence.py`, `tests/test_parlays.py` (add; adjust existing assertions that hard-code old line sets or `MAX_GOALS = 8`).

**Interfaces (produces):**

```python
# models.py
MAX_GOALS = 10
GOAL_LINES = {"ft": (0.5, 1.5, 2.5, 3.5, 4.5, 5.5), "ht": (0.5, 1.5, 2.5, 3.5), "2h": (0.5, 1.5, 2.5, 3.5)}
TEAM_LINES = {"ft": (0.5, 1.5, 2.5, 3.5), "ht": (0.5, 1.5, 2.5), "2h": (0.5, 1.5, 2.5)}
AH_LINES = tuple(x / 2 for x in range(-7, 8))        # -3.5 … +3.5, home perspective
H3W_LINES = (-3, -2, -1, 1, 2, 3)
def goal_markets_from_matrix(mat, lines=..., team_lines=..., period="ft") -> dict
    # adds "ah": {line: {"home": p, "away": p, "push": p}}, "h3w": {line: {"1": p, "X": p, "2": p}} (h3w only ft)
def ladder_lines(pmf: np.ndarray, mean: float, lo=0.03, hi=0.97, max_lines=14) -> list[float]
    # all .5 lines with lo <= P(over) <= hi, always containing main_lines(mean); if more than max_lines keep the ones nearest the mean
def count_markets(home_df, away_df, w_home_counts, w_away_counts, period="ft", lines_override=None,
                  mean_factors: Optional[dict] = None) -> dict
    # period ∈ ft|ht|2h; each family dict gains "most": {"1": p, "X": p, "2": p}
    # mean_factors = {"cards": 1.08, "fouls": 0.97}: multiplies both teams' means (variance scaled by factor²)
```

AH semantics: home covers when `H + line > A`; half line → `home + away = 1`, `push = 0`; whole line → `push = P(H + line == A)`, `home = P(H+line > A) / (1 − push)`. `ah` line 0 equals `dnb`. `h3w` line L: "1" = `H + L > A`, "X" = `H + L == A`, "2" otherwise.

`confidence.py`: rows for `ah` (family `handicap`, label `"{home} hándicap {line:+g}"` / `"{away} hándicap {-line:+g}"`, extra column `push`), `h3w` (family `handicap`), counts for `2h` (suffix `_2h`, period label `2T`), `count.<fam>_1x2[_ht|_2h].<1|X|2>` (labels `"Más córners: {home}"`, `"Más córners: empate"`…). `PERIOD_LABEL`/`PERIOD_PREFIX` unchanged. `RANKED_FAMILIES` adds `"handicap"`. `is_ranked`: every `ou`, team total, `ah` half line, 1x2/dc/dnb/btts in all three periods, every count over/under in all periods, `*_1x2`; not ranked: `h3w`, whole-line `ah`, clean sheet, win to nil, htft, red card. `compute_all_markets(..., only_ranked: bool = False, mean_factors: Optional[dict] = None, priors: Optional[dict] = None, lam_factors: tuple[float, float] = (1.0, 1.0))`: `only_ranked` skips variants, empirical, htft and non-ranked rows (used by `bootstrap_markets`); `priors` and `lam_factors` are consumed in Task 3 (accept and pass through to `m.estimate_lambdas`/multiply final lambdas; default behaviour unchanged). `count_lines_from_aux` covers `2h`. `aux["counts"]` gains key `"2h"`.

`parlays.py`: `LINE_FAMILIES` adds `ah`, `h3w` parsing (`parse_key("ft.ah.-1.5.home") == {"period": "ft", "family": "ah", "line": -1.5, "side": "home"}`); `leg_mask` supports `ah` (whole line: mask of strict cover; `joint_probability` marks it not exact) and `h3w`.

- [ ] **Step 1: tests**
  - `test_goal_lines_full_range`: all of 0.5…5.5 in `mk["ou"]` for ft; over+under == 1; monotone decreasing over.
  - `test_ah_half_lines_sum_to_one`, `test_ah_zero_equals_dnb`, `test_ah_minus_half_equals_home_win` (`ah[-0.5]["home"] == 1x2["1"]`), `test_ah_whole_line_push` (push > 0, home+away == 1).
  - `test_h3w_sums_to_one`; `h3w[-1]["X"] == P(H − A == 1)`.
  - `test_matrix_tail`: with λ = (3.0, 2.5) the 11×11 matrix sums to 1 and P(total > 5.5) within 0.01 of the Poisson(5.5) tail.
  - `test_ladder_lines`: Poisson mean 10 → lines strictly increasing, all `.5`, contains the three `main_lines`, P(over) within [0.03, 0.97], length ≤ 14; mean 0.3 → at least `[0.5]`.
  - `test_counts_second_half_requires_four_rows`: synthetic frames with `_2h` columns and `stats_missing_2h`; 3 valid rows → `count_markets(..., "2h") == {}`; 6 valid rows → corners present.
  - `test_most_x_sums_to_one`; `test_mean_factors_scale_cards_only`.
  - `test_small_sample_three_matches_does_not_raise`: `compute_all_markets` on 3-row frames returns rows, no 2T counts.
  - `test_is_ranked_new_families`; `test_parse_key_negative_line`; `test_leg_mask_ah_half_line_matches_market`.
  - `test_bootstrap_time_budget`: on the existing 10-match synthetic fixture used in `tests/test_confidence.py`, `bootstrap_markets(B=100)` finishes under 8 s (measure the pre-change time for B=100 first; if it was above 5 s, set the bound to 1.5× that and note it in the test docstring).
  - Every `market_key` produced is unique within `variant == "mezcla"`.
- [ ] **Step 2–4:** fail → implement → full suite green (update old tests whose expectations legitimately changed; do not delete coverage).
- [ ] **Step 5:** commit `feat(markets): full line ladders, handicaps, second-half counts`.

---

### Task 3: League priors, cross-league correction, referee factor

**Files:** Create `config/leagues.py`, `analysis/league.py`, `analysis/referee.py`, `tests/test_league.py`, `tests/test_referee.py`. Modify `analysis/models.py` (`estimate_lambdas(..., priors: Optional[tuple[float, float]] = None)`), `analysis/confidence.py` (use `priors`, `lam_factors`; `MarketSettings` gains `priors: Optional[dict] = None`, `lam_factors: tuple = (1.0, 1.0)`, `mean_factors: Optional[dict] = None`, `tier_cap: Optional[str] = None`; `attach_confidence(..., tier_cap=None, capped_families=("resultado","goles","equipo","mitades","handicap"))` downgrades `Alta` → `Media` for those families when `tier_cap == "Media"`).

**Interfaces (produces):**

```python
# config/leagues.py
LEAGUES: list[dict]   # {"keywords": ("laliga", "la liga"), "country": "espana", "home": 1.50, "away": 1.15, "strength": 0.95}
DEFAULT_PRIOR = (1.40, 1.15)
# ≈ 40 entries: top-5 Europe, Portugal, Netherlands, Belgium, Turkey, Scotland, Championship, Argentina, Brazil A/B,
# Colombia (Liga BetPlay, Torneo BetPlay), Mexico, MLS, Chile, Ecuador, Peru, Uruguay, Paraguay, Saudi, Japan,
# Champions/Europa/Conference, Libertadores/Sudamericana, etc. Match on normalized full competition name
# ("España, LaLiga") so "Primera División" is disambiguated by country.

# analysis/league.py
def league_entry(competition_name: Optional[str]) -> Optional[dict]
def gold_league_means(competition_name: str, min_matches: int = 40) -> Optional[dict]   # {"home","away","n"} from fact_team_match is_home=1 rows
def league_prior(competition_name: Optional[str], use_gold: bool = True) -> dict        # {"home","away","source": "base propia"|"tabla"|"por defecto","n"}
def period_priors(prior: dict) -> dict     # {"ft": (h, a), "ht": (0.44h, 0.44a), "2h": (0.56h, 0.56a)}
def dominant_league(sample: pd.DataFrame, w: pd.Series) -> Optional[str]                # tier-1 competition_name with most weight; None if no tier-1 rows
def cross_league(home_league: Optional[str], away_league: Optional[str]) -> dict
    # {"differs": bool, "factor_home": float, "factor_away": float, "applied": bool, "strength_home", "strength_away", "note": str}
    # rel = s_home / s_away; factor_home = clip(rel**0.5, 0.80, 1.25); factor_away = clip(rel**-0.5, 0.80, 1.25)

# analysis/referee.py
REF_DEFAULTS = {"cards_pg": 4.2, "fouls_pg": 24.0, "reds_pg": 0.17}
def referee_profile(name: Optional[str]) -> Optional[dict]          # {"name","matches","cards_pg","fouls_pg","reds_pg"} per match (both teams summed) from all Gold
def reference_means(competition_name: Optional[str], min_matches: int = 40) -> dict   # {"cards_pg","fouls_pg","reds_pg","source"}
def referee_factors(profile: Optional[dict], reference: dict, manual_cards_pg: Optional[float] = None, k: float = 8.0) -> dict
    # {"cards": f, "fouls": f, "reds": f, "source": "historial"|"manual"|"sin datos", "n": int}; each f clipped to [0.75, 1.35]; no profile → 1.0
    # manual: cards from manual value with n = 20; fouls/reds stay 1.0 unless profile exists
```

Gold queries use `engine_gold` with bound parameters (follow `analysis/loaders.py`); tests build a temporary Gold the way `tests/conftest.py` / `tests/test_loaders.py` already do.

- [ ] **Step 1: tests**
  - `test_league_entry_disambiguates_by_country` ("España, LaLiga" vs "Argentina, Primera División" vs "Chile, Primera División").
  - `test_league_prior_sources`: Gold with 40 home rows of one competition → `source == "base propia"` and means equal the data; 39 rows → table; unknown name → `DEFAULT_PRIOR`, `"por defecto"`.
  - `test_period_priors_proportions`.
  - `test_cross_league_symmetric_and_clipped`: same league → factors 1.0, `differs False`; strengths 1.0 vs 0.6 → `factor_home == 1.25` (clipped), `factor_away == 0.80`; product within clip symmetric for 0.95 vs 0.85; unknown league → `applied False`, `differs True`.
  - `test_dominant_league_ignores_cups`.
  - `test_estimate_lambdas_uses_given_prior`: empty-weight sample returns the passed prior.
  - `test_lam_factors_scale_ft_and_halves`: `compute_all_markets` with `lam_factors=(1.2, 0.9)` → FT λ scaled, and λ_1T + λ_2T == λ_FT still holds.
  - `test_tier_cap_downgrades_goal_families_only`.
  - `test_referee_factor_no_history_is_one`, `test_referee_factor_shrinks_and_clips` (profile cards 8.0 over n=2 vs ref 4.2 → `(2*8+8*4.2)/10/4.2`; n=200 → 1.35), `test_manual_referee_takes_priority`.
  - `test_referee_profile_sums_both_teams` on a temp Gold with one referee and two matches.
- [ ] **Step 2–4:** fail → implement → suite green. **Step 5:** commit `feat(model): league priors, cross-league correction, referee factor`.

---

### Task 4: Value and tracking

**Files:** Create `analysis/value.py`, `analysis/tracking.py`, `tests/test_value.py`, `tests/test_tracking.py`. Modify `db/models/gold_models.py` (+ `PredictionLog`, `OddsSnapshot`), `db/migrations.py` if needed, `tests/test_migrations.py`.

**Interfaces (consumes):** `markets` DataFrame as produced by `conf.attach_confidence` (`market_key, family, period, label, prob, p05, p95, tier, variant, ranked`); odds DataFrame with `ODDS_COLUMNS` from Task 1.

**Interfaces (produces):**

```python
# analysis/value.py
NICHE_FAMILIES = {"corners", "tarjetas", "faltas", "tiros", "mitades", "equipo", "handicap", "jugadores"}
VALUE_COLUMNS = ["market_key", "label", "family", "period", "prob", "p05", "p95", "tier", "odd", "house",
                 "odd_rushbet", "odd_betplay", "implied", "fair_market", "overround", "edge", "ev", "ev_low",
                 "prob_blend", "ev_blend", "kelly_quarter", "approx", "niche", "flag"]
FLAGS = ("Valor firme", "Valor posible", "Revisar", "Sin valor")
def value_table(markets: pd.DataFrame, odds: Optional[pd.DataFrame]) -> pd.DataFrame   # one row per market_key with a mapped odd; best odd across houses
def blue_oceans(value: pd.DataFrame, top: int = 10) -> pd.DataFrame                    # niche & flag in (firme, posible), sorted by ev_low desc (NaN last)
def unmapped_offers(odds: Optional[pd.DataFrame]) -> pd.DataFrame                      # house, criterion, odd

# analysis/tracking.py
def log_predictions(match_id: Optional[int], fixture_date, home_name: str, away_name: str,
                    markets: pd.DataFrame, value: pd.DataFrame, is_scheduled: bool) -> int   # rows written; 0 if not scheduled or no match_id
def log_odds_snapshot(match_id: Optional[int], odds: Optional[pd.DataFrame]) -> int
def odds_movement(match_id: int) -> pd.DataFrame                # market_key, house, first_odd, last_odd, change_pct
def outcome(market_key: str, home_row: pd.Series) -> Optional[int]
def settle_pending() -> int                                     # settles log rows whose match_id has a home row in fact_team_match
def load_log() -> pd.DataFrame
def import_log(df: pd.DataFrame) -> int
def calibration(log: pd.DataFrame, bins: int = 5) -> dict
    # {"n": int, "brier": float|None, "log_loss": float|None, "bins": DataFrame[bin_low, bin_high, n, expected, observed],
    #  "by_family": DataFrame[family, n, hit_rate, avg_prob, roi], "by_flag": DataFrame[flag, n, hit_rate, roi]}
```

Flag rules (spec 7.4), evaluated in this order: no odd → not in table; `abs(prob − fair_market) > 0.15` (when `fair_market` finite) → `Revisar`; `ev_low > 0` and tier ≠ Baja and not approx → `Valor firme`; `ev_blend > 0.02` and tier ≠ Baja → `Valor posible` (when `fair_market` is NaN, `prob_blend = (prob + implied)/2`); else `Sin valor`. `kelly_quarter = max(0, (b·p − (1 − p))/b)/4` with `p = prob_blend`, `b = odd − 1`. `family` for `player.*` keys = `"jugadores"`; player rows only join if `markets` contains that key (Task 5 adds them).

`outcome` (home_row = the home team's `fact_team_match` row; read exact column names from `db/models/gold_models.py`): goals families from `goals[_ht|_2h]_for/against`; `ah` whole-line push → None; counts from `<base>[_ht|_2h]_for/against` and None when the matching `stats_missing[_ht|_2h] == 1` or value is NaN; `count.red_card` from red-card columns; `htft.*`; unknown family or `player.*` → None. ROI = mean of `outcome·odd − 1` over settled rows with an odd.

- [ ] **Step 1: tests**
  - `test_value_flags`: constructed rows — (prob .60, p05 .55, odd 2.00, fair .48, Media) → `Valor firme`, ev .20, ev_low .10; (prob .60, p05 .45, odd 1.80, fair .53, Media) → `Valor posible`; (prob .70, fair .50) → `Revisar`; tier Baja with positive ev_low → `Sin valor`; approx with ev_low > 0 → `Valor posible`.
  - `test_best_odd_across_houses` (keeps both house odds and names the best).
  - `test_odds_without_model_row_ignored_and_model_without_odds_absent`.
  - `test_blue_oceans_only_niche`; `test_unmapped_offers`.
  - `test_outcome_each_family`: home row goals 2-1 (ht 1-0), corners 6/3, cards 2/3: `ft.1x2.1`→1, `ft.ou.2.5.over`→1, `ft.ou.3.5.over`→0, `ft.btts.yes`→1, `ht.1x2.1`→1, `2h.ou.0.5.over`→1, `ft.ah.-1.home`→None, `ft.ah.-0.5.home`→1, `ft.ah.-1.5.home`→0, `ft.h3w.-1.X`→1, `count.corners_total.8.5.over`→1, `count.corners_1x2.1`→1, `count.cards_home.2.5.under`→1, `htft.ht_ft.1/1`→1.
  - `test_outcome_missing_stats_is_none`.
  - `test_log_only_scheduled_with_match_id`, `test_relog_replaces`, `test_settle_pending_sets_outcome`, `test_odds_movement`.
  - `test_calibration_synthetic`: 100 rows prob 0.7 with 70 hits → observed 0.7 in that bin, brier 0.21.
  - `test_import_export_roundtrip`.
  - migrations: both tables exist after `ensure_schema()` on an old Gold.
- [ ] **Step 2–4:** fail → implement → suite green. **Step 5:** commit `feat(value): model vs market value flags, prediction log and calibration`.

---

### Task 5: Pipeline and app wiring

**Files:** Create `analysis/extras.py`, `tests/test_extras.py`. Modify `analysis/pipeline.py`, `analysis/players.py` (expose player prop probabilities as market rows), `app.py`, `tests/test_pipeline.py`, `tests/_apptest_state.py` (if it builds results).

**Interfaces (produces):**

```python
# analysis/extras.py
def head_to_head(home_id: int, away_id: int, before_date=None) -> pd.DataFrame      # Fecha, Competición, Local, Marcador, Visitante, córners, tarjetas (names, no ids)
def splits(sample: pd.DataFrame, w: pd.Series) -> pd.DataFrame                     # rows Local/Visitante/Total × goals for/against, xG, corners, cards; plus 1T/2T goal shares
def absence_impact(players_raw: pd.DataFrame, unavailable_ids: set, team_id: int) -> dict   # {"players": [...names], "goals_share", "xg_share", "minutes_share"}
def xg_performance(sample: pd.DataFrame) -> dict                                   # {"goals", "xg", "diff", "note"}

# pipeline.py
AnalysisSettings += use_league_prior: bool = True, adjust_cross_league: bool = True, adjust_referee: bool = True,
                    manual_referee: Optional[str] = None, manual_referee_cards: Optional[float] = None,
                    fetch_odds: bool = True, odds_event_id: Optional[int] = None, log_prediction: bool = True
AnalysisResult += odds: Optional[OddsResult], value: pd.DataFrame, blue_oceans: pd.DataFrame, league: dict,
                  referee: dict, h2h: pd.DataFrame, splits: dict, absence_impact: dict, xg_performance: dict,
                  odds_movement: pd.DataFrame, competition_name: Optional[str], is_scheduled: bool
run_analysis(..., odds_fetcher: Optional[Callable[..., OddsResult]] = None, competition_name: Optional[str] = None,
             is_scheduled: bool = False, match_id: Optional[int] = None)
```

`league = {"prior": league_prior(...), "home_league", "away_league", "cross": cross_league(...)}`; `referee = {"name", "profile", "reference", "factors"}`. Order inside `run_analysis`: samples → weights → strength → league/referee → markets (`MarketSettings` with `priors`, `lam_factors`, `mean_factors={"cards": f, "fouls": f}`, `tier_cap`) → red-card probability × `factors["reds"]` (clip to [0.02, 0.6]) → bootstrap → player rows appended to `markets` (`player.<kind>.<normalized name>.<n>`, family `jugadores`, period `FT`, `ranked False`, tier from appearances: ≥ 8 Media else Baja; normalize with `odds.normalize_team`-style helper shared from `analysis/odds.py`) → odds (`odds_fetcher or odds.get_odds`, wrapped in try/except → None) → `value_table`, `blue_oceans` → `tracking.log_predictions` + `log_odds_snapshot` when `log_prediction` and `is_scheduled` and `match_id`. New warnings: cross-league (applied / not applied), league prior source when `por defecto`, referee factor applied with value, odds status when not ok, approx note for cards.

`app.py`: sidebar toggles "Usar promedio de la liga", "Corregir ligas distintas", "Ajustar por árbitro", text input "Árbitro (manual)" + number "Tarjetas por partido del árbitro", toggle "Buscar cuotas (Rushbet / BetPlay)", button "Actualizar cuotas"; `@st.cache_data(ttl=300)` wrapper around `odds.get_odds` keyed by names/start/event_id; when `result.odds.status == "sin_partido"` and candidates exist, the Cuotas tab (Task 6) offers a selectbox that sets `st.session_state["odds_event_id"]` and reruns. Pass `match_id`, `competition_name`, `is_scheduled` from the selected fixture.

- [ ] **Step 1: tests**
  - `test_run_analysis_with_injected_odds`: existing pipeline fixture + `odds_fetcher` returning an `OddsResult` built from two hand-made rows → `result.value` non-empty with `VALUE_COLUMNS`, `result.odds.status == "ok"`.
  - `test_run_analysis_odds_failure_is_silent`: fetcher raises → `result.odds is None`, `result.value` empty with columns, warning present.
  - `test_cross_league_warning_and_cap`: samples from two different tier-1 competitions → warning text contains "ligas distintas", no goal-family row with tier `Alta`.
  - `test_referee_factor_changes_card_means`: Gold with a strict referee history → `aux["counts"]["ft"]["cards"]["total"]["mean"]` higher than with `adjust_referee=False`.
  - `test_player_rows_in_markets`.
  - `test_no_log_for_finished_match`.
  - extras: `test_head_to_head_names_only`, `test_splits_home_away`, `test_absence_impact_shares`, `test_xg_performance`.
  - Existing AppTest suite still passes (new result fields present in any hand-built result used by tests).
- [ ] **Step 2–4:** fail → implement → suite green + `.venv/Scripts/python tests/smoke_streamlit.py`. **Step 5:** commit `feat(pipeline): odds, value, league and referee wired into the analysis`.

---

### Task 6: Interface

**Files:** Create `ui/page_value.py`, `ui/page_ladders.py`, `ui/page_history.py`. Delete `ui/page_markets.py`, `ui/page_props.py` (move `market_table` helpers as needed). Modify `ui/charts.py`, `ui/components.py`, `ui/page_overview.py`, `ui/page_form.py`, `ui/page_context.py`, `app.py` (tabs), `tests/test_pages_apptest.py`, `tests/test_charts.py`, `tests/screenshots.py`.

**Interfaces (produces):** `render_value(result)`, `render_ladders(result)`, `render_history()`; charts `fig_ladder(rows, market_points, mode)`, `fig_model_vs_market(value, mode)`, `fig_calibration(bins, mode)`, `fig_timeline` rebuilt as two stacked panels (`make_subplots(rows=2, shared_xaxes=True)`).

Tabs, in order: `["Resumen", "Cuotas y valor", "Mercados", "Jugadores", "Rendimiento", "Contexto", "Combinadas", "Historial", "Exportar"]`. Content per spec 7.7. `page_ladders`: `st.segmented_control` for family (Resultado, Goles, Hándicap, Mitades, Córners, Tiros a puerta, Remates, Faltas, Tarjetas) and period (Completo, 1T, 2T; hide periods without data); Resultado shows 1X2/DC/DNB table + score matrix + agreement expander; Mitades shows HT/FT + both-halves; line families show `fig_ladder` + one table (Línea, Más de, Intervalo 90%, Cuota justa, Cuota casa, Casa, Ventaja, Nivel) with scope selector (Total, local, visitante). Context page shows referee profile/factor, league prior/source, cross-league note, H2H, splits, absence impact.

Anti-overlap rules (spec 7.7) are acceptance criteria: one y-axis per panel, ≤ 3 series, legend below with computed bottom margin, x labels truncated (≤ 14 chars) and rotated −35° when > 8 ticks, explicit heights, no in-plot annotations, two columns only when each chart ≥ 480 px wide (otherwise stack).

- [ ] **Step 1: tests** — `tests/test_charts.py`: each new figure builds with empty and populated input; `fig_timeline` has 2 rows and ≤ 3 traces per row; `fig_ladder` y in [0, 1]. `tests/test_pages_apptest.py`: all nine tabs render without exception for (a) result with odds, (b) result without odds (`odds=None`), (c) `sin_partido` with candidates; history tab renders with empty log.
- [ ] **Step 2–3:** fail → implement.
- [ ] **Step 4:** suite green; run `tests/screenshots.py` (extend to widths 1440 and 1024, light and dark, all nine tabs, output `tests/_shots/oceanos/`), open every PNG and fix any overlapping/clipped text or chart; repeat until clean. Report which screenshots were inspected.
- [ ] **Step 5:** commit `feat(ui): value tab, unified market ladders, history, decluttered charts`.

---

### Task 7: AI package, docs, delivery

**Files:** Modify `analysis/dossier.py`, `ui/page_export.py`, `tests/test_dossier.py`, `README.md`, `DATA_DICTIONARY.md`.

**Interfaces:** `build_markdown(result, include_json=False, size="completo")` with `size ∈ {"completo", "compacto"}`; `build_json`, `build_zip` extended (`cuotas.csv`, `valor.csv`, `historial.csv`).

New/extended sections (spec 7.8), each present with a "sin datos" line when empty: Cuotas y valor; Océanos azules; Otras cuotas de la casa (completo only, max 150 rows); Escaleras por familia y período (completo only); Árbitro; Liga y corrección entre ligas; H2H; Splits local/visitante y por mitad; Impacto de bajas; Rendimiento vs xG; Movimiento de cuota; Calibración histórica del modelo. Últimos partidos table gains 1T/2T goals and corners columns. Prompt sugerido rewritten per spec 7.8. Export page: radio Completo/Compacto, size caption, remove the sentence "Esta app no obtiene cuotas"; keep the manual calculator.

- [ ] **Step 1: tests** — new section titles present with and without odds; compacto lacks "Escaleras" and "Otras cuotas"; no numeric-ID pattern (reuse the existing ID test); JSON has keys `odds`, `value`, `blue_oceans`, `league`, `referee`, `h2h`, `splits`, `absence_impact`, `calibration`; ZIP contains the three new CSVs; completo ≤ 60k tokens by `package_stats` on the test fixture.
- [ ] **Step 2–4:** fail → implement → suite green + smoke.
- [ ] **Step 5:** update README (odds source and its limits, new tabs, methodology additions, personal-use note) and DATA_DICTIONARY (two tables); commit `feat(export): AI package with odds, value, league, referee and calibration; docs`.
- [ ] **Step 6:** build `../../football_etl_pipeline-oceanos-azules.zip` from the tracked files (`git archive --format=zip -o ../../football_etl_pipeline-oceanos-azules.zip HEAD`).
