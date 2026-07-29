"""Deterministic per-entity seed derivation.

Python's built-in `hash()` is randomised per process for strings and cannot be
used here. See docs/engineering/synthetic-data.md.
"""

import hashlib

import numpy as np

from bramvel_platform.lib import parameters


def seed_for(entity_name: str, master_seed: int = parameters.MASTER_SEED) -> int:
    digest = hashlib.sha256(f"{master_seed}:{entity_name}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


def rng_for(entity_name: str, master_seed: int = parameters.MASTER_SEED) -> np.random.Generator:
    return np.random.default_rng(seed_for(entity_name, master_seed))
