import tomllib
from pathlib import Path

import plotly.graph_objects as go

from ui import theme

ROOT = Path(__file__).resolve().parent.parent


def test_tokens_per_mode():
    light, dark = theme.tokens("light"), theme.tokens("dark")
    assert light["home"] == "#2563EB" and dark["home"] == "#3B82F6"
    assert light["away"] == "#EA580C" and dark["away"] == "#EA580C"
    assert light["ink"] != dark["ink"] and light["bg"] != dark["bg"]
    assert set(light["tier"]) == {"Alta", "Media", "Baja"}
    assert set(light["shots"]) == {"Gol", "Atajado", "Fallado", "Poste", "Bloqueado", "Otro"}
    assert theme.tokens("otro")["home"] == light["home"]  # modo desconocido → claro


def test_streamlit_theme_config():
    cfg = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert "Inter" in cfg["theme"]["font"] and "sans-serif" in cfg["theme"]["font"]
    assert cfg["theme"]["dark"]["backgroundColor"] == "#0F1115"
    assert cfg["theme"]["light"]["primaryColor"] == "#2563EB" and cfg["theme"]["dark"]["primaryColor"] == "#3B82F6"
    assert cfg["theme"]["baseRadius"]


def test_base_layout_uses_mode_tokens():
    fig = theme.base_layout(go.Figure(), 300, mode="dark")
    assert fig.layout.font.color == theme.tokens("dark")["ink"]
    fig2 = theme.base_layout(go.Figure(), 300, mode="light")
    assert fig2.layout.font.color == theme.tokens("light")["ink"]
    assert theme.current_mode() in ("light", "dark")
