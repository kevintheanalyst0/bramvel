"""Makes `eatp003` importable without installing this project as a package.

`EATP-003` is not a valid Python identifier (the hyphen), so this project's
code cannot hang off a dotted `projects.EATP-003...` path the way
`bramvel_platform` does. Only `src/` is put on `sys.path`, and the inner
package is named `eatp003` — globally unique — so no other EATP project's
test run can collide with it even though the whole `projects/` tree is
collected in one pytest session (see root `pyproject.toml`'s `testpaths`).

`app/main.py` is deliberately NOT added to `sys.path` here: its package is
named plain `app`, and every future EATP project's own FastAPI app will want
that same name (the methodology's mandatory structure calls it `app/`, not a
uniquely-named subpackage) — inserting it globally would let two projects'
test sessions collide on the same module name. `tests/test_app.py` loads it
by file path instead (`importlib.util.spec_from_file_location`), which
never touches `sys.path`.
"""

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))
