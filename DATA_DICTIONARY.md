# Diccionario de datos — capa Gold (`03_gold.db`)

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
Pares clave/valor de control: `meta_key` (PK), `meta_value`. Clave usada: `schema_version`.

## Hechos

### `fact_team_match`
Grano: un equipo en un partido (dos filas por partido).

**Claves y contexto**: `match_id`, `date_key`, `team_id`, `opponent_id`, `competition_id`, `referee_id`,
`season_num`, `is_home`.

**Goles**: `goals_for`, `goals_against`, `total_goals`; por mitades `goals_ht_for`, `goals_ht_against`,
`total_goals_ht`, `goals_2h_for`, `goals_2h_against`, `total_goals_2h`. Las columnas de mitades son **NULL** cuando no
se pueden conocer; `ht_available` (1/0) lo indica.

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
`fouls_committed_roll3`, `passes_completed_roll3`.

### `fact_shot` (nueva)
Grano: un tiro. `match_id`, `date_key`, `team_id`, `opponent_id`, `player_id`, `minute`, `xg`, `xgot`, `body_part`,
`outcome_name` (Gol / Atajado / Bloqueado / Fallado / Poste), `is_goal`, `is_on_target` (Gol + Atajado),
`position_x` (posición lateral 0–100, `line` en la API), `position_y` (profundidad hacia el arco 0–100, `side` en la API; verificado con datos reales: goles cerca de 100).

### `fact_event` (nueva)
Grano: un evento. `match_id`, `date_key`, `team_id`, `minute` (sin descuento; la API trae `addedTime` aparte),
`event_type_name`, `event_sub_type`, `primary_player_id`, `secondary_player_id`, `is_goal`, `is_yellow`, `is_red`,
`is_sub`.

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
| `market_key` | TEXT (PK) | Clave del mercado: `<periodo>.<familia>[.<línea>].<lado>`, p. ej. `ft.ou.2.5.over`, `ht.btts.yes`, `count.corners_total.9.5.over`, `ft.ah.-1.5.home` |
| `label` | TEXT | Nombre legible del mercado |
| `family` | TEXT | `resultado`, `goles`, `equipo`, `mitades`, `tiros`, `corners`, `faltas`, `tarjetas`, `handicap`, `jugadores` |
| `period` | TEXT | `FT`, `1T` o `2T` |
| `prob` | REAL | Probabilidad del modelo (variante mezcla), 0 a 1 |
| `p05`, `p95` | REAL, NULL | Límites del intervalo bootstrap del 90% |
| `tier` | TEXT, NULL | Nivel de confianza: Alta, Media o Baja |
| `odd` | REAL, NULL | Mejor cuota decimal entre casas al analizar (NULL si el mercado no tenía cuota) |
| `house` | TEXT, NULL | Casa de esa cuota (Rushbet o BetPlay) |
| `fair_market` | REAL, NULL | Probabilidad de mercado sin margen (NULL si la oferta es de un solo lado) |
| `flag` | TEXT, NULL | Valor firme, Valor posible, Sin intervalo, Revisar o Sin valor |
| `created_at` | TEXT | Momento del análisis (ISO) |
| `home_name`, `away_name` | TEXT | Nombres de los equipos (para leer el registro sin joins) |
| `fixture_date` | TEXT, NULL | Fecha del partido |
| `outcome` | INTEGER, NULL | 1 acertó, 0 falló; NULL = pendiente, apuesta nula (hándicap entero empatado) o dato faltante |
| `settled_at` | TEXT, NULL | Momento de la liquidación |

### `odds_snapshot` (nueva)
Grano: una cuota observada en un análisis. Solo se agregan filas; sirve para el movimiento de cuota entre análisis (primera vs. última cuota
por `match_id`, `house` y `market_key`).

| Columna | Tipo | Significado |
|---|---|---|
| `id` | INTEGER (PK, autoincremental) | Identificador de la fila |
| `match_id` | INTEGER (indexada) | Partido analizado |
| `house` | TEXT | Rushbet o BetPlay |
| `market_key` | TEXT | Misma clave que en `prediction_log` |
| `odd` | REAL | Cuota decimal |
| `fetched_at` | TEXT | Momento en que se consultó la cuota (ISO) |

## Silver (referencia)

`silver_matches`, `silver_match_stats` (EAV por período), `silver_match_events`, `silver_match_lineups` (ahora con
`goals`, `assists`, `total_shots`, `shots_on_target`, `shots_off_target`, `shots_blocked`, `xg`, `xgot`, `rating`,
`position_name`, `formation_name`), `silver_match_shots`.

## Bronze (referencia)

`raw_match_data`: `match_id`, `endpoint_source`, `raw_json` (JSON completo: `{"general": ..., "stats": {...}}`),
`scraped_at`. Permite reconstruir Silver y Gold sin volver a la API.
