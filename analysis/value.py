# analysis/value.py
"""Valor del modelo frente al mercado: une probabilidades (variante mezcla) con cuotas reales.

Reglas de etiqueta, en este orden: sin cuota no hay fila; el modelo contradice mucho al mercado
(`|prob − justa| > 0.15` o `|logit(prob) − logit(justa)| > 0.75`) → Revisar; `ev_low > 0`, nivel ≠ Baja y comparación
no aproximada → Valor firme; sin intervalo del modelo y `ev_blend > 0.02` → Sin intervalo; `ev_blend > 0.02` y
nivel ≠ Baja → Valor posible; si no, Sin valor.

Las dos etiquetas de valor obedecen a la misma puerta que CON VALOR: la familia del mercado tiene que haber pasado la
prueba contra el mercado (`core.mixing.Weight.beats_market`, que sale de `core.validation.gate`). Si no la ha pasado,
la fila que sería Valor firme o Valor posible queda en «Sin prueba» y ninguna fila de esa familia lleva monto.

"Firme" solo dice que el EV sigue positivo en el extremo bajo del intervalo del 90%, y ese intervalo mide el ruido de
la muestra de partidos, no el error del modelo ni de sus ajustes: no es una garantía.

Opiniones: muchas filas expresan la misma idea (Gana Elche, Elche empate anula, Elche hándicap −0.5, 2T Gana Elche…).
La columna `opinion` las agrupa; `opinion_lead` marca la mejor fila de cada opinión con valor y
`stake_quarter_kelly` da una sola apuesta por opinión (el total se acota a `MAX_TOTAL_STAKE`).

Equivalentes: apuestas que pagan en los mismos marcadores (doble oportunidad 1X y hándicap +0.5, 1X2 y hándicap −0.5,
empate anula y hándicap 0, hándicap de 3 vías y asiático de media línea) comparten `canonical_key` y salen en una sola
fila: la del mejor precio, con una única probabilidad de mercado (media de todas sus ofertas completas). La columna
`equivalents` lista los otros mercados y su cuota.

Guardia de mercado (`value_guard`): si el modelo se separa más de 8 puntos del mercado sin margen en el 1X2 o en el
más/menos 2.5, todas las filas que dependen de esa misma opinión quedan como mucho en Valor posible.
"""
from __future__ import annotations

import math
import re
from typing import Optional, Tuple

import numpy as np
import pandas as pd

from analysis.confidence import COUNT_NOUN
from analysis.odds import HOUSES
from analysis.parlays import parse_key
from core import mixing

NICHE_FAMILIES = {"corners", "tarjetas", "faltas", "tiros", "mitades", "equipo", "handicap", "jugadores"}
VALUE_COLUMNS = ["market_key", "label", "family", "period", "prob", "p05", "p95", "tier", "odd", "house",
                 "odd_rushbet", "odd_betplay", "implied", "fair_market", "overround", "edge", "ev", "ev_low",
                 "prob_blend", "ev_blend", "kelly_quarter", "stake_quarter_kelly", "opinion", "opinion_lead",
                 "approx", "niche", "flag", "equivalents", "required_prob", "cost", "fair_estimated", "margin_used",
                 "obs_home_hits", "obs_home_n", "obs_away_hits", "obs_away_n", "obs_rate", "agreement", "agreement_of",
                 "obs_venue_hits", "obs_venue_n", "obs_venue_rate", "opta", "w", "w_n", "w_matches", "w_estimated", "family_ok"]
FIRME, POSIBLE, SIN_INTERVALO, REVISAR, SIN_VALOR = "Valor firme", "Valor posible", "Sin intervalo", "Revisar", "Sin valor"
SIN_PRUEBA = "Sin prueba"       # el cálculo da valor, pero la familia no ha pasado la prueba contra el mercado
FLAGS = (FIRME, POSIBLE, SIN_PRUEBA, SIN_INTERVALO, REVISAR, SIN_VALOR)
VALUE_FLAGS = (FIRME, POSIBLE)
CONTRADICTION = 0.15
CONTRADICTION_LOGIT = 0.75
LOGIT_CLIP = (0.01, 0.99)
BLEND_MIN_EV = 0.02
GAP_LIMIT = 0.08
MAX_TOTAL_STAKE = 0.10
TARGET_MIN_PROB = 0.70          # perfil del apostador: probabilidad mínima deseada
TARGET_ODD_MIN, TARGET_ODD_MAX = 1.30, 1.60   # rango de cuota deseado
TARGET_ODD_FLOOR = 1.20         # cuota mínima absoluta
MAX_STAKE_PER_BET = 0.02       # tope por apuesta que se aplica en la columna del cuarto de Kelly
OBS_MIN_N = 8                  # partidos oficiales (ambos equipos sumados) para que lo observado cuente en el acuerdo
DEFAULT_MARGIN = 0.08          # margen típico de una oferta de dos lados cuando el partido no da referencia
DEFAULT_MARGIN_PLAYER = 0.10   # props de jugador: siempre de un lado, no hay con qué medirlo (supuesto conservador)
GOAL_OPINIONS = ("Más goles", "Menos goles")
RESULT_GUARD_FAMILIES = ("resultado", "handicap", "equipo")
PLAYER_NOUN = {"goal": "gol", "sot": "tiros a puerta", "shots": "remates", "fouls": "faltas", "card": "tarjeta"}
MARKET_INFO_NOTE = "y lo habitual es que el mercado tenga información que el modelo no (bajas, rotaciones, motivación)"


# ----------------------------------------------------------------------------- apuestas equivalentes
_AH_RE = re.compile(r"^(ft|ht|2h)\.ah\.(-?\d+(?:\.\d+)?)\.(home|away)$")
_H3W_RE = re.compile(r"^(ft|ht|2h)\.h3w\.(-?\d+(?:\.\d+)?)\.([12])$")
_AH_SAME_AS = {(-0.5, "home"): "1x2.1", (0.5, "away"): "1x2.2", (0.5, "home"): "dc.1X", (-0.5, "away"): "dc.X2",
               (0.0, "home"): "dnb.1", (0.0, "away"): "dnb.2"}


def canonical_key(market_key: str) -> str:
    """Clave única para apuestas que pagan exactamente en los mismos marcadores.

    Hándicap asiático −0.5 / +0.5 / 0 = 1X2, doble oportunidad y empate anula; hándicap de 3 vías (gana un equipo)
    = hándicap asiático de media línea (local con −1 en 3 vías = local −1.5). El resto de claves no cambia.
    La línea del hándicap va siempre desde el local: "ft.ah.-0.5.away" es el visitante con +0.5.
    """
    key = str(market_key)
    m = _H3W_RE.match(key)
    if m:
        line = float(m.group(2))
        if line != int(line):
            return key
        key = (f"{m.group(1)}.ah.{line - 0.5:g}.home" if m.group(3) == "1" else f"{m.group(1)}.ah.{line + 0.5:g}.away")
    m = _AH_RE.match(key)
    if m:
        same = _AH_SAME_AS.get((float(m.group(2)) + 0.0, m.group(3)))
        if same:
            return f"{m.group(1)}.{same}"
        return f"{m.group(1)}.ah.{float(m.group(2)) + 0.0:g}.{m.group(3)}"
    return key


def _empty() -> pd.DataFrame:
    return pd.DataFrame(columns=VALUE_COLUMNS)


def _logit(p: float) -> float:
    p = min(max(float(p), LOGIT_CLIP[0]), LOGIT_CLIP[1])
    return math.log(p / (1.0 - p))


def _is_contradiction(prob: float, fair: float) -> bool:
    """El modelo contradice mucho al mercado: 15 puntos absolutos o 0.75 en escala logit (relativo en los extremos)."""
    if not (np.isfinite(prob) and np.isfinite(fair)):
        return False
    return abs(prob - fair) > CONTRADICTION or abs(_logit(prob) - _logit(fair)) > CONTRADICTION_LOGIT


def _flag(prob: float, fair: float, p05: float, ev_low: float, ev_blend: float, tier: str, approx: bool) -> str:
    if _is_contradiction(prob, fair):
        return REVISAR
    blend_ok = np.isfinite(ev_blend) and ev_blend > BLEND_MIN_EV
    if blend_ok and np.isfinite(ev_low) and ev_low > 0 and tier != "Baja" and not approx:
        return FIRME
    if blend_ok and not np.isfinite(p05):
        return SIN_INTERVALO  # ventaja aparente, sin intervalo para confirmarla
    if blend_ok and tier != "Baja":
        return POSIBLE
    return SIN_VALOR


# ----------------------------------------------------------------------------- opiniones
def _strip_prefix(label: str) -> str:
    for p in ("1T: ", "2T: "):
        if label.startswith(p):
            return label[len(p):]
    return label


def team_names(markets: Optional[pd.DataFrame], home_name: Optional[str] = None,
               away_name: Optional[str] = None) -> Tuple[str, str]:
    """Nombres de local y visitante: los dados, o los de las etiquetas "Gana X" del 1X2; si no, genéricos."""
    if (home_name and away_name) or markets is None or markets.empty or "label" not in markets.columns:
        return home_name or "local", away_name or "visitante"
    labels = dict(zip(markets["market_key"], markets["label"].astype(str)))
    found = {}
    for side, key in (("home", "ft.1x2.1"), ("away", "ft.1x2.2")):
        lab = _strip_prefix(labels.get(key, ""))
        if lab.startswith("Gana "):
            found[side] = lab[len("Gana "):].strip()
    for side, key in (("home", "ft.dnb.1"), ("away", "ft.dnb.2")):
        lab = labels.get(key, "")
        if side not in found and lab.endswith(" (empate anula)"):
            found[side] = lab[: -len(" (empate anula)")].strip()
    return home_name or found.get("home") or "local", away_name or found.get("away") or "visitante"


def _player_opinion(market_key: str, label: str) -> str:
    kind = market_key.split(".")[1] if market_key.count(".") >= 1 else ""
    name = str(label or "").strip()
    if ":" in name:
        name = name.split(":", 1)[0].strip()
    for suffix in (" recibe tarjeta", " marca"):
        if name.endswith(suffix):
            name = name[: -len(suffix)].strip()
    return f"{name}: {PLAYER_NOUN.get(kind, kind)}"


def opinion_of(market_key: str, label: str, home: str, away: str) -> str:
    """La idea de fondo que expresa una fila (en español). Filas con la misma opinión son una sola apuesta."""
    key = str(market_key)
    if key.startswith("player."):
        return _player_opinion(key, label)
    try:
        k = parse_key(key)
    except (IndexError, ValueError):
        return str(label)
    period, fam, side = k["period"], k["family"], k["side"]
    fav_home, fav_away = f"A favor de {home}", f"A favor de {away}"
    if period in ("ft", "ht", "2h"):
        if fam in ("1x2", "dnb"):
            return {"1": fav_home, "2": fav_away, "X": "Empate"}.get(side, str(label))
        if fam == "dc":
            return {"1X": fav_home, "X2": fav_away, "12": "No empate"}.get(side, str(label))
        if fam == "ah":
            return fav_home if side == "home" else fav_away
        if fam == "h3w":
            return {"1": fav_home, "2": fav_away}.get(side, _strip_prefix(str(label)))
        if fam in ("ou", "btts"):
            return "Más goles" if side in ("over", "yes") else "Menos goles"
        if fam == "home_totals":
            return fav_home if side == "over" else fav_away
        if fam == "away_totals":
            return fav_away if side == "over" else fav_home
        if fam in ("clean_sheet", "win_to_nil"):
            return fav_home if side == "home" else fav_away
        return str(label)
    if period == "htft":
        if fam == "ht_ft":
            final = side.split("/")[-1]
            return {"1": fav_home, "2": fav_away, "X": "Empate"}.get(final, str(label))
        if fam == "both_halves":
            return fav_home if side == "home" else fav_away
        if fam == "goal_both_halves":
            return "Más goles" if side == "yes" else "Menos goles"
        return str(label)
    if period == "count":
        if fam == "red_card":
            return "Más tarjetas" if side == "yes" else "Menos tarjetas"
        scope = fam
        for suffix in ("_ht", "_2h"):
            if scope.endswith(suffix):
                scope = scope[: -len(suffix)]
        base, _, kind = scope.partition("_")
        noun = COUNT_NOUN.get(base)
        if noun is None:
            return str(label)
        if kind == "1x2":
            who = {"1": home, "2": away}.get(side)
            return f"Más {noun}: {who}" if who else f"{noun.capitalize()} igualados"
        more = "Más" if side == "over" else "Menos"
        if kind == "home":
            return f"{more} {noun}: {home}"
        if kind == "away":
            return f"{more} {noun}: {away}"
        return f"{more} {noun}"
    return str(label)


# ----------------------------------------------------------------------------- guardia de mercado
def _rows_for(value: pd.DataFrame, key: str) -> pd.DataFrame:
    """Fila de `key` o de una apuesta equivalente (la tabla conserva solo la del mejor precio)."""
    return value[value["market_key"].map(canonical_key) == key]


def _gap(value: pd.DataFrame, key: str) -> Optional[float]:
    row = _rows_for(value, key)
    if row.empty:
        return None
    prob = pd.to_numeric(row["prob"], errors="coerce").iloc[0]
    fair = pd.to_numeric(row["fair_market"], errors="coerce").iloc[0]
    if not (np.isfinite(prob) and np.isfinite(fair)):
        return None
    return float(prob - fair)


def _side_name(value: pd.DataFrame, key: str, default: str) -> str:
    row = _rows_for(value, key)
    if row.empty:
        return default
    op = str(row["opinion"].iloc[0]) if "opinion" in row.columns else ""
    return op[len("A favor de "):] if op.startswith("A favor de ") else default


def value_guard(value: Optional[pd.DataFrame]) -> dict:
    """Distancia modelo − mercado sin margen en el 1X2 y en el más/menos 2.5 (tiempo completo).

    `result` = {"team", "gap"} si algún lado del 1X2 se separa más de `GAP_LIMIT`; `total` = {"gap"} igual para
    más de 2.5. `warnings` trae el texto para la UI, el dossier y las advertencias del análisis.
    """
    out = {"result": None, "total": None, "warnings": []}
    if value is None or value.empty or not {"market_key", "prob", "fair_market"} <= set(value.columns):
        return out
    cands = [(g, _side_name(value, k, name)) for k, name in (("ft.1x2.1", "local"), ("ft.1x2.2", "visitante"))
             if (g := _gap(value, k)) is not None]
    if cands:
        gap, team = max(cands, key=lambda c: abs(c[0]))
        if abs(gap) > GAP_LIMIT:
            out["result"] = {"team": team, "gap": gap}
            pts = f"{abs(gap) * 100:.0f}"
            if gap > 0:
                out["warnings"].append(
                    f"El modelo ve a {team} {pts} puntos por encima del mercado en el resultado: todas las filas de valor "
                    f"a su favor son la misma opinión, {MARKET_INFO_NOTE}")
            else:
                out["warnings"].append(
                    f"El modelo ve a {team} {pts} puntos por debajo del mercado en el resultado: todas las filas de valor "
                    f"en su contra son la misma opinión, {MARKET_INFO_NOTE}")
    total = _gap(value, "ft.ou.2.5.over")
    if total is not None and abs(total) > GAP_LIMIT:
        out["total"] = {"gap": total}
        pts = f"{abs(total) * 100:.0f}"
        side = "más goles" if total > 0 else "menos goles"
        out["warnings"].append(
            f"El modelo ve el más de 2.5 goles {pts} puntos {'por encima' if total > 0 else 'por debajo'} del mercado: "
            f"todas las filas de valor de {side} (totales, ambos marcan, goles por mitad) son la misma opinión, "
            f"{MARKET_INFO_NOTE}")
    return out


def _apply_guard(df: pd.DataFrame) -> pd.DataFrame:
    guard = value_guard(df)
    goal_row = df["opinion"].isin(GOAL_OPINIONS)
    mask = pd.Series(False, index=df.index)
    if guard["result"] is not None:
        mask |= df["family"].isin(RESULT_GUARD_FAMILIES) | ((df["family"] == "mitades") & ~goal_row)
    if guard["total"] is not None:
        mask |= (df["family"] == "goles") | ((df["family"] == "mitades") & goal_row)
    df.loc[mask & (df["flag"] == FIRME), "flag"] = POSIBLE
    return df


def _apply_gate(df: pd.DataFrame) -> pd.DataFrame:
    """Sin la prueba de la familia superada (`family_ok`) no hay etiqueta de valor ni monto sugerido."""
    closed = ~df["family_ok"].astype(bool)
    df.loc[closed & df["flag"].isin(VALUE_FLAGS), "flag"] = SIN_PRUEBA
    df.loc[closed, "kelly_quarter"] = 0.0
    return df


def margin_group(market_key: str) -> str:
    """Familia de mercado para estimar el margen: `ft.ou`, `ht.ah`, `count.corners_total`, `player.goal`..."""
    return ".".join(str(market_key).split(".")[:2])


def typical_margins(od: pd.DataFrame) -> dict:
    """Margen típico (mediana) por familia, medido en las ofertas completas de este mismo partido.

    Claves: la familia (`margin_group`), `"count"` (todas las de conteo) y `"*"` (todas)."""
    full = od[pd.to_numeric(od["overround"], errors="coerce").notna()]
    if full.empty:
        return {}
    per_offer = full.drop_duplicates(["house", "offer_id"])
    grp = per_offer["market_key"].map(margin_group)
    out = per_offer["overround"].astype(float).groupby(grp).median().to_dict()
    counts = per_offer[per_offer["market_key"].str.startswith("count.")]
    if not counts.empty:
        out["count"] = float(counts["overround"].astype(float).median())
    out["*"] = float(per_offer["overround"].astype(float).median())
    return out


def estimated_margin(market_key: str, margins: dict) -> float:
    """Margen para una oferta de un solo lado: el de su familia en este partido; si no hay, el de los conteos (para
    conteos), el del partido o el valor por defecto. Jugadores: nunca por debajo de `DEFAULT_MARGIN_PLAYER`."""
    key = str(market_key)
    grp = margin_group(key)
    if key.startswith("player."):
        return max(DEFAULT_MARGIN_PLAYER, float(margins.get("*", 0.0)))
    if grp in margins:
        return float(margins[grp])
    if key.startswith("count.") and "count" in margins:
        return float(margins["count"])
    return float(margins.get("*", DEFAULT_MARGIN))


def _stakes(df: pd.DataFrame, max_stake: float = MAX_STAKE_PER_BET) -> pd.DataFrame:
    """Una fila líder por opinión (mejor EV pesimista, luego EV mezclado) y una sola apuesta por opinión.
    Cada monto se limita a `max_stake` y el total a `MAX_TOTAL_STAKE`."""
    elig = df[df["flag"].isin(VALUE_FLAGS)]
    order = elig.sort_values(["ev_low", "ev_blend"], ascending=[False, False], na_position="last", kind="stable")
    leads = order.drop_duplicates("opinion", keep="first").index
    df["opinion_lead"] = df.index.isin(leads)
    stake = np.where(df["opinion_lead"], df["kelly_quarter"].fillna(0.0), 0.0).astype(float)
    if max_stake is not None and max_stake > 0:
        stake = np.minimum(stake, float(max_stake))
    total = float(stake.sum())
    if total > MAX_TOTAL_STAKE:
        stake = stake * (MAX_TOTAL_STAKE / total)
    df["stake_quarter_kelly"] = stake
    return df


def value_table(markets: pd.DataFrame, odds: Optional[pd.DataFrame], home_name: Optional[str] = None,
                away_name: Optional[str] = None, max_stake: float = MAX_STAKE_PER_BET, weights: Optional[dict] = None) -> pd.DataFrame:
    """Una fila por `market_key` con cuota mapeada; la mejor cuota entre casas (se conservan ambas).

    `home_name` / `away_name` nombran las opiniones; si faltan se leen de las etiquetas del 1X2.
    """
    if markets is None or markets.empty or odds is None or odds.empty:
        return _empty()
    mk = markets[markets["variant"] == "mezcla"].drop_duplicates("market_key").copy()
    for col, default in (("p05", np.nan), ("p95", np.nan), ("tier", "Baja")):
        if col not in mk.columns:
            mk[col] = default
    od = odds[odds["mapped"].eq(True) & odds["market_key"].notna()].copy()
    od = od[pd.to_numeric(od["odd"], errors="coerce") > 1.0]
    od = od[od["market_key"].isin(set(mk["market_key"]))]  # solo ofertas que el modelo calcula
    if mk.empty or od.empty:
        return _empty()
    home, away = team_names(mk, home_name, away_name)
    od["odd"] = od["odd"].astype(float)
    margins = typical_margins(odds[odds["mapped"].eq(True) & odds["market_key"].notna()])
    # Apuestas equivalentes (misma clave canónica) son una sola fila: la del mejor precio. A igual cuota se
    # prefiere el mercado sencillo (1X2, doble oportunidad, empate anula) sobre el hándicap.
    od["_canon"] = od["market_key"].map(canonical_key)
    od["_plain"] = od["market_key"].eq(od["_canon"])
    od = od.sort_values(["odd", "_plain", "house"], ascending=[False, False, True], kind="stable")
    best = od.drop_duplicates("_canon", keep="first")
    by_house = od.pivot_table(index="_canon", columns="house", values="odd", aggfunc="max")
    # Probabilidad sin margen: una sola por apuesta, la media de todas las ofertas completas de sus mercados
    # equivalentes y de ambas casas (la casa de la mejor cuota suele ser la de probabilidad más baja, así que usar
    # solo la suya inflaría la ventaja). La cuota del EV sigue siendo la mejor.
    fair_mean = pd.to_numeric(od["fair_market"], errors="coerce").groupby(od["_canon"]).mean()
    approx_any = od["approx"].eq(True).groupby(od["_canon"]).max()
    best = best.set_index("market_key")
    best["fair_market"] = fair_mean.reindex(best["_canon"]).to_numpy()
    best["approx"] = approx_any.reindex(best["_canon"]).to_numpy()
    if "opta" not in best.columns:
        best["opta"] = None
    odd_cols = ["house", "odd", "implied", "fair_market", "overround", "approx", "opta", "_canon"]
    df = mk.drop(columns=[c for c in odd_cols if c in mk.columns]).set_index("market_key").join(best[odd_cols], how="inner")
    if df.empty:
        return _empty()
    # Intervalo y nivel: si la fila del mejor precio no tiene bootstrap (p. ej. hándicap de 3 vías), se toman de un
    # mercado equivalente que sí lo tenga; la probabilidad del modelo es la misma por construcción.
    donors = mk.assign(_canon=mk["market_key"].map(canonical_key))
    donors = donors[pd.to_numeric(donors["p05"], errors="coerce").notna()].drop_duplicates("_canon").set_index("_canon")
    lacks = pd.to_numeric(df["p05"], errors="coerce").isna() & df["_canon"].isin(donors.index)
    for col in ("p05", "p95", "tier"):
        df.loc[lacks, col] = donors[col].reindex(df.loc[lacks, "_canon"]).to_numpy()
    labels = dict(zip(mk["market_key"], mk["label"].astype(str)))
    other = od.drop_duplicates(["_canon", "market_key"], keep="first")  # mejor cuota de cada mercado equivalente
    equivalents = {}
    for canon, g in other.groupby("_canon", sort=False):
        chosen = best.index[best["_canon"] == canon][0]
        rest = [f"{labels.get(k, k)} ({o:.2f} {h})" for k, o, h in zip(g["market_key"], g["odd"], g["house"]) if k != chosen]
        equivalents[canon] = "; ".join(rest)
    df["equivalents"] = df["_canon"].map(equivalents).fillna("")
    by_house = by_house.reindex(df["_canon"])
    by_house.index = df.index
    for house in HOUSES.values():
        df[f"odd_{house.lower()}"] = by_house[house].reindex(df.index) if house in by_house else np.nan
    df = df.reset_index()
    df["family"] = np.where(df["market_key"].str.startswith("player."), "jugadores", df["family"])
    for col in ("prob", "p05", "p95", "implied", "fair_market", "overround", "odd"):
        df[col] = pd.to_numeric(df[col], errors="coerce").astype(float)
    df["approx"] = df["approx"].eq(True)
    # Oferta de un solo lado: no se puede quitar el margen con la propia oferta; se estima con el margen típico de
    # su familia en este partido (justa ≈ implícita / (1 + margen)). Queda marcada y nunca es Valor firme.
    df["fair_estimated"] = df["fair_market"].isna() & df["implied"].notna()
    df["margin_used"] = df["overround"]
    est = df["fair_estimated"]
    df.loc[est, "margin_used"] = [estimated_margin(k, margins) for k in df.loc[est, "market_key"]]
    df.loc[est, "fair_market"] = df.loc[est, "implied"] / (1.0 + df.loc[est, "margin_used"])
    df["required_prob"] = 1.0 / df["odd"]
    df["cost"] = df["fair_market"] * df["odd"] - 1.0
    df["edge"] = df["prob"] - df["fair_market"]
    df["ev"] = df["prob"] * df["odd"] - 1.0
    df["ev_low"] = df["p05"] * df["odd"] - 1.0
    ref = df["fair_market"].where(df["fair_market"].notna(), df["implied"])
    picked = [mixing.weight_for(weights, mixing.group("football", f, k)) for f, k in zip(df["family"], df["market_key"])]
    df["w"], df["w_n"] = [w.w for w in picked], [w.n for w in picked]
    df["w_matches"], df["w_estimated"] = [w.matches for w in picked], [w.estimated for w in picked]
    df["family_ok"] = [w.beats_market for w in picked]
    df["prob_blend"] = mixing.mix(df["prob"], ref, df["w"])
    df["ev_blend"] = df["prob_blend"] * df["odd"] - 1.0
    b = df["odd"] - 1.0
    df["kelly_quarter"] = (((b * df["prob_blend"] - (1.0 - df["prob_blend"])) / b).clip(lower=0.0) / 4.0)
    df["niche"] = df["family"].isin(NICHE_FAMILIES)
    df["opinion"] = [opinion_of(k, lab, home, away) for k, lab in zip(df["market_key"], df["label"])]
    df["flag"] = [_flag(r.prob, r.fair_market, r.p05, r.ev_low, r.ev_blend, r.tier, r.approx or r.fair_estimated)
                  for r in df.itertuples()]
    df = _stakes(_apply_gate(_apply_guard(df)), max_stake)
    for col in ("obs_home_hits", "obs_home_n", "obs_away_hits", "obs_away_n"):
        df[col] = 0
    df["obs_rate"] = np.nan
    df["obs_venue_hits"], df["obs_venue_n"], df["obs_venue_rate"] = 0, 0, np.nan
    df = _agreement(df)
    return df[VALUE_COLUMNS].reset_index(drop=True)


def _agreement(df: pd.DataFrame) -> pd.DataFrame:
    """`agreement` = cuántas fuentes (modelo, mercado sin margen, observado) superan la probabilidad que exige la
    cuota; `agreement_of` = cuántas fuentes había (lo observado solo cuenta con `OBS_MIN_N` partidos o más)."""
    req = pd.to_numeric(df["required_prob"], errors="coerce")
    n_obs = pd.to_numeric(df["obs_home_n"], errors="coerce").fillna(0) + pd.to_numeric(df["obs_away_n"], errors="coerce").fillna(0)
    sources = [pd.to_numeric(df["prob"], errors="coerce"), pd.to_numeric(df["fair_market"], errors="coerce"),
               pd.to_numeric(df["obs_rate"], errors="coerce").where(n_obs >= OBS_MIN_N)]
    df["agreement"] = sum(((s > req) & s.notna()).astype(int) for s in sources)
    df["agreement_of"] = sum(s.notna().astype(int) for s in sources)
    return df


def attach_observed(value: pd.DataFrame, observed: Optional[pd.DataFrame]) -> pd.DataFrame:
    """Añade la frecuencia observada (`analysis.observed.observed_frequencies`) y recalcula el acuerdo."""
    if value is None or value.empty or observed is None or observed.empty:
        return value
    obs = observed.drop_duplicates("market_key").set_index("market_key")
    out = value.copy()
    for col in ("obs_home_hits", "obs_home_n", "obs_away_hits", "obs_away_n"):
        out[col] = out["market_key"].map(obs[col]).fillna(0).astype(int)
    out["obs_rate"] = out["market_key"].map(obs["obs_rate"]).astype(float)
    if "obs_venue_n" in obs.columns:
        for col in ("obs_venue_hits", "obs_venue_n"):
            out[col] = out["market_key"].map(obs[col]).fillna(0).astype(int)
        out["obs_venue_rate"] = out["market_key"].map(obs["obs_venue_rate"]).astype(float)
    return _agreement(out)[VALUE_COLUMNS]


NEAR_ODD_ABOVE = 0.30   # «cerca del rango»: hasta esta distancia por encima de la cuota máxima


def candidates(value: Optional[pd.DataFrame], min_prob: float = TARGET_MIN_PROB, odd_min: float = TARGET_ODD_MIN,
               odd_max: float = TARGET_ODD_MAX) -> pd.DataFrame:
    """Filas que cumplen el perfil del apostador: probabilidad del modelo ≥ `min_prob` y cuota en [odd_min, odd_max].
    Orden: menor costo frente a la casa (costo más cercano a cero primero), luego más acuerdo y más probabilidad."""
    if value is None or value.empty:
        return _empty()
    odd = pd.to_numeric(value["odd"], errors="coerce")
    prob = pd.to_numeric(value["prob"], errors="coerce")
    sel = value[(prob >= float(min_prob) - 1e-12) & (odd >= float(odd_min) - 1e-9) & (odd <= float(odd_max) + 1e-9)]
    return sel.sort_values(["cost", "agreement", "prob"], ascending=[False, False, False], na_position="last",
                           kind="stable").reset_index(drop=True)


def near_candidates(value: Optional[pd.DataFrame], min_prob: float = TARGET_MIN_PROB, odd_min: float = TARGET_ODD_MIN,
                    odd_max: float = TARGET_ODD_MAX, odd_floor: float = TARGET_ODD_FLOOR) -> pd.DataFrame:
    """Misma probabilidad mínima pero cuota justo fuera del rango: [odd_floor, odd_min) o (odd_max, odd_max + 0.30]."""
    if value is None or value.empty:
        return _empty()
    low = candidates(value, min_prob, odd_floor, odd_min - 0.005)
    high = candidates(value, min_prob, odd_max + 0.005, odd_max + NEAR_ODD_ABOVE)
    both = pd.concat([low, high], ignore_index=True)
    return both.sort_values(["cost", "agreement", "prob"], ascending=[False, False, False], na_position="last",
                            kind="stable").reset_index(drop=True)


def blue_oceans(value: pd.DataFrame, top: int = 10) -> pd.DataFrame:
    """Una fila por opinión (la líder) en familias nicho, por `ev_low` descendente (NaN al final)."""
    if value is None or value.empty:
        return _empty()
    lead = value["opinion_lead"].eq(True) if "opinion_lead" in value.columns else value["flag"].isin(VALUE_FLAGS)
    sel = value[value["niche"] & lead & value["flag"].isin(VALUE_FLAGS)]
    return sel.sort_values("ev_low", ascending=False, na_position="last", kind="stable").head(top).reset_index(drop=True)


def flag_rank(flag) -> int:
    """Posición de una bandera en el orden de FLAGS (desconocidas al final)."""
    return FLAGS.index(flag) if flag in FLAGS else len(FLAGS)


def unmapped_offers(odds: Optional[pd.DataFrame]) -> pd.DataFrame:
    """Ofertas de la casa que el modelo no sabe mapear (para mostrarlas sin comparar)."""
    cols = ["house", "criterion", "odd"]
    if odds is None or odds.empty:
        return pd.DataFrame(columns=cols)
    return odds[~odds["mapped"].eq(True)][cols].reset_index(drop=True)
