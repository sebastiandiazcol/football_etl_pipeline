"""Capturas de la app con Playwright (solo desarrollo).

Uso: .venv/Scripts/python tests/screenshots.py [--out tests/_shots/oceanos] [--home 156 --away 135 --game 4750758 --n 10]
     [--widths 1440,1024] [--modes light,dark]

Lanza la app en el puerto 8601 con un directorio de datos temporal, abre el enlace directo, inicia sesión con las
credenciales por defecto, espera el análisis (descarga real de la API la primera vez; para ver cuotas el partido debe
estar programado) y captura cada pestaña en cada ancho y modo, más varias selecciones de la pestaña Mercados.

Streamlit desplaza el contenido dentro de su propio contenedor, así que antes de cada captura se agranda la ventana
al alto real del contenido. También se avisa si la página tiene barra de desplazamiento horizontal.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
import unicodedata
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = "8601"
TABS = ["Resumen", "Cuotas y valor", "Mercados", "Jugadores", "Rendimiento", "Contexto", "Combinadas", "Historial", "Exportar"]
# (familia, período) de la pestaña Mercados; un período que no existe se omite
LADDER_VIEWS = [("Goles", None), ("Goles", "1T"), ("Resultado", None), ("Hándicap", None), ("Mitades", None),
                ("Córners", None), ("Córners", "2T"), ("Tiros a puerta", "1T"), ("Tarjetas", None), ("Faltas", None)]
_CONTENT_JS = """() => {
  let scroller = document.scrollingElement;
  for (const el of document.querySelectorAll('*')) {
    const st = getComputedStyle(el);
    if ((st.overflowY === 'auto' || st.overflowY === 'scroll') && el.scrollHeight > el.clientHeight + 1 &&
        el.scrollHeight > scroller.scrollHeight * 0.5 && el.clientWidth > 600) { scroller = el; break; }
  }
  // fondo real: el panel de pestaña visible (las pestañas ocultas no cuentan)
  let bottom = 0;
  for (const el of document.querySelectorAll('[role="tabpanel"], [data-testid="stMainBlockContainer"] > *')) {
    const r = el.getBoundingClientRect();
    if (r.height > 0 && el.offsetParent !== null) bottom = Math.max(bottom, r.bottom + (scroller.scrollTop || 0));
  }
  const overflowX = Array.from(document.querySelectorAll('[data-testid="stMain"], [data-testid="stAppViewContainer"], body'))
    .some(el => el.scrollWidth > el.clientWidth + 1);
  return {height: Math.ceil(bottom) + 60, overflowX};
}"""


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
    s = unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode()
    return "".join(ch if ch.isalnum() else "_" for ch in s).strip("_")


def _shoot(page, path: Path, width: int) -> None:
    """Agranda la ventana al alto del contenido (con tope) y captura; avisa de desborde horizontal."""
    page.set_viewport_size({"width": width, "height": 900})
    page.wait_for_timeout(600)
    info = page.evaluate(_CONTENT_JS)
    height = max(900, min(int(info["height"]), 16000))
    page.set_viewport_size({"width": width, "height": height})
    page.wait_for_timeout(1500)  # los gráficos responsivos se redibujan
    page.screenshot(path=str(path), full_page=True)
    if page.evaluate(_CONTENT_JS)["overflowX"]:
        print("AVISO desborde horizontal:", path.name)


def _login_and_wait(page, url: str) -> None:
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
    tabs.wait_for(timeout=900_000)
    page.wait_for_timeout(2000)


def _click_segment(page, label: str) -> bool:
    btn = page.locator("button:visible", has_text=re.compile(rf"^\s*{re.escape(label)}\s*$"))
    if not btn.count():
        return False
    btn.first.click()
    page.wait_for_timeout(2500)
    return True


def capture(page, out: Path, mode: str, width: int, url: str) -> None:
    _login_and_wait(page, url)
    prefix = f"{width}_{mode}"
    for i, tab in enumerate(TABS, start=1):
        page.get_by_role("tab", name=tab).click()
        page.wait_for_timeout(2500)
        _shoot(page, out / f"{prefix}_{i:02d}_{_slug(tab)}.png", width)
        print("captura:", prefix, tab)
    page.get_by_role("tab", name="Mercados").click()
    page.wait_for_timeout(1500)
    for family, period in LADDER_VIEWS:
        if not _click_segment(page, family):
            print("sin familia:", family)
            continue
        if period and not _click_segment(page, period):
            print("sin período:", family, period)
            continue
        _shoot(page, out / f"{prefix}_03_mercados_{_slug(family)}_{_slug(period or 'completo')}.png", width)
        print("captura:", prefix, "Mercados", family, period or "Completo")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "tests" / "_shots" / "oceanos"))
    ap.add_argument("--home", default="156")
    ap.add_argument("--away", default="135")
    ap.add_argument("--game", default="4750758")
    ap.add_argument("--n", default="10")
    ap.add_argument("--data-dir", default=str(ROOT / "tests" / "_tmp" / "shots_data"))
    ap.add_argument("--modes", default="light,dark")
    ap.add_argument("--widths", default="1440,1024")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    os.makedirs(args.data_dir, exist_ok=True)

    env = dict(os.environ, FOOTBALL_DATA_DIR=args.data_dir, PYTHONIOENCODING="utf-8")
    log = open(out / "app.log", "w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-m", "streamlit", "run", str(ROOT / "app.py"), "--server.headless", "true", "--server.port", PORT,
         "--browser.gatherUsageStats", "false"],
        cwd=str(ROOT), env=env, stdout=log, stderr=subprocess.STDOUT,
    )
    try:
        if not _wait_health():
            print("la app no arrancó")
            return 1
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch()
            for width in [int(w) for w in args.widths.split(",")]:
                for mode in args.modes.split(","):
                    phone = {"user_agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148",
                             "is_mobile": True, "has_touch": True} if width < 600 else {}
                    context = browser.new_context(viewport={"width": width, "height": 900}, color_scheme=mode, **phone)
                    page = context.new_page()
                    page.set_default_timeout(60_000)
                    embed = "&embed_options=dark_theme" if mode == "dark" else "&embed_options=light_theme"
                    url = f"http://localhost:{PORT}/?home={args.home}&away={args.away}&game={args.game}&n={args.n}{embed}"
                    capture(page, out, mode, width, url)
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
        log.close()


if __name__ == "__main__":
    sys.exit(main())
