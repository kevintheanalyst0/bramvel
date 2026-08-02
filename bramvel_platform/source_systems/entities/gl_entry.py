"""gl_entry (one journal line) and ap_invoice (one supplier invoice) —
transactional, append-only.

docs/domains/finance.md rules applied directly:
- "The ledger balances by design: total debits equal total credits per
  journal" — every journal built here is balanced by construction (revenue
  postings debit Cash/AR for gross including tax, credit Revenue and Tax
  Payable separately; COGS debits COGS and credits Inventory; and so on).
- "Local amounts convert at the transaction-date rate, never the
  period-end rate" — sales postings for non-EUR countries convert using
  that entry's own month's exchange_rate (stage 1), not a fixed rate.
  Payroll, AP and overhead are posted directly in EUR: payroll is already
  EUR-denominated in employee.py, and corporate/warehouse departments carry
  no country (only store_operations departments do), so there is no
  reliable local currency to convert from for those postings.
- "EBITDA excludes depreciation and amortisation, identified by account
  type, not by department" — a DEPRECIATION account_type exists
  specifically so a downstream EBITDA calculation can filter by type
  alone.

Revenue/COGS/tax postings are aggregated daily by store (or a single
pseudo-store for pure e-commerce), matching "sales are posted to the
ledger daily by store and channel". AP/inventory postings aggregate daily
by (warehouse, supplier) from goods_receipt/purchase_order_line. Payroll,
opex and depreciation post monthly by department/warehouse, matching the
department-month grain used elsewhere (docs/domains/human-resources.md).

ap_invoice is one row per goods_receipt event (a simplification — real
invoices sometimes batch several receipts) with a payment status/date
modelling Days Payable Outstanding. The flat opex-per-employee rate and
depreciation-per-warehouse amounts, and the payment-terms distribution, have
no documented per-category figure behind them and are implementation
choices — but the opex rate is not arbitrary: it is solved so that, added to
the real payroll bill, total annual Operating Expenses reproduces the 6.9%
EBITDA margin parameter (docs/business/parameters.md) given the 24.8% gross
margin, per the EBITDA formula in docs/catalogs/kpi-catalog.md.

Payroll, opex and depreciation are computed from full, unscaled headcount
and warehouse counts (docs/business/parameters.md: "all other dimensions
keep full cardinality at every profile") because that is what makes their
*ratio* to revenue realistic. But revenue itself is a scaled fact
(fact_sales_line/fact_sales_transaction shrink with the profile factor), so
posting the full-scale cost alongside scaled-down revenue would swamp it —
EATP-011's first calibration attempt found EBITDA margin around -55% at dev
scale before this was caught. `profile_factor` rescales the *posted amount*
of these three cost postings to match revenue's scale, while leaving
headcount/warehouse row counts (and therefore HR-domain dimensional
analysis) untouched.
"""

from datetime import date, timedelta

import numpy as np
import polars as pl

from bramvel_platform.lib import parameters

_ECOM_PSEUDO_STORE = "ECOM"

_REVENUE_ACCOUNT = ("4000", "Net Sales Revenue", "REVENUE")
_TAX_PAYABLE_ACCOUNT = ("2100", "Sales Tax Payable", "LIABILITY")
_CASH_AR_ACCOUNT = ("1000", "Cash and Receivables", "ASSET")
_COGS_ACCOUNT = ("5000", "Cost of Goods Sold", "COGS")
_INVENTORY_ACCOUNT = ("1300", "Inventory", "ASSET")
_ACCOUNTS_PAYABLE_ACCOUNT = ("2000", "Accounts Payable", "LIABILITY")
_PAYROLL_EXPENSE_ACCOUNT = ("6000", "Payroll Expense", "OPEX")
_PAYROLL_PAYABLE_ACCOUNT = ("2200", "Payroll Payable", "LIABILITY")
_OPEX_ACCOUNT = ("6100", "Operating Expenses", "OPEX")
_CASH_ACCOUNT = ("1000", "Cash", "ASSET")
_DEPRECIATION_EXPENSE_ACCOUNT = ("6200", "Depreciation Expense", "DEPRECIATION")
_ACCUMULATED_DEPRECIATION_ACCOUNT = ("1600", "Accumulated Depreciation", "ASSET")

_DEPRECIATION_PER_WAREHOUSE_MONTHLY_EUR = 8_000.0

_PAYMENT_TERMS_DAYS_RANGE = (30, 60)
_INVOICE_LAG_DAYS_RANGE = (1, 5)
_PAID_SHARE = 0.90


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


def _clip_to_history(d: date) -> date:
    return min(max(d, parameters.HISTORY_START), parameters.HISTORY_END)


def _fy2025_net_sales_and_gross_profit_eur(
    sales_transaction_batches: dict[date, pl.DataFrame],
    sales_line_batches: dict[date, pl.DataFrame],
    exchange_rate_snapshots: dict[date, pl.DataFrame],
    inventory_position_df: pl.DataFrame,
) -> tuple[float, float]:
    """Net sales and gross profit for 2025, computed the same way
    fact_sales_line.sql computes them (net = gross - discount, converted at
    the transaction's own rate_to_eur; cost = quantity x the product's
    average standard cost from stg_wms__inventory_position) -- not the flat
    GROSS_MARGIN parameter. The two diverge: GROSS_MARGIN (24.8%) is close
    to the *5-year blended* margin this generator produces, but per-product
    cost combined with the channel/country mix drifting over the history
    means no single year actually lands on it (2021 measures ~22.9%, 2025
    ~27.0%) -- calibrating opex against the wrong margin for the year that
    matters would miss the EBITDA margin target by roughly the same gap.
    """
    avg_cost = inventory_position_df.group_by("product_id").agg(
        pl.col("standard_cost_eur").mean().alias("_avg_cost")
    )
    net_sales_eur = 0.0
    cost_eur = 0.0
    for month, line_df in sales_line_batches.items():
        if month.year != 2025:
            continue
        txn = sales_transaction_batches[month].select(["transaction_id", "currency_code"])
        rates = exchange_rate_snapshots[month].select(["currency_code", "rate_to_eur"])
        joined = (
            line_df.select(
                ["transaction_id", "product_id", "quantity", "gross_amount", "discount_amount"]
            )
            .join(txn, on="transaction_id", how="left")
            .join(rates, on="currency_code", how="left")
            .join(avg_cost, on="product_id", how="left")
        )
        net_sales_eur += (
            (joined["gross_amount"] - joined["discount_amount"]) * joined["rate_to_eur"]
        ).sum()
        cost_eur += (joined["quantity"] * joined["_avg_cost"].fill_null(0.0)).sum()
    return net_sales_eur, net_sales_eur - cost_eur


def _calibrated_opex_per_employee_monthly_eur(
    employee_snapshots: dict[date, pl.DataFrame],
    fy2025_net_sales_eur: float,
    fy2025_gross_profit_eur: float,
) -> float:
    """Solve the flat opex-per-employee rate so that payroll + flat opex
    reproduces the 6.9% EBITDA margin parameter for FY2025.

    EBITDA = Gross Profit - Operating Expenses (docs/catalogs/kpi-catalog.md),
    so target annual OPEX = FY2025 Gross Profit - FY2025 Net Sales x
    EBITDA_MARGIN. Payroll is a real employee.py figure (base_salary_eur),
    not an implementation choice, so it is left as generated; this solves
    only for the residual "other operating expenses" (rent, marketing,
    admin, etc. -- categories the generator does not model individually)
    needed to close the gap.

    Calibrated against FY2025 alone, not averaged across the 5-year history:
    EBITDA_MARGIN in docs/business/parameters.md is explicitly a "Commercial
    performance (FY2025)" figure, and revenue grows 6.2%/year across the
    history, so an all-years average payroll would be calibrated against a
    revenue base no single year actually has. The resulting flat rate still
    applies to every month once solved (2021-24 will run a richer margin
    than 2025, since revenue was smaller then against the same cost base --
    a realistic operating-leverage effect, not an error).
    """
    fy2025_payroll_eur = (
        sum(
            df["base_salary_eur"].sum()
            for month, df in employee_snapshots.items()
            if month.year == 2025
        )
        / 12
    )
    target_annual_opex_eur = (
        fy2025_gross_profit_eur - fy2025_net_sales_eur * parameters.EBITDA_MARGIN
    )
    target_annual_flat_opex_eur = max(target_annual_opex_eur - fy2025_payroll_eur, 0.0)
    return target_annual_flat_opex_eur / parameters.EMPLOYEES / 12


def generate(
    rng: np.random.Generator,
    profile_factor: float,
    warehouse_df: pl.DataFrame,
    employee_snapshots: dict[date, pl.DataFrame],
    exchange_rate_snapshots: dict[date, pl.DataFrame],
    purchase_order_batches: dict[date, pl.DataFrame],
    purchase_order_line_batches: dict[date, pl.DataFrame],
    goods_receipt_batches: dict[date, pl.DataFrame],
    sales_transaction_batches: dict[date, pl.DataFrame],
    sales_line_batches: dict[date, pl.DataFrame],
    inventory_position_df: pl.DataFrame,
) -> tuple[dict[date, pl.DataFrame], dict[date, pl.DataFrame]]:
    months = _months(parameters.HISTORY_START, parameters.HISTORY_END)

    # fact_sales_line-equivalent net sales/gross profit computed here are
    # already scaled down by profile_factor (sales_transaction_batches and
    # sales_line_batches are the scaled fact rows for this profile) --
    # rescale to a full-scale reference before calibrating against
    # EBITDA_MARGIN (a full-scale parameter), since payroll below is real,
    # unscaled headcount x salary and would otherwise be compared against a
    # gross profit figure at the wrong scale. profile_factor is re-applied
    # once, uniformly, at posting time below.
    fy2025_net_sales_scaled_eur, fy2025_gross_profit_scaled_eur = (
        _fy2025_net_sales_and_gross_profit_eur(
            sales_transaction_batches,
            sales_line_batches,
            exchange_rate_snapshots,
            inventory_position_df,
        )
    )
    opex_per_employee_monthly_eur = _calibrated_opex_per_employee_monthly_eur(
        employee_snapshots,
        fy2025_net_sales_scaled_eur / profile_factor,
        fy2025_gross_profit_scaled_eur / profile_factor,
    )
    warehouse_ids = warehouse_df["warehouse_id"].to_list()
    po_line_lookup = pl.concat(
        [df.select(["po_line_id", "product_id"]) for df in purchase_order_line_batches.values()]
    )
    # supplier_id lives on the PO header, not the line — join line -> header.
    po_header_supplier = pl.concat(
        [df.select(["po_id", "supplier_id"]) for df in purchase_order_batches.values()]
    )
    po_line_cost = pl.concat(
        [
            df.select(["po_line_id", "po_id", "unit_cost_eur"])
            for df in purchase_order_line_batches.values()
        ]
    ).join(po_header_supplier, on="po_id", how="left")

    gl_batches: dict[date, pl.DataFrame] = {}
    invoice_batches: dict[date, pl.DataFrame] = {}
    next_entry_seq = 1
    next_journal_seq = 1
    next_invoice_seq = 1

    for month in months:
        rate_by_currency = dict(
            zip(
                exchange_rate_snapshots[month]["currency_code"],
                exchange_rate_snapshots[month]["rate_to_eur"],
                strict=True,
            )
        )

        journal_rows = []

        # --- revenue / COGS / tax, daily by store (or a single e-commerce pseudo-store) ---
        # Grouped by the transaction's own currency_code, not a store-based
        # country lookup: the e-commerce pseudo-store merges customers from
        # every country into one _post_store, so a lookup keyed on
        # _post_store cannot tell a Colombian e-commerce order (COP) from a
        # French one (EUR) -- it silently defaulted every one of them to EUR
        # (rate 1.0), posting raw COP/CLP/MXN face values as if already
        # converted and inflating GL revenue roughly 150x at dev scale. Real
        # stores' currency never changes, so this fix is a no-op for them.
        txn = sales_transaction_batches[month].select(
            ["transaction_id", "channel", "store_id", "transaction_date", "currency_code"]
        )
        lines = sales_line_batches[month].select(["transaction_id", "net_amount", "tax_amount"])
        sales = lines.join(txn, on="transaction_id", how="left").with_columns(
            pl.when(pl.col("channel") == "ecommerce")
            .then(pl.lit(_ECOM_PSEUDO_STORE))
            .otherwise(pl.col("store_id"))
            .alias("_post_store")
        )
        daily_sales = sales.group_by(
            ["_post_store", "currency_code", "transaction_date"], maintain_order=True
        ).agg(pl.col("net_amount").sum().alias("_net"), pl.col("tax_amount").sum().alias("_tax"))

        for row in daily_sales.iter_rows(named=True):
            currency = row["currency_code"]
            rate = rate_by_currency.get(currency, 1.0)
            net_local, tax_local = row["_net"], row["_tax"]
            net_eur, tax_eur = round(net_local * rate, 2), round(tax_local * rate, 2)
            cogs_eur = round(net_eur * (1 - parameters.GROSS_MARGIN), 2)
            journal_id = f"JNL{next_journal_seq:010d}"
            next_journal_seq += 1
            entry_date = row["transaction_date"]

            # Cash/Revenue/Tax are genuine local-currency transaction amounts.
            # COGS/Inventory are a central margin allocation, not a local
            # transaction, so they post directly in EUR — giving them the
            # store's local currency_code would mislabel a EUR amount as
            # MXN/COP/CLP.
            for account, currency_code, debit_local, credit_local, debit_eur, credit_eur in (
                (_CASH_AR_ACCOUNT, currency, net_local + tax_local, 0.0, net_eur + tax_eur, 0.0),
                (_REVENUE_ACCOUNT, currency, 0.0, net_local, 0.0, net_eur),
                (_TAX_PAYABLE_ACCOUNT, currency, 0.0, tax_local, 0.0, tax_eur),
                (_COGS_ACCOUNT, parameters.REPORTING_CURRENCY, cogs_eur, 0.0, cogs_eur, 0.0),
                (_INVENTORY_ACCOUNT, parameters.REPORTING_CURRENCY, 0.0, cogs_eur, 0.0, cogs_eur),
            ):
                journal_rows.append(
                    {
                        "journal_id": journal_id,
                        "entry_date": entry_date,
                        "account_code": account[0],
                        "account_name": account[1],
                        "account_type": account[2],
                        "department_id": None,
                        "store_id": row["_post_store"]
                        if row["_post_store"] != _ECOM_PSEUDO_STORE
                        else None,
                        "warehouse_id": None,
                        "supplier_id": None,
                        "currency_code": currency_code,
                        "debit_amount_local": round(debit_local, 2),
                        "credit_amount_local": round(credit_local, 2),
                        "debit_amount_eur": debit_eur,
                        "credit_amount_eur": credit_eur,
                    }
                )

        # --- AP / inventory, daily by (warehouse, supplier) ---
        receipts = (
            goods_receipt_batches[month]
            .join(po_line_lookup, on="po_line_id", how="left")
            .join(po_line_cost, on="po_line_id", how="left")
        )
        receipts = receipts.with_columns(
            (pl.col("received_quantity") * pl.col("unit_cost_eur")).alias("_amount_eur")
        )
        daily_ap = receipts.group_by(
            ["warehouse_id", "supplier_id", "receipt_date"], maintain_order=True
        ).agg(pl.col("_amount_eur").sum().alias("_amount"))

        for row in daily_ap.iter_rows(named=True):
            amount = round(row["_amount"], 2)
            if not amount:
                continue
            journal_id = f"JNL{next_journal_seq:010d}"
            next_journal_seq += 1
            for account, debit_eur, credit_eur in (
                (_INVENTORY_ACCOUNT, amount, 0.0),
                (_ACCOUNTS_PAYABLE_ACCOUNT, 0.0, amount),
            ):
                journal_rows.append(
                    {
                        "journal_id": journal_id,
                        "entry_date": row["receipt_date"],
                        "account_code": account[0],
                        "account_name": account[1],
                        "account_type": account[2],
                        "department_id": None,
                        "store_id": None,
                        "warehouse_id": row["warehouse_id"],
                        "supplier_id": row["supplier_id"],
                        "currency_code": parameters.REPORTING_CURRENCY,
                        "debit_amount_local": debit_eur,
                        "credit_amount_local": credit_eur,
                        "debit_amount_eur": debit_eur,
                        "credit_amount_eur": credit_eur,
                    }
                )

        # --- payroll, monthly by department ---
        month_end_day = date(month.year + (month.month == 12), month.month % 12 + 1, 1) - timedelta(
            days=1
        )
        payroll_by_dept = (
            employee_snapshots[month]
            .group_by("department_id", maintain_order=True)
            .agg((pl.col("base_salary_eur").sum() / 12 * profile_factor).round(2).alias("_amount"))
        )
        for row in payroll_by_dept.iter_rows(named=True):
            amount = row["_amount"]
            if not amount:
                continue
            journal_id = f"JNL{next_journal_seq:010d}"
            next_journal_seq += 1
            for account, debit_eur, credit_eur in (
                (_PAYROLL_EXPENSE_ACCOUNT, amount, 0.0),
                (_PAYROLL_PAYABLE_ACCOUNT, 0.0, amount),
            ):
                journal_rows.append(
                    {
                        "journal_id": journal_id,
                        "entry_date": month_end_day,
                        "account_code": account[0],
                        "account_name": account[1],
                        "account_type": account[2],
                        "department_id": row["department_id"],
                        "store_id": None,
                        "warehouse_id": None,
                        "supplier_id": None,
                        "currency_code": parameters.REPORTING_CURRENCY,
                        "debit_amount_local": debit_eur,
                        "credit_amount_local": credit_eur,
                        "debit_amount_eur": debit_eur,
                        "credit_amount_eur": credit_eur,
                    }
                )

        # --- opex, monthly by department ---
        headcount_by_dept = (
            employee_snapshots[month]
            .group_by("department_id", maintain_order=True)
            .agg(pl.len().alias("_headcount"))
        )
        for row in headcount_by_dept.iter_rows(named=True):
            amount = round(row["_headcount"] * opex_per_employee_monthly_eur * profile_factor, 2)
            journal_id = f"JNL{next_journal_seq:010d}"
            next_journal_seq += 1
            for account, debit_eur, credit_eur in (
                (_OPEX_ACCOUNT, amount, 0.0),
                (_CASH_ACCOUNT, 0.0, amount),
            ):
                journal_rows.append(
                    {
                        "journal_id": journal_id,
                        "entry_date": month_end_day,
                        "account_code": account[0],
                        "account_name": account[1],
                        "account_type": account[2],
                        "department_id": row["department_id"],
                        "store_id": None,
                        "warehouse_id": None,
                        "supplier_id": None,
                        "currency_code": parameters.REPORTING_CURRENCY,
                        "debit_amount_local": debit_eur,
                        "credit_amount_local": credit_eur,
                        "debit_amount_eur": debit_eur,
                        "credit_amount_eur": credit_eur,
                    }
                )

        # --- depreciation, monthly by warehouse ---
        for warehouse_id in warehouse_ids:
            journal_id = f"JNL{next_journal_seq:010d}"
            next_journal_seq += 1
            amount = round(_DEPRECIATION_PER_WAREHOUSE_MONTHLY_EUR * profile_factor, 2)
            for account, debit_eur, credit_eur in (
                (_DEPRECIATION_EXPENSE_ACCOUNT, amount, 0.0),
                (_ACCUMULATED_DEPRECIATION_ACCOUNT, 0.0, amount),
            ):
                journal_rows.append(
                    {
                        "journal_id": journal_id,
                        "entry_date": month_end_day,
                        "account_code": account[0],
                        "account_name": account[1],
                        "account_type": account[2],
                        "department_id": None,
                        "store_id": None,
                        "warehouse_id": warehouse_id,
                        "supplier_id": None,
                        "currency_code": parameters.REPORTING_CURRENCY,
                        "debit_amount_local": debit_eur,
                        "credit_amount_local": credit_eur,
                        "debit_amount_eur": debit_eur,
                        "credit_amount_eur": credit_eur,
                    }
                )

        for row in journal_rows:
            row["entry_id"] = f"GL{next_entry_seq:010d}"
            next_entry_seq += 1

        gl_batches[month] = pl.DataFrame(
            journal_rows,
            schema={
                "entry_id": pl.Utf8,
                "journal_id": pl.Utf8,
                "entry_date": pl.Date,
                "account_code": pl.Utf8,
                "account_name": pl.Utf8,
                "account_type": pl.Utf8,
                "department_id": pl.Utf8,
                "store_id": pl.Utf8,
                "warehouse_id": pl.Utf8,
                "supplier_id": pl.Utf8,
                "currency_code": pl.Utf8,
                "debit_amount_local": pl.Float64,
                "credit_amount_local": pl.Float64,
                "debit_amount_eur": pl.Float64,
                "credit_amount_eur": pl.Float64,
            },
        ).select(
            [
                "entry_id",
                "journal_id",
                "entry_date",
                "account_code",
                "account_name",
                "account_type",
                "department_id",
                "store_id",
                "warehouse_id",
                "supplier_id",
                "currency_code",
                "debit_amount_local",
                "credit_amount_local",
                "debit_amount_eur",
                "credit_amount_eur",
            ]
        )

        # --- ap_invoice: one row per goods_receipt event ---
        invoice_rows = []
        n = receipts.height
        if n:
            lag = rng.integers(*_INVOICE_LAG_DAYS_RANGE, size=n)
            terms = rng.integers(*_PAYMENT_TERMS_DAYS_RANGE, size=n)
            is_paid = rng.random(n) < _PAID_SHARE
            receipt_dates = receipts["receipt_date"].to_list()
            supplier_ids = receipts["supplier_id"].to_list()
            amounts = receipts["_amount_eur"].to_list()
            for i in range(n):
                invoice_date = _clip_to_history(receipt_dates[i] + timedelta(days=int(lag[i])))
                due_date = _clip_to_history(invoice_date + timedelta(days=int(terms[i])))
                invoice_rows.append(
                    {
                        "invoice_id": f"INV{next_invoice_seq:010d}",
                        "supplier_id": supplier_ids[i],
                        "invoice_date": invoice_date,
                        "due_date": due_date,
                        "amount_eur": round(amounts[i], 2),
                        "payment_status": "PAID" if is_paid[i] else "OPEN",
                        "payment_date": due_date if is_paid[i] else None,
                    }
                )
                next_invoice_seq += 1

        invoice_batches[month] = pl.DataFrame(
            invoice_rows,
            schema={
                "invoice_id": pl.Utf8,
                "supplier_id": pl.Utf8,
                "invoice_date": pl.Date,
                "due_date": pl.Date,
                "amount_eur": pl.Float64,
                "payment_status": pl.Utf8,
                "payment_date": pl.Date,
            },
        )

    return gl_batches, invoice_batches
