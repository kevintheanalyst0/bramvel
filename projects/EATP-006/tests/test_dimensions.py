import duckdb
import pytest
from eatp006_scorecard import dimensions as dims
from eatp006_scorecard.tables import TableConfig


@pytest.fixture
def con():
    c = duckdb.connect(":memory:")
    c.sql("create schema core")
    yield c
    c.close()


def test_completeness_counts_nulls_across_required_columns(con):
    con.sql("""
        create table core.t as select * from (values
            (1, 'a', 10), (2, NULL, 20), (3, 'c', NULL), (4, 'd', 40)
        ) as t(id, name, amount)
    """)
    cfg = TableConfig(
        name="t", kind="fact", surrogate_key="id", required_not_null=("id", "name", "amount")
    )
    # 12 cells checked, 2 null -> 100 * (1 - 2/12)
    assert dims.completeness(con, "core", cfg, None) == pytest.approx(100 * (1 - 2 / 12))


def test_completeness_is_100_with_no_required_columns(con):
    con.sql("create table core.t as select 1 as id")
    cfg = TableConfig(name="t", kind="fact", surrogate_key="id")
    assert dims.completeness(con, "core", cfg, None) == 100.0


def test_uniqueness_penalises_duplicate_surrogate_keys(con):
    con.sql("""
        create table core.t as select * from (values (1), (1), (2), (3)) as t(id)
    """)
    cfg = TableConfig(name="t", kind="fact", surrogate_key="id")
    # 4 rows, 3 distinct -> 100 * 3/4
    assert dims.uniqueness(con, "core", cfg, None) == pytest.approx(75.0)


def test_uniqueness_flags_a_natural_key_with_two_current_rows(con):
    con.sql("""
        create table core.t as select * from (values
            (1, 'A', true), (2, 'A', true), (3, 'B', true)
        ) as t(surrogate_key, natural_key, is_current)
    """)
    cfg = TableConfig(
        name="t",
        kind="dimension",
        scd_type=2,
        surrogate_key="surrogate_key",
        natural_key="natural_key",
    )
    # surrogate uniqueness is perfect (100); natural key 'A' has 2 current rows
    # out of 2 distinct natural keys -> natural_key_score = 100*(1 - 1/2) = 50
    assert dims.uniqueness(con, "core", cfg, None) == pytest.approx((100 + 50) / 2)


def test_validity_enum_and_range_checks(con):
    con.sql("""
        create table core.t as select * from (values
            (1, 'open', 5), (2, 'bogus', 5), (3, 'open', -1)
        ) as t(id, status, qty)
    """)
    cfg = TableConfig(
        name="t",
        kind="fact",
        surrogate_key="id",
        enum_checks={"status": ("open", "closed")},
        range_checks={"qty": (0, None)},
    )
    # 3 rows x 2 checks = 6 checks, 2 fail (row 2 status, row 3 qty)
    assert dims.validity(con, "core", cfg, None) == pytest.approx(100 * (1 - 2 / 6))


def test_validity_is_none_with_no_checks_declared(con):
    con.sql("create table core.t as select 1 as id")
    cfg = TableConfig(name="t", kind="fact", surrogate_key="id")
    assert dims.validity(con, "core", cfg, None) is None


def test_validity_nulls_pass_silently():
    con = duckdb.connect(":memory:")
    con.sql("create schema core")
    con.sql("create table core.t as select * from (values (1, NULL)) as t(id, status)")
    cfg = TableConfig(name="t", kind="fact", surrogate_key="id", enum_checks={"status": ("open",)})
    assert dims.validity(con, "core", cfg, None) == 100.0


def test_referential_integrity_only_minus_one_counts_as_failure(con):
    con.sql("""
        create table core.t as select * from (values (5), (-1), (-2), (7)) as t(fk)
    """)
    cfg = TableConfig(name="t", kind="fact", surrogate_key="fk", fk_checks={"fk": "dim_x"})
    # -2 (Not Applicable) is a legitimate value, only -1 (Unknown) fails
    assert dims.referential_integrity(con, "core", cfg, None) == pytest.approx(75.0)


def test_referential_integrity_breakdown_only_lists_failing_columns(con):
    con.sql("""
        create table core.t as select * from (values (5, -2), (-1, -2), (7, -2)) as t(a, b)
    """)
    cfg = TableConfig(
        name="t", kind="fact", surrogate_key="a", fk_checks={"a": "dim_x", "b": "dim_y"}
    )
    breakdown = dims.referential_integrity_breakdown(con, "core", cfg)
    assert breakdown == pytest.approx({"a": 100 / 3})


def test_timeliness_score_within_warn_window_is_perfect():
    assert dims.timeliness_score(10.0, warn_hours=26.0) == 100.0
    assert dims.timeliness_score(26.0, warn_hours=26.0) == 100.0


def test_timeliness_score_decays_past_the_warn_window():
    assert dims.timeliness_score(39.0, warn_hours=26.0) == pytest.approx(50.0)
    assert dims.timeliness_score(1000.0, warn_hours=26.0) == 0.0
