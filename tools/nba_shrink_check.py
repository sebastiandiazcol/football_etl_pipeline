# tools/nba_shrink_check.py
"""Freno (`k`) del modelo publicado de la NBA: qué pasaría con otro valor, en partidos ya descargados.

Uso:  python tools/nba_shrink_check.py [--data CARPETA] [--cut 2026-12-10] [--look] [--candidates 5,10,15,20,30,40,60]
                                        [--jobs 2] [--cache CARPETA | --no-cache] [--resamples 20000]

El modelo publicado (`sports.simple_model`) acerca a cada equipo a la media de la liga con un freno `k`, que está en
`config/sports/nba.toml` (`[dossier] k`). Esta herramienta no toca ese archivo ni la app: llama al código de producción
con cada candidato, como lo llama el dossier, y cada partido solo con lo anterior al primer partido de su día.

1. Elige con los partidos de selección (los anteriores a `--cut`) y con una sola cuenta: la media de las cuatro familias
   del partido entero (total, hándicap, total de cada equipo y ganador; cada familia pesa lo mismo) en log loss sobre la
   escalera de cuantiles. Gana el menor; si empatan, el más cercano al de hoy. Mientras elige, a los candidatos no se les
   pide ningún partido posterior al corte.
2. Solo con `--look` abre los partidos de prueba, y solo para el elegido contra el de hoy: las cuatro familias en las dos
   escaleras, CRPS y error absoluto, con intervalo 90 % (`tools/nba_team_check.py: compare`). «Se sostiene» únicamente si
   la cuenta de las cuatro familias mejora con el intervalo fuera de 0 en las dos escaleras y ninguna familia empeora con
   el intervalo fuera de 0. Esos partidos ya se miraron al medir el motor: lo que diga no es un veredicto nuevo; el
   siguiente sale de partidos jugados después.
3. Dice lo que vería cambiar el usuario (puntos esperados, probabilidad del ganador, favoritos que cambian) y, aparte, cómo
   queda el paso 1 (`sports/basketball/team_markets.py`) alrededor de las medias del elegido.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import warnings
from pathlib import Path
from typing import Dict, Tuple

import numpy as np
import pandas as pd

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
warnings.filterwarnings("ignore")

from sports.basketball import team_engine as TE  # noqa: E402
from tools import nba_team_check as check  # noqa: E402

CANDIDATES = (5.0, 10.0, 15.0, 20.0, 30.0, 40.0, 60.0)
FAMILY = {"total": "total", "margin": "hándicap", "home": "total por equipo", "away": "total por equipo"}
FAMILIES = ("total", "hándicap", "total por equipo", "ganador")
STEP_ONE = {"1.ª mitad (todo)": (("h1",), TE.VARIABLES), "1.er cuarto (todo)": (("q1",), TE.VARIABLES),
            "1.ª mitad y 1.er cuarto (todo)": (("h1", "q1"), TE.VARIABLES), "mitades y cuartos (todo)": (check.PERIODS, TE.VARIABLES),
            "partido: total por equipo": (("game",), check.TEAMS)}
STRONG = 0.70                                  # desde aquí apuesta el usuario


def name(k: float) -> str:
    return f"k{k:g}"


def label(candidate: str) -> str:
    return candidate.replace("k", "k ")


def _number(x: float, digits: int = 2) -> str:
    return f"{x:.{digits}f}".replace(".", ",")


# ----------------------------------------------------------------------------- pérdidas, criterio y elección

def score(result: dict, candidates: Dict[str, dict], games: pd.DataFrame) -> pd.DataFrame:
    """Una fila por partido, escalera y mercado del partido entero (total, margen, cada equipo y ganador) con las pérdidas
    de cada candidato y de la liga, en las mismas líneas que usa `tools/nba_team_check.py`."""
    out = []
    for g in games.itertuples(index=False):
        models = {"liga": result["projections"]["liga"][g.game_id], **{n: found[g.game_id] for n, found in candidates.items()}}
        _, markets = check._score(g, models, result["day_lines"][g.game_id], scopes=("game",))
        for market in markets:
            market["family"] = FAMILY[market["variable"]]
        won = float(g.pts > g.opp_pts)
        for ladder in check.LADDERS:
            row = dict(game_id=g.game_id, start_utc=g.start_utc, ladder=ladder, scope="game", variable="winner", y=won, family="ganador")
            for n, model in models.items():
                p = float(np.clip(check._home_win(model), 1e-6, 1 - 1e-6))
                row[f"logloss_{n}"], row[f"brier_{n}"] = float(-(won * np.log(p) + (1 - won) * np.log(1 - p))), (p - won) ** 2
            markets.append(row)
        out += markets
    return pd.DataFrame(out)


def criterion(rows: pd.DataFrame) -> pd.DataFrame:
    """Una fila por partido y escalera: la media de sus cuatro familias en log loss; cada familia pesa lo mismo."""
    names = [c for c in rows.columns if c.startswith("logloss_")]
    by_family = rows.groupby(["game_id", "start_utc", "ladder", "family"], as_index=False)[names].mean()
    return by_family.groupby(["game_id", "start_utc", "ladder"], as_index=False)[names].mean()


def choose(rows: pd.DataFrame) -> Tuple[str, pd.DataFrame]:
    """(elegido, tabla). El elegido es el candidato con menor criterio en la escalera de cuantiles (si empatan, el primero).
    La tabla, una fila por candidato: el criterio en cada escalera y cada familia en la de cuantiles."""
    c = criterion(rows)
    names = [col[len("logloss_"):] for col in c.columns if col.startswith("logloss_")]
    columns = [f"logloss_{n}" for n in names]
    table = pd.DataFrame({ladder: c.loc[c["ladder"] == ladder, columns].mean().to_numpy() for ladder in check.LADDERS}, index=names)
    quantiles = rows[rows["ladder"] == "cuantiles"]
    for family in FAMILIES:
        table[family] = quantiles.loc[quantiles["family"] == family, columns].mean().to_numpy()
    return table.loc[[n for n in names if n != "liga"], "cuantiles"].idxmin(), table


def holds(verdicts: dict) -> bool:
    """La regla fijada antes de mirar: el criterio mejora con el intervalo fuera de 0 en las dos escaleras y ninguna
    familia empeora con el intervalo fuera de 0 en ninguna. `verdicts`: {(qué, escalera): veredicto de `check.compare`}."""
    return all(verdicts.get(("criterio", ladder)) == "mejor" for ladder in check.LADDERS) and "peor" not in verdicts.values()


def changes(games: pd.DataFrame, a: dict, b: dict) -> pd.DataFrame:
    """Lo que cambia en cada partido al pasar del modelo `a` al `b` (proyecciones del modelo publicado): puntos esperados
    (48 minutos), probabilidad de que gane el local, si cambia el favorito y si cada uno lo da con 70 % o más."""
    out = []
    for g in games.itertuples(index=False):
        pa, pb = a[g.game_id], b[g.game_id]
        wa, wb, won = check._home_win(pa), check._home_win(pb), g.pts > g.opp_pts
        out.append(dict(game_id=g.game_id, total=(pb.mu_h + pb.mu_a) - (pa.mu_h + pa.mu_a), margin=(pb.mu_h - pb.mu_a) - (pa.mu_h - pa.mu_a),
                        home=pb.mu_h - pa.mu_h, away=pb.mu_a - pa.mu_a, winner=wb - wa, flip=(wa > 0.5) != (wb > 0.5),
                        strong_a=max(wa, 1 - wa) >= STRONG, strong_b=max(wb, 1 - wb) >= STRONG,
                        hit_a=(wa > 0.5) == won, hit_b=(wb > 0.5) == won))
    return pd.DataFrame(out)


def changes_text(c: pd.DataFrame, a: str, b: str) -> list:
    def moved(values, digits=2) -> str:
        v = np.abs(np.asarray(values, float))
        return f"cambia {_number(v.mean(), digits)} de media (9 de cada 10 partidos, menos de {_number(np.quantile(v, 0.9), digits)}; " \
               f"máximo {_number(v.max(), max(digits - 1, 1))})"
    picks = lambda who: f"{int(c[f'strong_{who}'].sum())} (acertó {int((c[f'strong_{who}'] & c[f'hit_{who}']).sum())})"  # noqa: E731
    return [f"  lo que vería cambiar el usuario al pasar de {a} a {b}, en {len(c)} partidos:",
            f"    total esperado (puntos): {moved(c['total'])}",
            f"    margen esperado (puntos): {moved(c['margin'])}",
            f"    puntos esperados de un equipo: {moved(np.r_[c['home'], c['away']])}",
            f"    probabilidad del ganador: {moved(c['winner'], 3)}",
            f"    el favorito cambia en {int(c['flip'].sum())} de {len(c)} partidos",
            f"    ganadores con {STRONG:.0%} o más".replace("%", " %") + f": {a} da {picks('a')}; {b} da {picks('b')}"]


# ----------------------------------------------------------------------------- el estudio

def _step_one(result: dict, table: pd.DataFrame, base: TE.TeamParams, full: dict, min_pool: int) -> tuple:
    """El paso 1 alrededor de las medias del elegido, al lado del paso 1 de hoy, de los números del elegido a partes
    iguales, de la liga y del motor: (líneas, mercados) de todos los partidos evaluados."""
    rows = TE.season_rows(table, pd.Timestamp.max)
    around = check.around_published(result["means"], full, rows, base, min_pool)
    lines, markets = [], []
    for g in result["games"].itertuples(index=False):
        models = {n: result["projections"][n][g.game_id] for n in ("liga", "hoy", "paso1", "motor")}
        models.update({"partes": full[g.game_id], "paso1k": around[g.game_id]})
        a, b = check._score(g, models, result["day_lines"][g.game_id])
        lines.extend(a)
        markets.extend(b)
    return pd.DataFrame(lines), pd.DataFrame(markets)


def study(table: pd.DataFrame, base: TE.TeamParams, cut: pd.Timestamp, candidates=CANDIDATES, jobs: int = 1, cache=None,
          look: bool = False, **sizes) -> dict:
    """Elige el freno con los partidos anteriores a `cut` y, con `look`, mira una vez los posteriores (solo el elegido
    contra el publicado). Devuelve lo medido; `report` lo convierte en texto."""
    from sports.config import load_sport

    result = check.run(table, base, jobs=jobs, cache=cache, **sizes)
    means, games = result["means"], result["games"]
    published = name(float(load_sport("nba").raw["dossier"]["k"]))
    early = means[means["start_utc"] < cut]
    key = check._key(table, base, sorted(sizes.items()), str(cut))
    found = {}
    for k in candidates:
        found[name(k)] = (result["projections"]["hoy_all"] if name(k) == published else
                          check._cached(cache, f"today_{name(k)}_antes_{key}.pkl", lambda k=k: check.today(table, early, jobs, k=k)))
    selection = score(result, found, games[games["start_utc"] < cut])
    best, chosen_with = choose(selection)
    out = dict(result=result, cut=cut, candidates=found, published=published, selection=selection, best=best, table=chosen_with,
               look=None)
    if look and best != published:
        k = float(best[1:])
        full = check._cached(cache, f"today_{best}_todo_{key}.pkl", lambda: check.today(table, means, jobs, k=k))
        rows = score(result, {published: found[published], best: full}, games)
        lines, markets = _step_one(result, table, base, full, sizes.get("min_pool", 60))
        out["look"] = dict(rows=rows, full=full, changes=changes(games, found[published], full), lines=lines, markets=markets)
    return out


# ----------------------------------------------------------------------------- informe

def _selection(s: dict) -> list:
    games, table = s["result"]["games"], s["table"]
    early = games[games["start_utc"] < s["cut"]]
    out = [f"=== selección: {len(early)} partidos, del {early['start_utc'].min():%Y-%m-%d} al {early['start_utc'].max():%Y-%m-%d} "
           "(solo con estos se elige) ===", "",
           "  log loss. Criterio = media de las cuatro familias; se elige el menor en la escalera de cuantiles",
           f"    {'':12s}{'criterio':>10s}{'criterio':>10s}   |  en la escalera de cuantiles",
           f"    {'':12s}{'cuantiles':>10s}{'liga':>10s}   |  " + "".join(f"{f:>18s}" for f in FAMILIES)]
    for candidate, r in table.iterrows():
        mark = " (hoy)" if candidate == s["published"] else " (referencia)" if candidate == "liga" else ""
        chosen = "   <- elegido" if candidate == s["best"] else ""
        out.append(f"    {label(candidate) + mark:14s}{r['cuantiles']:8.4f}{r['liga']:10.4f}   |  " +
                   "".join(f"{r[f]:18.4f}" for f in FAMILIES) + chosen)
    c = criterion(s["selection"])
    if s["best"] != s["published"]:
        gap = "; ".join(f"{check.LADDER_TEXT[ladder]}: {check._gap(c[c['ladder'] == ladder], s['published'], s['best'], 'logloss')}"
                        for ladder in check.LADDERS)
        out += ["", f"  elegido: {label(s['best'])}. Contra {label(s['published'])} en estos mismos partidos (con ellos se eligió: no "
                f"vale como comprobación): {gap}"]
    else:
        out += ["", f"  elegido: {label(s['best'])}, el de hoy: en selección ningún otro freno da un criterio menor."]
    return out


def _versus(rows: pd.DataFrame, a: str, b: str) -> Tuple[list, dict]:
    """Tabla del elegido contra el de hoy en unos partidos, y los veredictos que usa la regla."""
    c, verdicts = criterion(rows), {}
    head = f"    {'':20s}" + "".join(f"{text:44s}" for text in (*(check.LADDER_TEXT[ladder] for ladder in check.LADDERS),
                                                                "CRPS (sin líneas)", "error absoluto de la media"))
    out = [f"  {label(b)} − {label(a)}; log loss en las dos escaleras, CRPS y error absoluto [90 %]", head]
    cells = []
    for ladder in check.LADDERS:
        r = check.compare(c[c["ladder"] == ladder], a, b, "logloss")
        verdicts[("criterio", ladder)] = r["verdict"]
        cells.append(check._interval(r))
    out.append(f"    {'las cuatro familias':20s}" + "".join(f"{cell:44s}" for cell in cells))
    for family in FAMILIES:
        d, cells = rows[rows["family"] == family], []
        for ladder in check.LADDERS:
            r = check.compare(d[d["ladder"] == ladder], a, b, "logloss")
            verdicts[(family, ladder)] = r["verdict"]
            cells.append(check._interval(r))
        one = d[d["ladder"] == check.LADDERS[0]]
        cells += ["—" if family == "ganador" else check._gap(one, a, b, metric, 3) for metric in ("crps", "abs")]
        out.append(f"    {family:20s}" + "".join(f"{cell:44s}" for cell in cells))
    return out, verdicts


def _step_one_text(lines: pd.DataFrame, markets: pd.DataFrame, best: str) -> list:
    pairs = (("paso1", "paso1k"), ("partes", "paso1k"), ("liga", "paso1k"), ("motor", "paso1k"))
    names = {"paso1": "paso 1 de hoy", "partes": f"{label(best)} a partes iguales", "liga": "liga", "motor": "motor"}
    out = [f"  el paso 1 alrededor de las medias de {label(best)} (se decidió mirarlo después de ver el paso 1 de hoy: exploratorio)"]
    for metric, title, ladders in (("logloss", "log loss", check.LADDERS), ("crps", "CRPS (sin líneas)", check.LADDERS[:1])):
        for ladder in ladders:
            d = markets[markets["ladder"] == ladder]
            where = f", {check.LADDER_TEXT[ladder]}" if metric == "logloss" else ""
            out += [f"    {title}{where}",
                    f"      {'':32s}{'paso 1 con ' + label(best):>16s}  |  " + "".join(f"{'− ' + names[a]:44s}" for a, _ in pairs)]
            for family, (scopes, variables) in STEP_ONE.items():
                f = d[d["scope"].isin(scopes) & d["variable"].isin(variables)]
                out.append(f"      {family:32s}{f[f'{metric}_paso1k'].mean():16.4f}  |  " +
                           "".join(f"{check._gap(f, a, b, metric):44s}" for a, b in pairs))
    out.append("    donde apuesta el usuario (70 % o más a un lado; cuantiles 20 a 80 % de los partidos anteriores)")
    for text, scopes, variables in (("1.ª mitad", ("h1",), TE.VARIABLES), ("1.er cuarto", ("q1",), TE.VARIABLES),
                                    ("partido: total por equipo", ("game",), check.TEAMS)):
        for model, who in (("paso1k", f"paso 1 con {label(best)}"), ("paso1", "paso 1 de hoy")):
            b = check.user_bets(lines, model, scopes, variables)
            out.append(f"      {text:28s}{who:18s}" + (f"n {b['n']:5d} en {b['games']:3d} partidos   dice {b['says']:.3f}   pasa "
                                                        f"{b['happens']:.3f}   pasa − dice {b['text']}" if b["n"] else "nunca llega a 70 %"))
    return out


def report(s: dict) -> str:
    games, cut = s["result"]["games"], s["cut"]
    out = [f"Freno del modelo publicado: candidatos {', '.join(label(c) for c in s['candidates'])}; hoy se publica {label(s['published'])}. "
           f"Código de producción; intervalos 90 % con {check.RESAMPLES} remuestreos de partidos enteros.", ""] + _selection(s)
    if s["look"] is None:
        why = "el elegido es el de hoy: no hay nada que comparar" if s["best"] == s["published"] else "falta --look"
        return "\n".join(out + ["", f"Los partidos desde el {cut:%Y-%m-%d} siguen sin mirar para los candidatos ({why})."])
    look, a, b = s["look"], s["published"], s["best"]
    late = games[games["start_utc"] >= cut]
    out += ["", f"=== prueba: {len(late)} partidos, del {late['start_utc'].min():%Y-%m-%d} al {late['start_utc'].max():%Y-%m-%d}. "
            "Partidos ya mirados por quien hizo el motor, por la revisión y por la coordinación: no es un veredicto nuevo ===", ""]
    pick = lambda d, ids: d[d["game_id"].isin(set(ids))]  # noqa: E731
    table, verdicts = _versus(pick(look["rows"], late["game_id"]), a, b)
    good = holds(verdicts)
    out += table + ["", "  regla fijada antes de mirar: se sostiene solo si las cuatro familias juntas mejoran con el intervalo fuera de 0 "
                    "en las dos escaleras y ninguna familia empeora con el intervalo fuera de 0.",
                    "  resultado: " + ("SE SOSTIENE en estos partidos ya mirados; el veredicto limpio sale de partidos jugados después."
                                       if good else "NO SE MUESTRA: con estos partidos no se puede decir que el freno elegido sea mejor."), ""]
    out += _step_one_text(pick(look["lines"], late["game_id"]), pick(look["markets"], late["game_id"]), b)
    out += ["", f"=== todo: {len(games)} partidos (los de selección, con los que se eligió, y los de prueba) ===", ""]
    out += _versus(look["rows"], a, b)[0] + [""] + changes_text(look["changes"], label(a), label(b)) + [""]
    out += _step_one_text(look["lines"], look["markets"], b)
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=os.environ.get("FOOTBALL_DATA_DIR") or str(Path(__file__).resolve().parents[1] / "data"),
                    help="carpeta de datos (la que contiene nba/gold.db)")
    ap.add_argument("--cut", default="2026-12-10", help="primer día de la prueba (UTC)")
    ap.add_argument("--look", action="store_true", help="abre los partidos de prueba para el elegido contra el de hoy")
    ap.add_argument("--candidates", default=",".join(f"{k:g}" for k in CANDIDATES))
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--cache", default=str(Path(tempfile.gettempdir()) / "nba_team_check"))
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--resamples", type=int, default=check.RESAMPLES, help="remuestreos de cada intervalo")
    a = ap.parse_args()
    check.RESAMPLES = a.resamples
    s = study(check.load_table(a.data), TE.load_params(), pd.Timestamp(a.cut), tuple(float(k) for k in a.candidates.split(",")),
              jobs=a.jobs, cache=None if a.no_cache else a.cache, look=a.look)
    print(report(s))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
