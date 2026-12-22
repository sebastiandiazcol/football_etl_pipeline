# main.py
import argparse
import json

from db.database import init_db, SessionBronze, SessionSilver, SessionGold
from db.models.bronze_models import RawMatchData
from extract.api_client import BASE, BASE_PARAMS, StopRun, football_client

from transform.bronze_to_silver import BronzeToSilverETL
from transform.silver_to_gold import SilverToGoldETL, compute_rolling_averages, compute_dim_referee, generate_dim_date

from utils.logger import setup_logger

logger = setup_logger("MainPipeline")

STATS_PERIODS = {"Partido_Completo": None, "Primer_Tiempo": 6, "Segundo_Tiempo": 8}


def fetch_and_save_bronze(match_id: int, db_bronze, client=None) -> tuple:
    """Pide el partido y sus estadísticas (total, 1T y 2T) por el cliente con pausa y lo guarda en Bronze.
    Un 403/429 (`StopRun`) no se captura: detiene a quien llama. Devuelve (general, stats) en JSON o (None, None)."""
    client = client or football_client()
    logger.info(f"[{match_id}] Descargando datos crudos de la API...")
    status, general = client.get_json(f"{BASE}/game/", dict(BASE_PARAMS, gameId=int(match_id)))
    if status != 200 or not general:
        logger.error(f"[{match_id}] La API no dio el partido (HTTP {status}).")
        return None, None
    stats = {}
    for period, filter_id in STATS_PERIODS.items():
        params = dict(BASE_PARAMS, games=int(match_id))
        if filter_id:
            params["filterId"] = filter_id
        s_status, payload = client.get_json(f"{BASE}/game/stats/", params)
        stats[period] = payload if s_status == 200 and payload is not None else {}
    try:
        existing_raw = db_bronze.query(RawMatchData).filter_by(match_id=str(match_id)).first()
        if existing_raw:
            db_bronze.delete(existing_raw)
            db_bronze.flush()
        db_bronze.add(RawMatchData(match_id=str(match_id), endpoint_source="general_and_stats_all_periods",
                                   raw_json=json.dumps({"general": general, "stats": stats})))
        db_bronze.commit()
    except Exception as e:  # noqa: BLE001 - un fallo de la base local no detiene a los demás partidos
        logger.error(f"[{match_id}] Error guardando en Bronze: {e}")
        db_bronze.rollback()
        return None, None
    logger.info(f"[{match_id}] Guardado en BRONZE exitoso.")
    return json.dumps(general), json.dumps(stats)

def run_full_pipeline(match_id: int, client=None):
    """Orquestador principal del ETL para un partido especifico. Un 403/429 (`StopRun`) sube a quien llama."""
    logger.info(f"{'='*50}")
    logger.info(f"INICIANDO PIPELINE MEDALLION PARA MATCH ID: {match_id}")
    logger.info(f"{'='*50}")

    db_bronze = SessionBronze()
    db_silver = SessionSilver()
    db_gold = SessionGold()

    try:
        general_json, stats_json = fetch_and_save_bronze(match_id, db_bronze, client=client)
        
        if not general_json:
            logger.error("Abortando pipeline por fallo en extraccion.")
            return

        silver_etl = BronzeToSilverETL(db_silver)
        silver_etl.process_match(general_json, stats_json)
        
        gold_etl = SilverToGoldETL(db_silver, db_gold)
        gold_etl.process_match_to_gold(match_id)
        
        logger.info(f"PIPELINE COMPLETADO CON EXITO PARA MATCH {match_id}")

    finally:
        db_bronze.close()
        db_silver.close()
        db_gold.close()

def finished_match_ids(games: list, max_matches: int) -> list:
    """IDs de los `max_matches` partidos finalizados más recientes (orden descendente por fecha)."""
    finished = [g for g in games if g.get('statusGroup') == 4 and g.get('id')]
    finished.sort(key=lambda g: g.get('startTime') or '', reverse=True)
    return [int(g['id']) for g in finished[:max_matches]]


def process_team_matches(team_id: int, max_matches: int = 10, progress_callback=None,
                         skip_match_ids=None, games=None, client=None) -> int:
    """
    Descarga y procesa los últimos N partidos finalizados de un equipo.
    - `games`: lista ya obtenida de la API (evita una segunda llamada).
    - `skip_match_ids`: partidos que ya están en Gold y no deben re-descargarse.
    - `client`: cliente con pausa (por defecto el de fútbol, compartido por el proceso).
    Un 403/429 detiene el ciclo y sube como `StopRun`. Devuelve cuántos partidos se procesaron.
    """
    from analysis.strength import fetch_team_results

    client = client or football_client()
    logger.info(f"Buscando los ultimos {max_matches} partidos del equipo {team_id}...")
    if games is None:
        games = fetch_team_results(team_id, timeout=15, client=client)
    if not games:
        logger.warning(f"No se encontraron partidos para el equipo {team_id}")
        return 0

    wanted = finished_match_ids(games, max_matches)
    skip = set(skip_match_ids or ())
    to_process = [mid for mid in wanted if mid not in skip]
    by_id = {int(g['id']): g for g in games if g.get('id')}
    logger.info(f"{len(wanted)} partidos finalizados recientes; {len(to_process)} por descargar.")

    for i, match_id in enumerate(to_process, 1):
        game = by_id.get(match_id, {})
        home = (game.get('homeCompetitor') or {}).get('name', 'Local')
        away = (game.get('awayCompetitor') or {}).get('name', 'Visitante')
        if progress_callback:
            progress_callback(i, len(to_process), f"{home} vs {away}")
        logger.info(f"[{i}/{len(to_process)}] Pipeline para: {home} vs {away} (ID: {match_id})")
        try:
            run_full_pipeline(match_id, client=client)
        except StopRun as e:
            logger.warning(f"Descarga detenida en el partido {match_id}: {e}")
            raise
        except Exception as e:
            logger.error(f"Error procesando partido {match_id}: {e}")

    logger.info(f"PROCESAMIENTO COMPLETADO PARA EL EQUIPO {team_id}.")
    return len(to_process)

def main():
    parser = argparse.ArgumentParser(description="Football Data Medallion ETL Pipeline")
    
    parser.add_argument(
        '--mode', 
        choices=['process_match', 'process_team'], 
        required=True, 
        help="Modo de ejecucion."
    )
    parser.add_argument('--match', type=int, help="ID del partido especifico a procesar (para process_match)")
    parser.add_argument('--team', type=int, help="ID del equipo a procesar (para process_team)")
    parser.add_argument('--matches', type=int, default=10, help="Numero de partidos a extraer (por defecto 10)")
    
    args = parser.parse_args()

    init_db()

    if args.mode == 'process_match':
        if not args.match:
            logger.error("[ERROR] Debes proporcionar el ID del partido con --match")
            return
        run_full_pipeline(args.match)
        
    elif args.mode == 'process_team':
        if not args.team:
            logger.error("[ERROR] Debes proporcionar el ID del equipo con --team")
            return
        process_team_matches(args.team, args.matches)
        
        # Post-procesamiento Gold
        logger.info("Ejecutando post-procesamiento Gold...")
        compute_rolling_averages()
        compute_dim_referee()
        generate_dim_date()
        logger.info("Post-procesamiento completado.")

if __name__ == "__main__":
    main()