"""Couche 1 : données déterministes, sans LLM. Chaque chiffre garde sa source."""
from __future__ import annotations

import ast
import csv
import operator
from pathlib import Path

from .models import DataPoint

ROOT = Path(__file__).resolve().parents[1]


def load_production(csv_path: str) -> list[dict]:
    rows = []
    with open(ROOT / csv_path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            for k in ("mine_2024_kt", "mine_2025e_kt", "refinery_2024_kt", "refinery_2025e_kt", "reserves_kt"):
                r[k] = float(r[k]) if r[k] else None
            rows.append(r)
    return rows


def load_sites(csv_path: str) -> list[dict]:
    with open(ROOT / csv_path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["lat"], r["lon"] = float(r["lat"]), float(r["lon"])
    return rows


FR = {"United States": "États-Unis", "Australia": "Australie", "Canada": "Canada", "Chile": "Chili",
      "China": "Chine", "Congo (Kinshasa)": "RD Congo", "Germany": "Allemagne", "India": "Inde",
      "Indonesia": "Indonésie", "Japan": "Japon", "Kazakhstan": "Kazakhstan", "Korea, Republic of": "Corée du Sud",
      "Mexico": "Mexique", "Peru": "Pérou", "Poland": "Pologne", "Russia": "Russie", "Zambia": "Zambie"}


def production_datapoints(rows: list[dict]) -> list[DataPoint]:
    """Points de données citables par les agents : D1, D2, ..."""
    world = next(r for r in rows if r["country"].startswith("World"))
    dps: list[DataPoint] = []

    def add(label, value, unit, r, formula=None):
        dps.append(DataPoint(id=f"D{len(dps) + 1}", label=label, value=round(value, 2), unit=unit,
                             source_url=r["source_url"], source_label=r["source_label"], formula=formula))

    add("Production minière mondiale de cuivre 2025e", world["mine_2025e_kt"], "kt", world)
    add("Production raffinée mondiale de cuivre 2025e", world["refinery_2025e_kt"], "kt", world)
    add("Réserves mondiales de cuivre", world["reserves_kt"], "kt", world)
    for r in rows:
        if r is world or r["country"].startswith("Other"):
            continue
        name = FR.get(r["country"], r["country"])
        if r["mine_2025e_kt"]:
            add(f"Production minière {name} 2025e", r["mine_2025e_kt"], "kt", r)
            add(f"Part de {name} dans la production minière mondiale 2025e",
                100 * r["mine_2025e_kt"] / world["mine_2025e_kt"], "%", r,
                formula=f"{r['mine_2025e_kt']:g} / {world['mine_2025e_kt']:g} × 100")
        if r["refinery_2025e_kt"]:
            add(f"Part de {name} dans le raffinage mondial 2025e",
                100 * r["refinery_2025e_kt"] / world["refinery_2025e_kt"], "%", r,
                formula=f"{r['refinery_2025e_kt']:g} / {world['refinery_2025e_kt']:g} × 100")
    return dps


# --- Calculs demandés par l'analyste, exécutés par code ---------------------------------
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def safe_eval(formula: str, allowed: set[float]) -> float:
    """Évalue + - * / sur des nombres. Chaque opérande doit être un chiffre sourcé
    (ou 100 / 1000 pour les conversions). Lève ValueError sinon."""
    conv = {100.0, 1000.0, 1e6}

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            v = float(node.value)
            if v not in conv and not any(abs(v - a) <= 1e-6 * max(1, abs(a)) for a in allowed):
                raise ValueError(f"opérande non sourcé : {v:g}")
            return v
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.left), ev(node.right))
        raise ValueError("expression non autorisée")

    return ev(ast.parse(formula.replace("×", "*").replace("÷", "/"), mode="eval"))
