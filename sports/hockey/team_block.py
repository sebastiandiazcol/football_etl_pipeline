"""Lo que el dossier de NHL enseña del motor de equipos (`sports/hockey/team_engine.py`), en tres piezas:

- la nota del hándicap: con qué valor de liga se corrigió «por cuántos goles se gana», con cuántos partidos se aprendió
  y hasta qué día; o que falta, y entonces el hándicap es el cálculo publicado;
- los conteos esperados de cada equipo: tiros a puerta y, donde hay jugada a jugada, intentos de tiro y tiros a puerta
  del primer periodo. Son información: cada uno con el modelo que lo hizo y los partidos del equipo, sin porcentaje.
  Donde no hay dato, la tabla dice por qué;
- la fila de «De dónde sale cada dato» con la edad del valor de liga;
- el «Cálculo» de las filas de hándicap de la sección de selecciones (`row_calc`): no son el cálculo de equipo a secas.

`fill` calcula una vez por exportación y deja el resultado en la vista (`team_counts`); `lines` y `source_rows` solo
escriben lo que ya viaja. La jugada a jugada vive en el Silver de este equipo y no se sube: en la nube solo está la de
los partidos recién bajados, y con tan pocos el motor no da intentos ni periodos (y lo dice).
"""
from __future__ import annotations

import logging
from typing import List, Optional

import pandas as pd

from sports.hockey import team_engine
from sports.hockey.team_features import add_team_features, pbp_team_features

log = logging.getLogger(__name__)

TITLE = "### Hándicap y conteos esperados"
REFRESH = "python -m tools.nhl_margin_refresh --write"
ROWS = (("sog", "Tiros a puerta del partido"),
        ("attempts", "Intentos de tiro (a puerta, desviados y bloqueados)"),
        ("sog_p1", "Tiros a puerta en el 1.er periodo"))


# ----------------------------------------------------------------------------- calcular (una vez por exportación)

def local_plays(cfg) -> Optional[pd.DataFrame]:
    """La jugada a jugada guardada en este equipo (Silver local). None si no hay ninguna o no se puede leer."""
    from sports.storage import get_engines

    try:
        plays = pd.read_sql("select game_id, period, type_name, type_id, competitor_num, comment from pbp_event",
                            get_engines(cfg.key).silver)
    except Exception as exc:  # noqa: BLE001 - sin jugada a jugada, los conteos que la necesitan salen vacíos y lo dicen
        log.warning("Sin jugada a jugada local: %s", type(exc).__name__)
        return None
    return plays if len(plays) else None


def _cell(dist: team_engine.CountDist) -> dict:
    return {"mean": None if dist.mean is None else float(dist.mean), "n": int(dist.n), "model": dist.model, "note": dist.note}


def _counts(cfg, view: dict, tg: pd.DataFrame, pg: Optional[pd.DataFrame], plays: Optional[pd.DataFrame]) -> dict:
    table = add_team_features(tg, pbp_team_features(plays)) if plays is not None and len(plays) else tg
    # el recorrido de producción solo sirve a los goles; los conteos no lo usan y aquí se ahorra
    res = team_engine.predict(cfg, team_engine.load_params(), table, pg, int(view["home"]["id"]), int(view["away"]["id"]),
                              view["start_utc"], walk=pd.DataFrame())
    if res.status != "ok":
        return {"status": res.status, "reason": res.reason, "model": res.model, "rows": []}
    no_period = {"mean": None, "n": None, "model": res.model, "note": res.period_shots_note}
    first = res.period_shots.get(1)
    by_key = {"sog": res.shots, "attempts": res.attempts,
              "sog_p1": first if first else {"home": None, "away": None}}
    rows = [{"key": key, "label": label,
             **{side: _cell(by_key[key][side]) if by_key[key][side] is not None else dict(no_period) for side in ("home", "away")}}
            for key, label in ROWS]
    return {"status": "ok", "reason": "", "model": res.model, "rows": rows}


def fill(cfg, view: dict, tg: pd.DataFrame, pg: Optional[pd.DataFrame], plays: Optional[pd.DataFrame] = None) -> dict:
    """La vista con `team_counts`: los conteos esperados del partido con lo jugado antes de su inicio. `plays`: la
    jugada a jugada (`local_plays`); sin ella no hay intentos ni primer periodo. Otro deporte: la misma vista.
    Nunca impide exportar: si el cálculo falla, la vista lleva el motivo y el dossier sale sin conteos."""
    if cfg.key != "nhl":
        return view
    try:
        counts = _counts(cfg, view, tg, pg, plays)
    except Exception as exc:  # noqa: BLE001 - los conteos son información: un fallo aquí no tumba el dossier
        log.exception("Sin conteos esperados del motor de equipos")
        counts = {"status": "error", "reason": f"no se pudieron calcular: {type(exc).__name__}", "model": "", "rows": []}
    return {**view, "team_counts": counts}


# ----------------------------------------------------------------------------- escribir

def _day(value) -> str:
    return f"{pd.Timestamp(value):%d/%m/%Y}"


def _age_days(cfg, view: dict, proj) -> int:
    """Días entre el último partido con que se aprendió el valor de liga y el día (de Colombia) de este partido."""
    from sports.dossier import local_day

    return int((local_day(cfg, view["start_utc"]).date() - pd.Timestamp(proj.margin_until).date()).days)


def _handicap_lines(proj) -> List[str]:
    if proj.status != "ok":
        return []
    if proj.margin_shift is None:
        return ["- Hándicap: falta el valor de liga que corrige «por cuántos goles se gana» (`handicap_margins` en "
                "config/sports/nhl.toml), así que sale del cálculo publicado, que pone de más los partidos que acaban por un gol "
                f"exacto. Se calcula con `{REFRESH}`.", ""]
    side = str(team_engine.load_params()["margins"].get("side_note") or "")
    return [f"- Hándicap: «por cuántos goles se gana» va corregido con un valor de liga de {proj.margin_shift:+.2f} (en logit), "
            f"aprendido con {proj.margin_games} partidos decididos en 60 minutos, hasta el {_day(proj.margin_until)}. La tabla del "
            "modelo ponía de más los partidos que acaban por un gol exacto: no cuenta los goles a portería vacía. Quién gana, el "
            "empate a 60 minutos y los totales no cambian.",
            *([f"- {side}"] if side else []), ""]


def row_calc(cfg, proj, row: dict) -> dict:
    """«Cálculo» propio de una fila de hándicap de NHL corregida con el valor de liga: el de equipo que ya trae la fila
    (`calc`, `calc_name`, `calc_why`) más la corrección y su porqué. Cualquier otra fila, otro deporte o sin valor de
    liga: vacío, y la fila conserva el suyo."""
    if cfg.key != "nhl" or row.get("family") != "spread" or proj.margin_shift is None:
        return {}
    tag, cut = str(row["calc"]), " (sin portero)"
    tag = f"{tag[:-len(cut)]}+márgenes{cut}" if tag.endswith(cut) else f"{tag}+márgenes"
    return dict(calc=tag,
                calc_name=f"{row['calc_name']}; «por cuántos goles se gana» corregido con un valor de liga de "
                          f"{proj.margin_shift:+.2f} ({proj.margin_games} partidos, hasta el {_day(proj.margin_until)})",
                calc_why=f"{row['calc_why']}; la tabla del modelo pone de más los partidos que acaban por un gol exacto")


def lines(cfg, view: dict, proj) -> List[str]:
    """Bloque de la sección 7 del dossier de NHL: la nota del hándicap y la tabla de conteos esperados. Otro deporte: nada."""
    if cfg.key != "nhl":
        return []
    from sports.dossier import SIN, _table, f

    out = [TITLE, "", *_handicap_lines(proj)]
    counts = view.get("team_counts")
    if not counts:
        return out + ["- Conteos esperados: no se calcularon en esta exportación.", ""]
    if counts["status"] != "ok":
        return out + [f"- Conteos esperados: {SIN} ({counts['reason']}).", ""]
    cell = lambda c: SIN if c["mean"] is None else f"{f(c['mean'])} (n={c['n']})"  # noqa: E731
    both = lambda r, key: "; ".join(dict.fromkeys(x for x in (r["home"][key], r["away"][key]) if x)) or "—"  # noqa: E731
    table = _table(["Conteo", view["home"]["name"], view["away"]["name"], "Modelo", "Nota"],
                   [[r["label"], cell(r["home"]), cell(r["away"]), both(r, "model"), both(r, "note")] for r in counts["rows"]])
    return out + ["Conteos esperados por el motor de equipos. Son información para leer el partido: no son probabilidades ni "
                  "líneas, y no entran en las selecciones. «n» = partidos del equipo con ese dato.", "", *table.split("\n"), ""]


def source_rows(cfg, view: dict, proj) -> List[tuple]:
    """Fila de «De dónde sale cada dato»: de cuándo es el valor de liga del hándicap, y si ya toca actualizarlo."""
    if cfg.key != "nhl" or proj.status != "ok":
        return []
    name = "Hándicap: valor de liga de «por cuántos goles se gana»"
    if proj.margin_shift is None:
        return [(name, "NO está en la configuración", f"el hándicap sale del cálculo publicado; se calcula con `{REFRESH}`")]
    age = _age_days(cfg, view, proj)
    limit = int(team_engine.load_params()["margins"]["stale_after_days"])
    when = f"aprendido con {proj.margin_games} partidos, hasta el {_day(proj.margin_until)}"
    if age > 0:
        when += f" ({age} día{'' if age == 1 else 's'} antes de este partido)"
    if age > limit:
        when += f"; tiene más de {limit} días: actualízalo con `{REFRESH}`"
    return [(name, "cálculo propio con los partidos ya jugados de la temporada", when)]
