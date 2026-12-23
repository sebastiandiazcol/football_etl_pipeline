# sports/quality.py
"""Controles de calidad de Gold NBA/NHL: qué no cuadra entre el marcador, los períodos, el equipo y sus jugadores.

Aquí solo se compara y se marca. Cada marca dice el partido, el equipo, el jugador (si aplica), la estadística, el
control que falló y los números que no cuadran. `apply_marks` anota las marcas en la columna `quality_flags` de
`team_game` y `player_game` y, si `exclude` es cierto, deja nulo lo que se demuestra que está mal, y solo eso:

- jugadores que no suman el equipo (NBA, con el mapa de tiros): si a un jugador con tiros en el mapa le falta la fila,
  el total del equipo y las filas presentes están bien: se avisa y no se anula nada (`missing_player_row`); si la fila
  de un jugador trae menos tiros que su mapa y eso es justo lo que le falta al equipo, se excluye esa fila entera y
  ninguna más (`truncated_row`); si los puntos de un jugador no salen de sus tiros y esa casilla explica la diferencia
  entera, se excluye esa casilla;
- sin culpable a la vista: esa estadística queda nula en los jugadores de ese equipo y partido (y lo que se calcula
  con ella); la fila del equipo se conserva y se marca, porque su total coincide con el marcador;
- un jugador cuyos puntos no salen de sus tiros, o con más minutos que el partido: esa casilla queda nula;
- períodos que no suman el marcador final: quedan nulos los períodos, nunca el marcador.

Ningún valor se pierde: `apply_marks` devuelve además la tabla `excluded_value`, con cada casilla que dejó nula, su
valor original, la regla y los números. Se guarda en Gold y se publica con las filas.

Hay marcas que solo avisan y no anulan nada (`excluded` falso): partido sin jugadores o sin hoja de equipo, minutos
del equipo que no dan la duración del partido, jugador repetido o paradas que no cuadran con los tiros en contra.

Nunca se toca `in_model` ni el marcador: sacar un partido entero bajaría la muestra del equipo y la app lo leería
como «muestra incompleta» (`analysis/sample_guard.py`). Lo que es así por definición no se marca: las pérdidas del
equipo en NBA incluyen las «de equipo» y en NHL el total del equipo incluye las penalizaciones de banquillo; ahí solo
se marca si los jugadores suman MÁS que el equipo. En NHL el total del equipo incluye además lo que hace el portero
(goles, asistencias, tiros a puerta, pérdidas), que su hoja no trae: se suma lo que dice el jugada a jugada (columnas
`goalie_*` de `team_game`, `sports/hockey/gold.py`) y, con ese dato, la suma debe ser exacta.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

MARK_COLUMNS = ["game_id", "team_id", "player_id", "stat", "check", "detail", "excluded"]
KEPT_COLUMNS = ["game_id", "team_id", "player_id", "stat", "value", "rule", "detail"]   # tabla `excluded_value`
KEYS = ["game_id", "team_id"]
# lo que identifica una fila de jugador: no son estadísticas y nunca se anulan
ROW_KEYS = ("game_id", "team_id", "player_id", "name", "started", "in_model", "start_utc", "position", "position_group",
            "position_role", "is_goalie", "quality_flags")
SHOOTING = ("pts", "fgm", "fg3m", "ftm")       # puntos = 2 × fgm + fg3m + ftm: un descuadre en una no señala a la otra

# estadística del jugador -> columna del equipo con la que debe sumar igual
NBA_SUMS = {k: k for k in ("pts", "fgm", "fga", "fg3m", "fg3a", "ftm", "fta", "oreb", "dreb", "ast", "stl", "blk", "pf")}
NBA_AT_MOST = {"tov": "tov"}
NHL_SUMS = {"goals": "_goals", "assists": "assists", "sog": "sog", "hits": "hits", "blocks": "blocks", "takeaways": "takeaways"}
NHL_AT_MOST = {"giveaways": "giveaways", "pim": "pim"}
# lo que hace el portero y su hoja no trae -> columna del equipo con el conteo del jugada a jugada (nulo si no se sabe)
NHL_GOALIE_PART = {"goals": "goalie_goals", "assists": "goalie_assists", "sog": "goalie_sog", "giveaways": "goalie_giveaways"}
# columnas del jugador que se calculan con otra: si una queda nula, la otra también
LINKED = {"oreb": ("reb",), "dreb": ("reb",), "goals": ("points",), "assists": ("points",), "seconds": ("usage",),
          "fga": ("usage",), "fta": ("usage",), "tov": ("usage",)}
PERIOD_COLS = tuple(f"{side}{p}{i}" for p, n in (("q", 4), ("p", 3)) for i in range(1, n + 1) for side in ("", "opp_"))
TEAM_WIDE = ("players_sum", "players_above_team")
NHL_SKATERS = 18
NHL_REGULATION_S, NHL_OT_S, NHL_PLAYOFF_OT_S = 3600.0, 300.0, 1200.0


def mark(game_id, team_id, player_id, stat: str, check: str, detail: str, excluded: bool) -> dict:
    """Una marca: qué estadística de qué equipo (y jugador, si aplica) falló qué control, con los números, y si se excluye."""
    return dict(game_id=int(game_id), team_id=int(team_id), player_id=None if player_id is None else int(player_id),
                stat=stat, check=check, detail=detail, excluded=bool(excluded))


def frame(rows: List[dict]) -> pd.DataFrame:
    """Lista de marcas -> tabla `data_check`."""
    df = pd.DataFrame(rows, columns=MARK_COLUMNS)
    df["player_id"] = pd.array(df["player_id"], dtype="Int64")
    return df.astype({"excluded": bool}) if len(df) else df


def _has(df: Optional[pd.DataFrame], cols) -> bool:
    return df is not None and len(df) > 0 and all(c in df.columns for c in cols)


def _num(df: pd.DataFrame, col: str, default: float = 0.0) -> pd.Series:
    if col not in df.columns:
        return pd.Series(default, index=df.index, dtype=float)
    return pd.to_numeric(df[col], errors="coerce").astype(float)


def _period_marks(tg: pd.DataFrame, periods: Optional[pd.DataFrame], score: str) -> List[dict]:
    """Períodos + prórroga (+ 1 gol al ganador de la tanda) = marcador final. Sin algún período no se afirma nada."""
    if not _has(periods, ["game_id", "period_key", "home", "away"]) or not _has(tg, ["game_id", "team_id", "is_home", score]):
        return []
    played = periods[periods["period_key"].astype(str).str.fullmatch(r"(q|p|ot)\d+")]
    incomplete = set(played.loc[played[["home", "away"]].isna().any(axis=1), "game_id"])
    sums = played.groupby("game_id")[["home", "away"]].sum()
    so = periods[periods["period_key"] == "so"].drop_duplicates("game_id").set_index("game_id")
    out = []
    for gid, tid, is_home, final in zip(tg["game_id"], tg["team_id"], tg["is_home"], pd.to_numeric(tg[score], errors="coerce")):
        if gid not in sums.index or gid in incomplete or pd.isna(final):
            continue
        side, other = ("home", "away") if bool(is_home) else ("away", "home")
        total = float(sums.at[gid, side])
        if gid in so.index and pd.notna(so.at[gid, side]) and pd.notna(so.at[gid, other]) and so.at[gid, side] > so.at[gid, other]:
            total += 1
        if total != float(final):
            out.append(mark(gid, tid, None, "periods", "periods_sum", f"períodos {total:g}, final {final:g}", True))
    return out


def _sum_marks(tg: pd.DataFrame, pg: pd.DataFrame, sums: Dict[str, str], at_most: Dict[str, str],
               extra: Optional[Dict[str, str]] = None) -> List[dict]:
    """Jugadores contra equipo. Un nulo del jugador suma 0 (NHL omite los ceros). Sin total del equipo no se compara.
    `extra`: estadística -> columna del equipo con la parte de los porteros que su hoja no trae; se suma a los jugadores
    y, donde se conoce, la suma debe ser exacta aunque la estadística sea de las de «como mucho»."""
    if not _has(pg, KEYS) or not _has(tg, KEYS):
        return []
    stats = [s for s in list(sums) + list(at_most) if s in pg.columns]
    if not stats:
        return []
    players = pg.groupby(KEYS)[stats].sum(min_count=0).add_prefix("p_").reset_index()
    m = players.merge(tg, on=KEYS, how="inner")
    out = []
    for stat in stats:
        equal = stat in sums
        team_col = sums[stat] if equal else at_most[stat]
        if team_col not in m.columns:
            continue
        team, mine = pd.to_numeric(m[team_col], errors="coerce"), m[f"p_{stat}"].astype(float)
        part = _num(m, (extra or {}).get(stat, ""), np.nan)
        exact = part.notna() | equal
        total = mine + part.fillna(0.0)
        bad = team.notna() & ((total != team) & exact | (total > team))
        for gid, tid, t, p, g, e in zip(m.loc[bad, "game_id"], m.loc[bad, "team_id"], team[bad], mine[bad], part[bad], exact[bad]):
            out.append(mark(gid, tid, None, stat, "players_sum" if e else "players_above_team",
                             f"equipo {t:g}, jugadores {p:g}" + (f", porteros {g:g}" if pd.notna(g) and g else ""), True))
            out[-1]["gap"] = float(t - p - (g if pd.notna(g) else 0.0))         # lo que al equipo le sobra sobre sus jugadores
    return out


def _missing_sheet(tg: pd.DataFrame, anchor: str) -> List[dict]:
    """Partido terminado sin hoja de equipo: la fuente no la mandó o llegó vacía (`gold_common.null_empty_sheets`)."""
    if not _has(tg, KEYS + [anchor]):
        return []
    gone = tg[pd.to_numeric(tg[anchor], errors="coerce").isna()]
    return [mark(g, t, None, "sheet", "missing_sheet", "sin estadísticas de equipo", False) for g, t in zip(gone["game_id"], gone["team_id"])]


def _missing_players(tg: pd.DataFrame, pg: pd.DataFrame) -> List[dict]:
    if not _has(tg, KEYS):
        return []
    have = set(zip(pg["game_id"], pg["team_id"])) if _has(pg, KEYS) else set()
    return [mark(g, t, None, "players", "missing_players", "sin filas de jugador", False)
            for g, t in zip(tg["game_id"], tg["team_id"]) if (g, t) not in have]


def _duplicate_players(pg: pd.DataFrame) -> List[dict]:
    if not _has(pg, KEYS + ["player_id", "name"]):
        return []
    dup = pg[pg["name"].notna() & pg.duplicated(KEYS + ["name"], keep=False)]
    return [mark(g, t, p, "row", "duplicate_player", f"«{n}» aparece dos veces en el mismo equipo", False)
            for g, t, p, n in zip(dup["game_id"], dup["team_id"], dup["player_id"], dup["name"])]


def _nba_points(tg: pd.DataFrame, pg: pd.DataFrame) -> List[dict]:
    """Puntos = 2 × tiros de campo + triples + libres (los triples ya están dentro de los tiros de campo)."""
    out = []
    need = ["pts", "fgm", "fg3m", "ftm"]
    if _has(pg, KEYS + ["player_id"] + need):
        v = pg[need].apply(pd.to_numeric, errors="coerce")
        calc = 2 * v["fgm"] + v["fg3m"] + v["ftm"]
        bad = v.notna().all(axis=1) & (v["pts"] != calc)
        for g, t, p, a, b in zip(pg.loc[bad, "game_id"], pg.loc[bad, "team_id"], pg.loc[bad, "player_id"], v.loc[bad, "pts"], calc[bad]):
            out.append(mark(g, t, p, "pts", "player_points", f"puntos {a:g}, sus tiros dan {b:g}", True))
            out[-1]["fix"] = float(b - a)                                       # lo que cambia la suma si se corrige
    if _has(tg, KEYS + need):
        v = tg[need].apply(pd.to_numeric, errors="coerce")
        calc = 2 * v["fgm"] + v["fg3m"] + v["ftm"]
        bad = v.notna().all(axis=1) & (v["pts"] != calc)
        for g, t, a, b in zip(tg.loc[bad, "game_id"], tg.loc[bad, "team_id"], v.loc[bad, "pts"], calc[bad]):
            out += [mark(g, t, None, stat, "team_points", f"marcador {a:g}, los tiros del equipo dan {b:g}", False)
                    for stat in ("fgm", "fg3m", "ftm")]
    return out


def _nba_minutes(tg: pd.DataFrame, pg: pd.DataFrame, tolerance_s: float) -> List[dict]:
    """Los jugadores de un equipo suman 5 × la duración del partido; nadie juega más que el partido."""
    if not _has(pg, KEYS + ["player_id", "seconds"]) or not _has(tg, KEYS + ["minutes"]):
        return []
    length = tg[KEYS].assign(team_s=60.0 * _num(tg, "minutes"))
    p = pg[KEYS + ["player_id"]].assign(seconds=_num(pg, "seconds")).merge(length, on=KEYS, how="inner")
    out = []
    total = p.groupby(KEYS).agg(seconds=("seconds", "sum"), team_s=("team_s", "first")).reset_index()
    off = total[total["team_s"].notna() & ((total["seconds"] - total["team_s"]).abs() > tolerance_s)]
    out += [mark(g, t, None, "seconds", "team_minutes", f"jugadores {s:g} s, partido {e:g} s", False)
            for g, t, s, e in zip(off["game_id"], off["team_id"], off["seconds"], off["team_s"])]
    limit = p["team_s"] / 5.0
    bad = p[p["seconds"].notna() & limit.notna() & ((p["seconds"] < 0) | (p["seconds"] > limit + tolerance_s))]
    out += [mark(g, t, pid, "seconds", "player_minutes", f"{s:g} s en un partido de {e / 5.0:g} s", True)
            for g, t, pid, s, e in zip(bad["game_id"], bad["team_id"], bad["player_id"], bad["seconds"], bad["team_s"])]
    return out


def _nhl_ice_time(tg: pd.DataFrame, pg: pd.DataFrame, tolerance_s: float) -> List[dict]:
    """Nadie pasa en el hielo más que la duración del partido; cada equipo viste 18 patinadores."""
    if not _has(pg, KEYS + ["player_id", "toi_s"]) or not _has(tg, KEYS):
        return []
    playoff_ot = NHL_PLAYOFF_OT_S * _num(tg, "ot_periods").fillna(1).clip(lower=1)
    extra = np.where(_num(tg, "is_playoffs").fillna(0) > 0, playoff_ot, NHL_OT_S) * (_num(tg, "went_ot").fillna(0) > 0)
    p = pg.merge(tg[KEYS].assign(game_s=NHL_REGULATION_S + extra), on=KEYS, how="inner")
    toi = pd.to_numeric(p["toi_s"], errors="coerce")
    bad = p[toi.notna() & ((toi < 0) | (toi > p["game_s"] + tolerance_s))]
    out = [mark(g, t, pid, "toi_s", "player_minutes", f"{s:g} s en un partido de {e:g} s", True)
           for g, t, pid, s, e in zip(bad["game_id"], bad["team_id"], bad["player_id"], bad["toi_s"], bad["game_s"])]
    if "is_goalie" in p.columns:
        skaters = p[pd.to_numeric(p["is_goalie"], errors="coerce").fillna(0) == 0].groupby(KEYS).size()
        out += [mark(g, t, None, "players", "roster_size", f"{int(n)} patinadores", False)
                for (g, t), n in skaters.items() if n != NHL_SKATERS]
    return out


def _nhl_saves(tg: pd.DataFrame) -> List[dict]:
    """Paradas + goles en contra (sin el de la tanda) = tiros en contra."""
    need = ["saves", "shots_against", "goals_final", "opp_goals_final"]
    if not _has(tg, KEYS + need):
        return []
    v = tg[need].apply(pd.to_numeric, errors="coerce")
    against = v["opp_goals_final"] - ((_num(tg, "went_so").fillna(0) > 0) & (v["opp_goals_final"] > v["goals_final"])).astype(int)
    bad = v.notna().all(axis=1) & (v["saves"] + against != v["shots_against"])
    return [mark(g, t, None, "saves", "saves_identity", f"paradas {s:g} + goles en contra {a:g} distinto de tiros en contra {x:g}", False)
            for g, t, s, a, x in zip(tg.loc[bad, "game_id"], tg.loc[bad, "team_id"], v.loc[bad, "saves"], against[bad], v.loc[bad, "shots_against"])]


def _chart_shots(tg: pd.DataFrame, chart: Optional[pd.DataFrame]) -> Dict[tuple, Dict[int, Tuple[int, int]]]:
    """(partido, equipo) -> jugador -> (tiros, anotados) según el mapa de tiros (`competitor_num` 1 = local; `type` 0 =
    anotado)."""
    out: Dict[tuple, Dict[int, Tuple[int, int]]] = defaultdict(dict)
    if not _has(chart, ["game_id", "competitor_num", "player_id", "type"]) or not _has(tg, KEYS + ["is_home"]):
        return out
    side = {(int(g), 1 if bool(h) else 2): int(t) for g, t, h in zip(tg["game_id"], tg["team_id"], tg["is_home"])}
    c = chart.dropna(subset=["game_id", "competitor_num", "player_id"])
    c = c.assign(made=(pd.to_numeric(c["type"], errors="coerce") == 0).astype(int))
    shots = c.groupby(["game_id", "competitor_num", "player_id"])["made"].agg(["size", "sum"])
    for (gid, num, pid), (n, made) in zip(shots.index, shots.to_numpy()):
        team = side.get((int(gid), int(num)))
        if team is not None:
            out[(int(gid), team)][int(pid)] = (int(n), int(made))
    return out


def _like_a_line(gaps: Dict[str, float]) -> bool:
    """Lo que le falta al equipo puede ser la línea de un jugador: todo positivo, puntos = 2 × anotados + triples +
    libres y nunca más anotados que intentados."""
    g = defaultdict(float, gaps)
    return (all(v > 0 for v in gaps.values()) and g["pts"] == 2 * g["fgm"] + g["fg3m"] + g["ftm"]
            and g["fgm"] <= g["fga"] and g["fg3m"] <= g["fg3a"] and g["ftm"] <= g["fta"]
            and g["fg3m"] <= g["fgm"] and g["fg3a"] <= g["fga"])


def _find_culprits(rows: List[dict], tg: pd.DataFrame, pg: pd.DataFrame, chart: Optional[pd.DataFrame]) -> List[dict]:
    """Jugadores que no suman el equipo: busca a quién señalan los datos y deja sin excluir a todos los demás.

    - Fila que falta o fila incompleta: jugadores con tiros en el mapa de tiros de ese equipo y sin fila en el partido,
      o con más tiros en el mapa que en su fila. Solo vale si lo que le falta al equipo puede ser la línea de un
      jugador (`_like_a_line`) y si los tiros (intentados y anotados) que muestra el mapa son exactamente los que le
      faltan al equipo. Entonces las filas presentes están bien: un jugador sin fila solo se avisa; una fila incompleta
      se excluye entera. El mapa solo trae tiros: a quien le falte la fila sin haber tirado no se le encuentra.
    - Una casilla: los puntos de un jugador que no salen de sus tiros, si corregirlos cierra la diferencia de puntos y
      los tiros del equipo sí suman.
    Si nada lo explica exactamente, la marca queda como estaba: se excluye la estadística de ese equipo y partido."""
    sums: Dict[tuple, Dict[str, dict]] = defaultdict(dict)
    cells: Dict[tuple, List[dict]] = defaultdict(list)
    for m in rows:
        if m["check"] == "players_sum" and m["player_id"] is None:
            sums[(m["game_id"], m["team_id"])][m["stat"]] = m
        elif m["check"] == "player_points" and m["player_id"] is not None:
            cells[(m["game_id"], m["team_id"])].append(m)
    if not sums or not _has(pg, KEYS + ["player_id"]):
        return rows
    shots = _chart_shots(tg, chart)
    box = {(int(g), int(p)): (int(t), a, b) for g, p, t, a, b in
           zip(pg["game_id"], pg["player_id"], pg["team_id"], _num(pg, "fga", np.nan), _num(pg, "fgm", np.nan))}
    extra: List[dict] = []
    for (gid, tid), marks in sums.items():
        gaps = {stat: m["gap"] for stat, m in marks.items()}
        ghosts, short = {}, {}
        for pid, (n, made) in sorted(shots.get((gid, tid), {}).items()):
            if (gid, pid) not in box:
                ghosts[pid] = (n, made)
            else:
                team, fga, fgm = box[(gid, pid)]
                if team == tid and pd.notna(fga) and pd.notna(fgm) and n > fga and made >= fgm:
                    short[pid] = (n - fga, made - fgm, fga)
        missing_a = sum(v[0] for v in ghosts.values()) + sum(v[0] for v in short.values())
        missing_m = sum(v[1] for v in ghosts.values()) + sum(v[1] for v in short.values())
        if (ghosts or short) and _like_a_line(gaps) and gaps.get("fga", 0.0) == missing_a and gaps.get("fgm", 0.0) == missing_m:
            for pid, (n, _made) in ghosts.items():
                extra.append(mark(gid, tid, None, "players", "missing_player_row",
                                  f"falta la fila del jugador {pid}: {n:g} tiros en el mapa de tiros", False))
            for pid, (more, _made, fga) in short.items():
                extra.append(mark(gid, tid, pid, "row", "truncated_row",
                                  f"fila incompleta: {fga:g} tiros en su hoja, {fga + more:g} en el mapa de tiros", True))
            who = [f"falta la fila del jugador {p}" for p in ghosts] + [f"la fila del jugador {p} está incompleta" for p in short]
            for m in marks.values():
                m["excluded"], m["detail"] = False, f"{m['detail']}; lo explica: {', '.join(who)}"
            continue
        fixes = cells.get((gid, tid), [])
        if set(gaps) & set(SHOOTING) == {"pts"} and fixes and sum(c["fix"] for c in fixes) == gaps["pts"]:
            who = ", ".join(str(c["player_id"]) for c in fixes)
            m = marks["pts"]
            m["excluded"], m["detail"] = False, f"{m['detail']}; lo explica la casilla de puntos del jugador {who}"
    return rows + extra


def nba_marks(tg: pd.DataFrame, pg: pd.DataFrame, periods: Optional[pd.DataFrame], tolerance_s: float = 60.0,
              chart: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    """Marcas de NBA: cuartos + prórroga = final, jugadores suman el equipo (y, con el mapa de tiros `chart`, quién es
    el culpable cuando no suman), puntos según los tiros, minutos válidos, jugadores repetidos y partidos sin jugadores."""
    rows = _find_culprits(_sum_marks(tg, pg, NBA_SUMS, NBA_AT_MOST) + _nba_points(tg, pg), tg, pg, chart)
    rows = (_period_marks(tg, periods, "pts") + rows
            + _nba_minutes(tg, pg, tolerance_s) + _duplicate_players(pg) + _missing_players(tg, pg) + _missing_sheet(tg, "fga"))
    return frame(rows)


def nhl_marks(tg: pd.DataFrame, pg: pd.DataFrame, periods: Optional[pd.DataFrame], tolerance_s: float = 60.0) -> pd.DataFrame:
    """Marcas de NHL: períodos + prórroga + tanda = final, jugadores (+ lo del portero según el jugada a jugada) suman el
    equipo (un nulo del patinador suma 0), tiempo en hielo válido, 18 patinadores, paradas coherentes, jugadores
    repetidos y partidos sin jugadores."""
    team = tg
    if _has(tg, ["goals_final", "opp_goals_final"]):
        goals, against = pd.to_numeric(tg["goals_final"], errors="coerce"), pd.to_numeric(tg["opp_goals_final"], errors="coerce")
        team = tg.assign(_goals=goals - ((_num(tg, "went_so").fillna(0) > 0) & (goals > against)).astype(int))
    rows = (_period_marks(tg, periods, "goals_final") + _sum_marks(team, pg, NHL_SUMS, NHL_AT_MOST, NHL_GOALIE_PART)
            + _nhl_ice_time(tg, pg, tolerance_s) + _nhl_saves(tg) + _duplicate_players(pg) + _missing_players(tg, pg)
            + _missing_sheet(tg, "sog"))
    return frame(rows)


def excludes(cfg) -> bool:
    """`[quality] exclude` del TOML (por defecto cierto): además de marcar, dejar nulo lo que no cuadra."""
    return bool(cfg.raw.get("quality", {}).get("exclude", True))


def marks_for(cfg, tg: pd.DataFrame, pg: pd.DataFrame, periods: Optional[pd.DataFrame],
              chart: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    """Las marcas del deporte. `chart`: mapa de tiros de Silver (NBA), para señalar al culpable de un descuadre."""
    tolerance = float(cfg.raw.get("quality", {}).get("minutes_tolerance_s", 60.0))
    if cfg.key == "nba":
        return nba_marks(tg, pg, periods, tolerance, chart)
    if cfg.key == "nhl":
        return nhl_marks(tg, pg, periods, tolerance)
    raise ValueError(f"Sin controles de calidad para {cfg.key!r}")


def kept_frame(rows: List[dict]) -> pd.DataFrame:
    """Lista de casillas excluidas -> tabla `excluded_value`, con sus tipos aunque venga vacía."""
    df = pd.DataFrame(rows, columns=KEPT_COLUMNS).sort_values(["game_id", "team_id", "player_id", "stat"], na_position="first")
    df = df.astype({"game_id": "int64", "team_id": "int64", "value": "float64"}).reset_index(drop=True)
    df["player_id"] = pd.array(df["player_id"], dtype="Int64")
    return df.astype({"stat": object, "rule": object, "detail": object})


def _null_cells(df: pd.DataFrame, why: List[Dict[str, List[tuple]]], ids: List[tuple], kept: List[dict]) -> None:
    """Deja nulas en `df` las casillas de `why` (por fila: columna -> [(regla, detalle)]) y anota en `kept` las que tenían
    valor. `ids`: (partido, equipo, jugador o None) de cada fila."""
    for col in sorted(set().union(*why)) if why else []:
        if col not in df.columns:
            continue
        numbers = pd.to_numeric(df[col], errors="coerce").astype(float)
        if numbers.notna().sum() != df[col].notna().sum():
            continue                                               # trae texto: no es una estadística y no se toca
        rows = [i for i, w in enumerate(why) if col in w]
        for i in rows:
            if pd.notna(numbers.iat[i]):
                gid, tid, pid = ids[i]
                kept.append(dict(game_id=gid, team_id=tid, player_id=pid, stat=col, value=float(numbers.iat[i]),
                                 rule=",".join(sorted({r for r, _ in why[i][col]})),
                                 detail="; ".join(dict.fromkeys(d for _, d in why[i][col]))))
        numbers.iloc[rows] = np.nan
        df[col] = numbers


def apply_marks(tg: pd.DataFrame, pg: pd.DataFrame, marks: pd.DataFrame,
                exclude: bool = True) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Devuelve copias de `team_game` y `player_game` con la columna `quality_flags` (estadísticas marcadas de esa fila,
    separadas por comas; nulo si no hay) y, si `exclude`, con lo que las marcas excluyen en nulo; y la tabla
    `excluded_value` con cada casilla que quedó nula, su valor original, la regla y los números (`KEPT_COLUMNS`).
    Una marca de equipo que excluye cubre a todos los jugadores de ese equipo y partido; una que solo avisa (porque el
    culpable ya está señalado, o no hay nada que quitar) se anota en la fila del equipo y no toca a los jugadores.
    `players` en la fila del equipo quiere decir que sus filas de jugador no son el equipo completo: falta la de un
    jugador o una quedó excluida entera."""
    tg, pg = tg.copy(), pg.copy()
    team_flags = defaultdict(set)                                  # (partido, equipo) -> marcas de la fila del equipo
    wide_flags, wide_why = defaultdict(set), defaultdict(dict)     # (partido, equipo) -> todos sus jugadores
    own_flags, own_why = defaultdict(set), defaultdict(dict)       # (partido, jugador) -> ese jugador
    row_why: Dict[tuple, List[tuple]] = defaultdict(list)          # (partido, jugador) -> su fila entera
    periods_why: Dict[tuple, List[tuple]] = defaultdict(list)
    for m in marks.itertuples(index=False):
        key, reason = (int(m.game_id), int(m.team_id)), (m.check, m.detail)
        stats = {m.stat, *(LINKED.get(m.stat, ()) if m.excluded else ())}
        if pd.isna(m.player_id):
            team_flags[key].add(m.stat)
            if m.check in TEAM_WIDE and m.excluded:
                wide_flags[key] |= stats
                for stat in stats:
                    wide_why[key].setdefault(stat, []).append(reason)
            if m.stat == "periods" and m.excluded:
                periods_why[key].append(reason)
        else:
            player = (int(m.game_id), int(m.player_id))
            if m.stat == "row":
                own_flags[player].add("row")
                team_flags[key].add("players")    # sin esa fila los jugadores ya no suman el equipo en nada
                if m.excluded:
                    row_why[player].append(reason)
                continue
            own_flags[player] |= stats
            for stat in stats if m.excluded else ():
                own_why[player].setdefault(stat, []).append(reason)

    kept: List[dict] = []
    if all(c in pg.columns for c in KEYS + ["player_id"]) and len(pg):
        teams = list(zip(pg["game_id"].astype("int64"), pg["team_id"].astype("int64")))
        players = list(zip(pg["game_id"].astype("int64"), pg["player_id"].astype("int64")))
        if exclude:
            row_stats = [c for c in pg.columns if c not in ROW_KEYS]
            why = []
            for t, p in zip(teams, players):
                cell: Dict[str, List[tuple]] = {}
                for source in (wide_why.get(t, {}), own_why.get(p, {}), {c: row_why[p] for c in row_stats} if p in row_why else {}):
                    for stat, reasons in source.items():
                        cell.setdefault(stat, []).extend(reasons)
                why.append(cell)
            _null_cells(pg, why, [(int(t[0]), int(t[1]), int(p[1])) for t, p in zip(teams, players)], kept)
        flags = [wide_flags.get(t, set()) | own_flags.get(p, set()) for t, p in zip(teams, players)]
        pg["quality_flags"] = [",".join(sorted(f)) if f else None for f in flags]
    else:
        pg["quality_flags"] = None

    if all(c in tg.columns for c in KEYS) and len(tg):
        keys = list(zip(tg["game_id"].astype("int64"), tg["team_id"].astype("int64")))
        if exclude:
            why = [{c: periods_why[k] for c in PERIOD_COLS if c in tg.columns} if k in periods_why else {} for k in keys]
            _null_cells(tg, why, [(int(g), int(t), None) for g, t in keys], kept)
        tg["quality_flags"] = [",".join(sorted(team_flags[k])) if k in team_flags else None for k in keys]
    else:
        tg["quality_flags"] = None
    return tg, pg, kept_frame(kept)
