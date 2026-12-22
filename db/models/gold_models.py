# db/models/gold_models.py
# Modelo Copo de Nieve (Snowflake Schema) para Power BI + Análisis de Apuestas
# 7 tablas: 2 hechos + 5 dimensiones

from sqlalchemy import Column, Integer, String, Float, Date, DateTime, Index, LargeBinary
from db.database import BaseGold


# ============================================================
# DIMENSIONES
# ============================================================

class DimTeam(BaseGold):
    __tablename__ = "dim_team"
    team_id = Column(Integer, primary_key=True)
    team_name = Column(String, nullable=False)


class DimPlayer(BaseGold):
    __tablename__ = "dim_player"
    player_id = Column(Integer, primary_key=True)
    player_name = Column(String, nullable=False)


class DimCompetition(BaseGold):
    __tablename__ = "dim_competition"
    competition_id = Column(Integer, primary_key=True)
    competition_name = Column(String, nullable=False)
    tier = Column(Integer, nullable=True)  # 1 liga, 2 copa, 3 internacional, 4 amistoso/juvenil


class DimTeamStrength(BaseGold):
    """Fuerza reciente de un equipo (rival) calculada solo con marcadores de la API."""
    __tablename__ = "dim_team_strength"
    team_id = Column(Integer, primary_key=True)
    team_name = Column(String)
    matches_n = Column(Integer)
    ppg = Column(Float)
    gf_pg = Column(Float)
    ga_pg = Column(Float)
    gd_pg = Column(Float)
    fetched_at = Column(DateTime)
    source = Column(String, default="api_results")


class MetaInfo(BaseGold):
    """Pares clave/valor de control (p. ej. schema_version)."""
    __tablename__ = "meta_info"
    key = Column("meta_key", String, primary_key=True)
    value = Column("meta_value", String)


class DimReferee(BaseGold):
    __tablename__ = "dim_referee"
    referee_id = Column(Integer, primary_key=True)  # hash del nombre
    referee_name = Column(String, nullable=False)
    matches_refereed = Column(Integer, default=0)
    avg_yellow_cards = Column(Float, default=0.0)
    avg_red_cards = Column(Float, default=0.0)
    total_yellow_cards = Column(Integer, default=0)
    total_red_cards = Column(Integer, default=0)


class DimDate(BaseGold):
    __tablename__ = "dim_date"
    date_key = Column(Integer, primary_key=True)  # ej: 20241027
    date_actual = Column(Date)
    year = Column(Integer)
    quarter = Column(Integer)
    month = Column(Integer)
    month_name = Column(String)
    day = Column(Integer)
    day_name = Column(String)
    is_weekend = Column(Integer)


# ============================================================
# HECHOS - TABLA PRINCIPAL: EQUIPO POR PARTIDO
# Grano: 1 fila por equipo por partido (2 filas por partido)
# ============================================================

class FactTeamMatch(BaseGold):
    __tablename__ = "fact_team_match"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # --- Claves / Dimensiones ---
    match_id = Column(Integer, nullable=False, index=True)
    date_key = Column(Integer, index=True)          # FK → dim_date
    team_id = Column(Integer, nullable=False, index=True)   # FK → dim_team
    opponent_id = Column(Integer, nullable=False, index=True)  # FK → dim_team
    competition_id = Column(Integer, index=True)     # FK → dim_competition
    referee_id = Column(Integer, nullable=True)       # FK → dim_referee
    season_num = Column(Integer)
    is_home = Column(Integer)  # 1=Local, 0=Visitante

    # --- Goles: Partido Completo (FT) ---
    goals_for = Column(Integer)
    goals_against = Column(Integer)
    total_goals = Column(Integer)

    # --- Goles: Primer Tiempo (HT) --- NULL cuando no se pueden conocer
    goals_ht_for = Column(Integer, nullable=True)
    goals_ht_against = Column(Integer, nullable=True)
    total_goals_ht = Column(Integer, nullable=True)
    ht_available = Column(Integer, default=0)  # 1 si los goles por mitad son confiables

    # --- Goles: Segundo Tiempo (2H) ---
    goals_2h_for = Column(Integer, nullable=True)
    goals_2h_against = Column(Integer, nullable=True)
    total_goals_2h = Column(Integer, nullable=True)

    # Las estadísticas de conteo no tienen valor por defecto: si la API no da el dato, la columna queda NULL (nunca 0).
    # --- Calidad del dato ---
    stats_missing = Column(Integer, default=0)      # 1 si la API no entregó stats FT
    stats_missing_ht = Column(Integer, default=0)
    stats_missing_2h = Column(Integer, default=0)
    extra_time = Column(Integer, default=0)   # 1 = hubo prórroga: goles y estadísticas son solo de los 90 minutos
    xg_source = Column(String, nullable=True)        # 'stats' | 'shotmap' | NULL
    total_shots_source = Column(String, nullable=True)  # 'stats' | 'sum' | NULL

    # --- Rojas (minuto de la primera) ---
    first_red_for_minute = Column(Float, nullable=True)
    first_red_against_minute = Column(Float, nullable=True)

    # --- Stats ampliadas FT ---
    shots_blocked_for = Column(Integer, nullable=True)
    shots_blocked_against = Column(Integer, nullable=True)
    shots_inside_box_for = Column(Integer, nullable=True)
    shots_inside_box_against = Column(Integer, nullable=True)
    big_chances_for = Column(Integer, nullable=True)
    big_chances_against = Column(Integer, nullable=True)
    woodwork_for = Column(Integer, nullable=True)
    woodwork_against = Column(Integer, nullable=True)
    passes_completed_for = Column(Integer, nullable=True)
    passes_completed_against = Column(Integer, nullable=True)
    passes_total_for = Column(Integer, nullable=True)
    passes_total_against = Column(Integer, nullable=True)

    # --- Stats ampliadas HT ---
    shots_blocked_ht_for = Column(Integer, nullable=True)
    shots_blocked_ht_against = Column(Integer, nullable=True)
    shots_inside_box_ht_for = Column(Integer, nullable=True)
    shots_inside_box_ht_against = Column(Integer, nullable=True)
    big_chances_ht_for = Column(Integer, nullable=True)
    big_chances_ht_against = Column(Integer, nullable=True)
    woodwork_ht_for = Column(Integer, nullable=True)
    woodwork_ht_against = Column(Integer, nullable=True)
    passes_completed_ht_for = Column(Integer, nullable=True)
    passes_completed_ht_against = Column(Integer, nullable=True)
    passes_total_ht_for = Column(Integer, nullable=True)
    passes_total_ht_against = Column(Integer, nullable=True)

    # --- Stats ampliadas 2H ---
    shots_blocked_2h_for = Column(Integer, nullable=True)
    shots_blocked_2h_against = Column(Integer, nullable=True)
    shots_inside_box_2h_for = Column(Integer, nullable=True)
    shots_inside_box_2h_against = Column(Integer, nullable=True)
    big_chances_2h_for = Column(Integer, nullable=True)
    big_chances_2h_against = Column(Integer, nullable=True)
    woodwork_2h_for = Column(Integer, nullable=True)
    woodwork_2h_against = Column(Integer, nullable=True)
    passes_completed_2h_for = Column(Integer, nullable=True)
    passes_completed_2h_against = Column(Integer, nullable=True)
    passes_total_2h_for = Column(Integer, nullable=True)
    passes_total_2h_against = Column(Integer, nullable=True)

    # --- Stats: Partido Completo (FT) — A Favor / En Contra ---
    shots_on_target_for = Column(Integer, nullable=True)
    shots_on_target_against = Column(Integer, nullable=True)
    shots_off_target_for = Column(Integer, nullable=True)
    shots_off_target_against = Column(Integer, nullable=True)
    total_shots_for = Column(Integer, nullable=True)
    total_shots_against = Column(Integer, nullable=True)
    corners_for = Column(Integer, nullable=True)
    corners_against = Column(Integer, nullable=True)
    fouls_for = Column(Integer, nullable=True)
    fouls_against = Column(Integer, nullable=True)
    yellow_cards_for = Column(Integer, nullable=True)
    yellow_cards_against = Column(Integer, nullable=True)
    red_cards_for = Column(Integer, nullable=True)
    red_cards_against = Column(Integer, nullable=True)
    possession_for = Column(Float, nullable=True)

    # --- Stats: Primer Tiempo (HT) — A Favor / En Contra ---
    shots_on_target_ht_for = Column(Integer, nullable=True)
    shots_on_target_ht_against = Column(Integer, nullable=True)
    shots_off_target_ht_for = Column(Integer, nullable=True)
    shots_off_target_ht_against = Column(Integer, nullable=True)
    total_shots_ht_for = Column(Integer, nullable=True)
    total_shots_ht_against = Column(Integer, nullable=True)
    corners_ht_for = Column(Integer, nullable=True)
    corners_ht_against = Column(Integer, nullable=True)
    fouls_ht_for = Column(Integer, nullable=True)
    fouls_ht_against = Column(Integer, nullable=True)
    yellow_cards_ht_for = Column(Integer, nullable=True)
    yellow_cards_ht_against = Column(Integer, nullable=True)
    red_cards_ht_for = Column(Integer, nullable=True)
    red_cards_ht_against = Column(Integer, nullable=True)
    possession_ht_for = Column(Float, nullable=True)

    # --- Stats: Segundo Tiempo (2H) — A Favor / En Contra ---
    shots_on_target_2h_for = Column(Integer, nullable=True)
    shots_on_target_2h_against = Column(Integer, nullable=True)
    shots_off_target_2h_for = Column(Integer, nullable=True)
    shots_off_target_2h_against = Column(Integer, nullable=True)
    total_shots_2h_for = Column(Integer, nullable=True)
    total_shots_2h_against = Column(Integer, nullable=True)
    corners_2h_for = Column(Integer, nullable=True)
    corners_2h_against = Column(Integer, nullable=True)
    fouls_2h_for = Column(Integer, nullable=True)
    fouls_2h_against = Column(Integer, nullable=True)
    yellow_cards_2h_for = Column(Integer, nullable=True)
    yellow_cards_2h_against = Column(Integer, nullable=True)
    red_cards_2h_for = Column(Integer, nullable=True)
    red_cards_2h_against = Column(Integer, nullable=True)
    possession_2h_for = Column(Float, nullable=True)

    # --- xG (Expected Goals) --- NULL cuando no hay fuente (sin default: el ORM
    #     aplicaría el default al recibir None)
    xg_for = Column(Float, nullable=True)
    xg_against = Column(Float, nullable=True)
    overperformance = Column(Float, nullable=True)  # goals_for - xg_for

    # --- Mercados de Apuestas: Partido Completo (FT) ---
    match_result = Column(String)   # W / D / L
    points = Column(Integer)  # 3 / 1 / 0
    win = Column(Integer)
    draw = Column(Integer)
    loss = Column(Integer)
    is_btts = Column(Integer)  # Both Teams To Score
    is_over_0_5 = Column(Integer)
    is_over_1_5 = Column(Integer)
    is_over_2_5 = Column(Integer)
    is_over_3_5 = Column(Integer)
    is_over_4_5 = Column(Integer)
    clean_sheet = Column(Integer)  # 1 si no recibió gol
    scored_first = Column(Integer)
    conceded_first = Column(Integer)
    first_goal_minute = Column(Float, nullable=True)

    # --- Mercados de Apuestas: Primer Tiempo (HT) ---
    result_ht = Column(String, nullable=True)   # W / D / L del HT (NULL si no se conoce el 1T)
    is_btts_ht = Column(Integer, nullable=True)
    is_over_0_5_ht = Column(Integer, nullable=True)
    is_over_1_5_ht = Column(Integer, nullable=True)
    clean_sheet_ht = Column(Integer, nullable=True)

    # --- Rolling Averages (Tendencias) ---
    goals_for_roll3 = Column(Float)
    goals_for_roll5 = Column(Float)
    goals_against_roll3 = Column(Float)
    goals_against_roll5 = Column(Float)
    xg_for_roll3 = Column(Float)
    xg_for_roll5 = Column(Float)
    shots_on_target_for_roll3 = Column(Float)
    total_shots_for_roll3 = Column(Float)
    corners_for_roll3 = Column(Float)

    # Índices compuestos para optimizar consultas de Power BI
    __table_args__ = (
        Index('idx_ftm_match_team', 'match_id', 'team_id', unique=True),
        Index('idx_ftm_team_date', 'team_id', 'date_key'),
    )


# ============================================================
# HECHOS - TABLA SECUNDARIA: JUGADOR POR PARTIDO (PLAYER PROPS)
# Grano: 1 fila por jugador por partido
# ============================================================

class FactPlayerMatch(BaseGold):
    __tablename__ = "fact_player_match"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # --- Claves / Dimensiones ---
    match_id = Column(Integer, nullable=False, index=True)
    date_key = Column(Integer, index=True)             # FK → dim_date
    player_id = Column(Integer, nullable=False, index=True)  # FK → dim_player
    team_id = Column(Integer, nullable=False, index=True)    # FK → dim_team
    jersey_number = Column(Integer, nullable=True)
    is_home = Column(Integer, default=0)
    is_starter = Column(Integer, default=0)  # 1=Titular

    # --- Stats Principales ---
    minutes_played = Column(Integer)
    goals = Column(Integer)
    total_shots = Column(Integer)
    shots_on_target = Column(Integer)
    xg = Column(Float)
    passes_completed = Column(Integer)
    key_passes = Column(Integer)
    xa = Column(Float)
    fouls_committed = Column(Integer)
    fouls_received = Column(Integer)
    interceptions = Column(Integer)
    clearances = Column(Integer)

    # --- Ampliación: disciplina, aporte, posición, fuente ---
    yellow_cards = Column(Integer)
    red_cards = Column(Integer)
    assists = Column(Integer)
    shots_blocked = Column(Integer)
    rating = Column(Float, nullable=True)
    xgot = Column(Float, nullable=True)
    position_name = Column(String, nullable=True)   # Portero / Defensor / Mediocampista / Delantero
    formation_line = Column(Integer, nullable=True)  # 1..4
    stats_source = Column(String, nullable=True)     # 'lineup' | 'shotmap' | NULL

    # --- Rolling Averages (Tendencias) ---
    goals_roll3 = Column(Float)
    goals_roll5 = Column(Float)
    total_shots_roll3 = Column(Float)
    total_shots_roll5 = Column(Float)
    sot_roll3 = Column(Float)
    sot_roll5 = Column(Float)
    key_passes_roll3 = Column(Float)
    fouls_committed_roll3 = Column(Float)
    passes_completed_roll3 = Column(Float)

    # Índices compuestos para optimizar
    __table_args__ = (
        Index('idx_fpm_match_player', 'match_id', 'player_id', unique=True),
        Index('idx_fpm_player_date', 'player_id', 'date_key'),
    )


# ============================================================
# HECHOS - TIROS (grano: 1 tiro)
# ============================================================

class FactShot(BaseGold):
    __tablename__ = "fact_shot"

    id = Column(Integer, primary_key=True, autoincrement=True)
    match_id = Column(Integer, nullable=False, index=True)
    date_key = Column(Integer, index=True)
    team_id = Column(Integer, index=True)
    opponent_id = Column(Integer)
    player_id = Column(Integer, index=True)
    minute = Column(Float)
    added_time = Column(Float)   # minutos de adición del tiro («90 + 2» → 2)
    xg = Column(Float)
    xgot = Column(Float)
    body_part = Column(String)
    outcome_name = Column(String)
    is_goal = Column(Integer, default=0)
    is_on_target = Column(Integer, default=0)
    position_x = Column(Float)  # profundidad 0-100 ('line' en la API)
    position_y = Column(Float)  # lateral 0-100 ('side' en la API)


# ============================================================
# HECHOS - EVENTOS (grano: 1 evento)
# ============================================================

class FactEvent(BaseGold):
    __tablename__ = "fact_event"

    id = Column(Integer, primary_key=True, autoincrement=True)
    match_id = Column(Integer, nullable=False, index=True)
    date_key = Column(Integer, index=True)
    team_id = Column(Integer, index=True)
    minute = Column(Float)
    event_type_name = Column(String)
    event_sub_type = Column(String)
    primary_player_id = Column(Integer)
    secondary_player_id = Column(Integer)
    is_goal = Column(Integer, default=0)
    is_yellow = Column(Integer, default=0)
    is_red = Column(Integer, default=0)
    is_sub = Column(Integer, default=0)


# ============================================================
# CONTROLES DE DATOS (grano: 1 control que no cuadró en un partido)
# ============================================================

class DataCheck(BaseGold):
    """Lo que no cuadró en un partido. La estadística marcada ya quedó nula en las tablas de hechos."""
    __tablename__ = "data_check"

    match_id = Column(Integer, primary_key=True)
    team_id = Column(Integer, primary_key=True)   # 0 = del partido entero
    check = Column(String, primary_key=True)      # mitades, jugadores, minutos, tiro_repetido, evento_repetido, sin_marcador, sin_fecha
    stat = Column(String, primary_key=True)       # estadística excluida; "" si no aplica
    detail = Column(String)
    created_at = Column(String)


class LeagueResult(BaseGold):
    """Marcador de cada partido terminado de una liga (`analysis/league_table.py`). Es dato descargado, no calculado: ningún
    reproceso lo borra."""
    __tablename__ = "league_result"

    match_id = Column(Integer, primary_key=True)
    competition_id = Column(Integer, nullable=False)
    season_num = Column(Integer, nullable=False)
    stage_num = Column(Integer, nullable=True)       # Apertura, Clausura, fase de liga... de la misma temporada
    group_num = Column(Integer, nullable=True)
    round_num = Column(Integer, nullable=True)       # jornada; nulo en eliminatorias
    start_utc = Column(String, nullable=False)       # ISO UTC
    home_id = Column(Integer, nullable=False)
    away_id = Column(Integer, nullable=False)
    home_score = Column(Integer, nullable=False)
    away_score = Column(Integer, nullable=False)
    minutes = Column(Float, nullable=True)           # 90, o más con la adición; 120 o más con prórroga o penaltis
    fetched_at = Column(String, nullable=False)

    __table_args__ = (Index('idx_league_result_time', 'competition_id', 'start_utc'),)


# ============================================================
# SEGUIMIENTO DE PREDICCIONES Y CUOTAS (calibración del modelo)
# Fechas como texto ISO para no depender del parseo de SQLite.
# ============================================================

class PredictionLog(BaseGold):
    """Una fila por (partido, mercado) predicho antes del partido; `outcome` se rellena al liquidar."""
    __tablename__ = "prediction_log"
    match_id = Column(Integer, primary_key=True)
    market_key = Column(String, primary_key=True)
    label = Column(String)
    family = Column(String)
    period = Column(String)
    prob = Column(Float)
    p05 = Column(Float, nullable=True)
    p95 = Column(Float, nullable=True)
    tier = Column(String, nullable=True)
    odd = Column(Float, nullable=True)
    house = Column(String, nullable=True)
    fair_market = Column(Float, nullable=True)
    flag = Column(String, nullable=True)
    created_at = Column(String)
    home_name = Column(String)
    away_name = Column(String)
    fixture_date = Column(String, nullable=True)
    outcome = Column(Integer, nullable=True)   # 1 | 0 | NULL (nula o dato faltante)
    settled_at = Column(String, nullable=True)
    model_version = Column(String, nullable=True)
    w = Column(Float, nullable=True)           # peso del modelo en la mezcla de ese día


class OddsSnapshot(BaseGold):
    """Cuotas observadas en cada análisis (solo se agregan filas)."""
    __tablename__ = "odds_snapshot"
    id = Column(Integer, primary_key=True, autoincrement=True)
    match_id = Column(Integer, nullable=False, index=True)
    house = Column(String, nullable=False)
    market_key = Column(String, nullable=False)
    period = Column(String, nullable=True)     # FT, 1T, 2T o 1T/FT; con `line`, sale de market_key (core/market_key.py)
    line = Column(Float, nullable=True)
    odd = Column(Float, nullable=False)
    fetched_at = Column(String, nullable=False)


class SelectionLog(BaseGold):
    """B5: cada selección CON VALOR / DIVERSIÓN de la última exportación antes del inicio, por versión del modelo.
    `outcome` sale de 365Scores al liquidar; `manual` = 1 si el usuario lo corrigió (p. ej. con Opta)."""
    __tablename__ = "selection_log"
    match_id = Column(Integer, primary_key=True)
    model_version = Column(String, primary_key=True)
    market_key = Column(String, primary_key=True)
    label = Column(String)
    family = Column(String)
    column = Column(String)
    house = Column(String, nullable=True)
    odds = Column(Float)
    model = Column(Float, nullable=True)
    fair = Column(Float, nullable=True)
    mix = Column(Float, nullable=True)
    value = Column(Float, nullable=True)
    cost = Column(Float, nullable=True)
    opta_settled = Column(Integer, nullable=True)   # 1 | 0 | NULL (sin dato)
    fetched_at = Column(String, nullable=True)
    kickoff_utc = Column(String)
    home_name = Column(String)
    away_name = Column(String)
    created_at = Column(String)
    last_odds = Column(Float, nullable=True)        # última cuota guardada antes del inicio (al liquidar)
    outcome = Column(Integer, nullable=True)        # 1 | 0 | NULL (nula o dato faltante)
    settled_at = Column(String, nullable=True)
    manual = Column(Integer, nullable=True)
    note = Column(String, nullable=True)
    review = Column(String, nullable=True)          # tarjetas: "ok" | "revisar: ..." (eventos frente a estadísticas)
    retro = Column(Integer, nullable=True)          # 1 = retrospectiva (recalculada después): no cuenta
    hidden = Column(Integer, nullable=True)         # 1 = oculta (misma idea / opinión / topes): liquidada, aparte
    hidden_reason = Column(String, nullable=True)
    w = Column(Float, nullable=True)                # peso del modelo usado en la mezcla, y su muestra
    w_n = Column(Integer, nullable=True)
    p05 = Column(Float, nullable=True)              # intervalo del 90 % del modelo
    p95 = Column(Float, nullable=True)


class OddsRaw(BaseGold):
    """Respuesta completa de la casa (JSON comprimido con gzip) en cada consulta, para repetir una prueba después."""
    __tablename__ = "odds_raw"
    id = Column(Integer, primary_key=True, autoincrement=True)
    sport = Column(String, nullable=False)
    match_id = Column(Integer, nullable=True, index=True)
    house = Column(String, nullable=False)
    event_id = Column(Integer, nullable=True)
    kind = Column(String, nullable=False)           # "event" (ofertas del partido) | "list" (lista de partidos)
    fetched_at = Column(String, nullable=False)
    payload = Column(LargeBinary, nullable=False)
