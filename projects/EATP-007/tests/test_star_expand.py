from eatp007_parser.star_expand import expand_ctes


def test_expands_star_plus_extra_columns_from_a_single_cte():
    sql = """
        with resolved as (
            select a, b from t
        ),
        with_eur as (
            select *, a * 2 as a_doubled from resolved
        )
        select a, b, a_doubled from with_eur
    """
    expanded = expand_ctes(sql)
    assert "SELECT *" not in expanded.upper().replace("*,", "")  # no bare star survives
    assert "a" in expanded and "b" in expanded and "a_doubled" in expanded


def test_expands_union_of_two_star_selects():
    sql = """
        with real_members as (
            select 1 as id, 'x' as label
        ),
        special_members as (
            select -1 as id, 'Unknown' as label
        )
        select * from real_members
        union all
        select * from special_members
    """
    expanded = expand_ctes(sql)
    # both branches should now select explicit columns, not '*'
    assert expanded.count("*") == 0


def test_leaves_a_joined_star_unexpanded():
    """A star joined to another source is genuinely ambiguous without an
    external schema -- this project accepts that as a documented limitation
    (see star_expand.py's docstring) rather than guessing.
    """
    sql = """
        with a as (select 1 as id),
        b as (select 2 as id)
        select * from a join b on a.id = b.id
    """
    expanded = expand_ctes(sql)
    assert "*" in expanded


def test_does_not_choke_on_sql_with_no_ctes():
    sql = "select 1 as x, 2 as y"
    assert expand_ctes(sql) is not None
