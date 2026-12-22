# main.py
import argparse
import json

from db import bronze_store, football_store
from db.bronze_store import STATS_PERIODS
from db.database import init_db, SessionBronze
from db.models.bronze_models import _utcnow
from extract.api_client import BASE, BASE_PARAMS, StopRun, data_config, football_client, is_finished

from transform.reprocess import reprocess_match
from transform.silver_to_gold import compute_rolling_averages, compute_dim_referee, generate_dim_date

from utils.logger import setup_logger

logger = setup_logger("MainPipeline")


def _answered(status: int) -> bool:
    """La API contestó por ese partido, aunque sea para decir que no está. Un corte de red o un 5xx no es un intento."""
    return 0 < status < 500


def fetch_and_save_bronze(match_id: int, db_bronze, client=None) -> tuple:
    """Pide un partido terminado y sus estadísticas (total, 1T y 2T) por el cliente con pausa y lo guarda en Bronze.
    Un 403/429 (`StopRun`) no se captura: detiene a quien llama. Devuelve (general, stats) en JSON, o (None, None) si no
    hay nada que guardar: la API no respondió, o el partido no ha terminado o se aplazó."""
    client = client or football_client()
    logger.info(f"[{match_id}] Descargando datos crudos de la API...")
    status, general = client.get_json(f"{BASE}/game/", dict(BASE_PARAMS, gameId=int(match_id)))
    if status != 200 or not is_finished((general or {}).get("game")):
        logger.error(f"[{match_id}] Sin partido terminado que guardar (HTTP {status}).")
        if _answered(status):
            bronze_store.count_attempt(db_bronze, match_id)
        return None, None
    stats, answered = {}, True
    for period, filter_id in STATS_PERIODS.items():
        params = dict(BASE_PARAMS, games=int(match_id))
        if filter_id:
            params["filterId"] = filter_id
        s_status, payload = client.get_json(f"{BASE}/game/stats/", params)
        stats[period] = payload if s_status == 200 and payload is not None else {}
        answered = answered and _answered(s_status)
    try:
        saved = bronze_store.save(db_bronze, match_id, general, stats, counts=answered)
    except Exception as e:  # noqa: BLE001 - un fallo de la base local no detiene a los demás partidos
        logger.error(f"[{match_id}] Error guardando en Bronze: {e}")
        db_bronze.rollback()
        return None, None
    logger.info(f"[{match_id}] Guardado en BRONZE exitoso.")
    return json.dumps(saved["general"]), json.dumps(saved["stats"])


def _must_download(info) -> bool:
    return bronze_store.needs_download(info, _utcnow(), float(data_config()["retry_incomplete_after_h"]))


def _from_store(match_id: int) -> bool:
    """El partido llegó completo de la base compartida. Si ella no responde, un solo partido sí se pide a la API."""
    try:
        return bool(football_store.pull_matches([match_id])) and not _must_download(bronze_store.stored([match_id])[match_id])
    except football_store.StoreUnavailable:
        return False


def run_full_pipeline(match_id: int, client=None) -> bool:
    """Deja un partido en Gold; a la API solo se le pide si no lo tienen terminado y completo ni Bronze ni la base
    compartida, y entonces se sube a ella. Un 403/429 (`StopRun`) sube a quien llama. False si no se pudo."""
    match_id, downloaded = int(match_id), False
    if _must_download(bronze_store.stored([match_id]).get(match_id)) and not _from_store(match_id):
        db_bronze = SessionBronze()
        try:
            downloaded = fetch_and_save_bronze(match_id, db_bronze, client=client)[0] is not None
        finally:
            db_bronze.close()
    done = reprocess_match(match_id)
    if downloaded:
        try:
            football_store.push_matches([match_id])
        except football_store.StoreUnavailable as e:        # queda en Bronze; tools/push_store.py lo sube después
            logger.warning(f"[{match_id}] Sin subir: {e}.")
    logger.info(f"[{match_id}] " + ("Listo en GOLD." if done else "No quedó en la base."))
    return done


def finished_match_ids(games: list, max_matches: int) -> list:
    """IDs de los `max_matches` partidos finalizados más recientes (orden descendente por fecha)."""
    finished = [g for g in games if is_finished(g) and g.get('id')]
    finished.sort(key=lambda g: g.get('startTime') or '', reverse=True)
    return [int(g['id']) for g in finished[:max_matches]]


def history_match_ids(games: list, official_target: int) -> list:
    """IDs de los partidos finalizados, del más nuevo al más viejo, hasta contar `official_target` oficiales. Los
    amistosos de ese tramo entran, pero no cuentan."""
    from analysis.context import is_official

    by_id, ids, official = {int(g['id']): g for g in games if g.get('id')}, [], 0
    for match_id in finished_match_ids(games, len(games)):
        if official >= official_target:
            break
        ids.append(match_id)
        official += is_official(by_id[match_id].get('competitionDisplayName'))
    return ids


def process_team_matches(team_id: int, max_matches: int = 10, progress_callback=None, games=None, client=None,
                         force: bool = False, match_ids=None) -> int:
    """
    Deja en Gold los últimos N partidos finalizados de un equipo. Cada uno se descarga una sola vez: lo que ya está en
    Bronze o en la base compartida se procesa desde ahí, y antes de pedir nada.
    - `games`: lista ya obtenida de la API (evita una segunda llamada).
    - `client`: cliente con pausa (por defecto el de fútbol, compartido por el proceso).
    - `force`: vuelve a procesar también los que ya están en Gold, y descarga aunque la base compartida no responda.
    - `match_ids`: partidos ya elegidos (`history_match_ids`) en vez de los `max_matches` más recientes.
    Un 403/429 detiene el ciclo y sube como `StopRun`; también la base compartida si no responde y aquí falta más de la
    mitad de los partidos (`StoreUnavailable`). Devuelve cuántos partidos se procesaron.
    """
    from analysis.loaders import existing_match_ids
    from analysis.strength import fetch_team_results

    client = client or football_client()
    if games is None:
        games = fetch_team_results(team_id, timeout=15, client=client)
    if not games:
        logger.warning(f"No se encontraron partidos para el equipo {team_id}")
        return 0

    wanted = finished_match_ids(games, max_matches) if match_ids is None else list(match_ids)
    saved, in_gold = bronze_store.stored(wanted), existing_match_ids(team_id)
    pending = [mid for mid in wanted if mid in saved or force or mid not in in_gold]
    download, shared = [mid for mid in pending if _must_download(saved.get(mid))], []
    try:
        shared = football_store.pull_matches(download)
    except football_store.StoreUnavailable:
        if 2 * len(download) > len(wanted) and not force:
            raise
    saved.update(bronze_store.stored(shared))
    download = [mid for mid in download if _must_download(saved.get(mid))]
    rebuild = [mid for mid in pending if mid not in download and (force or mid in shared or mid not in in_gold)]
    to_process = rebuild + download
    if not to_process:
        return 0
    by_id = {int(g['id']): g for g in games if g.get('id')}
    logger.info(f"Equipo {team_id}: {len(wanted)} partidos finalizados recientes; {len(rebuild)} por procesar desde lo "
                f"guardado y {len(download)} por descargar.")

    done = 0
    for i, match_id in enumerate(to_process, 1):
        game = by_id.get(match_id, {})
        home = (game.get('homeCompetitor') or {}).get('name', 'Local')
        away = (game.get('awayCompetitor') or {}).get('name', 'Visitante')
        if progress_callback:
            progress_callback(i, len(to_process), f"{home} vs {away}")
        logger.info(f"[{i}/{len(to_process)}] Pipeline para: {home} vs {away} (ID: {match_id})")
        try:
            done += bool(run_full_pipeline(match_id, client=client))
        except StopRun as e:
            logger.warning(f"Descarga detenida en el partido {match_id}: {e}")
            raise
        except Exception as e:
            logger.error(f"Error procesando partido {match_id}: {e}")

    logger.info(f"PROCESAMIENTO COMPLETADO PARA EL EQUIPO {team_id}: {done} de {len(to_process)}.")
    return done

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