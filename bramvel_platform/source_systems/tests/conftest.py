"""Session-scoped fixtures for the expensive master entities.

Generating product/employee/customer takes real time (tens of seconds
each). Before this file existed, every test module regenerated them
independently, pushing the full suite past 8 minutes. Session scope means
each is generated exactly once per test run and reused everywhere.

Every fixture below reads from the single `pipeline_context` build rather
than calling its entity's `generate()` a second time -- both paths use the
same default-seeded `rng_for(name)` (parameters.MASTER_SEED = 20250101,
the same value `pipeline_context` passes explicitly), so the two were
always byte-identical, just computed twice. Running a full independent
`generate.run_stage_1..12` pipeline *and* a second, separate copy of every
base entity for the other test modules pushed peak RSS over 8GB on this
16GB-class machine and nearly caused a second OOM -- found while adding
test_calibration.py, which made the always-latent duplication large enough
to actually hit the wall.
"""

import polars as pl
import pytest

from bramvel_platform.lib import io, parameters
from bramvel_platform.source_systems import generate

TEST_PROFILE = parameters.get_scale_profile("test")


@pytest.fixture(scope="session")
def raw_root(tmp_path_factory):
    root = tmp_path_factory.mktemp("raw")
    patcher = pytest.MonkeyPatch()
    patcher.setattr(io, "RAW_DATA_ROOT", root)
    yield root
    patcher.undo()


@pytest.fixture(scope="session")
def pipeline_context(raw_root):
    """Runs stage 1-12 exactly once per test session -- the single source of
    generated data every other fixture in this file, and every test module
    that needs the full pipeline (test_generate.py, test_calibration.py),
    reads from."""
    context = generate.run_stage_1(master_seed=20250101)
    context = generate.run_stage_2(master_seed=20250101, context=context)
    context = generate.run_stage_3(20250101, context)
    context = generate.run_stage_4(
        20250101, profile_customers=TEST_PROFILE.customers, context=context
    )
    context = generate.run_stage_5(20250101, profile_factor=TEST_PROFILE.factor, context=context)
    context = generate.run_stage_6(20250101, profile_factor=TEST_PROFILE.factor, context=context)
    context = generate.run_stage_7(20250101, profile_factor=TEST_PROFILE.factor, context=context)
    generate.run_stage_8(20250101, context)
    generate.run_stage_9(20250101, context)
    generate.run_stage_10(20250101, context)
    generate.run_stage_11(20250101, TEST_PROFILE.factor, context)
    generate.run_stage_12(20250101, context)
    return context


@pytest.fixture(scope="session")
def store_df(pipeline_context):
    return pipeline_context["store"]


@pytest.fixture(scope="session")
def warehouse_df(pipeline_context):
    return pipeline_context["warehouse"]


@pytest.fixture(scope="session")
def department_df(pipeline_context):
    return pipeline_context["department"]


@pytest.fixture(scope="session")
def supplier_df(pipeline_context):
    return pipeline_context["supplier"]


@pytest.fixture(scope="session")
def product_snapshots(pipeline_context):
    return pipeline_context["product_snapshots"]


@pytest.fixture(scope="session")
def product_conflicts(raw_root, pipeline_context):
    # Not retained in `context` -- stage 2 writes it straight to the
    # ground-truth Parquet file instead, so read it back from there.
    return pl.read_parquet(raw_root / "_ground_truth" / "product_attribute_conflicts.parquet")


@pytest.fixture(scope="session")
def product_generated(product_snapshots, product_conflicts):
    return product_snapshots, product_conflicts


@pytest.fixture(scope="session")
def opening_product_df(product_snapshots):
    return product_snapshots[parameters.HISTORY_START]


@pytest.fixture(scope="session")
def inventory_position_df(pipeline_context):
    return pipeline_context["inventory_position"]


@pytest.fixture(scope="session")
def employee_snapshots(pipeline_context):
    return pipeline_context["employee_snapshots"]


@pytest.fixture(scope="session")
def customer_snapshots(pipeline_context):
    return pipeline_context["customer_snapshots"]


@pytest.fixture(scope="session")
def customer_conflicts(raw_root, pipeline_context):
    # Not retained in `context` either -- same reasoning as product_conflicts.
    return pl.read_parquet(raw_root / "_ground_truth" / "customer_duplicate_pairs.parquet")


@pytest.fixture(scope="session")
def customer_generated(customer_snapshots, customer_conflicts):
    return customer_snapshots, customer_conflicts


@pytest.fixture(scope="session")
def exchange_rate_snapshots(pipeline_context):
    return pipeline_context["exchange_rate_snapshots"]
