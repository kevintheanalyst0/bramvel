from eatp003.governance import (
    BLOCKED,
    CERTIFIED,
    DOMAIN_OWNERS,
    GovernanceRecord,
    bootstrap,
    load_governance,
    save_governance,
)

from bramvel_platform.semantic.engine.registry import load_registry


def test_bootstrap_covers_every_registry_metric():
    registry = load_registry()
    records = bootstrap(registry, existing={}, as_of="2026-07-29")
    assert set(records) == set(registry)


def test_every_owner_is_an_approved_business_unit():
    registry = load_registry()
    records = bootstrap(registry, existing={}, as_of="2026-07-29")
    approved = set(DOMAIN_OWNERS.values())
    for record in records.values():
        assert record.owner in approved


def test_certification_mirrors_registry_availability():
    registry = load_registry()
    records = bootstrap(registry, existing={}, as_of="2026-07-29")
    for name, metric in registry.items():
        expected = CERTIFIED if metric.is_available else BLOCKED
        assert records[name].certification_status == expected


def test_bootstrap_is_idempotent_and_preserves_existing_history():
    registry = load_registry()
    first = bootstrap(registry, existing={}, as_of="2026-07-29")

    hand_edited = dict(first)
    some_name = next(iter(hand_edited))
    hand_edited[some_name] = GovernanceRecord(
        owner="Commercial",
        certification_status="certified",
        review_date="2026-08-15",
        change_history=(*hand_edited[some_name].change_history,),
    )

    second = bootstrap(registry, existing=hand_edited, as_of="2026-09-01")
    assert second[some_name].review_date == "2026-08-15"  # untouched, not re-defaulted
    assert len(second) == len(registry)


def test_committed_governance_file_has_a_record_for_every_metric():
    """The file EATP-003 actually ships (data/governance.yaml) — not just what
    bootstrap() can produce in memory.
    """
    registry = load_registry()
    records = load_governance()
    assert set(records) == set(registry)
    for record in records.values():
        assert record.owner
        assert record.certification_status in (CERTIFIED, BLOCKED)
        assert record.review_date
        assert record.change_history


def test_save_and_load_roundtrip(tmp_path):
    registry = load_registry()
    records = bootstrap(registry, existing={}, as_of="2026-07-29")
    path = tmp_path / "governance.yaml"
    save_governance(records, path)
    reloaded = load_governance(path)
    assert reloaded == records
