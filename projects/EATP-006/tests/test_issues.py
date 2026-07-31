from eatp006_scorecard.issues import (
    KNOWN_FK_GAPS,
    _referential_integrity_explanation,
    collect_breaches,
)


def _table_result(
    domain="Sales", statuses=None, scores=None, breakdown=None, row_count_change_pct=None
):
    statuses = statuses or {"completeness": "pass"}
    scores = scores or {d: 100.0 for d in statuses}
    return {
        "domain": domain,
        "statuses": statuses,
        "scores": scores,
        "referential_integrity_breakdown": breakdown or {},
        "row_count_change_pct": row_count_change_pct,
    }


def test_fully_known_fk_gap_is_accepted():
    table = next(iter(KNOWN_FK_GAPS))[0]
    col = next(c for (t, c) in KNOWN_FK_GAPS if t == table)
    known, detail = _referential_integrity_explanation(table, {col: 12.3})
    assert known is not None
    assert detail == ""


def test_unexplained_column_keeps_the_breach_open_even_next_to_a_known_one():
    table = next(iter(KNOWN_FK_GAPS))[0]
    known_col = next(c for (t, c) in KNOWN_FK_GAPS if t == table)
    known, detail = _referential_integrity_explanation(
        table, {known_col: 12.3, "totally_new_fk": 4.0}
    )
    assert known is None
    assert "totally_new_fk" in detail
    assert "unexplained" in detail


def test_collect_breaches_skips_passing_dimensions():
    snapshot = {
        "tables": {"dim_x": _table_result(statuses={"completeness": "pass", "uniqueness": "pass"})}
    }
    assert collect_breaches(snapshot) == []


def test_collect_breaches_flags_row_count_swings_over_20_percent():
    snapshot = {
        "tables": {
            "fact_x": _table_result(statuses={"completeness": "pass"}, row_count_change_pct=35.0)
        }
    }
    breaches = collect_breaches(snapshot)
    assert len(breaches) == 1
    assert breaches[0]["dimension"] == "row_count_stability"
    assert breaches[0]["issue_status"] == "Open"


def test_collect_breaches_does_not_flag_row_count_swings_under_20_percent():
    snapshot = {
        "tables": {
            "fact_x": _table_result(statuses={"completeness": "pass"}, row_count_change_pct=5.0)
        }
    }
    assert collect_breaches(snapshot) == []


def test_open_issues_sort_before_accepted_of_the_same_severity():
    snapshot = {
        "tables": {
            "z_table": _table_result(
                domain="Sales",
                statuses={"validity": "fail"},
                scores={"validity": 10.0},
            ),
            "a_table": _table_result(
                domain="Sales",
                statuses={"validity": "fail"},
                scores={"validity": 10.0},
            ),
        }
    }
    breaches = collect_breaches(snapshot)
    assert [b["table"] for b in breaches] == ["a_table", "z_table"]
