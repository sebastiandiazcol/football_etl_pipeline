# tools/dossier_compare.py
"""Dos `datos_completos.json` del mismo partido, antes y después de un cambio: ¿se movió algo de lo que ya estaba?

Uso:  python tools/dossier_compare.py antes.json despues.json [--ignore ruta ...] [--tolerance 0]

Recorre todo lo que trae «antes» y lo busca en «después» en el mismo sitio. Un número, un texto o una lista distintos es un
cambio; un dato que ya no está, también. Lo que solo trae «después» son campos nuevos: se cuentan y se listan, no fallan.
Sirve para probar que un cambio de presentación no tocó ninguna probabilidad ni la columna de ninguna selección.
No lee la red ni escribe nada. Sale con 1 si algo cambió o falta.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Tuple

# Lo que cambia aunque el cálculo sea el mismo: la versión de la plantilla y las horas del reloj del PC.
DEFAULT_IGNORE = ("meta.template_version", "generated_at", "_meta.generated_at", "opponent_strength.rivals[].fetched_at")


@dataclass
class Report:
    leaves: int = 0                                           # datos de «antes» comparados
    same: int = 0
    changed: List[Tuple[str, object, object]] = field(default_factory=list)     # (sitio, antes, después)
    missing: List[str] = field(default_factory=list)          # estaba y ya no está
    new: Dict[str, int] = field(default_factory=dict)         # campo nuevo -> en cuántos sitios aparece
    ignored: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.changed and not self.missing


def _pattern(path: str) -> str:
    """El sitio sin la posición en la lista: `selections[3].model` → `selections[].model`."""
    return re.sub(r"\[\d+\]", "[]", path)


def _equal(a, b, tolerance: float) -> bool:
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None:
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
            return True
        return a == b if tolerance <= 0 else math.isclose(a, b, rel_tol=tolerance, abs_tol=tolerance)
    return type(a) is type(b) and a == b


def _walk(before, after, path: str, ignore: Sequence[str], tolerance: float, r: Report) -> None:
    if _pattern(path) in ignore or path in ignore:
        r.ignored.append(path)
        return
    if isinstance(before, dict) and isinstance(after, dict):
        for key, value in before.items():
            place = f"{path}.{key}" if path else str(key)
            if key not in after:
                if _pattern(place) in ignore:
                    r.ignored.append(place)
                else:
                    r.missing.append(place)
                continue
            _walk(value, after[key], place, ignore, tolerance, r)
        for key in after.keys() - before.keys():
            name = _pattern(f"{path}.{key}" if path else str(key))
            r.new[name] = r.new.get(name, 0) + 1
        if not before:
            r.leaves, r.same = r.leaves + 1, r.same + 1
        return
    if isinstance(before, list) and isinstance(after, list) and len(before) == len(after):
        for i, (x, y) in enumerate(zip(before, after)):
            _walk(x, y, f"{path}[{i}]", ignore, tolerance, r)
        if not before:
            r.leaves, r.same = r.leaves + 1, r.same + 1
        return
    r.leaves += 1
    if isinstance(before, (dict, list)) or isinstance(after, (dict, list)) or not _equal(before, after, tolerance):
        r.changed.append((path, before, after))
    else:
        r.same += 1


def compare(before, after, ignore: Sequence[str] = (), tolerance: float = 0.0) -> Report:
    """Todo lo de `before` debe estar igual en `after`. `ignore`: sitios que pueden cambiar (`a.b`, o `lista[].campo` para
    todos los elementos). `tolerance` = 0 pide números idénticos; mayor, los acepta a esa distancia relativa (otro PC)."""
    r = Report()
    _walk(before, after, "", tuple(ignore), float(tolerance), r)
    r.new = dict(sorted(r.new.items()))
    return r


def selection_summary(selections: Sequence[dict]) -> dict:
    """Filas por columna, cuántas de las que pasan se muestran y cuántas falla cada filtro de CANDIDATA."""
    rows = list(selections or [])
    columns = Counter(s.get("column") or "ninguna" for s in rows)
    filters = Counter(f for s in rows for f in s.get("failed_fun") or [])
    return {"filas": len(rows), "CON VALOR": columns.get("CON VALOR", 0), "CANDIDATA": columns.get("CANDIDATA", 0),
            "ninguna": columns.get("ninguna", 0), "mostradas": sum(bool(s.get("column")) and bool(s.get("shown", True)) for s in rows),
            "filtros": dict(sorted(filters.items()))}


def report_lines(name: str, before: dict, after: dict, r: Report, show: int = 20) -> List[str]:
    a, b = selection_summary(before.get("selections")), selection_summary(after.get("selections"))
    out = [f"{name}: {r.leaves} datos comparados, {r.same} idénticos, {len(r.changed)} cambiadas, {len(r.missing)} que faltan, "
           f"{len(r.ignored)} sin comparar (versión de plantilla y horas del reloj).",
           "  selecciones: " + " · ".join(f"{k} {a[k]} → {b[k]}" for k in ("filas", "CON VALOR", "CANDIDATA", "ninguna", "mostradas"))
           + (" · filtros que fallan iguales" if a["filtros"] == b["filtros"] else " · FILTROS DISTINTOS")]
    out += [f"  CAMBIÓ {path}: {x!r} → {y!r}" for path, x, y in r.changed[:show]]
    out += [f"  FALTA {path}" for path in r.missing[:show]]
    if r.new:
        out.append("  campos nuevos: " + ", ".join(f"{k} ({n})" for k, n in r.new.items()))
    return out


def main(argv: Sequence[str] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("before")
    ap.add_argument("after")
    ap.add_argument("--ignore", nargs="*", default=list(DEFAULT_IGNORE))
    ap.add_argument("--tolerance", type=float, default=0.0)
    args = ap.parse_args(argv)
    with open(args.before, encoding="utf-8") as fh:
        before = json.load(fh)
    with open(args.after, encoding="utf-8") as fh:
        after = json.load(fh)
    r = compare(before, after, args.ignore, args.tolerance)
    print("\n".join(report_lines(args.after, before, after, r)))
    return 0 if r.ok else 1


if __name__ == "__main__":
    sys.exit(main())
