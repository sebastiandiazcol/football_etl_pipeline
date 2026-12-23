"""Escaleras de jugador de Kambi: ofertas de un solo lado «N+ <estadística>» («10+ puntos», «4+ rebotes»).

Cada peldaño de la escalera (un «escalón») es una apuesta a que el jugador llega a N o más, es decir «más de N − 0,5».
La casa solo vende el «Sí», así que el escalón no trae su propia probabilidad sin margen.

Reglas:
- Un escalón se reconoce por su forma, no por el deporte: un solo resultado, de tipo «Sí», con línea entera N ≥ 1 y
  ese mismo N escrito en el texto de la oferta.
- Qué escaleras se guardan lo dice la tabla `[kambi_ladders]` del TOML del deporte (texto con `{n}` donde va el número
  -> familia de la línea normal). Las demás se cuentan y se nombran en el resumen, y no se guardan.
- Se guarda como lado «más de», línea N − 0,5 y familia `<familia>_ladder`. La familia propia evita que un escalón que
  coincide con la línea normal de dos lados (misma apuesta, dos ofertas) le pise el precio o se mezcle con ella.
- Sin `fair` ni `overround`, igual que cualquier otra oferta de un solo lado.
- Los mercados que ya lee `[kambi_markets]` siguen como están y no se cuentan aquí.
"""
from __future__ import annotations

import re
from typing import Dict, Optional, Tuple

import pandas as pd

SUFFIX = "_ladder"
NO_MODEL, CLOSED, UNKNOWN_SCOPE = "sin modelo", "cerrada o sin cuota", "alcance desconocido"


def ladder_family(family: str) -> str:
    return f"{family}{SUFFIX}"


def base_family(family: str) -> str:
    """Familia de la línea normal: `player_points_ladder` -> `player_points`."""
    return family[:-len(SUFFIX)] if isinstance(family, str) and family.endswith(SUFFIX) else family


def is_ladder(family):
    """¿Es familia de escalera? Acepta un texto o una columna de familias."""
    if isinstance(family, pd.Series):
        return family.astype("object").map(lambda f: isinstance(f, str) and f.endswith(SUFFIX)).astype(bool)
    return isinstance(family, str) and family.endswith(SUFFIX)


def stat_key(cfg, family: str) -> str:
    """Clave corta de la estadística de una familia, la misma que usa el motor de jugadores: la columna de Gold si es
    una sola (`pts`, `reb`, `ast`, `fg3m`) y, en las sumas, la familia sin `player_` (`pra`, `pr`, `pa`, `ra`)."""
    family = base_family(family)
    columns = ((cfg.raw.get("dossier") or {}).get("prop_stats") or {}).get(family)
    if not columns:
        return family
    return str(columns[0]) if len(columns) == 1 else family.removeprefix("player_")


def without_ladders(df: pd.DataFrame) -> pd.DataFrame:
    """Las mismas filas sin los escalones (para lo que todavía no los muestra)."""
    if df is None or df.empty or "family" not in df:
        return df
    return df[~is_ladder(df["family"])]


def rung_of(offer: dict) -> Optional[Tuple[str, int, dict]]:
    """(texto de la oferta con `{n}` en el lugar del número, N, resultado) si la oferta es un escalón; None si no."""
    outcomes = offer.get("outcomes") or []
    if len(outcomes) != 1 or outcomes[0].get("type") != "OT_YES":
        return None
    line = outcomes[0].get("line")
    if not isinstance(line, (int, float)) or line < 1000 or line % 1000:
        return None
    n = int(line // 1000)
    label = (offer.get("criterion") or {}).get("englishLabel") or ""
    pattern, found = re.subn(rf"(?<!\d){n}(?!\d)", "{n}", label.rsplit(" - ", 1)[0], count=1)
    return (pattern, n, outcomes[0]) if found else None


def read(cfg, payload: dict, house: str) -> Tuple[pd.DataFrame, dict]:
    """Escalones de la respuesta de una casa: (filas con las columnas de `sports.odds`, resumen de la lectura).

    Resumen: `offers` (escalones vistos), `stored` (guardados), `by_family` (guardados por familia normal) y
    `skipped` ({motivo: {escalera: cuántos}}; motivos: sin modelo, cerrada o sin cuota, alcance desconocido)."""
    from sports.odds import COLUMNS, _family, scope_of

    events = payload.get("events") or []
    event = events[0] if events else {}
    home, away = event.get("homeName") or "", event.get("awayName") or ""
    table = {str(k).strip().lower(): str(v) for k, v in (getattr(cfg, "kambi_ladders", None) or {}).items()}
    rows, offers, skipped, by_family = [], 0, {}, {}
    for offer in payload.get("betOffers") or []:
        found = rung_of(offer)
        if found is None:
            continue
        pattern, n, oc = found
        label = (offer.get("criterion") or {}).get("englishLabel") or ""
        if _family(cfg, label.rsplit(" - ", 1)[0], home, away) is not None:
            continue                                        # ya se lee como mercado normal
        offers += 1
        family = table.get(pattern.strip().lower())
        scope, ot, so = scope_of(label)
        reason = (NO_MODEL if family is None else UNKNOWN_SCOPE if scope is None
                  else CLOSED if oc.get("status", "OPEN") != "OPEN" or not oc.get("odds") else None)
        if reason:
            names = skipped.setdefault(reason, {})
            name = pattern.replace("{n}", "N")
            names[name] = names.get(name, 0) + 1
            continue
        by_family[family] = by_family.get(family, 0) + 1
        rows.append({"house": house, "event_id": offer.get("eventId", event.get("id")), "offer_id": offer.get("id"),
                     "family": ladder_family(family), "scope": scope, "includes_ot": ot, "includes_so": so,
                     "label_en": label, "side": "over", "line": n - 0.5, "odds": oc["odds"] / 1000.0,
                     "participant": oc.get("participant") if family.startswith("player") else None})
    summary = {"offers": offers, "stored": len(rows), "skipped": {r: dict(sorted(v.items())) for r, v in skipped.items()},
               "by_family": dict(sorted(by_family.items()))}
    return pd.DataFrame(rows, columns=COLUMNS), summary


def _describe(summary: dict) -> str:
    text = f"{summary['stored']} escalones guardados"
    left = [f"{sum(names.values())} {reason} ({', '.join(f'{k} {v}' for k, v in names.items())})"
            for reason, names in summary["skipped"].items()]
    return text + (f"; no guardados: {'; '.join(left)}" if left else "")


def summary_text(summaries: Optional[Dict[str, dict]]) -> str:
    """Una línea para el registro de la captura; las casas con la misma lectura van juntas. Vacío si no hubo escaleras."""
    from analysis.odds import HOUSES

    groups: Dict[str, list] = {}
    for house, summary in (summaries or {}).items():
        if summary.get("offers"):
            groups.setdefault(_describe(summary), []).append(HOUSES.get(house, house))
    return "; ".join(f"escaleras {' y '.join(houses)}: {text}" for text, houses in groups.items())
