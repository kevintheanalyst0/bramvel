import hashlib

import numpy as np

from bramvel_platform.source_systems.seeds import rng_for, seed_for


def test_seed_for_matches_documented_mechanism():
    master_seed = 20250101
    expected_digest = hashlib.sha256(f"{master_seed}:product".encode()).digest()
    expected = int.from_bytes(expected_digest[:8], "big")
    assert seed_for("product", master_seed) == expected


def test_seed_for_is_deterministic():
    assert seed_for("customer") == seed_for("customer")


def test_seed_for_differs_by_entity():
    assert seed_for("customer") != seed_for("product")


def test_seed_for_differs_by_master_seed():
    assert seed_for("customer", 1) != seed_for("customer", 2)


def test_rng_for_is_reproducible():
    a = rng_for("sales_transaction").normal(size=5)
    b = rng_for("sales_transaction").normal(size=5)
    assert np.array_equal(a, b)
