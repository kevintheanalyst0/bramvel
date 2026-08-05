"""ABC-class cycle service level targets.

No formula or target exists in docs/catalogs/kpi-catalog.md for a service
level target (a policy choice, not a measured business figure), so this is
an explicit EATP-019 design decision -- same treatment EATP-009 gave its
own ABC revenue-share thresholds (inventory_abc_classification_by_sku.sql):
the standard textbook convention (Silver, Pyke & Peterson), tightest for
the A class that drives ~80% of revenue, loosest for C. Z is the standard
normal quantile for the target cycle service level (the probability of not
stocking out within one protection interval).

Every other current category shares these same ABC-driven targets -- no
catalog or parameter file gives grounds to differentiate a target further
by category (docs/business/parameters.md has no per-category service
figure), so inventing one would violate hard rule 5. The one category-level
differentiation this project makes is binary: Fresh Food is excluded
entirely (eligibility.py), not given a different target.
"""

from __future__ import annotations

from scipy.stats import norm

SERVICE_LEVEL_TARGET = {"A": 0.98, "B": 0.95, "C": 0.90}


def z_for_abc_class(abc_class: str) -> float:
    return float(norm.ppf(SERVICE_LEVEL_TARGET[abc_class]))


def z_for_service_level(service_level: float) -> float:
    return float(norm.ppf(service_level))
