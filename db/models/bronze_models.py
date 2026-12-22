# db/models/bronze_models.py
from sqlalchemy import Column, Integer, String, DateTime, Text
from datetime import datetime, timezone
from db.database import BaseBronze


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)

class RawMatchData(BaseBronze):
    __tablename__ = "raw_match_data"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    match_id = Column(String, index=True, nullable=False) # ID del partido de 365Scores
    endpoint_source = Column(String) # Ej: "game_details" o "stats"
    raw_json = Column(Text, nullable=False) # El JSON crudo guardado como texto
    scraped_at = Column(DateTime, default=_utcnow)
    complete = Column(Integer)             # 1 = con estadísticas del total y de cada mitad; NULL = por calcular o no terminado
    attempts = Column(Integer, default=1)  # veces que se pidió
    kickoff = Column(DateTime)             # inicio del partido (UTC)
    processed_to_silver = Column(Integer, default=0) # 0 = No, 1 = Sí (Para control del ETL)