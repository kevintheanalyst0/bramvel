"""Extends lineage into the Power BI model dependencies EATP-002 generates
(`projects/EATP-002/outputs/measures.dax`, from
`bramvel_platform/semantic/exporters/powerbi.py`).

No `.pbix` file exists yet for any project (EATP-008 onward, which would own
one per domain, hasn't started) -- so "Power BI model dependencies" here
means the one artefact that does exist: every generated DAX measure and the
`Table[Column]` pairs it reads, on the assumed one-table-per-core-relation
Power BI model the exporter documents ("Assumes a Power BI model with one
table per `core` fact/dimension, named identically"). A measure is keyed by
its display name, matching `Metric.display_name` in the semantic registry --
that's how the graph builder joins a measure back to its metric.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_TABLE_COLUMN_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\[([A-Za-z_][A-Za-z0-9_]*)\]")


@dataclass(frozen=True)
class MeasureEdge:
    measure_display_name: str
    fact: str
    column: str


def parse_measures(path: Path) -> list[MeasureEdge]:
    text = path.read_text()
    edges: list[MeasureEdge] = []

    for block in text.split("\n\n"):
        lines = [line for line in block.splitlines() if not line.strip().startswith("//")]
        if not lines or "=" not in lines[0]:
            continue
        measure_name = lines[0].split("=", 1)[0].strip()
        body = "\n".join(lines)

        seen: set[tuple[str, str]] = set()
        for table, column in _TABLE_COLUMN_RE.findall(body):
            if (table, column) in seen:
                continue
            seen.add((table, column))
            edges.append(MeasureEdge(measure_display_name=measure_name, fact=table, column=column))

    return edges
