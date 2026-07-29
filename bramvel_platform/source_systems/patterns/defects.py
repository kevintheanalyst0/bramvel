"""Deliberate defect injectors matching docs/engineering/synthetic-data.md.

Rates are documented per-entity in that file. Do not "fix" the output these
produce — the downstream quality and MDM projects exist to handle them.
"""

import numpy as np
import polars as pl


def inconsistent_address_format(
    df: pl.DataFrame, column: str, rng: np.random.Generator, rate: float
) -> pl.DataFrame:
    """Reformat `rate` of rows in `column` inconsistently (case, abbreviations, whitespace)."""
    values = df[column].to_list()
    affected = rng.random(len(values)) < rate
    variant_choice = rng.integers(0, 3, size=len(values))

    messy = list(values)
    for i, value in enumerate(values):
        if not affected[i] or value is None:
            continue
        variants = (
            value.upper(),
            value.replace("Street", "St").replace("Avenue", "Ave").replace(", ", " "),
            f"  {value.lower()}  ",
        )
        messy[i] = variants[variant_choice[i]]

    return df.with_columns(pl.Series(column, messy))


def null_non_critical(
    df: pl.DataFrame, columns: list[str], rng: np.random.Generator, rate: float
) -> pl.DataFrame:
    """Null out `rate` of rows across each of `columns`, independently."""
    result = df
    for column in columns:
        mask = rng.random(df.height) < rate
        values = result[column].to_list()
        nulled = [None if mask[i] else v for i, v in enumerate(values)]
        result = result.with_columns(pl.Series(column, nulled))
    return result
