from bramvel_platform.lib.allocation import largest_remainder


def test_sums_to_total():
    shares = [10.4, 20.3, 5.1, 14.2]
    result = largest_remainder(shares, 50)
    assert sum(result) == 50


def test_exact_shares_round_trivially():
    assert largest_remainder([2.0, 3.0, 5.0], 10) == [2, 3, 5]


def test_gives_extra_units_to_largest_remainders_first():
    # fractional parts: 0.9, 0.9, 0.2 -> floors 2+2+1=5, 2 short of 7.
    # The two largest remainders (indices 0, 1) each get one more.
    result = largest_remainder([2.9, 2.9, 1.2], 7)
    assert result == [3, 3, 1]
