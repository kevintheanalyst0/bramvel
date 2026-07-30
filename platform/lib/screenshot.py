"""Headless-browser screenshot capture for Phase 4 visual verification
(docs/governance/methodology.md's "Visual verification" step).

Usage, from a project's own code:

    import sys
    sys.path.insert(0, "<repo_root>/platform/lib")  # or a relative equivalent
    from screenshot import capture

    capture("http://localhost:8010", "projects/EATP-0XX/docs/screenshots/app.png")
    capture("projects/EATP-0XX/app/static/index.html", "out.png")  # a local file works too

Or as a script:

    uv run python platform/lib/screenshot.py <url_or_path> <out_path> [wait_ms]

(There is no `platform/__init__.py` — this directory is a plain asset folder,
not an importable package, and `platform` is also a Python stdlib module
name, so `import platform.lib.screenshot` is never the right way to reach
this file.)

Requires Playwright + a Chromium build:

    uv add playwright
    uv run playwright install chromium

`playwright install chromium --with-deps` additionally installs the OS
packages Chromium needs via apt, which requires root. Where that isn't
available, extract the missing packages without installing them and point
`LD_LIBRARY_PATH` at the result instead — this module looks for that
directory automatically (see `_ensure_library_path`):

    apt-get download libnspr4 libnss3 libasound2t64
    for f in *.deb; do dpkg-deb -x "$f" ~/.local/lib/playwright-deps; done
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

_FALLBACK_LIB_DIR = (
    Path.home() / ".local" / "lib" / "playwright-deps" / "usr" / "lib" / "x86_64-linux-gnu"
)


def _ensure_library_path() -> None:
    """Best-effort fallback for sandboxes without root: if Chromium's usual
    OS dependencies (libnspr4, libnss3, libasound2, ...) were extracted
    locally instead of installed system-wide (see module docstring), make
    sure the dynamic linker can find them. A no-op everywhere else.
    """
    if not _FALLBACK_LIB_DIR.is_dir():
        return
    current = os.environ.get("LD_LIBRARY_PATH", "")
    if str(_FALLBACK_LIB_DIR) not in current.split(":"):
        os.environ["LD_LIBRARY_PATH"] = (
            f"{_FALLBACK_LIB_DIR}:{current}" if current else str(_FALLBACK_LIB_DIR)
        )


def capture(url_or_path: str, out_path: str, wait_ms: int = 800) -> str:
    """Render `url_or_path` in headless Chromium and save a full-page PNG to
    `out_path`. `url_or_path` may be an http(s) URL or a local filesystem
    path to a static `.html` file (converted to a `file://` URL). Waits
    `wait_ms` after load for any client-side rendering (fetch calls, a
    JS-built DOM) to settle before capturing. Returns `out_path`.
    """
    _ensure_library_path()

    url = url_or_path if "://" in url_or_path else Path(url_or_path).resolve().as_uri()

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto(url, wait_until="networkidle")
            page.wait_for_timeout(wait_ms)
            page.screenshot(path=str(out), full_page=True)
        finally:
            browser.close()

    return str(out)


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        raise SystemExit("Usage: python screenshot.py <url_or_path> <out_path> [wait_ms]")
    target, destination = sys.argv[1], sys.argv[2]
    wait = int(sys.argv[3]) if len(sys.argv) == 4 else 800
    print(capture(target, destination, wait))
