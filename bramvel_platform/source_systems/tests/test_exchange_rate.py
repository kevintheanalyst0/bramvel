from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import exchange_rate
from bramvel_platform.source_systems.seeds import rng_for


def test_one_snapshot_per_month_of_history():
    snapshots = exchange_rate.generate(rng_for("exchange_rate"))
    assert len(snapshots) == 60  # 5 years * 12 months


def test_eur_always_rate_one():
    snapshots = exchange_rate.generate(rng_for("exchange_rate"))
    for df in snapshots.values():
        eur_row = df.filter(df["currency_code"] == "EUR").row(0, named=True)
        assert eur_row["rate_to_eur"] == 1.0


def test_every_snapshot_covers_every_currency():
    snapshots = exchange_rate.generate(rng_for("exchange_rate"))
    expected = {c.currency for c in parameters.COUNTRIES}
    for df in snapshots.values():
        assert set(df["currency_code"]) == expected


def test_deterministic_across_runs():
    a = exchange_rate.generate(rng_for("exchange_rate"))
    b = exchange_rate.generate(rng_for("exchange_rate"))
    first_month = parameters.HISTORY_START.replace(day=1)
    assert a[first_month].equals(b[first_month])
