"""The governed vocabulary a free-text scenario description may ever match
against: category names (ES/EN) and scenario-type keywords. Category
mappings are the same ES/EN pairs EATP-022's resolver/catalog.py curated by
hand against docs/business/parameters.md's category list -- reused verbatim
here (not cross-imported, per the self-contained-project convention; see
simulate/formulas.py's docstring) rather than re-derived with different
wording.

Per-scenario-type *valid* category lists are not hardcoded here -- they
depend on which categories actually have a usable elasticity/promotion/
inventory mart row at this warehouse, which only a live DuckDB query can
answer (simulate/data.py's `list_*_categories`). `build_catalog(con)` loads
those once, at app startup, mirroring EATP-022's own `load_registry()` at
lifespan startup.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..simulate import data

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

# Longest phrase first, so "health & beauty" matches before a shorter,
# accidental substring would.
_CATEGORY_PHRASES = sorted(CATEGORY_VALUES, key=len, reverse=True)

SCENARIO_TYPE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "price_change": ("price", "precio", "pricing"),
    "promotion": ("promotion", "promo", "promoción", "promocion", "campaign", "campaña"),
    "service_level": (
        "service level",
        "nivel de servicio",
        "stockout",
        "quiebre de stock",
        "fill rate",
    ),
    "assortment": (
        "assortment",
        "surtido",
        "delist",
        "discontinue",
        "descatalogar",
        "sku",
        "skus",
        "product range",
        "gama de productos",
    ),
}

_INCREASE_WORDS = ("increase", "raise", "up", "aumentar", "subir", "incrementar", "elevar")
_DECREASE_WORDS = ("decrease", "lower", "cut", "down", "bajar", "reducir", "disminuir")

_PERCENT_RE = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*%")
_WEEKS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:week|weeks|semana|semanas)", re.IGNORECASE)
_COUNT_RE = re.compile(
    r"(\d+)\s*(?:sku|skus|product|products|producto|productos|item|items)", re.IGNORECASE
)

DEFAULT_LEVER = {
    "price_change": -10.0,
    "promotion": 2.0,
    "service_level": 0.98,
    "assortment": 50,
}

# UI hints for the scenario builder -- min/max/step are the sane, documented
# ranges each chain module itself expects (see each module's own docstring
# for why): price_change mirrors EATP-020's own +/-20% sweep, service_level
# is validated in service_level.run (0.5, 0.999), the rest are practical
# operating ranges with no hard upstream limit.
LEVER_SPECS: dict[str, dict] = {
    "price_change": {
        "label_en": "Price change",
        "label_es": "Cambio de precio",
        "min": -20,
        "max": 20,
        "step": 1,
        "unit": "pct",
        "default": DEFAULT_LEVER["price_change"],
    },
    "promotion": {
        "label_en": "Campaign length (weeks)",
        "label_es": "Duración de campaña (semanas)",
        "min": 1,
        "max": 12,
        "step": 1,
        "unit": "weeks",
        "default": DEFAULT_LEVER["promotion"],
    },
    "service_level": {
        "label_en": "Target service level",
        "label_es": "Objetivo de nivel de servicio",
        "min": 0.80,
        "max": 0.995,
        "step": 0.01,
        "unit": "pct",
        "default": DEFAULT_LEVER["service_level"],
    },
    "assortment": {
        "label_en": "SKUs to discontinue",
        "label_es": "SKUs a descatalogar",
        "min": 10,
        "max": 1000,
        "step": 10,
        "unit": "count",
        "default": DEFAULT_LEVER["assortment"],
    },
}

SCENARIO_TYPE_LABELS = {
    "price_change": {"en": "Price change", "es": "Cambio de precio"},
    "promotion": {"en": "Promotion", "es": "Promoción"},
    "service_level": {"en": "Service level target", "es": "Objetivo de nivel de servicio"},
    "assortment": {"en": "Assortment change", "es": "Cambio de surtido"},
}


_ES_STOPWORDS = {
    "el",
    "la",
    "los",
    "las",
    "de",
    "del",
    "en",
    "por",
    "para",
    "que",
    "si",
    "qué",
    "cuál",
    "cuánto",
    "quiero",
    "podemos",
    "deberíamos",
    "nuestra",
    "nuestro",
}
_EN_STOPWORDS = {
    "the",
    "of",
    "in",
    "for",
    "what",
    "if",
    "we",
    "should",
    "would",
    "our",
    "can",
}


def detect_language(text: str) -> str:
    """Spanish/English detection via a closed-vocabulary stopword vote --
    same technique as EATP-022's parser/language.py, ties default to "en"."""
    tokens = {t.strip(".,?¿!¡").lower() for t in text.split()}
    es_hits = len(tokens & _ES_STOPWORDS)
    en_hits = len(tokens & _EN_STOPWORDS)
    has_es_accent = any(ch in text for ch in "áéíóúñ¿¡")
    if es_hits > en_hits or (es_hits == en_hits and has_es_accent):
        return "es"
    return "en"


@dataclass(frozen=True)
class Catalog:
    categories_by_type: dict[str, list[str]]

    def is_valid(self, scenario_type: str, category: str) -> bool:
        return category in self.categories_by_type.get(scenario_type, [])


def build_catalog(con) -> Catalog:
    return Catalog(
        categories_by_type={
            "price_change": data.list_price_change_categories(con),
            "promotion": data.list_promotion_categories(con),
            "service_level": data.list_inventory_categories(con),
            "assortment": [*data.list_inventory_categories(con), "Fresh Food"],
        }
    )


def match_category(text: str) -> str | None:
    lowered = text.lower()
    for phrase in _CATEGORY_PHRASES:
        if phrase in lowered:
            return CATEGORY_VALUES[phrase]
    return None


def match_scenario_type(text: str) -> str | None:
    lowered = text.lower()
    scores = {
        stype: sum(1 for kw in keywords if kw in lowered)
        for stype, keywords in SCENARIO_TYPE_KEYWORDS.items()
    }
    best_type, best_score = max(scores.items(), key=lambda kv: kv[1])
    if best_score == 0:
        return None
    # A tie between two scenario types is a genuine ambiguity, not a pick.
    ties = [t for t, s in scores.items() if s == best_score]
    return best_type if len(ties) == 1 else None


def match_lever_value(text: str, scenario_type: str) -> tuple[float | None, bool]:
    """(value, was_explicit) -- was_explicit is False when no number was
    found and the caller should fall back to `DEFAULT_LEVER`."""
    lowered = text.lower()
    if scenario_type == "price_change":
        m = _PERCENT_RE.search(text)
        if m:
            value = float(m.group(1))
            if not m.group(1).startswith(("+", "-")) and any(w in lowered for w in _DECREASE_WORDS):
                value = -abs(value)
            elif not m.group(1).startswith(("+", "-")) and any(
                w in lowered for w in _INCREASE_WORDS
            ):
                value = abs(value)
            return value, True
        return None, False
    if scenario_type == "promotion":
        m = _WEEKS_RE.search(text)
        return (float(m.group(1)), True) if m else (None, False)
    if scenario_type == "service_level":
        m = _PERCENT_RE.search(text)
        return (abs(float(m.group(1))) / 100.0, True) if m else (None, False)
    if scenario_type == "assortment":
        m = _COUNT_RE.search(text)
        return (float(m.group(1)), True) if m else (None, False)
    return None, False
