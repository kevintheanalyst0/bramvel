"""Present so pytest's default import mode gives this project's test modules
a unique dotted name (`tests.test_app`, `tests.test_store`, ...) instead of
their bare basename. Without it, `test_app.py`/`test_store.py` collide with
the identically-named files in `projects/EATP-003/tests/` the moment both
are collected in the same pytest session (root `pyproject.toml`'s
`testpaths` includes all of `projects/`).
"""
