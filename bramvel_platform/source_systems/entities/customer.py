"""Customer master data — monthly snapshots of the loyalty member base.

Master-with-monthly-snapshot class. Customer count is the one entity scaled
by profile (docs/business/parameters.md scaling rule): `profile_customers`
is the total loyalty member base as of 2025-12, matching that profile's
`customers` figure exactly.

Active/lapsed status uses the two documented churn figures — ~18%/year
churn among active members (docs/engineering/synthetic-data.md), 41% active
today (docs/business/parameters.md) — solving analytically for the
reactivation rate that holds that steady state, rather than inventing a
new rate. Registration dates are spread across an 11-year window
(2015-2025) so the visible 2021-2025 history shows genuine membership
growth toward the documented total, ending exactly at `profile_customers`
by 2025-12 — an implementation choice, not a business figure.

Loyalty tier is derived deterministically from membership tenure
(docs/domains/customer.md: "Type 2 attribute ... tier in force at
transaction date"), giving that history for free without simulating
promotions.

Injects "duplicate customer records" (3.2%, CRM vs e-commerce) and
"inconsistent address formatting" (12%) per docs/engineering/synthetic-data.md.
"""

from datetime import date, timedelta

import numpy as np
import polars as pl
from faker import Faker

from bramvel_platform.lib import parameters
from bramvel_platform.lib.dates import date_range
from bramvel_platform.source_systems.patterns.defects import inconsistent_address_format

_REGISTRATION_WINDOW_START = date(2015, 1, 1)
_ANNUAL_CHURN_RATE = 0.18
_ACTIVE_SHARE_TARGET = 0.41
_DUPLICATE_RATE = 0.032
_ADDRESS_DEFECT_RATE = 0.12
_MARKETING_CONSENT_SHARE = 0.70
_REGISTRATION_CHANNELS = ("store", "web", "app")
_REGISTRATION_CHANNEL_WEIGHTS = (0.45, 0.35, 0.20)
_TIER_THRESHOLDS_MONTHS = ((0, "Bronze"), (12, "Silver"), (36, "Gold"), (72, "Platinum"))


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


def _tier_for_tenure(tenure_months: int) -> str:
    tier = _TIER_THRESHOLDS_MONTHS[0][1]
    for threshold, name in _TIER_THRESHOLDS_MONTHS:
        if tenure_months >= threshold:
            tier = name
    return tier


def _tenure_months(registration_date: date, as_of: date) -> int:
    return (as_of.year - registration_date.year) * 12 + (as_of.month - registration_date.month)


def _messy_email(email: str, rng: np.random.Generator) -> str:
    local, _, domain = email.partition("@")
    variants = (email.upper(), f"{local}.{domain}".replace("@", ""), f" {email} ")
    return variants[int(rng.integers(0, len(variants)))]


def generate(
    rng: np.random.Generator, profile_customers: int
) -> tuple[dict[date, pl.DataFrame], pl.DataFrame]:
    months = _months(parameters.HISTORY_START, parameters.HISTORY_END)
    monthly_churn = _ANNUAL_CHURN_RATE / 12
    monthly_reactivation = monthly_churn * _ACTIVE_SHARE_TARGET / (1 - _ACTIVE_SHARE_TARGET)

    fake = Faker()
    fake.seed_instance(int(rng.integers(0, 2**31 - 1)))

    n_duplicates = round(profile_customers * _DUPLICATE_RATE)
    total = profile_customers + n_duplicates

    registration_window = list(date_range(_REGISTRATION_WINDOW_START, parameters.HISTORY_END))
    registration_dates = [
        registration_window[i]
        for i in rng.integers(0, len(registration_window), size=profile_customers)
    ]

    country_codes = [c.code for c in parameters.COUNTRIES]
    country_weights = np.array([c.stores for c in parameters.COUNTRIES], dtype=float)
    country_weights /= country_weights.sum()

    canonical_ids = [f"CUST{i:08d}" for i in range(1, profile_customers + 1)]
    canonical = {
        cid: {
            "customer_name": fake.name(),
            "email": fake.unique.email(),
            "phone": fake.phone_number(),
            "address": fake.address().replace("\n", ", "),
            "country_code": country_codes[rng.integers(0, len(country_codes))],
            "registration_channel": _REGISTRATION_CHANNELS[
                rng.choice(len(_REGISTRATION_CHANNELS), p=_REGISTRATION_CHANNEL_WEIGHTS)
            ],
            "registration_date": reg_date,
            "marketing_consent": bool(rng.random() < _MARKETING_CONSENT_SHARE),
            "source_system": "crm",
            "canonical_id": cid,
        }
        for cid, reg_date in zip(canonical_ids, registration_dates, strict=True)
    }

    duplicate_of = rng.choice(profile_customers, size=n_duplicates, replace=False)
    records = dict(canonical)
    conflict_rows = []
    for i, canonical_index in enumerate(duplicate_of):
        canonical_id = canonical_ids[canonical_index]
        source = canonical[canonical_id]
        duplicate_id = f"CUST{profile_customers + i + 1:08d}"
        records[duplicate_id] = {
            "customer_name": source["customer_name"],
            "email": _messy_email(source["email"], rng),
            "phone": source["phone"],
            "address": source["address"],
            "country_code": source["country_code"],
            "registration_channel": "web",
            "registration_date": min(
                source["registration_date"] + timedelta(days=int(rng.integers(0, 60))),
                parameters.HISTORY_END,
            ),
            "marketing_consent": bool(rng.random() < _MARKETING_CONSENT_SHARE),
            "source_system": "ecommerce",
            "canonical_id": canonical_id,
        }
        conflict_rows.append(
            {
                "source_system": "ecommerce",
                "source_customer_id": duplicate_id,
                "canonical_customer_id": canonical_id,
            }
        )

    all_ids = list(records)
    # Month index, not day-ordinal: a registration is visible from its own
    # calendar month onward, regardless of which day within that month it
    # fell on.
    registration_month_index = np.array(
        [
            records[cid]["registration_date"].year * 12 + records[cid]["registration_date"].month
            for cid in all_ids
        ]
    )

    is_active = np.zeros(total, dtype=bool)
    registered_mask = np.zeros(total, dtype=bool)

    snapshots: dict[date, pl.DataFrame] = {}
    for month in months:
        month_index = month.year * 12 + month.month
        newly_registered = (registration_month_index <= month_index) & ~registered_mask
        registered_mask |= newly_registered
        n_new = int(newly_registered.sum())
        if n_new:
            is_active[newly_registered] = rng.random(n_new) < _ACTIVE_SHARE_TARGET

        already_registered = registered_mask & ~newly_registered
        active_idx = np.where(already_registered & is_active)[0]
        lapsed_idx = np.where(already_registered & ~is_active)[0]

        churn_draws = rng.random(len(active_idx)) < monthly_churn
        is_active[active_idx[churn_draws]] = False

        reactivation_draws = rng.random(len(lapsed_idx)) < monthly_reactivation
        is_active[lapsed_idx[reactivation_draws]] = True

        rows = [
            {
                "customer_id": cid,
                "customer_name": records[cid]["customer_name"],
                "email": records[cid]["email"],
                "phone": records[cid]["phone"],
                "address": records[cid]["address"],
                "country_code": records[cid]["country_code"],
                "registration_channel": records[cid]["registration_channel"],
                "registration_date": records[cid]["registration_date"],
                "loyalty_tier": _tier_for_tenure(
                    _tenure_months(records[cid]["registration_date"], month)
                ),
                "marketing_consent": records[cid]["marketing_consent"],
                "is_active": bool(is_active[i]),
                "source_system": records[cid]["source_system"],
            }
            for i, cid in enumerate(all_ids)
            if registered_mask[i]
        ]
        df = pl.DataFrame(rows)
        snapshots[month] = inconsistent_address_format(df, "address", rng, _ADDRESS_DEFECT_RATE)

    conflicts = pl.DataFrame(
        conflict_rows,
        schema={
            "source_system": pl.Utf8,
            "source_customer_id": pl.Utf8,
            "canonical_customer_id": pl.Utf8,
        },
    )
    return snapshots, conflicts
