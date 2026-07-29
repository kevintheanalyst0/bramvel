"""Typed access to docs/business/parameters.md.

Mirrors that file exactly. Never hardcode a business figure elsewhere —
import it from here.
"""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Country:
    code: str
    name: str
    currency: str
    stores: int
    entered: int


@dataclass(frozen=True)
class ScaleProfile:
    name: str
    factor: float
    customers: int


# --- Corporate --------------------------------------------------------------

FOUNDED = 1994
HEADQUARTERS = "Barcelona, Spain"
REPORTING_CURRENCY = "EUR"
EMPLOYEES = 31_400
ACTIVE_SUPPLIERS = 2_840

# --- Geography ----------------------------------------------------------------

COUNTRIES = (
    Country("ES", "Spain", "EUR", 168, 1994),
    Country("PT", "Portugal", "EUR", 61, 1999),
    Country("FR", "France", "EUR", 74, 2004),
    Country("MX", "Mexico", "MXN", 58, 2011),
    Country("CO", "Colombia", "COP", 29, 2016),
    Country("CL", "Chile", "CLP", 22, 2018),
)
TOTAL_STORES = 412

# --- Network --------------------------------------------------------------

STORES_HYPER = 48
STORES_MARKET = 214
STORES_EXPRESS = 150
DISTRIBUTION_CENTRES = 8
REGIONAL_WAREHOUSES = 14
TOTAL_STOCK_HOLDING_LOCATIONS = 434

# --- Departments --------------------------------------------------------------
#
# Fixed cardinality at every scale profile, like the rest of the network.

DEPARTMENTS_CORPORATE = 42
DEPARTMENTS_DISTRIBUTION_CENTRES = 24
DEPARTMENTS_REGIONAL_WAREHOUSES = 28
DEPARTMENTS_STORE_OPERATIONS = 86
TOTAL_DEPARTMENTS = 180

# --- Assortment --------------------------------------------------------------

ACTIVE_SKUS = 68_000
CATEGORIES = (
    "Fresh Food",
    "Grocery",
    "Frozen",
    "Beverages",
    "Dairy",
    "Bakery",
    "Health & Beauty",
    "Household",
    "Baby",
    "Pet",
    "Home & Living",
    "General Merchandise",
)
SUBCATEGORIES = 340
BRANDS = 4_100
PRIVATE_LABEL_SHARE_OF_SKUS = 0.22

# --- Commercial performance (FY2025) -----------------------------------------

NET_REVENUE_EUR = 8.40e9
GROSS_MARGIN = 0.248
EBITDA_MARGIN = 0.069
STORE_TRANSACTIONS_PER_YEAR = 209_000_000
STORE_AVERAGE_TICKET_EUR = 33.00
STORE_REVENUE_EUR = 6.897e9
ECOMMERCE_ORDERS_PER_YEAR = 21_000_000
ECOMMERCE_AVERAGE_ORDER_VALUE_EUR = 72.00
ECOMMERCE_REVENUE_EUR = 1.512e9
ECOMMERCE_SHARE_OF_REVENUE = 0.180
AVERAGE_LINES_PER_STORE_TRANSACTION = 4.7
AVERAGE_LINES_PER_ECOMMERCE_ORDER = 3.2
TOTAL_SALES_LINES_PER_YEAR = 1_049_500_000
RETURN_RATE_STORE = 0.014
RETURN_RATE_ECOMMERCE = 0.068

# --- Customers --------------------------------------------------------------

LOYALTY_MEMBERS = 11_300_000
TRANSACTIONS_WITH_IDENTIFIED_CUSTOMER = 0.62
ACTIVE_MEMBERS_SHARE = 0.41

# --- Operations --------------------------------------------------------------

INVENTORY_TURNOVER_PER_YEAR = 9.2
AVERAGE_DAYS_OF_INVENTORY = 39.7
PURCHASE_ORDERS_ISSUED_PER_YEAR = 1_240_000
OTIF_SUPPLIER_DELIVERY = 0.914
STOCKOUT_RATE_STORE_SKU_DAY = 0.031
SHRINKAGE_SHARE_OF_REVENUE = 0.016

# --- Data history --------------------------------------------------------------

HISTORY_START = date(2021, 1, 1)
HISTORY_END = date(2025, 12, 31)
YEARS_OF_HISTORY = 5
CURRENT_DATE_FOR_ANALYSIS = date(2025, 12, 31)
REVENUE_GROWTH_PER_YEAR = 0.062
ECOMMERCE_SHARE_2021 = 0.11
ECOMMERCE_SHARE_2025 = 0.18

# --- Scale profiles --------------------------------------------------------------
#
# The factor applies to fact rows and customers only. All other dimensions
# (stores, SKUs, employees, suppliers) keep full cardinality at every profile.

MASTER_SEED = 20_250_101

SCALE_PROFILES = {
    "test": ScaleProfile("test", 0.0001, 1_000),
    "dev": ScaleProfile("dev", 0.001, 15_000),
    "demo": ScaleProfile("demo", 0.01, 120_000),
    "full": ScaleProfile("full", 1.0, 11_300_000),
}


def get_scale_profile(name: str) -> ScaleProfile:
    """Look up a scale profile by name. Raises ValueError if unknown."""
    try:
        return SCALE_PROFILES[name]
    except KeyError:
        known = sorted(SCALE_PROFILES)
        raise ValueError(f"Unknown scale profile {name!r}. Expected one of {known}.") from None
