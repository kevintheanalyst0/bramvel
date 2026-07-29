"""Weekly and annual seasonality weights, and the revenue/channel-share model.

Weight shapes are anchored to the two ratios docs/engineering/synthetic-data.md
gives exactly — Saturday ≈ 1.9x Tuesday, December +38%/August -12% — with the
remaining days/months filled in as a plausible smooth curve (implementation
detail) and then normalised to average 1.0, so applying the weights never
changes the annual/weekly total on its own.
"""

from datetime import date

import numpy as np

from bramvel_platform.lib import parameters

# Monday=0 .. Sunday=6
_RAW_DAY_OF_WEEK_WEIGHTS = np.array([0.85, 0.75, 0.85, 0.90, 1.05, 1.425, 1.10])
DAY_OF_WEEK_WEIGHTS = _RAW_DAY_OF_WEEK_WEIGHTS / _RAW_DAY_OF_WEEK_WEIGHTS.mean()

# January .. December
_RAW_MONTH_WEIGHTS = np.array(
    [0.95, 0.92, 0.98, 1.00, 1.02, 1.00, 0.95, 0.88, 0.98, 1.02, 1.10, 1.38]
)
MONTH_WEIGHTS = _RAW_MONTH_WEIGHTS / _RAW_MONTH_WEIGHTS.mean()


def day_weight(d: date) -> float:
    return float(DAY_OF_WEEK_WEIGHTS[d.weekday()])


def month_weight(month_number: int) -> float:
    return float(MONTH_WEIGHTS[month_number - 1])


def ecommerce_share_for_year(year: int) -> float:
    """Linear interpolation between the documented 2021 and 2025 shares."""
    start_year, end_year = parameters.HISTORY_START.year, parameters.HISTORY_END.year
    start_share, end_share = parameters.ECOMMERCE_SHARE_2021, parameters.ECOMMERCE_SHARE_2025
    fraction = (year - start_year) / (end_year - start_year)
    return start_share + fraction * (end_share - start_share)


def total_revenue_for_year(year: int) -> float:
    """Documented FY2025 revenue, discounted backwards by the documented growth rate."""
    years_before_2025 = parameters.HISTORY_END.year - year
    return (
        parameters.NET_REVENUE_EUR / (1 + parameters.REVENUE_GROWTH_PER_YEAR) ** years_before_2025
    )


def channel_revenue_for_year(year: int) -> tuple[float, float]:
    """(store_revenue, ecommerce_revenue) for a given year, consistent with the
    documented FY2025 revenue, growth rate, and e-commerce share curve."""
    total = total_revenue_for_year(year)
    ecommerce_share = ecommerce_share_for_year(year)
    return total * (1 - ecommerce_share), total * ecommerce_share
