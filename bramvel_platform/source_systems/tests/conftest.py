"""Session-scoped fixtures for the expensive master entities.

Generating product/employee/customer takes real time (tens of seconds
each). Before this file existed, every test module regenerated them
independently, pushing the full suite past 8 minutes. Session scope means
each is generated exactly once per test run and reused everywhere.
"""

import pytest

from bramvel_platform.lib import parameters
from bramvel_platform.source_systems.entities import (
    customer,
    department,
    employee,
    exchange_rate,
    product,
    store,
    supplier,
    warehouse,
)
from bramvel_platform.source_systems.seeds import rng_for

TEST_PROFILE = parameters.get_scale_profile("test")


@pytest.fixture(scope="session")
def store_df():
    return store.generate(rng_for("store"))


@pytest.fixture(scope="session")
def warehouse_df():
    return warehouse.generate()


@pytest.fixture(scope="session")
def department_df(warehouse_df):
    return department.generate(warehouse_df)


@pytest.fixture(scope="session")
def supplier_df():
    return supplier.generate(rng_for("supplier"))


@pytest.fixture(scope="session")
def product_generated():
    return product.generate(rng_for("product"))


@pytest.fixture(scope="session")
def product_snapshots(product_generated):
    return product_generated[0]


@pytest.fixture(scope="session")
def product_conflicts(product_generated):
    return product_generated[1]


@pytest.fixture(scope="session")
def opening_product_df(product_snapshots):
    return product_snapshots[parameters.HISTORY_START]


@pytest.fixture(scope="session")
def employee_snapshots(department_df, store_df):
    return employee.generate(rng_for("employee"), department_df, store_df)


@pytest.fixture(scope="session")
def customer_generated():
    return customer.generate(rng_for("customer"), TEST_PROFILE.customers)


@pytest.fixture(scope="session")
def customer_snapshots(customer_generated):
    return customer_generated[0]


@pytest.fixture(scope="session")
def customer_conflicts(customer_generated):
    return customer_generated[1]


@pytest.fixture(scope="session")
def exchange_rate_snapshots():
    return exchange_rate.generate(rng_for("exchange_rate"))
