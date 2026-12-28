# Diccionario de datos

| Deporte | Dónde |
|---|---|
| Fútbol | `data/01_bronze.db`, `02_silver.db`, `03_gold.db` |
| NBA y NHL | `data/nba/` y `data/nhl/`: `bronze.db`, `silver.db`, `gold.db`, `odds.db` (ver «NBA y NHL») |
| Registros (los tres) | Postgres si `DATABASE_URL` está configurada; si no, bases locales (ver «Registros») |

# Fútbol — capa Gold (`03_gold.db`)

**NULL es «sin dato», nunca cero**: la API no lo trajo, o no cuadró y quedó marcado en `data_check`. Un 0 es un 0 de verdad.

Esquema estrella consumido por la app Streamlit y replicable a SQL Server / Power BI. Todas las tablas nuevas y
columnas nuevas son aditivas; `db/migrations.py` las crea en bases existentes y `meta_info.schema_version` dispara el
reprocesamiento desde Bronze cuando hace falta.

## Dimensiones

### `dim_team`
`team_id` (PK, id de la API), `team_name`.

### `dim_player`
`player_id` (PK), `player_name`.

### `dim_competition`
`competition_id` (PK), `competition_name` (tal como lo entrega la API, p. ej. "España, LaLiga"),
`tier` (1 liga, 2 copa, 3 internacional de clubes, 4 amistoso / juvenil / reserva; heurística por nombre).

### `dim_referee`
`referee_id` (hash del nombre), `referee_name`, `matches_refereed`, `avg_yellow_cards`, `avg_red_cards`,
`total_yellow_cards`, `total_red_cards`. El nombre se inserta al cargar cada partido; los agregados se recalculan en el
post-proceso.

### `dim_date`
Calendario 2020–2030: `date_key` (YYYYMMDD), `date_actual`, `year`, `quarter`, `month`, `month_name`, `day`,
`day_name`, `is_weekend`.

### `dim_team_strength` (nueva)
Fuerza reciente de un equipo (normalmente un rival) con solo marcadores de la API:
`team_id` (PK), `team_name`, `matches_n`, `ppg`, `gf_pg`, `ga_pg`, `gd_pg`, `fetched_at`, `source`. Caché de 7 días.

### `meta_info` (nueva)
Pares clave/valor de control: `meta_key` (PK), `meta_value`. Claves: `schema_version` y `league_sync:<competition_id>` (JSON: si
los resultados de esa liga están completos, por qué página iba si se cortó, hora y problema de la última consulta).

## Hechos

### `fact_team_match`
Grano: un equipo en un partido (dos filas por partido).

**Claves y contexto**: `match_id`, `date_key`, `team_id`, `opponent_id`, `competition_id`, `referee_id`,
`season_num`, `is_home`.

**Goles**: `goals_for`, `goals_against`, `total_goals`; por mitades `goals_ht_for`, `goals_ht_against`,
`total_goals_ht`, `goals_2h_for`, `goals_2h_against`, `total_goals_2h`. Las columnas de mitades son **NULL** cuando no
se pueden conocer; `ht_available` (1/0) lo indica. Salen de los minutos de los goles y, si no explican el marcador, del marcador al
descanso que da la API.

**Prórroga**: `extra_time` (1 si la hubo). Goles y estadísticas son siempre los de los 90 minutos; si no se conoce el marcador a los
90, los goles son NULL.

**Estadísticas por período** (sufijo vacío = FT, `_ht` = 1T, `_2h` = 2T; cada una `_for` y `_against`):
`shots_on_target`, `shots_off_target`, `shots_blocked`, `total_shots` (directo de "Total Remates" de la API; incluye
bloqueados), `shots_inside_box`, `big_chances`, `woodwork`, `corners`, `fouls`, `yellow_cards`, `red_cards`,
`passes_completed`, `passes_total`; `possession<periodo>_for`.

**xG**: `xg_for`, `xg_against`, `overperformance` (goles − xG). `xg_source` ∈ {`stats` (xG oficial de la API),
`shotmap` (suma de tiros), NULL (sin fuente; entonces `xg_for` es NULL, nunca 0)}. `total_shots_source` ∈ {`stats`,
`sum`}.

**Calidad del dato**: `stats_missing`, `stats_missing_ht`, `stats_missing_2h` (1 si la API no entregó estadísticas de
ese período). Esos partidos pesan 0 en los mercados de conteo.

**Rojas**: `first_red_for_minute`, `first_red_against_minute` (minuto de la primera roja; NULL si no hubo).

**Banderas de mercado**: `match_result` (W/D/L), `points`, `win`, `draw`, `loss`, `is_btts`, `is_over_0_5` …
`is_over_4_5`, `clean_sheet`, `scored_first`, `conceded_first`, `first_goal_minute`; de 1T `result_ht`,
`is_btts_ht`, `is_over_0_5_ht`, `is_over_1_5_ht`, `clean_sheet_ht` (NULL si el 1T no se conoce).

**Promedios móviles** (post-proceso): `goals_for_roll3/5`, `goals_against_roll3/5`, `xg_for_roll3/5`,
`shots_on_target_for_roll3`, `total_shots_for_roll3`, `corners_for_roll3`.

### `fact_player_match`
Grano: un jugador en un partido.

`match_id`, `date_key`, `player_id`, `team_id`, `jersey_number`, `is_home`, `is_starter`, `minutes_played`,
`goals`, `assists`, `total_shots`, `shots_on_target`, `shots_blocked`, `xg`, `xgot`, `passes_completed`,
`key_passes`, `xa`, `fouls_committed`, `fouls_received`, `interceptions`, `clearances`, `yellow_cards`,
`red_cards` (desde eventos), `rating` (valoración de la API), `position_name` (Portero / Defensor / Mediocampista /
Delantero), `formation_line` (1 a 4), `stats_source` ∈ {`lineup` (stats individuales de la API), `shotmap`, NULL}.
Promedios móviles: `goals_roll3/5`, `total_shots_roll3/5`, `sot_roll3/5`, `key_passes_roll3`,
`fouls_committed_roll3`, `passes_completed_roll3`. Una estadística que la API no trae de un jugador es NULL.

### `fact_shot` (nueva)
Grano: un tiro de los 90 minutos (sin prórroga, tandas ni goles en propia puerta). `match_id`, `date_key`, `team_id`, `opponent_id`, `player_id`, `minute`, `added_time` (minutos de adición: «90 + 2»
es `minute` 90 y `added_time` 2), `xg`, `xgot`, `body_part`,
`outcome_name` (Gol / Atajado / Bloqueado / Fallado / Poste), `is_goal`, `is_on_target` (Gol + Atajado),
`position_x` (posición lateral 0–100, `line` en la API), `position_y` (profundidad hacia el arco 0–100, `side` en la API; verificado con datos reales: goles cerca de 100).

### `fact_event` (nueva)
Grano: un evento. `match_id`, `date_key`, `team_id`, `minute` (sin descuento; la API trae `addedTime` aparte),
`event_type_name`, `event_sub_type`, `primary_player_id`, `secondary_player_id`, `is_goal`, `is_yellow`, `is_red`,
`is_sub`.

### `league_result` (nueva)
Grano: un partido terminado de una liga, solo el marcador. Da la tabla de posiciones y el promedio de goles **tal como estaban antes
de un partido** (`analysis/league_table.py`). Es dato descargado: ningún reproceso lo borra. 365Scores muestra hasta un año atrás.

`match_id` (PK), `competition_id`, `season_num`, `stage_num` (Apertura, Clausura, fase de liga: etapas de una temporada),
`group_num`, `round_num` (jornada; NULL en eliminatorias), `start_utc`, `home_id`, `away_id`, `home_score`, `away_score`, `minutes`
(90 o más por la adición; 120 o más si hubo prórroga), `fetched_at`.

## Control de calidad

### `data_check` (nueva)
Lo que no cuadró en un partido. La estadística marcada quedó NULL en las tablas de hechos; el resto del partido se usa.

`match_id`, `team_id` (0 = del partido entero), `check`, `stat`, `detail`, `created_at`. Valores de `check`:

| `check` | Qué pasó | Qué se excluye |
|---|---|---|
| `mitades` | 1T + 2T no da el total, o los goles no explican el marcador | Esa estadística, total y mitades |
| `jugadores` | Los jugadores no suman lo del equipo (los goles, contando autogoles) | Esa estadística, de los jugadores y del equipo; si son goles, solo la de los jugadores |
| `minutos` | Un jugador con minutos negativos o más de 90 (120 con prórroga) | Esos minutos |
| `tiro_repetido`, `evento_repetido` | La misma fila dos veces | La copia |
| `sin_marcador`, `sin_fecha` | La API no lo trajo | Nada: queda NULL |

`python -m tools.data_quality_report --data data` cuenta todo esto sin escribir en la base.

## Seguimiento de predicciones

### `prediction_log` (nueva)
Grano: un mercado predicho para un partido programado, **un lado por mercado**: en los de dos lados (más/menos, sí/no, hándicap,
empate anula) el lado con valor (firme o posible) si lo hay y si no el más probable; en los de varias salidas (1X2, doble oportunidad,
"más X", hándicap 3 vías, descanso/final) la salida más probable más cualquier salida con valor. Las filas escritas antes de este cambio
(ambos lados) siguen siendo válidas. Clave primaria (`match_id`, `market_key`): al volver a analizar un partido aún no jugado, sus filas se
reemplazan. Lo escribe `analysis/tracking.py` al analizar; el registro se liquida al terminar el partido. La calibración informa
"n predicciones en m partidos": las filas de un mismo partido no son independientes.

| Columna | Tipo | Significado |
|---|---|---|
| `match_id` | INTEGER (PK) | Partido (mismo id que `fact_team_match.match_id`) |
| `market_key` | TEXT (PK) | Clave del mercado: `<periodo>.<familia>[.<línea>].<lado>`, p. ej. `ft.ou.2.5.over`, `ht.btts.yes`, `count.corners_total.9.5.over`, `ft.ah.-1.5.home`, `player.shots.<jugador>.2` (2 o más remates) |
| `label` | TEXT | Nombre legible del mercado |
| `family` | TEXT | `resultado`, `goles`, `equipo`, `mitades`, `tiros`, `corners`, `faltas`, `tarjetas`, `handicap`, `jugadores` |
| `period` | TEXT | `FT`, `1T` o `2T` |
| `prob` | REAL | Probabilidad del modelo (variante mezcla), 0 a 1 |
| `p05`, `p95` | REAL, NULL | Límites del intervalo bootstrap del 90% |
| `tier` | TEXT, NULL | Nivel de confianza: Alta, Media o Baja |
| `odd` | REAL, NULL | Mejor cuota decimal entre casas al analizar (NULL si el mercado no tenía cuota) |
| `house` | TEXT, NULL | Casa de esa cuota (Rushbet o BetPlay) |
| `fair_market` | REAL, NULL | Probabilidad de mercado sin margen (NULL si la oferta es de un solo lado) |
| `flag` | TEXT, NULL | Valor firme, Valor posible, Sin prueba (la familia no ha pasado la prueba contra la casa), Sin intervalo, Revisar o Sin valor |
| `created_at` | TEXT | Momento del análisis (ISO) |
| `home_name`, `away_name` | TEXT | Nombres de los equipos (para leer el registro sin joins) |
| `fixture_date` | TEXT, NULL | Fecha del partido |
| `outcome` | INTEGER, NULL | 1 acertó, 0 falló; NULL = pendiente, apuesta nula (hándicap entero empatado) o dato faltante |
| `settled_at` | TEXT, NULL | Momento de la liquidación |
| `model_version` | TEXT, NULL | Versión del modelo que hizo la fila (`futbol-v11`…) |
| `w` | REAL, NULL | Peso del modelo en la mezcla de ese día |

### `odds_snapshot` (nueva)
Grano: una cuota observada en un análisis. Solo se agregan filas; sirve para el movimiento de cuota entre análisis (primera vs. última cuota
por `match_id`, `house` y `market_key`).

| Columna | Tipo | Significado |
|---|---|---|
| `id` | INTEGER (PK, autoincremental) | Identificador de la fila |
| `match_id` | INTEGER (indexada) | Partido analizado |
| `house` | TEXT | Rushbet, BetPlay, `bwin` o `bwin:apertura` (bwin solo como referencia) |
| `market_key` | TEXT | Misma clave que en `prediction_log` |
| `period` | TEXT, NULL | `FT`, `1T`, `2T` o `1T/FT` |
| `line` | REAL, NULL | Línea del mercado (2.5 en «más de 2.5»); en jugadores, el mínimo que se pide. NULL si el mercado no tiene línea |
| `odd` | REAL | Cuota decimal |
| `fetched_at` | TEXT | Momento en que se consultó la cuota (ISO) |

### `selection_log`
Grano: una selección CON VALOR o CANDIDATA de la última exportación antes del inicio. Clave: `match_id`, `model_version`,
`market_key`. Solo fútbol.

| Columnas | Significado |
|---|---|
| `label`, `family`, `column` | Nombre, familia y columna: CON VALOR, CANDIDATA o DIVERSIÓN (nombre anterior al 2026-12-21) |
| `house`, `odds`, `fetched_at` | Casa, cuota y hora de la cuota |
| `model`, `p05`, `p95`, `fair`, `mix` | Probabilidad del modelo con su intervalo, del mercado sin margen y mezcla |
| `value`, `cost` | mezcla × cuota − 1 y 1 − mercado × cuota |
| `w`, `w_n` | Peso del modelo y selecciones con que se calculó |
| `outcome`, `settled_at`, `last_odds` | Resultado (1, 0 o NULL), cuándo se liquidó y última cuota antes del inicio |
| `opta_settled` | 1 si la casa liquida ese mercado con datos de Opta |
| `manual`, `note`, `review` | Resultado corregido a mano, nota y aviso de tarjetas por revisar |
| `retro` | 1 = calculada después del partido: no cuenta |
| `hidden`, `hidden_reason` | 1 = no se mostró por repetir idea o por tope; se liquida aparte |
| `kickoff_utc`, `home_name`, `away_name`, `created_at` | Partido y momento de la exportación |

### `odds_raw`
Respuesta completa de la casa (JSON con gzip) en cada consulta, de los tres deportes: `id`, `sport`, `match_id`, `house`, `event_id`,
`kind` (`event` = cuotas del partido, `list` = lista de partidos), `fetched_at`, `payload`. Se borra pasados los días de `[odds_raw]`
en la configuración de cada deporte; las cuotas ya extraídas se quedan.

### `closing_price` (nueva)
La última cuota guardada antes del inicio, por casa, de cada mercado guardado del partido. La escribe la liquidación
(`core/settle.py`) para los tres deportes: `sport`, `match_id`, `market_key`, `house`, `odd`, `fair` (probabilidad sin margen, solo
de bwin), `observed_at`, `minutes_before` (minutos antes del inicio; NULL en bwin, que no da la hora), `saved_at`.

## Silver (referencia)

`silver_matches`, `silver_match_stats` (EAV por período), `silver_match_events`, `silver_match_lineups` (ahora con
`goals`, `assists`, `total_shots`, `shots_on_target`, `shots_off_target`, `shots_blocked`, `xg`, `xgot`, `rating`,
`position_name`, `formation_name`), `silver_match_shots`.

## Bronze (referencia)

`raw_match_data`: `match_id`, `endpoint_source`, `raw_json` (JSON completo: `{"general": ..., "stats": {...}}`),
`scraped_at`, `complete` (1 si trae las estadísticas del total y de cada mitad; NULL si no es un partido terminado), `attempts` (veces
que se pidió: como mucho 2) y `kickoff`. Permite reconstruir Silver y Gold sin volver a la API.

## Base compartida de fútbol (opcional, `FOOTBALL_STORE_URL`)

En Postgres, para que el PC y la nube no pidan dos veces lo mismo (`db/football_store.py`):

- `football_bronze`: `match_id` (PK), `home_id`, `away_id`, `competition_id`, `start_utc`, `payload` (gzip del `raw_json` de Bronze),
  `complete`, `attempts`, `scraped_at`.
- `football_league_result`: las columnas de `league_result`. Solo tiene ligas completas.

# NBA y NHL

Las tablas son las mismas en los dos deportes salvo las columnas de `team_game` y `player_game`. Bronze y Silver están definidas en
`sports/models.py`.

## Bronze (`bronze.db`)

`raw_payload`: el JSON de cada respuesta. `id`, `game_id`, `endpoint`, `url`, `params_json`, `status_code`, `raw_json`, `fetched_at`.

## Silver (`silver.db`)

| Tabla | Una fila por | Columnas principales |
|---|---|---|
| `game` | partido | fecha (`start_utc`, `start_local`), `season_num`, `game_type`, `in_model` (0 en pretemporada), `is_playoffs`, marcador final y reglamentario, `went_ot`, `ot_periods`, `went_so` (penales) |
| `game_period` | partido y periodo | `period_key`, `home`, `away` |
| `team_stat` | equipo, periodo y estadística | `stat_name`, `raw_value` y su lectura: `num`, `made`, `attempted`, `pct` |
| `player_stat` | jugador y estadística | lo mismo, con `position`, `formation` y `seconds` |
| `availability` | consulta de bajas | `status_text`, `reason`, `expected_return`, `fetched_at`. Se acumula, no se reemplaza |
| `pbp_event` | jugada | `period`, `clock`, `type_name`, `player_ids`, marcador, `strength` |
| `shot_chart` | tiro | `player_id`, `x`, `y`, `type`, `status` |
| `game_event` | evento destacado | `event_name`, `player_id`, `game_minute` |
| `team`, `player`, `alias` | equipo, jugador, nombre alterno | nombres normalizados para cruzar fuentes |
| `schedule_game`, `schedule_coverage` | partido del calendario y tramo consultado | para calcular el descanso |

## Gold (`gold.db`)

**`team_game`**: un equipo en un partido. El prefijo `opp_` es lo del rival. Comunes: `is_home`, `rest_days`, `b2b` (partidos en días
seguidos), `three_in_four` (3 partidos en 4 noches), `quality_flags`.

- NBA: `pts` (final) y `pts_reg` (sin prórroga), `q1` a `q4`; tiros `fgm`/`fga`, triples `fg3m`/`fg3a`, libres `ftm`/`fta`; `oreb`,
  `dreb`, `ast`, `stl`, `blk`, `tov`, `pf`; `poss` (posesiones), `pace` (ritmo), `off_rtg`, `def_rtg`, `net_rtg` (puntos por 100
  posesiones), `efg`, `tov_pct`, `orb_pct`, `ft_rate`.
- NHL: `goals_final` (con prórroga y penales) y `goals_reg` (60 minutos), `p1` a `p3`; `sog` (tiros a puerta), `shots_against`,
  `attempts`, `shot_attempts`, `shots_missed`, `shots_blocked`; `pp_goals`, `pp_opps` (superioridad), `sh_goals`, `ev_goals`; `pim`,
  `penalties`, `hits`, `blocks`, `giveaways`, `takeaways`, `fo_won`, `fo_total`, `assists`; `saves`, `save_pct`, `starting_goalie_id`,
  `goalie_pulled_s` (segundos con el portero retirado); `goalie_goals`, `goalie_assists`, `goalie_sog`, `goalie_giveaways`.

**`player_game`**: un jugador en un partido. Comunes: `name`, `started`, `in_model`, `start_utc`, `quality_flags`.

- NBA: `seconds`, `pts`, `reb`, `oreb`, `dreb`, `ast`, `stl`, `blk`, `tov`, `pf`, tiros, `plus_minus`, `usage`, `position_role` (PG a C),
  `position_group`.
- NHL: `toi_s` (segundos en pista), `goals`, `assists`, `points`, `sog`, `hits`, `blocks`, `pim`, `giveaways`, `takeaways`, `position`,
  `is_goalie`; porteros: `saves`, `shots_against`, `save_pct`.

**`data_check`**: lo que no cuadró (`stat`, `check`, `detail`, `excluded`). **`excluded_value`**: el valor original de lo que se dejó
nulo (`value`, `rule`, `detail`).

# Registros

En Postgres cuando hay `DATABASE_URL`. Las tablas propias de un deporte llevan su nombre delante (`nba_`, `nhl_`).

| Tabla | Qué guarda |
|---|---|
| `prediction_log`, `selection_log`, `odds_snapshot` | Registro de fútbol (arriba) |
| `odds_raw`, `closing_price`, `settle_attempts` | De los tres deportes: respuestas de la casa, última cuota previa y reintentos de liquidación |
| `nba_prediction_log`, `nhl_prediction_log` | Mercados de equipo de cada exportación: `family`, `scope` (alcance), `side`, `line`, `model`, `fair`, `mix`, `best_odds`, `best_house`, `n`, `price_label`, `model_version`, `column`, `excluded` (motivo por el que no cuenta), `w` |
| `nba_player_prediction_log`, `nhl_player_prediction_log` | Líneas de jugador: `player_id`, `player_name`, `family`, `side`, `line`, `model`, `ci_low`, `ci_high`, `proj`, `fair`, `best_odds` y `model_name` (qué motor la hizo) |
| `nba_odds_snapshot`, `nhl_odds_snapshot` | Cada cuota vista: `house`, `family`, `scope`, `side`, `line`, `odds`, `fair`, `overround` (margen de la casa), `participant`, `fetched_at` |
| `nba_` y `nhl_` con `team_game`, `player_game`, `team`, `availability`, `excluded_value` | Copia de Gold que lee la app en la nube |
| `export_file` | Último archivo recalculado solo de cada partido; se borra a los 3 días |
| `football_referee_match` | Tarjetas y faltas de cada partido con árbitro |
| `player_name_map` | Qué jugador es cada nombre de la casa, con su confianza |
| `sample_log` | Tamaño de muestra visto, para avisar si baja sin explicación |
| `sport_update_log` | Cada actualización de datos NBA y NHL |
| `sport_league_reference` | Referencia de la liga que usa el motor de patinadores NHL |
