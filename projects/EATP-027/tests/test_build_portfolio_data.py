"""Unit tests for src/build_portfolio_data.py -- pure file parsing against
the real roadmap/ROADMAP.md and roadmap/charters/, no warehouse needed."""

from __future__ import annotations

import pytest
from eatp027_src import build_portfolio_data as bpd

needs_roadmap = pytest.mark.skipif(
    not bpd.ROADMAP_PATH.exists(), reason="roadmap/ is not part of the repository"
)


@needs_roadmap
def test_parse_roadmap_projects_finds_all_27():
    rows = bpd.parse_roadmap_projects()
    ids = {r["id"] for r in rows}
    assert len(rows) == 27
    assert "EATP-001" in ids
    assert "EATP-026" in ids
    assert "EATP-027" in ids
    assert "EATP-000" not in ids  # prerequisite row, not one of the 27


@needs_roadmap
def test_parse_roadmap_projects_every_category_is_one_of_the_four():
    rows = bpd.parse_roadmap_projects()
    categories = {r["category"] for r in rows}
    assert categories == set(bpd.CATEGORY_ORDER)


@needs_roadmap
def test_parse_objective_reads_a_real_charter():
    text = bpd.parse_objective("EATP-018")
    assert "segment" in text.lower()
    assert "\n" not in text


def test_port_for_matches_project_id_convention():
    assert bpd.port_for("EATP-008") == 8008
    assert bpd.port_for("EATP-026") == 8026


def test_port_for_portal_is_8000_not_8027():
    assert bpd.port_for("EATP-027") == 8000


def test_port_for_no_app_projects_is_none():
    assert bpd.port_for("EATP-001") is None
    assert bpd.port_for("EATP-002") is None
    assert bpd.port_for("EATP-005") is None


def test_category_slug():
    assert bpd.category_slug("Enterprise Data Platform") == "enterprise-data-platform"
    assert bpd.category_slug("Artificial Intelligence") == "artificial-intelligence"


@needs_roadmap
def test_build_groups_cover_every_project_exactly_once():
    data = bpd.build()
    assert len(data["projects"]) == 27
    grouped_ids = [pid for g in data["groups"] for pid in g["projects"]]
    assert sorted(grouped_ids) == sorted(p["id"] for p in data["projects"])
    assert len(grouped_ids) == len(set(grouped_ids))


@needs_roadmap
def test_build_platform_stats_are_real_business_figures():
    data = bpd.build()
    stats = data["platform_stats"]
    assert stats["stores"] == 412
    assert stats["active_skus"] == 68_000
    assert stats["total_projects"] == 27


@needs_roadmap
def test_build_no_app_projects_have_null_port_and_flag():
    data = bpd.build()
    by_id = {p["id"]: p for p in data["projects"]}
    for pid in bpd.NO_APP_PROJECTS:
        assert by_id[pid]["port"] is None
        assert by_id[pid]["has_app"] is False
