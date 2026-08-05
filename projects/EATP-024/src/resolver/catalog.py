"""The governed surface this project may ever match a question against.

Two sources, both read, never copied by hand (so there is nothing here to
drift out of sync with the single source of truth):

  * Metric names, display names, domain, status -- EATP-002's own registry
    (`bramvel_platform.semantic.engine.registry.load_registry`).
  * Formula text for citations -- parsed straight out of
    `docs/catalogs/kpi-catalog.md`'s markdown tables, keyed by display name,
    so a citation always quotes the actual catalog row rather than a
    hand-copied paraphrase that could rot.

Dimension attributes are the one part that *is* curated by hand: not every
column EATP-001 built on a conformed dimension is something a business user
would say out loud (`is_inferred`, `version_number`, ...). The list below is
every column confirmed present on the live `core` schema (checked directly
against `bramvel_platform/warehouse/bramvel.duckdb` while building this
project) that a natural-language question plausibly names.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from bramvel_platform.semantic.engine.registry import Metric, load_registry

REPO_ROOT = Path(__file__).resolve().parents[4]
KPI_CATALOG_PATH = REPO_ROOT / "docs" / "catalogs" / "kpi-catalog.md"

_TABLE_ROW = re.compile(r"^\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|$")


@lru_cache(maxsize=1)
def load_metric_registry() -> dict[str, Metric]:
    return load_registry()


@lru_cache(maxsize=1)
def load_formula_text() -> dict[str, str]:
    """display_name -> Formula, parsed from every `| Metric | Formula | Grain |
    Notes |` table in kpi-catalog.md. Header/separator/section rows are
    skipped by requiring the Formula cell to contain a backtick -- every real
    formula row in the file is a `code span`, no heading or prose row is.
    """
    formulas: dict[str, str] = {}
    for line in KPI_CATALOG_PATH.read_text().splitlines():
        m = _TABLE_ROW.match(line)
        if not m:
            continue
        metric, formula, _grain, _notes = m.groups()
        if "`" not in formula or metric in ("Metric", "---", "Term"):
            continue
        # Some cells mix a `code span` with trailing prose (e.g. Active
        # Customers: "`COUNT(DISTINCT customer_key)` with a purchase..."),
        # so every backtick is stripped, not just the outer two.
        formulas[metric] = formula.replace("`", "").strip()
    return formulas


@dataclass(frozen=True)
class DimAttr:
    dim: str  # short name from bramvel_platform.semantic.engine.schema.DIMENSION_TABLES
    column: str
    en: tuple[str, ...]
    es: tuple[str, ...]

    @property
    def spec(self) -> str:
        return f"{self.dim}.{self.column}"


# Confirmed against `core.dim_*` columns, one row per attribute a question
# could plausibly filter or group by. Surrogate keys, SCD bookkeeping columns
# (valid_from, is_current, ...) and free-text columns with no closed value set
# a rule-based matcher could validate (product_name, description, address) are
# deliberately excluded.
DIMENSION_ATTRIBUTES: tuple[DimAttr, ...] = (
    # "country" resolves to geography.country_code only, never store.country_code
    # too -- dim_geography is the canonical location dimension (conformed-
    # dimensions.md: country -> region -> province -> city -> postal code) and
    # is joinable on every fact that carries a location, unlike dim_store.
    # Listing both here would make "by country" add two redundant GROUP BY
    # columns for the same concept.
    DimAttr("geography", "country_code", ("country",), ("país", "pais")),
    DimAttr("store", "store_format", ("store format", "format"), ("formato de tienda", "formato")),
    DimAttr("product", "category", ("category",), ("categoría", "categoria")),
    DimAttr("product", "brand_name", ("brand",), ("marca",)),
    DimAttr(
        "product",
        "is_private_label",
        ("private label", "own brand"),
        ("marca propia", "marca blanca"),
    ),
    DimAttr(
        "customer", "loyalty_tier", ("loyalty tier",), ("nivel de fidelización", "nivel de lealtad")
    ),
    DimAttr(
        "customer",
        "registration_channel",
        ("registration channel",),
        ("canal de registro",),
    ),
    DimAttr(
        "sales_channel", "channel_name", ("channel", "sales channel"), ("canal", "canal de venta")
    ),
    DimAttr(
        "supplier", "country", ("supplier country",), ("país del proveedor", "pais del proveedor")
    ),
    DimAttr(
        "warehouse", "warehouse_type", ("warehouse type",), ("tipo de almacén", "tipo de almacen")
    ),
    DimAttr("department", "department_group", ("department group",), ("grupo de departamento",)),
    DimAttr("date", "year", ("year",), ("año", "ano")),
    DimAttr("date", "quarter", ("quarter",), ("trimestre",)),
    DimAttr("date", "month_name", ("month",), ("mes",)),
)

# Closed value sets for the attributes above that a rule-based parser can
# validate deterministically. Everything else (brand_name, department_group,
# loyalty_tier, registration_channel, warehouse_type) has no fixed vocabulary
# in docs/business/parameters.md to hand-curate against, so filtering by them
# is out of scope for this project's rule-based path (README documents this).
COUNTRY_VALUES: dict[str, str] = {
    "spain": "ES",
    "españa": "ES",
    "espana": "ES",
    "spanish": "ES",
    "portugal": "PT",
    "portuguese": "PT",
    "france": "FR",
    "francia": "FR",
    "french": "FR",
    "mexico": "MX",
    "méxico": "MX",
    "mexican": "MX",
    "mexicano": "MX",
    "colombia": "CO",
    "colombian": "CO",
    "colombiano": "CO",
    "chile": "CL",
    "chilean": "CL",
    "chileno": "CL",
}

STORE_FORMAT_VALUES: dict[str, str] = {
    "hyper": "Hyper",
    "hypermarket": "Hyper",
    "hipermercado": "Hyper",
    "market": "Market",
    "mercado": "Market",
    "supermercado": "Market",
    "express": "Express",
}

CHANNEL_VALUES: dict[str, str] = {
    # Deliberately no bare "store" / "tienda" entry: both are substrings of
    # "store format" / "formato de tienda" (a dimension phrase, not a
    # channel value), so a bare entry falsely injected a Store-channel
    # filter on any question naming a store format. "in store" / "en
    # tienda" are unambiguous and don't collide with that phrase. Found
    # while building EATP-022's multi-turn conversations.
    "in store": "Store",
    "en tienda": "Store",
    "web": "Web",
    "online": "Web",
    "app": "App",
    "aplicación": "App",
    "aplicacion": "App",
    "click and collect": "Click&Collect",
    "click & collect": "Click&Collect",
    "click&collect": "Click&Collect",
    "recogida en tienda": "Click&Collect",
    "marketplace": "Marketplace",
    "telesales": "Telesales",
    "televentas": "Telesales",
}

CATEGORY_VALUES: dict[str, str] = {
    "fresh food": "Fresh Food",
    "alimentación fresca": "Fresh Food",
    "alimentacion fresca": "Fresh Food",
    "productos frescos": "Fresh Food",
    "grocery": "Grocery",
    "abarrotes": "Grocery",
    "comestibles": "Grocery",
    "frozen": "Frozen",
    "congelados": "Frozen",
    "beverages": "Beverages",
    "bebidas": "Beverages",
    "dairy": "Dairy",
    "lácteos": "Dairy",
    "lacteos": "Dairy",
    "bakery": "Bakery",
    "panadería": "Bakery",
    "panaderia": "Bakery",
    "health & beauty": "Health & Beauty",
    "health and beauty": "Health & Beauty",
    "salud y belleza": "Health & Beauty",
    "household": "Household",
    "hogar": "Household",
    "baby": "Baby",
    "bebé": "Baby",
    "bebe": "Baby",
    "pet": "Pet",
    "mascotas": "Pet",
    "home & living": "Home & Living",
    "home and living": "Home & Living",
    "hogar y vida": "Home & Living",
    "general merchandise": "General Merchandise",
    "mercancía general": "General Merchandise",
    "mercancia general": "General Merchandise",
}

PRIVATE_LABEL_PHRASES: tuple[str, ...] = (
    "private label",
    "own brand",
    "marca propia",
    "marca blanca",
)
