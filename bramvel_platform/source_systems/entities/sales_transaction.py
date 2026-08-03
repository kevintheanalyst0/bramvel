"""Sales transaction header and line — transactional, append-only.

Volume model: store and e-commerce revenue for a given year are derived
from the documented FY2025 total revenue (docs/business/parameters.md),
discounted backwards by the documented growth rate (6.2%/year) and split
by the documented e-commerce-share curve (11% in 2021 to 18% in 2025) —
see patterns/seasonality.py. Dividing by the documented average ticket/
order value (held constant across the history, a simplification) gives
transaction counts consistent with every one of those figures at once,
rather than inventing a separate volume figure. Within a month, volume is
shaped by the documented weekly (Saturday ~1.9x Tuesday) and annual
(December +38%, August -12%) seasonality.

docs/domains/sales.md rules applied: net_sales_amount = gross_sales_amount
- discount_amount (tax kept separate, never in revenue); click-and-collect
carries a collection store_id; returns are a separate entity (stage 9), not
negative rows here.

Customer identification uses docs/domains/customer.md's per-format rates
(78% hypermarket, 41% express; market interpolated) rather than a single
blended 38%, and reconciles to roughly the documented 62% blended figure
once e-commerce (assumed near-fully identified) is mixed in. A customer's
country of registration does not gate which store they can appear at — the
business rule only concerns attribution, not a generation constraint — so
occasional cross-border activity is allowed, matching real shopper
behaviour. A per-customer propensity weight, drawn once and reused every
month, produces the documented Pareto concentration (top 20% of customers
= 58% of identified revenue) without needing a separate mechanism per
month.

Promotional rate (14% of lines), discount magnitude, tax rates per country,
click-and-collect share, and `_STORE_QUANTITY_RANGE` have no documented
figure behind them and are implementation choices. `_ECOMMERCE_QUANTITY_RANGE`
**is** anchored, unlike the others -- see its own comment: solved from the
documented e-commerce order value against product.py's calibrated price mean.

Promotional lines also get a quantity uplift, `_PROMO_UPLIFT_BY_CATEGORY` --
docs/engineering/synthetic-data.md documents a 1.4x-3.2x range by category
but, until EATP-017, no generator logic implemented it (a promotional line
sold the same quantity as a non-promotional one). EATP-017 (Demand
Prediction) needs a real uplift pattern to estimate against, not EATP-020
as the gap table originally assumed -- moved up to the project that
actually needs it, per that table's own stated policy. The specific
per-category multiplier (evenly spaced across the documented range, in
`parameters.CATEGORIES` order) is this project's implementation choice
within that range, same treatment as the discount magnitude above.

**Store-channel lines are constrained to that store's own assortment**
(the same (store, product) set `inventory_position.py` sampled in stage 6),
not drawn from the full catalog -- found and fixed alongside the
`inventory_position.py`/`purchase_order.py` calibration fixes while
investigating EATP-009's Stockout Rate criterion (docs/model.md there has
the full account). Before this fix, a store-channel line could sell a
product that store's own opening position never carried; the reactive
TRANSFER_IN/TRANSFER_OUT replenishment in inventory_movement.py always
matched such a sale exactly (net zero for the week), so the position
correctly ends at zero on-hand for that SKU-store every time -- a real,
permanent-looking stockout for a SKU that store's assortment never actually
carried. Click-and-collect and pure e-commerce lines are deliberately left
unconstrained: they fulfil from a DC, which the same-named parameter in
inventory_position.py already ranges 85-90% of the (non-fresh) catalog, so
there is no meaningful assortment gap to close there. The assortment is
re-filtered to each month's active product catalog before sampling (see
`_store_assortment_map`) -- the opening position isn't itself updated as
products launch/delist over the 5-year history, so an unfiltered later-month
sale could otherwise land on an already-delisted SKU.

Injects "late-arriving transactions" (0.8% of store transactions, landing
in the file for a later month than they occurred) and "currency rounding
differences" (0.1%, non-EUR only) per docs/engineering/synthetic-data.md.

Line amounts (gross/discount/net/tax) are in the transaction's local
currency, per stg_pos__sales_line's documented contract — computed by
converting the product's EUR catalog price with that transaction month's
rate_to_eur (1.0 for EUR countries, so ES/PT/FR are unaffected). unit_price_eur
stays the un-converted EUR reference price. Found and fixed during EATP-002:
this conversion was missing entirely — gross/discount/net/tax were computed
directly from the EUR price for every country, correct only for EUR ones by
coincidence, and silently ~1/rate_to_eur too small once core's fact_sales_line
divided by that same rate a second time to derive the EUR columns.
"""

from datetime import date, timedelta

import numpy as np
import polars as pl

from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.patterns.seasonality import (
    channel_revenue_for_year,
    day_weight,
    month_weight,
)

_IDENTIFICATION_RATE_BY_FORMAT = {"hyper": 0.78, "market": 0.60, "express": 0.41}
_ECOMMERCE_IDENTIFICATION_RATE = 0.97
_CLICK_AND_COLLECT_SHARE_OF_ECOMMERCE = 0.15
_STORE_FORMAT_TXN_WEIGHT = {"hyper": 3.0, "market": 1.5, "express": 1.0}

_PROMOTIONAL_LINE_RATE = 0.14
_DISCOUNT_PCT_RANGE = (0.10, 0.30)
# docs/engineering/synthetic-data.md: "uplift 1.4x-3.2x by category" --
# evenly spaced across parameters.CATEGORIES' fixed order, an
# implementation choice within the documented range (see module docstring).
_PROMO_UPLIFT_BY_CATEGORY = dict(
    zip(
        parameters.CATEGORIES,
        np.linspace(1.4, 3.2, len(parameters.CATEGORIES)),
        strict=True,
    )
)
_STORE_QUANTITY_RANGE = (1, 4)
# Solved, not invented: both channels draw from the same product.py price
# distribution (mean ~EUR 3.51, calibrated to the store side of this same
# equation -- see product.py's docstring), so e-commerce's own documented
# order value (EUR 72.00 at 3.2 lines/order) can only be reached by a
# channel-specific quantity, not a channel-specific price:
# ECOMMERCE_AVERAGE_ORDER_VALUE_EUR / (AVERAGE_LINES_PER_ECOMMERCE_ORDER x
# EUR 3.51) ~= 6.4 units/line, i.e. (1, 13) at this range's mean of 6.5.
# Larger per-line quantities than in-store is a real grocery-delivery
# pattern (delivery minimizes the marginal cost of buying in bulk/stocking
# up, unlike an impulse-driven store visit), not just a fitted number.
_ECOMMERCE_QUANTITY_RANGE = (1, 13)
_TAX_RATE_BY_COUNTRY = {"ES": 0.21, "PT": 0.23, "FR": 0.20, "MX": 0.16, "CO": 0.19, "CL": 0.19}
_DEFAULT_TAX_RATE = 0.21
_CURRENCY_BY_COUNTRY = {c.code: c.currency for c in parameters.COUNTRIES}

_LATE_ARRIVAL_RATE = 0.008
_LATE_ARRIVAL_DAYS_RANGE = (1, 3)
_CURRENCY_ROUNDING_RATE = 0.001
_CURRENCY_ROUNDING_CENTS_RANGE = (-0.05, 0.05)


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


def _month_end(month: date) -> date:
    next_month = date(month.year + (month.month == 12), month.month % 12 + 1, 1)
    return next_month - timedelta(days=1)


def _store_assortment_map(
    inventory_position_df: pl.DataFrame, active_product_ids: np.ndarray
) -> dict[str, np.ndarray]:
    """Each store's assortment, restricted to products still active this month.

    The opening (2021-01-01) inventory position isn't updated as products
    launch/delist over the 5-year history (product.py's ~8%/~7% yearly
    rates), so a store's raw opening assortment can contain SKUs no longer
    in this month's product_df. Filtering here, via polars' hash-based
    `is_in` over the full ~12.5M-row store position table in one vectorized
    call, replaced a per-store-per-month numpy filter (isin/searchsorted on
    object-dtype string arrays, both O(n log n) with Python-level string
    comparisons under the hood) that took hours instead of seconds at this
    row count -- found while re-verifying the calibration fix this filter
    belongs to (docs/model.md, EATP-009).
    """
    stores = inventory_position_df.filter(
        pl.col("location_type") == "store", pl.col("product_id").is_in(active_product_ids)
    )
    return {
        store_id: group["product_id"].to_numpy()
        for (store_id,), group in stores.group_by("location_id")
    }


def generate(
    rng: np.random.Generator,
    profile_factor: float,
    store_df: pl.DataFrame,
    customer_snapshots: dict[date, pl.DataFrame],
    product_snapshots: dict[date, pl.DataFrame],
    exchange_rate_snapshots: dict[date, pl.DataFrame],
    inventory_position_df: pl.DataFrame,
) -> tuple[dict[date, pl.DataFrame], dict[date, pl.DataFrame]]:
    months = _months(parameters.HISTORY_START, parameters.HISTORY_END)

    store_ids = store_df["store_id"].to_list()
    store_formats = dict(zip(store_df["store_id"], store_df["store_format"], strict=True))
    store_countries = dict(zip(store_df["store_id"], store_df["country_code"], strict=True))
    store_weights = np.array([_STORE_FORMAT_TXN_WEIGHT[store_formats[sid]] for sid in store_ids])
    store_weights = store_weights / store_weights.sum()

    all_customer_ids = customer_snapshots[max(customer_snapshots)]["customer_id"].to_numpy()
    propensity_by_id = dict(
        zip(all_customer_ids, rng.exponential(1.0, size=len(all_customer_ids)), strict=True)
    )

    txn_batches: dict[date, pl.DataFrame] = {}
    line_batches: dict[date, pl.DataFrame] = {}
    next_txn_seq = 1
    next_line_seq = 1

    for month in months:
        month_end = _month_end(month)
        days_in_month = [month + timedelta(days=i) for i in range((month_end - month).days + 1)]
        day_w = np.array([day_weight(d) for d in days_in_month])
        day_w = day_w / day_w.sum()

        rate_snapshot = exchange_rate_snapshots[month]
        rate_by_currency = dict(
            zip(rate_snapshot["currency_code"], rate_snapshot["rate_to_eur"], strict=True)
        )

        store_revenue, ecommerce_revenue = channel_revenue_for_year(month.year)
        m_weight = month_weight(month.month)
        annual_store_count = (store_revenue / parameters.STORE_AVERAGE_TICKET_EUR) * profile_factor
        annual_ecommerce_count = (
            ecommerce_revenue / parameters.ECOMMERCE_AVERAGE_ORDER_VALUE_EUR
        ) * profile_factor
        n_store = max(1, round(annual_store_count * m_weight / 12))
        n_ecommerce = max(1, round(annual_ecommerce_count * m_weight / 12))

        product_df = product_snapshots[month]
        product_ids = product_df["product_id"].to_numpy()
        store_assortment = _store_assortment_map(inventory_position_df, product_ids)

        customer_df = customer_snapshots[month]
        active_df = customer_df.filter(customer_df["is_active"])
        active_ids = active_df["customer_id"].to_numpy()
        active_countries = dict(
            zip(active_df["customer_id"], active_df["country_code"], strict=True)
        )
        active_weights = np.array([propensity_by_id[cid] for cid in active_ids])
        active_weights = active_weights / active_weights.sum()

        headers = []
        line_frames = []

        # --- store channel (includes click-and-collect placeholders folded in below) ---
        txn_store_ids = rng.choice(store_ids, size=n_store, p=store_weights)
        day_idx = rng.choice(len(days_in_month), size=n_store, p=day_w)
        txn_dates = [days_in_month[i] for i in day_idx]
        txn_formats = [store_formats[s] for s in txn_store_ids]
        id_rate = np.array([_IDENTIFICATION_RATE_BY_FORMAT[f] for f in txn_formats])
        is_identified = rng.random(n_store) < id_rate
        n_identified = int(is_identified.sum())
        chosen = (
            rng.choice(active_ids, size=n_identified, p=active_weights)
            if n_identified and len(active_ids)
            else np.array([], dtype=object)
        )
        txn_customers: list[str | None] = [None] * n_store
        pos = 0
        for i in range(n_store):
            if is_identified[i] and pos < len(chosen):
                txn_customers[i] = chosen[pos]
                pos += 1

        late_roll = rng.random(n_store) < _LATE_ARRIVAL_RATE
        late_extra_days = rng.integers(*_LATE_ARRIVAL_DAYS_RANGE, size=n_store)
        file_dates = [
            min(txn_dates[i] + timedelta(days=int(late_extra_days[i])), parameters.HISTORY_END)
            if late_roll[i]
            else txn_dates[i]
            for i in range(n_store)
        ]

        txn_ids = [f"TXN{next_txn_seq + i:09d}" for i in range(n_store)]
        next_txn_seq += n_store
        countries = [store_countries[s] for s in txn_store_ids]
        currencies = [_CURRENCY_BY_COUNTRY[c] for c in countries]

        headers.append(
            pl.DataFrame(
                {
                    "transaction_id": txn_ids,
                    "transaction_date": txn_dates,
                    "channel": ["store"] * n_store,
                    "store_id": txn_store_ids.tolist(),
                    "customer_id": txn_customers,
                    "country_code": countries,
                    "currency_code": currencies,
                }
            ).with_columns(pl.Series("_file_date", file_dates))
        )

        lines_per_txn = np.maximum(
            1, rng.poisson(parameters.AVERAGE_LINES_PER_STORE_TRANSACTION, size=n_store)
        )
        line_frames.append(
            _build_lines(
                rng,
                txn_ids,
                lines_per_txn,
                file_dates,
                product_ids,
                product_df,
                countries,
                _STORE_QUANTITY_RANGE,
                next_line_seq,
                rate_by_currency,
                store_id_per_txn=txn_store_ids,
                store_assortment=store_assortment,
            )
        )
        next_line_seq += int(lines_per_txn.sum())

        # --- e-commerce channel (a share fulfilled as click-and-collect) ---
        is_click_and_collect = rng.random(n_ecommerce) < _CLICK_AND_COLLECT_SHARE_OF_ECOMMERCE
        day_idx = rng.choice(len(days_in_month), size=n_ecommerce, p=day_w)
        txn_dates = [days_in_month[i] for i in day_idx]
        is_identified = rng.random(n_ecommerce) < _ECOMMERCE_IDENTIFICATION_RATE
        n_identified = int(is_identified.sum())
        chosen = (
            rng.choice(active_ids, size=n_identified, p=active_weights)
            if n_identified and len(active_ids)
            else np.array([], dtype=object)
        )
        txn_customers = [None] * n_ecommerce
        pos = 0
        for i in range(n_ecommerce):
            if is_identified[i] and pos < len(chosen):
                txn_customers[i] = chosen[pos]
                pos += 1

        cc_store_ids = rng.choice(store_ids, size=n_ecommerce)
        countries = [
            (active_countries.get(txn_customers[i], "ES") if txn_customers[i] else "ES")
            for i in range(n_ecommerce)
        ]
        currencies = [_CURRENCY_BY_COUNTRY[c] for c in countries]
        txn_ids = [f"TXN{next_txn_seq + i:09d}" for i in range(n_ecommerce)]
        next_txn_seq += n_ecommerce

        headers.append(
            pl.DataFrame(
                {
                    "transaction_id": txn_ids,
                    "transaction_date": txn_dates,
                    "channel": [
                        "click_and_collect" if is_click_and_collect[i] else "ecommerce"
                        for i in range(n_ecommerce)
                    ],
                    "store_id": [
                        cc_store_ids[i] if is_click_and_collect[i] else None
                        for i in range(n_ecommerce)
                    ],
                    "customer_id": txn_customers,
                    "country_code": countries,
                    "currency_code": currencies,
                }
            ).with_columns(pl.Series("_file_date", txn_dates))
        )

        lines_per_txn = np.maximum(
            1, rng.poisson(parameters.AVERAGE_LINES_PER_ECOMMERCE_ORDER, size=n_ecommerce)
        )
        line_frames.append(
            _build_lines(
                rng,
                txn_ids,
                lines_per_txn,
                txn_dates,
                product_ids,
                product_df,
                countries,
                _ECOMMERCE_QUANTITY_RANGE,
                next_line_seq,
                rate_by_currency,
            )
        )
        next_line_seq += int(lines_per_txn.sum())

        month_headers = pl.concat(headers)
        month_lines = pl.concat(line_frames)

        file_dates_list = month_headers["_file_date"].to_list()
        file_months = [date(d.year, d.month, 1) for d in file_dates_list]
        month_headers = month_headers.with_columns(pl.Series("_file_month", file_months)).drop(
            "_file_date"
        )

        # Lines carry no date of their own — they must land in the same file
        # month as their own header, including late-arriving transactions,
        # or a join back from inventory_movement.py finds lines with no
        # matching header in that month's batch.
        txn_file_month = month_headers.select(["transaction_id", "_file_month"])
        month_lines = month_lines.join(txn_file_month, on="transaction_id", how="left")

        for file_month in set(file_months):
            header_group = month_headers.filter(pl.col("_file_month") == file_month).drop(
                "_file_month"
            )
            line_group = month_lines.filter(pl.col("_file_month") == file_month).drop("_file_month")
            if file_month in txn_batches:
                txn_batches[file_month] = pl.concat([txn_batches[file_month], header_group])
                line_batches[file_month] = pl.concat([line_batches[file_month], line_group])
            else:
                txn_batches[file_month] = header_group
                line_batches[file_month] = line_group

    return txn_batches, line_batches


def _build_lines(
    rng: np.random.Generator,
    txn_ids: list[str],
    lines_per_txn: np.ndarray,
    file_dates: list[date],
    product_ids: np.ndarray,
    product_df: pl.DataFrame,
    txn_countries: list[str],
    quantity_range: tuple[int, int],
    line_seq_start: int,
    rate_by_currency: dict[str, float],
    store_id_per_txn: np.ndarray | None = None,
    store_assortment: dict[str, np.ndarray] | None = None,
) -> pl.DataFrame:
    total_lines = int(lines_per_txn.sum())
    if total_lines == 0 or not len(product_ids):
        return pl.DataFrame(
            schema={
                "line_id": pl.Utf8,
                "transaction_id": pl.Utf8,
                "line_number": pl.Int64,
                "product_id": pl.Utf8,
                "quantity": pl.Int64,
                "unit_price_eur": pl.Float64,
                "gross_amount": pl.Float64,
                "discount_amount": pl.Float64,
                "net_amount": pl.Float64,
                "tax_amount": pl.Float64,
                "is_promotional": pl.Boolean,
            }
        )

    txn_id_per_line = np.repeat(txn_ids, lines_per_txn)
    line_number = np.concatenate([np.arange(1, n + 1) for n in lines_per_txn])
    country_per_line = np.repeat(txn_countries, lines_per_txn)
    line_ids = [f"SL{line_seq_start + i:010d}" for i in range(total_lines)]

    chosen_products = rng.choice(product_ids, size=total_lines)
    if store_id_per_txn is not None and store_assortment is not None:
        # store_assortment is already filtered to this month's active
        # product_ids by _store_assortment_map's caller -- every id in it is
        # guaranteed present in product_df, so no further filtering is
        # needed here.
        store_per_line = np.repeat(store_id_per_txn, lines_per_txn)
        for store_id in np.unique(store_per_line):
            assortment = store_assortment.get(store_id)
            if assortment is None or len(assortment) == 0:
                continue  # no active assortment for this store this month -- fall back to full catalog
            mask = store_per_line == store_id
            chosen_products[mask] = rng.choice(assortment, size=int(mask.sum()))
    quantities = rng.integers(*quantity_range, size=total_lines)
    is_promotional = rng.random(total_lines) < _PROMOTIONAL_LINE_RATE
    discount_pct = np.where(
        is_promotional, rng.uniform(*_DISCOUNT_PCT_RANGE, size=total_lines), 0.0
    )
    is_rounding_defect = rng.random(total_lines) < _CURRENCY_ROUNDING_RATE
    rounding_noise_values = np.where(
        is_rounding_defect, rng.uniform(*_CURRENCY_ROUNDING_CENTS_RANGE, size=total_lines), 0.0
    )

    lines_df = pl.DataFrame(
        {
            "line_id": line_ids,
            "transaction_id": txn_id_per_line,
            "line_number": line_number,
            "product_id": chosen_products,
            "quantity": quantities,
            "_country_code": country_per_line,
            "_is_promotional": is_promotional,
            "_discount_pct": discount_pct,
            "_rounding_noise": rounding_noise_values,
        }
    ).join(
        product_df.select(["product_id", "base_price_eur", "category"]), on="product_id", how="left"
    )

    # Promotional uplift: applied to quantity before any amount is computed
    # from it, so gross/discount/net/tax all reflect the higher volume --
    # not a separate adjustment bolted on after the fact. Every uplift
    # factor is >= 1.4, so a quantity already >= 1 never rounds down to 0.
    lines_df = lines_df.with_columns(
        pl.col("category")
        .replace_strict(_PROMO_UPLIFT_BY_CATEGORY, default=1.0)
        .alias("_promo_uplift")
    ).with_columns(
        pl.when(pl.col("_is_promotional"))
        .then((pl.col("quantity") * pl.col("_promo_uplift")).round(0).cast(pl.Int64))
        .otherwise(pl.col("quantity"))
        .alias("quantity")
    )

    tax_rate_expr = (
        pl.col("_country_code")
        .replace_strict(_TAX_RATE_BY_COUNTRY, default=_DEFAULT_TAX_RATE)
        .alias("_tax_rate")
    )
    rate_to_eur_expr = (
        pl.col("_country_code")
        .replace_strict(_CURRENCY_BY_COUNTRY, default=parameters.REPORTING_CURRENCY)
        .replace_strict(rate_by_currency, default=1.0)
        .alias("_rate_to_eur")
    )
    lines_df = lines_df.with_columns(tax_rate_expr, rate_to_eur_expr).with_columns(
        (pl.col("base_price_eur") / pl.col("_rate_to_eur")).alias("_base_price_local")
    )

    gross = pl.col("quantity") * pl.col("_base_price_local")
    discount = gross * pl.col("_discount_pct")
    net = gross - discount + pl.col("_rounding_noise")

    lines_df = lines_df.with_columns(
        gross.round(2).alias("gross_amount"),
        discount.round(2).alias("discount_amount"),
        net.round(2).alias("net_amount"),
    ).with_columns((pl.col("net_amount") * pl.col("_tax_rate")).round(2).alias("tax_amount"))

    return lines_df.select(
        [
            "line_id",
            "transaction_id",
            "line_number",
            "product_id",
            "quantity",
            pl.col("base_price_eur").alias("unit_price_eur"),
            "gross_amount",
            "discount_amount",
            "net_amount",
            "tax_amount",
            pl.col("_is_promotional").alias("is_promotional"),
        ]
    )
