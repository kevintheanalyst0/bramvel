from eatp003.catalog_parser import parse_catalog
from eatp003.store import build_store

from bramvel_platform.semantic.engine.registry import load_registry


def test_store_has_exactly_one_entry_per_catalog_row():
    """The acceptance criterion "every metric in the markdown appears in the
    catalog with owner and status" as a coverage property: the store is
    registry-driven (registry is the implementation source, ADR-008), so this
    ties it back to the markdown via the row count both projects already
    agree is 70.
    """
    store = build_store()
    assert len(store.entries) == len(parse_catalog()) == len(load_registry())


def test_every_entry_has_owner_and_status():
    store = build_store()
    for entry in store.entries:
        assert entry.owner
        assert entry.status in ("available", "blocked")
        assert entry.certification_status in ("certified", "blocked")


def test_search_by_free_text():
    # `matches()` searches formula/notes too, not just the display name — a
    # search for "margin" should also surface a metric whose formula uses
    # Gross Margin % as a factor, not just metrics named "... Margin %".
    store = build_store()
    results = store.search(query="margin")
    assert {r.name for r in results} >= {"gross_margin_pct", "gross_margin_pct_finance"}


def test_search_by_domain():
    store = build_store()
    results = store.search(domain="hr")
    assert len(results) == 8
    assert all(r.domain == "hr" for r in results)


def test_search_by_owner():
    store = build_store()
    results = store.search(owner="Finance")
    assert results
    assert all(r.owner == "Finance" for r in results)


def test_search_by_certification_status():
    store = build_store()
    blocked = store.search(certification_status="blocked")
    assert len(blocked) == 13  # matches EATP-002's own count of blocked metrics
    assert all(r.certification_status == "blocked" for r in blocked)


def test_combined_filters():
    store = build_store()
    results = store.search(query="rate", domain="inventory")
    names = {r.display_name for r in results}
    assert names == {"Stockout Rate %", "In-Stock Rate %"}


def test_get_unknown_metric_returns_none():
    store = build_store()
    assert store.get("does_not_exist") is None


def test_get_known_metric():
    store = build_store()
    entry = store.get("gross_margin_pct")
    assert entry is not None
    assert entry.display_name == "Gross Margin %"
    assert entry.lineage.kind == "sql"
