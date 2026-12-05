"""Humo: lanza la app en modo headless, espera el endpoint de salud y exige que no haya Traceback.

Uso: .venv/Scripts/python tests/smoke_streamlit.py
"""
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = "8599"
TIMEOUT_S = 40


def main() -> int:
    env = dict(os.environ)
    env.setdefault("FOOTBALL_DATA_DIR", str(ROOT / "tests" / "_tmp" / "smoke"))
    os.makedirs(env["FOOTBALL_DATA_DIR"], exist_ok=True)
    env["PYTHONIOENCODING"] = "utf-8"
    cmd = [sys.executable, "-m", "streamlit", "run", str(ROOT / "app.py"), "--server.headless", "true",
           "--server.port", PORT, "--browser.gatherUsageStats", "false"]
    proc = subprocess.Popen(cmd, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, text=True, encoding="utf-8", errors="replace")
    healthy = False
    deadline = time.time() + TIMEOUT_S
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://localhost:{PORT}/_stcore/health", timeout=2) as r:
                if r.read().strip() == b"ok":
                    healthy = True
                    break
        except Exception:
            time.sleep(1.0)
    # dar tiempo a que el script principal corra una vez
    time.sleep(6.0)
    proc.terminate()
    try:
        out, _ = proc.communicate(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()
    if not healthy:
        print("SMOKE FAIL: el servidor no respondió al endpoint de salud")
        print(out[-3000:])
        return 1
    if "Traceback" in out or "Error" in out.replace("ErrorAction", ""):
        print("SMOKE FAIL: la salida contiene errores")
        print(out[-4000:])
        return 1
    print("SMOKE OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
