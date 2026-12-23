"""Escaleras de jugador de Kambi: ofertas de un solo lado «N+ <estadística>» («10+ puntos», «4+ rebotes»).

Cada peldaño de la escalera (un «escalón») es una apuesta a que el jugador llega a N o más, es decir «más de N − 0,5».
La casa solo vende el «Sí», así que el escalón no trae su propia probabilidad sin margen.

Reglas:
- Un escalón se reconoce por su forma, no por el deporte: un solo resultado, de tipo «Sí», con línea entera N ≥ 1 y
  ese mismo N escrito en el texto de la oferta.
- Qué escaleras se guardan lo dice la tabla `[kambi_ladders]` del TOML del deporte (texto con `{n}` donde va el número
  -> familia de la línea normal). Las demás se cuentan y se nombran en el resumen, y no se guardan.
- Ninguna oferta de un solo lado se pierde sin contar: toda oferta con un único resultado «Sí» que no sea ya un
  mercado normal se guarda o se cuenta con su motivo (vistas = guardadas + la suma de los motivos). También se
  cuenta, como «no leído», la oferta con el texto de una escalera de la tabla que llega con otra forma (dos lados,
  sin resultados, línea que no dice ese N): así se nota el día que la casa cambie cómo las publica.
- Se guarda como lado «más de», línea N − 0,5 y familia `<familia>_ladder`. La familia propia evita que un escalón que
  coincide con la línea normal de dos lados (misma apuesta, dos ofertas) le pise el precio o se mezcle con ella.
- Sin `fair` ni `overround`, igual que cualquier otra oferta de un solo lado.
- Los mercados que ya lee `[kambi_markets]` siguen como están y no se cuentan aquí.
- Rushbet y BetPlay comparten proveedor y casi siempre traen el mismo precio: el escalón que una casa anterior (en el
  orden de la configuración) ya trae al mismo precio se guarda una sola vez y se cuenta como «iguales en las dos
  casas»; si el precio difiere, se guardan las dos filas. Solo entre escalones: lo de dos lados no se toca.
- Un escalón nunca deja al partido sin cuotas: traiga lo que traiga una oferta de un solo lado, los mercados de dos
  lados salen como si no hubiera escaleras (`read_safe`, `attach`), y el escalón que no se puede guardar se cuenta en
  el resumen con su motivo.
"""
from __future__ import annotations

import logging
import math
import re
from typing import Dict, Optional, Tuple

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

SUFFIX = "_ladder"
NO_MODEL, CLOSED, UNKNOWN_SCOPE = "sin modelo", "cerrada o sin cuota", "alcance desconocido"
BAD_PRICE, NOT_READ, FAILED = "cuota ilegible", "no leído", "fallo al leer"
SAME_PRICE = "iguales en las dos casas"
BET = ["family", "scope", "includes_ot", "includes_so", "participant", "line", "odds"]      # una apuesta y su precio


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


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _label(offer: dict) -> str:
    criterion = offer.get("criterion")
    text = criterion.get("englishLabel") if isinstance(criterion, dict) else None
    return text if isinstance(text, str) else ""


def _pattern(label: str, n: int) -> Tuple[str, int]:
    """(texto de la oferta, sin el alcance, con `{n}` en el lugar del número; 1 si el número estaba, 0 si no)."""
    return re.subn(rf"(?<!\d){n}(?!\d)", "{n}", label.rsplit(" - ", 1)[0], count=1)


def _guess(label: str) -> str:
    """El texto de la oferta, sin el alcance, con `{n}` en el lugar de su primer número: para reconocer y nombrar
    la oferta cuya línea no dice qué número es N."""
    return re.sub(r"\d+", "{n}", label.rsplit(" - ", 1)[0], count=1)


def _one_yes(offer) -> Optional[dict]:
    """El único resultado de la oferta, si es un «Sí» suelto; None si no."""
    outcomes = offer.get("outcomes") if isinstance(offer, dict) else None
    if not isinstance(outcomes, list) or len(outcomes) != 1 or not isinstance(outcomes[0], dict):
        return None
    return outcomes[0] if outcomes[0].get("type") == "OT_YES" else None


def rung_of(offer: dict) -> Optional[Tuple[str, int, dict]]:
    """(texto de la oferta con `{n}` en el lugar del número, N, resultado) si la oferta es un escalón; None si no."""
    oc = _one_yes(offer)
    line = oc.get("line") if oc else None
    if not _number(line) or line < 1000 or line % 1000:
        return None
    n = int(line // 1000)
    pattern, found = _pattern(_label(offer), n)
    return (pattern, n, oc) if found else None


def _classify(cfg, offer: dict, table: dict, event: dict, house: str) -> Optional[Tuple[str, Optional[str], Optional[dict]]]:
    """None si la oferta no es de un solo lado ni tiene el texto de una escalera de la tabla, o si ya se lee como
    mercado normal; si no, (escalera, motivo para no guardarla o None, fila para guardar o None)."""
    from sports.odds import _family, scope_of

    if not isinstance(offer, dict):
        return None
    label, oc, found = _label(offer), _one_yes(offer), rung_of(offer)
    pattern = found[0] if found else _guess(label)
    family = table.get(pattern.strip().lower())
    if oc is None and family is None:
        return None
    if _family(cfg, label.rsplit(" - ", 1)[0], event.get("homeName") or "", event.get("awayName") or "") is not None:
        return None                                         # ya se lee como mercado normal
    name = pattern.replace("{n}", "N") or "(sin texto)"
    if family is None:
        return name, NO_MODEL, None
    if found is None:                                       # texto de la tabla, pero no es un «Sí» suelto con línea N
        return name, NOT_READ, None
    n, oc = found[1], found[2]
    scope, ot, so = scope_of(label)
    ids = (offer.get("eventId", event.get("id")), offer.get("id"))
    odds, player = oc.get("odds"), oc.get("participant")
    whole = all(isinstance(i, int) and not isinstance(i, bool) for i in ids)
    reason = (NOT_READ if not whole or not isinstance(player, (str, type(None)))           # no se puede guardar así
              else UNKNOWN_SCOPE if scope is None
              else CLOSED if oc.get("status", "OPEN") != "OPEN" or not odds                # lo mismo que `parse_event`
              else BAD_PRICE if not _number(odds) or odds <= 0 else None)
    if reason:
        return name, reason, None
    return name, None, {"house": house, "event_id": ids[0], "offer_id": ids[1], "family": ladder_family(family),
                        "scope": scope, "includes_ot": ot, "includes_so": so, "label_en": label, "side": "over",
                        "line": n - 0.5, "odds": odds / 1000.0, "participant": player if family.startswith("player") else None}


def read(cfg, payload: dict, house: str) -> Tuple[pd.DataFrame, dict]:
    """Escalones de la respuesta de una casa: (filas con las columnas de `sports.odds`, resumen de la lectura).

    Resumen: `offers` (ofertas de un solo lado vistas), `stored` (escalones guardados), `by_family` (guardados por
    familia normal) y `skipped` ({motivo: {escalera: cuántas}}). Motivos: sin modelo (su texto no está en la tabla:
    robos, tapones, doble-doble), no leído (texto de la tabla, pero no es un «Sí» suelto con línea N entera ≥ 1 y
    ese N en el texto, o la id de la oferta o del partido no es un entero, o el jugador no es texto), alcance
    desconocido, cerrada o sin cuota, cuota ilegible (no es un número mayor que cero) y fallo al leer (la oferta
    rompió el lector). Vistas = guardadas + la suma de los motivos."""
    from sports.odds import COLUMNS

    events = payload.get("events") or []
    event = events[0] if events else {}
    table = {str(k).strip().lower(): str(v) for k, v in (getattr(cfg, "kambi_ladders", None) or {}).items()}
    rows, offers, skipped = [], 0, {}
    for offer in payload.get("betOffers") or []:
        try:
            found = _classify(cfg, offer, table, event, house)
        except Exception:  # noqa: BLE001 - una oferta rara no deja al partido sin cuotas
            log.exception("Oferta de un solo lado sin leer (%s)", house)
            found = ("oferta ilegible", FAILED, None)
        if found is None:
            continue
        name, reason, row = found
        offers += 1
        if row is None:
            names = skipped.setdefault(reason, {})
            names[name] = names.get(name, 0) + 1
        else:
            rows.append(row)
    by_family: Dict[str, int] = {}
    for row in rows:
        by_family[base_family(row["family"])] = by_family.get(base_family(row["family"]), 0) + 1
    summary = {"offers": offers, "stored": len(rows), "skipped": {r: dict(sorted(v.items())) for r, v in skipped.items()},
               "by_family": dict(sorted(by_family.items()))}
    return pd.DataFrame(rows, columns=COLUMNS), summary


def read_safe(cfg, payload: dict, house: str) -> Tuple[pd.DataFrame, dict]:
    """`read`, sin fallar nunca: si el lector se rompe, esa casa queda sin escalones y su resumen lo dice (`failed`)."""
    try:
        return read(cfg, payload, house)
    except Exception as exc:  # noqa: BLE001 - los escalones nunca dejan al partido sin cuotas
        from sports.odds import COLUMNS

        log.exception("Escaleras de %s sin leer", house)
        return pd.DataFrame(columns=COLUMNS), {"offers": 0, "stored": 0, "skipped": {}, "by_family": {},
                                               "failed": f"{type(exc).__name__}: {exc}"[:120]}


def _once(rungs: Dict[str, pd.DataFrame], summaries: Dict[str, dict]) -> list:
    """Los escalones de cada casa, sin los que una casa anterior ya trae al mismo precio (mismo jugador, estadística,
    N y alcance); esos pasan de guardados a `SAME_PRICE` en el resumen de su casa. Dentro de una casa no se quita nada."""
    seen, out = set(), []
    for house, frame in rungs.items():
        bets = [tuple(None if pd.isna(v) else v for v in bet) for bet in zip(*(frame[c] for c in BET))]
        repeated = np.array([bet in seen for bet in bets], dtype=bool)
        seen.update(bets)
        out.append(frame[~repeated])
        summary, names = summaries[house], {}
        for label, line, family in zip(*(frame.loc[repeated, c] for c in ("label_en", "line", "family"))):
            name = _pattern(label, int(round(line + 0.5)))[0].replace("{n}", "N")
            names[name] = names.get(name, 0) + 1
            left = summary["by_family"][base_family(family)] - 1
            summary["by_family"].pop(base_family(family)) if left == 0 else summary["by_family"].update({base_family(family): left})
        if names:
            summary["skipped"][SAME_PRICE] = dict(sorted(names.items()))
            summary["stored"] -= int(repeated.sum())
    return out


def attach(two_sided: pd.DataFrame, rungs: Dict[str, pd.DataFrame], summaries: Dict[str, dict]) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """(filas por casa con los escalones al final, escalones combinados entre casas). `rungs`: los de cada casa, en
    el orden de las casas de la configuración; el que se repite con el mismo precio se guarda una vez (`_once`).

    `two_sided`: las filas de los mercados de siempre, ya con su probabilidad sin margen. Salen tal cual entraron,
    con los mismos valores y los mismos tipos: los escalones se añaden después y no entran en ese cálculo. Si
    añadirlos les cambiara algo, o algo falla, se quedan fuera y el resumen de cada casa los cuenta como fallo."""
    from sports.odds import combine

    try:
        frames = [f for f in _once(rungs, summaries) if len(f)]
        if not frames:
            return two_sided, combine(two_sided.iloc[:0])
        rows = pd.concat(frames, ignore_index=True)
        rows = rows.assign(implied=1.0 / rows["odds"], fair=np.nan, overround=np.nan)[list(two_sided.columns)]
        both = rows
        if len(two_sided):
            both = pd.concat([two_sided, rows.astype(two_sided.dtypes.to_dict())], ignore_index=True)
            if not both.iloc[:len(two_sided)].equals(two_sided):
                raise ValueError("los escalones cambiarían las filas de dos lados")
        return both, combine(both.iloc[len(two_sided):])
    except Exception:  # noqa: BLE001 - los escalones nunca dejan al partido sin cuotas
        log.exception("Escalones sin guardar")
        for summary in summaries.values():                  # lo leído no se guarda: pasa de guardado a fallo
            lost = summary.get("stored", 0) + sum(summary["skipped"].pop(SAME_PRICE, {}).values())
            if lost:
                summary["skipped"][FAILED] = dict(summary["skipped"].get(FAILED, {}), **{"escalones leídos": lost})
                summary["stored"], summary["by_family"] = 0, {}
        return two_sided, combine(two_sided.iloc[:0])


def _describe(summary: dict) -> str:
    if summary.get("failed"):
        return f"sin leer por un fallo ({summary['failed']})"
    text = f"{summary['stored']} escalones guardados"
    left = [f"{sum(names.values())} {reason}" + ("" if reason == SAME_PRICE else f" ({', '.join(f'{k} {v}' for k, v in names.items())})")
            for reason, names in summary["skipped"].items()]
    return text + (f"; no guardados: {'; '.join(left)}" if left else "")


def summary_text(summaries: Optional[Dict[str, dict]]) -> str:
    """Una línea para el registro de la captura; las casas con la misma lectura van juntas. Vacío si no hubo escaleras."""
    from analysis.odds import HOUSES

    groups: Dict[str, list] = {}
    for house, summary in (summaries or {}).items():
        if summary.get("offers") or summary.get("failed"):
            groups.setdefault(_describe(summary), []).append(HOUSES.get(house, house))
    return "; ".join(f"escaleras {' y '.join(houses)}: {text}" for text, houses in groups.items())


def saved_text(saved: int, summaries: Optional[Dict[str, dict]]) -> str:
    """Para la pantalla: «N cuotas guardadas» y, si la casa trae ofertas de un solo lado, qué hay dentro de esa
    cuenta: cuántas son escalones y cuántas ofertas de un solo lado no se guardaron (sumando las casas), con cada
    motivo. Sin ofertas de un solo lado, lo de siempre."""
    text = f"{saved} cuotas guardadas"
    read_ = [s for s in (summaries or {}).values() if s.get("offers") or s.get("failed")]
    if not saved or not read_:
        return text
    left: Dict[str, int] = {}
    for summary in read_:
        for reason, names in summary["skipped"].items():
            left[reason] = left.get(reason, 0) + sum(names.values())
    parts = [f"{sum(s['stored'] for s in read_)} son escalones «N+» de jugador"]
    if left:
        reasons = ", ".join(f"{n} {reason}" for reason, n in sorted(left.items(), key=lambda item: (-item[1], item[0])))
        parts.append(f"sin guardar {sum(left.values())} ofertas de un solo lado: {reasons}")
    if any(s.get("failed") for s in read_):
        parts.append("escaleras sin leer por un fallo")
    return f"{text} ({'; '.join(parts)})"
