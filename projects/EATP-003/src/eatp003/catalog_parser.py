"""Parses docs/catalogs/kpi-catalog.md into structured rows.

The markdown catalog stays authoritative (its own Rule 4: "Adding a metric
requires updating this file..." — EATP-003's charter explicitly puts
"changing metric definitions" out of scope). This module only reads the
domain tables into `CatalogRow` records for the rest of the project to join
against the semantic registry (ADR-008) and governance metadata.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

KPI_CATALOG = Path(__file__).resolve().parents[4] / "docs" / "catalogs" / "kpi-catalog.md"

# Markdown section header -> the domain slug used by
# bramvel_platform/semantic/registry/<slug>.yaml. Not a mechanical slugify
# ("Human Resources" -> "hr") so it is spelled out explicitly.
SECTION_DOMAINS: dict[str, str] = {
    "Sales": "sales",
    "Inventory": "inventory",
    "Procurement": "procurement",
    "Finance": "finance",
    "Customer": "customer",
    "Human Resources": "hr",
    "Logistics": "logistics",
    "Customer Service": "customer_service",
}


@dataclass(frozen=True)
class CatalogRow:
    domain: str
    display_name: str
    formula: str  # text inside the first backtick pair; "" if the cell has none
    formula_annotation: str  # prose outside the backticks, e.g. "in days"
    grain: str
    notes: str


def _split_row(line: str) -> list[str] | None:
    line = line.strip()
    if not line.startswith("|") or not line.endswith("|"):
        return None
    return [c.strip() for c in line.strip("|").split("|")]


def _is_separator_row(line: str) -> bool:
    body = line.replace("|", "").strip()
    return bool(body) and set(body) <= {"-", " "}


def _extract_formula(cell: str) -> tuple[str, str]:
    """(formula, annotation). `formula` is the text inside the first backtick
    pair; `annotation` is whatever prose sits outside it. A cell with no
    backticks at all (e.g. "Same as Sales") has an empty formula and the
    whole cell as annotation — the catalog's contested-definitions table
    resolves these as pure aliases, not independent formulas.
    """
    if "`" not in cell:
        return "", cell.strip()
    first = cell.index("`")
    second = cell.index("`", first + 1)
    formula = cell[first + 1 : second].strip()
    annotation = (cell[:first] + cell[second + 1 :]).strip()
    return formula, annotation


def parse_catalog(path: Path = KPI_CATALOG) -> list[CatalogRow]:
    """Every metric row in every domain table, in file order.

    Stops before "## Contested definitions" — that section documents naming
    rulings, not metrics, and has a different column shape (Term | Ruling).
    """
    rows: list[CatalogRow] = []
    domain: str | None = None
    header_seen = False

    for raw_line in path.read_text().splitlines():
        line = raw_line.rstrip()

        if line.startswith("## Contested definitions"):
            break

        if line.startswith("## "):
            domain = SECTION_DOMAINS.get(line[3:].strip())
            header_seen = False
            continue

        if domain is None:
            continue

        cells = _split_row(line)
        if cells is None:
            continue  # blank line or prose within a domain section

        if not header_seen:
            header_seen = True
            continue  # "| Metric | Formula | Grain | Notes |"

        if _is_separator_row(line):
            continue  # "|---|---|---|---|"

        if len(cells) < 4:
            continue

        display_name, formula_cell, grain, notes = cells[0], cells[1], cells[2], cells[3]
        formula, annotation = _extract_formula(formula_cell)
        rows.append(
            CatalogRow(
                domain=domain,
                display_name=display_name,
                formula=formula,
                formula_annotation=annotation,
                grain=grain,
                notes=notes,
            )
        )

    return rows
