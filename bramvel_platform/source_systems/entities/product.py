"""Product master data — monthly snapshots reflecting SKU lifecycle and price changes.

Master-with-monthly-snapshot class: each month's file is the full set of
currently active products, so EATP-001 can reconstruct SCD2 history from
consecutive snapshots.

Launch/delist/price-change rates come from docs/engineering/synthetic-data.md
(generation patterns), not docs/business/parameters.md — they are not
Bramvel business figures. The starting SKU count is solved backwards from
those rates so the history ends near the documented 68,000 active SKUs.

**`base_price_eur` is log-normal, calibrated to the documented Store Average
Ticket** (`docs/business/parameters.md`, EUR 33.00) — not the original
`uniform(1.5, 120.0)`, which had no calibration behind it at all (mean
EUR 60.75, ~17x too high) and produced a store ticket of ~EUR 555 / an
e-commerce order of ~EUR 285 instead of the documented EUR 33 / EUR 72 --
the "Average Ticket" defect already flagged as out-of-scope in EATP-008's
README, confirmed and root-caused here. `AVERAGE_LINES_PER_STORE_TRANSACTION`
(4.7) and `sales_transaction.py`'s own `_STORE_QUANTITY_RANGE` (mean 2.0
units/line) were already correct, so the fix solves backwards from those:
`STORE_AVERAGE_TICKET_EUR / (4.7 lines x 2.0 units) ≈ EUR 3.51` mean price.
Both channels share this one catalog and price distribution (no per-channel
pricing) -- e-commerce's own higher order value (EUR 72 vs EUR 33, at fewer
lines) is instead reconciled through `sales_transaction.py`'s
`_ECOMMERCE_QUANTITY_RANGE`, the parameter that already varied by channel
(bulk/stock-up online baskets vs impulse in-store quantities is a common
real grocery-delivery pattern), not a new per-channel pricing mechanism.
Log-normal (vs. uniform) also gives the realistic shape a retail catalog
actually has -- many inexpensive staples, a shrinking tail of pricier
items -- which a flat uniform distribution never could, independent of
which mean it's centered on.
"""

from datetime import date

import numpy as np
import polars as pl
from faker import Faker

from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.patterns.defects import null_non_critical

_LAUNCH_RATE_PER_YEAR = 0.08
_DELIST_RATE_PER_YEAR = 0.07
_PRICE_CHANGES_PER_YEAR = (2.0, 4.0)
_PRICE_CHANGE_STD_DEV = 0.08
_CONTRADICTORY_CATEGORY_RATE = 0.011
_NULL_DESCRIPTION_RATE = 0.04

# Solved from STORE_AVERAGE_TICKET_EUR / (AVERAGE_LINES_PER_STORE_TRANSACTION x
# sales_transaction.py's _STORE_QUANTITY_RANGE mean of 2.0 units/line) -- see
# module docstring. sigma=0.9 is an implementation choice (no documented
# price-distribution shape exists): enough spread for a believable tail of
# pricier items without one absurd draw dominating a SKU's cost basis.
_BASE_PRICE_TARGET_MEAN = parameters.STORE_AVERAGE_TICKET_EUR / (
    parameters.AVERAGE_LINES_PER_STORE_TRANSACTION * 2.0
)
_BASE_PRICE_LOGNORMAL_SIGMA = 0.9
_BASE_PRICE_LOGNORMAL_MU = np.log(_BASE_PRICE_TARGET_MEAN) - _BASE_PRICE_LOGNORMAL_SIGMA**2 / 2
_BASE_PRICE_MIN_EUR = 0.5
_BASE_PRICE_MAX_EUR = 150.0
_PRIVATE_LABEL_BRANDS = (
    "Bramvel Basics",
    "Bramvel Home",
    "Bramvel Fresh",
    "Bramvel Kids",
    "Bramvel Care",
    "Bramvel Pro",
)


def _months(start: date, end: date) -> list[date]:
    months = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        months.append(date(year, month, 1))
        month += 1
        if month > 12:
            month = 1
            year += 1
    return months


def _subcategories_per_category() -> dict[str, int]:
    n = len(parameters.CATEGORIES)
    per_category, remainder = divmod(parameters.SUBCATEGORIES, n)
    return {
        category: per_category + (1 if i < remainder else 0)
        for i, category in enumerate(parameters.CATEGORIES)
    }


def _external_brand_pool(rng: np.random.Generator) -> list[str]:
    fake = Faker()
    fake.seed_instance(int(rng.integers(0, 2**31 - 1)))
    n_external = parameters.BRANDS - len(_PRIVATE_LABEL_BRANDS)
    return [fake.unique.company() for _ in range(n_external)]


def generate(rng: np.random.Generator) -> tuple[dict[date, pl.DataFrame], pl.DataFrame]:
    months = _months(parameters.HISTORY_START, parameters.HISTORY_END)
    subcategory_counts = _subcategories_per_category()
    external_brands = _external_brand_pool(rng)

    monthly_launch_rate = _LAUNCH_RATE_PER_YEAR / 12
    monthly_delist_rate = _DELIST_RATE_PER_YEAR / 12
    net_monthly_growth = 1 + monthly_launch_rate - monthly_delist_rate
    opening_count = round(parameters.ACTIVE_SKUS / net_monthly_growth ** len(months))

    products: dict[str, dict] = {}
    active_ids: list[str] = []
    next_seq = 1

    def _launch(seq: int) -> str:
        product_id = f"SKU{seq:07d}"
        category = parameters.CATEGORIES[rng.integers(0, len(parameters.CATEGORIES))]
        subcat_n = rng.integers(1, subcategory_counts[category] + 1)
        is_private_label = rng.random() < parameters.PRIVATE_LABEL_SHARE_OF_SKUS
        brand = (
            _PRIVATE_LABEL_BRANDS[rng.integers(0, len(_PRIVATE_LABEL_BRANDS))]
            if is_private_label
            else external_brands[rng.integers(0, len(external_brands))]
        )
        has_conflict = rng.random() < _CONTRADICTORY_CATEGORY_RATE
        pos_category = category
        if has_conflict:
            others = [c for c in parameters.CATEGORIES if c != category]
            pos_category = others[rng.integers(0, len(others))]

        products[product_id] = {
            "product_name": f"{brand} {category} item {seq}",
            "category": category,
            "subcategory_id": f"{category[:3].upper()}-{subcat_n:03d}",
            "brand_name": brand,
            "is_private_label": is_private_label,
            "pos_category": pos_category,
            "has_category_conflict": has_conflict,
            "base_price_eur": round(
                float(
                    np.clip(
                        rng.lognormal(_BASE_PRICE_LOGNORMAL_MU, _BASE_PRICE_LOGNORMAL_SIGMA),
                        _BASE_PRICE_MIN_EUR,
                        _BASE_PRICE_MAX_EUR,
                    )
                ),
                2,
            ),
            "monthly_price_change_probability": float(rng.uniform(*_PRICE_CHANGES_PER_YEAR)) / 12,
        }
        return product_id

    for _ in range(opening_count):
        active_ids.append(_launch(next_seq))
        next_seq += 1

    snapshots: dict[date, pl.DataFrame] = {}
    for month_index, month in enumerate(months):
        if month_index > 0:
            delist_n = round(len(active_ids) * monthly_delist_rate)
            if delist_n:
                delist_positions = rng.choice(len(active_ids), size=delist_n, replace=False)
                for pos in sorted(delist_positions, reverse=True):
                    active_ids.pop(pos)

            launch_n = round(len(active_ids) * monthly_launch_rate)
            for _ in range(launch_n):
                active_ids.append(_launch(next_seq))
                next_seq += 1

        if active_ids:
            probabilities = np.array(
                [products[pid]["monthly_price_change_probability"] for pid in active_ids]
            )
            draws = rng.random(len(active_ids))
            changes = rng.normal(0, _PRICE_CHANGE_STD_DEV, size=len(active_ids))
            for i, pid in enumerate(active_ids):
                if draws[i] < probabilities[i]:
                    record = products[pid]
                    record["base_price_eur"] = round(
                        max(0.5, record["base_price_eur"] * (1 + changes[i])), 2
                    )

        rows = [
            {
                "product_id": pid,
                "product_name": products[pid]["product_name"],
                "category": products[pid]["category"],
                "subcategory_id": products[pid]["subcategory_id"],
                "brand_name": products[pid]["brand_name"],
                "is_private_label": products[pid]["is_private_label"],
                "pos_category": products[pid]["pos_category"],
                "base_price_eur": products[pid]["base_price_eur"],
                "description": f"{products[pid]['brand_name']} {products[pid]['category']}",
            }
            for pid in active_ids
        ]
        df = pl.DataFrame(rows)
        snapshots[month] = null_non_critical(df, ["description"], rng, _NULL_DESCRIPTION_RATE)

    conflicts = pl.DataFrame(
        [
            {
                "product_id": pid,
                "source_system": "pos",
                "true_category": record["category"],
                "observed_category": record["pos_category"],
            }
            for pid, record in products.items()
            if record["has_category_conflict"]
        ],
        schema={
            "product_id": pl.Utf8,
            "source_system": pl.Utf8,
            "true_category": pl.Utf8,
            "observed_category": pl.Utf8,
        },
    )
    return snapshots, conflicts
