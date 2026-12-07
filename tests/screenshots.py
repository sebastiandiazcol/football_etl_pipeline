"""Capturas de la app con Playwright (solo desarrollo).

Uso: .venv/Scripts/python tests/screenshots.py [--out tests/_shots] [--home 231 --away 235 --game 4732607 --n 10]

Lanza la app en el puerto 8601 con un directorio de datos temporal, abre el enlace directo, inicia sesión con las
credenciales por defecto, espera el análisis (descarga real de la API la primera vez) y captura cada pestaña a
1440 px de ancho en modo claro y oscuro.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = "8601"
TABS = ["Resumen", "Rendimiento", "Contexto", "Goles y resultado", "Tiros, córners, faltas y tarjetas", "Jugadores", "Combinadas", "Exportar"]


def _wait_health(timeout_s: int = 60) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://localhost:{PORT}/_stcore/health", timeout=2) as r:
                if r.read().strip() == b"ok":
                    return True
        except Exception:
            time.sleep(1)
    return False


def _slug(s: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in s.lower()).strip("_")


def capture(page, out: Path, mode: str, url: str) -> None:
    page.goto(url, wait_until="domcontentloaded")
    password = page.locator("input[type='password']")
    tabs = page.get_by_role("tab", name="Resumen")
    # la app tarda unos segundos en arrancar: esperar al login o directamente a las pestañas
    password.or_(tabs).first.wait_for(timeout=120_000)
    if password.count():
        page.locator("input[type='text']").first.fill(os.environ.get("AUTH_USER", "admin"))
        password.first.fill(os.environ.get("AUTH_PASSWORD", "futbol2026"))
        page.get_by_role("button", name="Iniciar sesión").click()
    # esperar a que aparezcan las pestañas del análisis (descarga + bootstrap pueden tardar)
    tabs.wait_for(timeout=420_000)
    page.wait_for_timeout(1500)
    for tab in TABS:
        page.get_by_role("tab", name=tab).click()
        page.wait_for_timeout(2200)
        page.screenshot(path=str(out / f"{mode}_{_slug(tab)}.png"), full_page=True)
        print("captura:", mode, tab)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "tests" / "_shots"))
    ap.add_argument("--home", default="231")
    ap.add_argument("--away", default="235")
    ap.add_argument("--game", default="4732607")
    ap.add_argument("--n", default="10")
    ap.add_argument("--data-dir", default=str(ROOT / "tests" / "_tmp" / "shots_data"))
    ap.add_argument("--modes", default="light,dark")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    os.makedirs(args.data_dir, exist_ok=True)

    env = dict(os.environ, FOOTBALL_DATA_DIR=args.data_dir, PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-m", "streamlit", "run", str(ROOT / "app.py"), "--server.headless", "true", "--server.port", PORT,
         "--browser.gatherUsageStats", "false"],
        cwd=str(ROOT), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        if not _wait_health():
            print("la app no arrancó")
            return 1
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch()
            for mode in args.modes.split(","):
                # viewport alto: el contenedor de Streamlit hace scroll interno y full_page no lo captura
                context = browser.new_context(viewport={"width": 1440, "height": int(os.environ.get("SHOT_HEIGHT", "2600"))}, color_scheme=mode)
                page = context.new_page()
                embed = "&embed_options=dark_theme" if mode == "dark" else "&embed_options=light_theme"
                url = f"http://localhost:{PORT}/?home={args.home}&away={args.away}&game={args.game}&n={args.n}{embed}"
                capture(page, out, mode, url)
                context.close()
            browser.close()
        print("capturas en", out)
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main())
