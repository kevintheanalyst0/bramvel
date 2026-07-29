"""Supplier reference data — one row per active supplier.

Static across the full history: docs/business/parameters.md documents no
supplier churn, so the same snapshot represents every month.
"""

import numpy as np
import polars as pl
from faker import Faker

from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.patterns.defects import inconsistent_address_format

_ADDRESS_DEFECT_RATE = 0.12
_OTIF_STD_DEV = 0.08


def generate(rng: np.random.Generator) -> pl.DataFrame:
    fake = Faker()
    fake.seed_instance(int(rng.integers(0, 2**31 - 1)))

    n = parameters.ACTIVE_SUPPLIERS
    otif_rate = np.clip(
        rng.normal(parameters.OTIF_SUPPLIER_DELIVERY, _OTIF_STD_DEV, size=n), 0.40, 0.999
    )

    df = pl.DataFrame(
        {
            "supplier_id": [f"SUP{i:05d}" for i in range(1, n + 1)],
            "supplier_name": [fake.unique.company() for _ in range(n)],
            "country": [fake.country() for _ in range(n)],
            "address": [fake.address().replace("\n", ", ") for _ in range(n)],
            "otif_rate": np.round(otif_rate, 4),
        }
    )
    return inconsistent_address_format(df, "address", rng, _ADDRESS_DEFECT_RATE)
