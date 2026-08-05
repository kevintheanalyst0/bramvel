"""Builds data/scenarios.json -- the pre-authored scenario library the
charter's deliverable table requires and the acceptance criterion "works
completely without ANTHROPIC_API_KEY, serving from the scenario library"
depends on. Every entry runs the real simulation chain (src/simulate/chain.py)
against the live warehouse; the "written during
construction" text is the hand-picked (question, category, lever) selection
below and the deterministic template explanation -- no live LLM call is used
to build this file, keeping it reproducible and free of API dependency.

    uv run python projects/EATP-026/src/build_scenario_library.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = PROJECT_DIR.parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(PROJECT_DIR))

from src.scenario.explain_template import explain_for_language  # noqa: E402
from src.simulate import chain, data  # noqa: E402

OUTPUT_PATH = PROJECT_DIR / "data" / "scenarios.json"

# (id, scenario_type, category, lever_value, question_en, question_es) --
# hand-picked to cover every scenario type at least twice, including both
# categories with a full inventory chain and Fresh Food (which has none),
# and both a "recommended" and a "not recommended" outcome per financial
# lever, so the library itself demonstrates the tool is not a rubber stamp.
EXAMPLES = [
    (
        "price-cut-beverages",
        "price_change",
        "Beverages",
        -10,
        "What if we cut Beverages prices by 10%?",
        "¿Qué pasa si bajamos el precio de Bebidas un 10%?",
    ),
    (
        "price-increase-household",
        "price_change",
        "Household",
        5,
        "What if we raise Household prices by 5%?",
        "¿Qué pasa si subimos el precio de Hogar un 5%?",
    ),
    (
        "promo-general-merchandise",
        "promotion",
        "General Merchandise",
        2,
        "Run a 2-week promotion on General Merchandise",
        "Lanzar una promoción de 2 semanas en Mercancía General",
    ),
    (
        "promo-fresh-food",
        "promotion",
        "Fresh Food",
        2,
        "Run a 2-week promotion on Fresh Food",
        "Lanzar una promoción de 2 semanas en Alimentación Fresca",
    ),
    (
        "service-level-up-household",
        "service_level",
        "Household",
        0.98,
        "Raise Household's service level target to 98%",
        "Subir el objetivo de nivel de servicio de Hogar al 98%",
    ),
    (
        "service-level-down-pet",
        "service_level",
        "Pet",
        0.90,
        "Lower Pet's service level target to 90%",
        "Bajar el objetivo de nivel de servicio de Mascotas al 90%",
    ),
    (
        "assortment-household",
        "assortment",
        "Household",
        300,
        "What if we discontinue the 300 lowest-revenue Household SKUs?",
        "¿Qué pasa si descatalogamos los 300 SKUs de Hogar con menor ingreso?",
    ),
    (
        "assortment-fresh-food",
        "assortment",
        "Fresh Food",
        100,
        "What if we discontinue the 100 lowest-revenue Fresh Food SKUs?",
        "¿Qué pasa si descatalogamos los 100 SKUs de Alimentación Fresca con menor ingreso?",
    ),
]


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def build() -> list[dict]:
    con = data.get_connection()
    entries = []
    for scenario_id, scenario_type, category, lever_value, question_en, question_es in EXAMPLES:
        log(f"Simulating {scenario_id}...")
        result = chain.run_scenario(con, scenario_type, category, lever_value)
        entries.append(
            {
                "id": scenario_id,
                "scenario_type": scenario_type,
                "category": category,
                "lever_value": lever_value,
                "question_en": question_en,
                "question_es": question_es,
                "result": result.to_dict(),
                "explanation_en": explain_for_language(result, "en"),
                "explanation_es": explain_for_language(result, "es"),
            }
        )
    con.close()
    return entries


def main() -> None:
    entries = build()
    OUTPUT_PATH.write_text(json.dumps(entries, indent=2, ensure_ascii=False))
    log(f"Wrote {len(entries)} scenarios to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
