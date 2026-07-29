"""CLI entry point for the source-system data generator.

Usage:
    uv run python -m bramvel_platform.source_systems.generate --profile dev --seed 20250101
"""

import argparse
from datetime import date

from bramvel_platform.lib import io, parameters
from bramvel_platform.source_systems import seeds
from bramvel_platform.source_systems.entities import currency, date_dim, exchange_rate, geography

_REFERENCE_SOURCE_SYSTEM = "reference"


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate Bramvel's synthetic source-system data.")
    parser.add_argument("--profile", choices=sorted(parameters.SCALE_PROFILES), default="dev")
    parser.add_argument("--seed", type=int, default=parameters.MASTER_SEED)
    return parser.parse_args(argv)


def _batch_id(master_seed: int, period: date) -> str:
    return f"gen-{master_seed}-{period.strftime('%Y%m')}"


def run_stage_1(master_seed: int) -> None:
    """geography, currency, exchange_rate, date — the static and reference layer."""
    snapshot_period = parameters.HISTORY_END

    for entity_name, df in (
        ("geography", geography.generate()),
        ("currency", currency.generate()),
        ("date", date_dim.generate()),
    ):
        io.write_parquet(
            df,
            entity=entity_name,
            period=snapshot_period,
            source_system=_REFERENCE_SOURCE_SYSTEM,
            batch_id=_batch_id(master_seed, snapshot_period),
        )

    rate_snapshots = exchange_rate.generate(seeds.rng_for("exchange_rate", master_seed))
    for period, month_df in rate_snapshots.items():
        io.write_parquet(
            month_df,
            entity="exchange_rate",
            period=period,
            source_system=_REFERENCE_SOURCE_SYSTEM,
            batch_id=_batch_id(master_seed, period),
        )


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    parameters.get_scale_profile(args.profile)  # validates now; scaled stages use it later
    run_stage_1(args.seed)


if __name__ == "__main__":
    main()
