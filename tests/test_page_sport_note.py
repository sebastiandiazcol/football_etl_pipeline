"""El aviso al pie de la pantalla de NBA y NHL solo nombra lo que de verdad falta."""
import inspect

from core.absences import ENABLED
from ui import page_sport


def test_note_names_only_what_the_model_leaves_out():
    note = page_sport.PHASE_NOTE.lower()
    assert "portero" not in note and "compañero" not in note and "pendiente" not in note     # ya funcionan
    assert "viajes" in note and "bajas" in note
    assert not ENABLED["nba"] and not ENABLED["nhl"]      # si algún día se activa el ajuste, este texto debe cambiar
    assert "PHASE_NOTE" in inspect.getsource(page_sport._render_match)
