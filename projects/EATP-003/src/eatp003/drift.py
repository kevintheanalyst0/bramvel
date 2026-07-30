"""Drift detection between docs/catalogs/kpi-catalog.md and the semantic
registry (bramvel_platform/semantic/registry/*.yaml).

Two independent checks:

  coverage  every catalog (domain, display_name) row must have exactly one
            registry entry, and vice versa — a metric documented but not
            implemented, or implemented but no longer documented, is drift.

  formula   the catalog's Formula cell and the registry's actual SQL must
            reference the same physical columns. The two are written in
            different vocabularies (the catalog uses business language like
            "Net Sales - Cost of Goods Sold"; the registry uses raw SQL like
            "SUM(net_sales_amount_eur)"), so a literal text diff would flag
            almost every metric as drifted for no real reason. Instead:
              - base/ratio/alias: the catalog formula is expanded by
                recursively substituting any other metric's display name it
                references with THAT metric's own catalog formula, bottoming
                out in raw SQL. The underscored, column-like tokens in the
                fully expanded catalog formula must all appear somewhere in
                the registry's own composed SQL (a subset check, not
                equality — the registry is allowed to be more specific, e.g.
                a real DATE_DIFF where the catalog just says "receipt_date -
                order_date").
              - computed: the registry's `notes` field is written as the
                catalog's own formula text plus extra implementation detail
                (verified by inspection of every registry/*.yaml file), so a
                normalized substring check is used instead of expansion.
              - blocked: not implemented at all — nothing to compare against,
                so formula drift is skipped (coverage still applies).

This intentionally finds and reports real, pre-existing mismatches in the
current corpus (e.g. Purchase Orders' catalog formula references
`purchase_order_id`, a column that doesn't exist — the registry uses
`po_number`) rather than being tuned to show a clean report on day one. That
divergence being deliberate/documented in the registry's own notes doesn't
make it not drift; it makes it drift someone already decided to accept.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from bramvel_platform.semantic.engine.registry import Metric
from eatp003.catalog_parser import CatalogRow

_COLUMN_TOKEN = re.compile(r"\b[a-z][a-z0-9]*_[a-z0-9_]*\b")
_MAX_EXPANSION_DEPTH = 6


@dataclass(frozen=True)
class DriftFinding:
    kind: str  # "missing_in_registry" | "orphan_in_registry" | "formula_mismatch"
    metric_name: str | None
    domain: str
    display_name: str
    detail: str


def _normalize(text: str) -> str:
    text = text.replace("≥", ">=").replace("≤", "<=")
    return re.sub(r"\s+", " ", text.lower()).strip()


def _catalog_formula_lookup(rows: list[CatalogRow]) -> dict[str, str]:
    """display_name -> its own catalog Formula text. Only the first
    non-empty formula per name is kept, in file order — the two
    intentionally-duplicated display names ("Gross Margin %" in both Sales
    and Finance) have exactly one real formula between them; the other is a
    "Same as ..." placeholder with no backticked formula at all, so it never
    overwrites the real one regardless of section order.
    """
    lookup: dict[str, str] = {}
    for row in rows:
        if row.formula and row.display_name not in lookup:
            lookup[row.display_name] = row.formula
    return lookup


def _expand_catalog_formula(formula: str, lookup: dict[str, str], depth: int = 0) -> str:
    if depth >= _MAX_EXPANSION_DEPTH:
        return formula
    expanded = formula
    changed = False
    for name in sorted(lookup, key=len, reverse=True):
        pattern = re.compile(rf"(?<!\w){re.escape(name)}(?!\w)")
        if pattern.search(expanded):
            expanded = pattern.sub(lambda _m, r=lookup[name]: f"({r})", expanded)
            changed = True
    return _expand_catalog_formula(expanded, lookup, depth + 1) if changed else expanded


def _registry_resolved_sql(
    metric: Metric, registry: dict[str, Metric], depth: int = 0
) -> str | None:
    """The registry's own formula, composed into one raw-SQL-ish string, in
    the same shape `_expand_catalog_formula` produces — so the two can be
    tokenized and compared. `None` for computed/blocked metrics, which are
    compared differently (or not at all).
    """
    if depth >= _MAX_EXPANSION_DEPTH:
        return None
    if metric.type == "alias":
        target = registry.get(metric.alias_of)
        return None if target is None else _registry_resolved_sql(target, registry, depth + 1)
    if metric.type == "base":
        return " ".join(f"{'-' if t.sign == '-' else '+'}{t.expression}" for t in metric.terms)
    if metric.type == "ratio":
        num = " ".join(f"{'-' if t.sign == '-' else '+'}{t.expression}" for t in metric.numerator)
        den = " ".join(f"{'-' if t.sign == '-' else '+'}{t.expression}" for t in metric.denominator)
        return f"({num}) / NULLIF(({den}), 0)"
    return None


def _tokens(text: str) -> set[str]:
    return set(_COLUMN_TOKEN.findall(_normalize(text)))


def _index_catalog(rows: list[CatalogRow]) -> dict[tuple[str, str], CatalogRow]:
    return {(row.domain, row.display_name): row for row in rows}


def check_drift(catalog_rows: list[CatalogRow], registry: dict[str, Metric]) -> list[DriftFinding]:
    findings: list[DriftFinding] = []
    catalog_by_key = _index_catalog(catalog_rows)
    registry_by_key = {(m.domain, m.display_name): m for m in registry.values()}
    formula_lookup = _catalog_formula_lookup(catalog_rows)

    for key, row in catalog_by_key.items():
        if key not in registry_by_key:
            findings.append(
                DriftFinding(
                    kind="missing_in_registry",
                    metric_name=None,
                    domain=row.domain,
                    display_name=row.display_name,
                    detail=(
                        f"kpi-catalog.md defines {row.display_name!r} in the {row.domain!r} "
                        "domain but no semantic registry entry matches it (same domain, "
                        "same display name)."
                    ),
                )
            )

    for key, metric in registry_by_key.items():
        if key not in catalog_by_key:
            findings.append(
                DriftFinding(
                    kind="orphan_in_registry",
                    metric_name=metric.name,
                    domain=metric.domain,
                    display_name=metric.display_name,
                    detail=(
                        f"Registry metric {metric.name!r} ({metric.display_name!r}, domain "
                        f"{metric.domain!r}) has no matching row in kpi-catalog.md."
                    ),
                )
            )

    for key, row in catalog_by_key.items():
        metric = registry_by_key.get(key)
        if metric is None or metric.status == "blocked" or not row.formula:
            continue  # coverage gap already reported, nothing implemented, or no formula to check

        if metric.type == "computed":
            catalog_text = _normalize(f"{row.formula} {row.formula_annotation}".strip())
            notes_text = _normalize(metric.notes or "")
            if catalog_text and catalog_text.rstrip(".") not in notes_text:
                findings.append(
                    DriftFinding(
                        kind="formula_mismatch",
                        metric_name=metric.name,
                        domain=row.domain,
                        display_name=row.display_name,
                        detail=(
                            f"Catalog formula {row.formula!r} does not appear in registry "
                            f"metric {metric.name!r}'s notes: {metric.notes!r}"
                        ),
                    )
                )
            continue

        expanded = _expand_catalog_formula(row.formula, formula_lookup)
        catalog_tokens = _tokens(expanded)
        if not catalog_tokens:
            continue  # nothing column-like to check (pure prose formula)

        registry_sql = _registry_resolved_sql(metric, registry)
        registry_tokens = _tokens(registry_sql) if registry_sql else set()
        missing = catalog_tokens - registry_tokens
        if missing:
            findings.append(
                DriftFinding(
                    kind="formula_mismatch",
                    metric_name=metric.name,
                    domain=row.domain,
                    display_name=row.display_name,
                    detail=(
                        f"Catalog formula {row.formula!r} references {sorted(missing)}, "
                        f"not present in the registry's implementation ({registry_sql!r})."
                    ),
                )
            )

    return findings
