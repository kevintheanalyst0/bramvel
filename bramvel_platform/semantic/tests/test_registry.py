"""Every metric in docs/catalogs/kpi-catalog.md has exactly one registry
entry — acceptance criterion "Every metric in kpi-catalog.md is implemented"
means either resolvable or explicitly marked blocked with a documented
reason, never silently missing.
"""

import re
from pathlib import Path

KPI_CATALOG = Path(__file__).resolve().parents[3] / "docs" / "catalogs" / "kpi-catalog.md"


def _catalog_row_count() -> int:
    text = KPI_CATALOG.read_text()
    count = 0
    in_contested = False
    for line in text.splitlines():
        if line.startswith("## Contested"):
            in_contested = True
        if in_contested:
            continue
        if re.match(r"^\| [A-Za-z]", line) and not line.startswith("| Metric |"):
            count += 1
    return count


def test_registry_has_one_entry_per_catalog_row(registry):
    assert len(registry) == _catalog_row_count()


def test_no_duplicate_display_names_outside_declared_aliases(registry):
    """kpi-catalog Rule 3: "A metric has one name." Two registry entries may
    share a display_name only when one is an alias of the other — so a
    caller never gets two different values for what looks like the same
    metric name. (Procurement and Logistics both used to have an "On-Time
    Delivery %" with no alias relationship between them — disambiguated in
    the catalog after EATP-002 found the collision.)
    """
    by_display_name: dict[str, list[str]] = {}
    for name, metric in registry.items():
        by_display_name.setdefault(metric.display_name, []).append(name)

    for display_name, names in by_display_name.items():
        if len(names) == 1:
            continue
        aliases = [registry[n] for n in names if registry[n].type == "alias"]
        assert len(aliases) == len(names) - 1, (
            f"{display_name!r} is used by {names} without alias_of relationships tying them together"
        )


def test_every_blocked_metric_has_a_reason(registry):
    for metric in registry.values():
        if metric.status == "blocked":
            assert metric.blocked_reason, f"{metric.name} is blocked but has no blocked_reason"


def test_every_available_metric_has_a_resolvable_shape(registry):
    for metric in registry.values():
        if not metric.is_available:
            continue
        if metric.type == "base":
            assert metric.terms
        elif metric.type == "ratio":
            assert metric.numerator and metric.denominator
        elif metric.type == "alias":
            assert metric.alias_of in registry
        elif metric.type == "computed":
            from bramvel_platform.semantic.engine import computed

            assert hasattr(computed, metric.computed), (
                f"{metric.name} references missing computed.{metric.computed}"
            )
        else:
            raise AssertionError(f"{metric.name} has unknown type {metric.type!r}")


def test_alias_targets_are_available(registry):
    for metric in registry.values():
        if metric.type == "alias":
            assert registry[metric.alias_of].is_available
