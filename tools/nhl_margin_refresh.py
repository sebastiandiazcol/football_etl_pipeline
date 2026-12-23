"""Valor de liga del hándicap de NHL («por cuántos» se gana): lo enseña, lo guarda y mide cuánto envejece.

Uso:  python -m tools.nhl_margin_refresh                  enseña el valor guardado y el que sale hoy (no escribe)
      python -m tools.nhl_margin_refresh --write          además guarda el de hoy en config/sports/nhl.toml
      python -m tools.nhl_margin_refresh --age-days 30    cuánto se mueve el hándicap con un valor de hace 30 días
      [--data DIR] carpeta de datos (por defecto, la de la app)   [--config RUTA] otro TOML (pruebas)

Se corre a mano cuando se quiera refrescar el valor: no hay tarea programada. Solo lee partidos ya descargados
(`<DIR>/nhl/gold.db`, solo lectura) y no llama a ninguna API. Después de `--write`, el cambio del TOML se publica como
cualquier otro cambio del código para que también lo use la nube.

El valor es un único número para toda la liga: lo que hay que mover (en logit) la parte de las victorias en 60 minutos
que llega por dos o más goles para que la tabla del modelo publicado coincida con lo que pasó en los partidos ya
jugados. Cómo se aprende: `sports/hockey/team_margins.py`.
"""
from __future__ import annotations

import argparse
import dataclasses
import re
import sqlite3
import sys
from pathlib import Path
from typing import List, Optional

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sports.compare import season_games, walk_simple  # noqa: E402
from sports.config import CONFIG_DIR, load_sport  # noqa: E402
from sports.hockey.team_margins import learn_shift  # noqa: E402
from sports.simple_model import league_margins, market_prob, project  # noqa: E402

KEY = "handicap_margins"
LINE = re.compile(rf"^{KEY} = \{{.*\}}[ \t]*$", re.MULTILINE)
LINES = (-1.5, 1.5, -2.5, 2.5)


def team_games(data_dir) -> pd.DataFrame:
    """`team_game` de Gold de NHL, solo lectura."""
    path = Path(data_dir) / "nhl" / "gold.db"
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        return pd.read_sql("select * from team_game", con, parse_dates=["start_utc"])
    finally:
        con.close()


def league_walk(cfg, tg: pd.DataFrame) -> pd.DataFrame:
    """El recorrido del modelo publicado por los partidos guardados (cada partido, solo con lo anterior a él)."""
    d = cfg.raw["dossier"]
    return walk_simple(cfg, tg, float(d["half_life_games"]), float(d["k"]), features=tuple(d.get("features", [])))


def _local_date(cfg, ts) -> str:
    t = pd.Timestamp(ts)
    return (t.tz_localize("UTC") if t.tzinfo is None else t).tz_convert(cfg.timezone).strftime("%Y-%m-%d")


def value_at(cfg, walk: Optional[pd.DataFrame], params: dict, before=None) -> Optional[dict]:
    """{"shift", "learned_until", "games"} con los partidos del recorrido anteriores a `before` (todos si es None).
    None si todavía no hay `shift_min_games` partidos decididos en 60 minutos."""
    if walk is None or len(walk) == 0:
        return None
    part = walk if before is None else walk[pd.to_datetime(walk["start_utc"]) < pd.Timestamp(before)]
    shift, games = learn_shift(part, float(params["shift_prior_sd"]))
    if games < int(params["shift_min_games"]):
        return None
    return {"shift": round(float(shift), 4), "learned_until": _local_date(cfg, part["start_utc"].max()), "games": int(games)}


def as_learned_before(cfg, proj, walk_before: Optional[pd.DataFrame], params: Optional[dict] = None):
    """La proyección con el valor de liga que se habría guardado justo antes de ese partido: `walk_before` es el
    recorrido solo con partidos anteriores a él. Sin partidos suficientes queda sin corregir. Una proyección que no
    trae valor de liga (otro deporte, o NHL sin `handicap_margins`) vuelve tal cual.
    Para medir con partidos ya jugados (`tools/market_backtest.py`): el valor de la configuración ya vio sus resultados."""
    if proj.margin_shift is None:
        return proj
    if params is None:
        from sports.hockey.team_engine import load_params

        params = load_params()["margins"]
    value = value_at(cfg, walk_before, params)
    if value is None:
        return dataclasses.replace(proj, margin_shift=None, margin_games=0, margin_until=None)
    return dataclasses.replace(proj, margin_shift=value["shift"], margin_games=value["games"], margin_until=value["learned_until"])


def config_line(value: dict) -> str:
    return (f'{KEY} = {{ shift = {float(value["shift"]):.4f}, learned_until = "{value["learned_until"]}", '
            f'games = {int(value["games"])} }}')


def rewrite(text: str, value: dict) -> str:
    """El TOML con la línea del valor cambiada y todo lo demás igual. ValueError si la línea no está una sola vez."""
    found = LINE.findall(text)
    if len(found) != 1:
        raise ValueError(f"se esperaba una sola línea «{KEY} = {{ … }}» en la configuración y hay {len(found)}")
    return LINE.sub(lambda _: config_line(value), text)


def staleness(cfg, tg: pd.DataFrame, walk: pd.DataFrame, params: dict, age_days: int) -> dict:
    """Cuánto cambia el hándicap si el valor tiene `age_days` días: el de hoy contra el que se habría aprendido
    entonces, en los partidos guardados desde aquel día. Solo usa lo que el modelo decía antes de cada partido, no su
    resultado. `moves`: por línea, cambio medio y máximo en puntos porcentuales (los dos equipos de cada partido)."""
    last = pd.Timestamp(pd.to_datetime(walk["start_utc"]).max())
    cut = last - pd.Timedelta(days=int(age_days))
    old, new = value_at(cfg, walk, params, before=cut), value_at(cfg, walk, params)
    out = {"old": old, "new": new, "cut": cut, "games": 0, "moves": None, "detail": None}
    if old is None or new is None:
        return out
    d = cfg.raw["dossier"]
    hl, k, feats = float(d["half_life_games"]), float(d["k"]), tuple(d.get("features", []))
    starts = pd.to_datetime(walk["start_utc"])
    rows = []
    for g in season_games(cfg, tg).sort_values("start_utc").itertuples(index=False):
        if pd.Timestamp(g.start_utc) < cut:
            continue
        p = project(cfg, tg, int(g.home_id), int(g.away_id), g.start_utc, hl, k, walk=walk[starts < g.start_utc], features=feats,
                    min_games=int(d["min_games_publish"]))
        if p.status != "ok":
            continue
        a, b = (dataclasses.replace(p, margin_shift=v["shift"]) for v in (old, new))
        row = {"game_id": int(g.game_id), "start_utc": g.start_utc, "home_id": int(g.home_id), "away_id": int(g.away_id)}
        for side in ("home", "away"):
            for line in LINES:
                row[f"{side}_{line:g}"] = abs(market_prob(b, "spread", "game", side, line) - market_prob(a, "spread", "game", side, line)) * 100
        rows.append(row)
    detail = pd.DataFrame(rows)
    if detail.empty:
        return out
    moves = []
    for line in LINES:
        both = pd.concat([detail[f"home_{line:g}"], detail[f"away_{line:g}"]])
        moves.append({"line": line, "rows": int(len(both)), "mean": float(both.mean()), "max": float(both.max())})
    return {**out, "games": int(len(detail)), "moves": pd.DataFrame(moves), "detail": detail}


def _text(value: Optional[dict]) -> str:
    if not value:
        return "ninguno (el hándicap sale de la tabla sin corregir)"
    return f"{value['shift']:+.4f} · {value['games']} partidos decididos en 60 minutos · hasta el {value['learned_until']}"


def _line_text(line: float) -> str:
    return f"{'+' if line > 0 else '−'}{abs(line):g}"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Valor de liga del hándicap de NHL: enseñar, guardar, medir cuánto envejece.")
    parser.add_argument("--data", default=None, help="carpeta de datos (por defecto, la de la app)")
    parser.add_argument("--config", default=str(CONFIG_DIR / "nhl.toml"), help="TOML donde vive el valor")
    parser.add_argument("--write", action="store_true", help="guardar el valor de hoy en la configuración")
    parser.add_argument("--age-days", type=int, default=0, help="medir cuánto se mueve el hándicap con un valor de hace N días")
    args = parser.parse_args(argv)
    from sports.hockey.team_engine import load_params
    from sports.storage import _data_dir

    cfg, params = load_sport("nhl"), load_params()["margins"]
    config = Path(args.config)
    text = config.read_text(encoding="utf-8")
    import tomllib

    stored_cfg = dataclasses.replace(cfg, raw=tomllib.loads(text))
    stored = league_margins(stored_cfg)
    stored = {"shift": stored["margin_shift"], "learned_until": stored["margin_until"], "games": stored["margin_games"]} if stored else None
    tg = team_games(args.data or _data_dir())
    walk = league_walk(cfg, tg)
    today = value_at(cfg, walk, params)
    print(f"Valor guardado: {_text(stored)}")
    print(f"Valor de hoy:   {_text(today) if today else 'todavía no se puede calcular'}")
    if args.age_days:
        age = staleness(cfg, tg, walk, params, args.age_days)
        print(f"\nCon un valor de hace {args.age_days} días (aprendido antes del {age['cut']:%Y-%m-%d}): {_text(age['old'])}")
        if age["moves"] is None:
            print("No hay con qué comparar: entonces aún no había partidos suficientes.")
        else:
            print(f"Cambio del hándicap en los {age['games']} partidos guardados desde entonces (puntos porcentuales; lo que el "
                  "modelo decía antes de cada partido, sin usar su resultado):")
            for r in age["moves"].itertuples(index=False):
                print(f"  hándicap {_line_text(r.line)}: cambio medio {r.mean:.2f} puntos, máximo {r.max:.2f} ({r.rows} filas)")
    if today is None:
        print(f"\nNo hay {int(params['shift_min_games'])} partidos decididos en 60 minutos: no se guarda nada y el hándicap "
              "sigue con lo que diga la configuración.")
        return 1 if args.write else 0
    if stored is not None and config_line(stored) == config_line(today):
        print("\nLa configuración ya está al día: no hay nada que cambiar.")
        return 0
    if not args.write:
        print("\nPara guardarlo: python -m tools.nhl_margin_refresh --write")
        return 0
    with open(config, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(rewrite(text, today))
    print(f"\nGuardado en {config}: {config_line(today)}")
    print("Publícalo como cualquier otro cambio para que también lo use la nube.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
