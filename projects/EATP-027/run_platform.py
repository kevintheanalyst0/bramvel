#!/usr/bin/env python3
"""Single-command launcher for the whole 27-project platform: rebuilds the
portal's own registry from `roadmap/ROADMAP.md`, starts EATP-027's portal
plus every other project's own `uvicorn` process on its documented port,
opens the default browser once the portal is up, and terminates every
child cleanly on Ctrl+C.

Local/dev-only, by design -- this is not what a future static export (see
this project's README and `docs/adr/ADR-017-platform-portal-layered-
navigation.md`) would run. Netlify serves static files, not 23 live
processes; this script is how you see the whole platform running on this
machine, today.

    uv run python projects/EATP-027/run_platform.py
"""

from __future__ import annotations

import json
import signal
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
REPO_ROOT = PROJECT_DIR.parents[1]
LOG_DIR = PROJECT_DIR / "outputs" / "server_logs"

sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(PROJECT_DIR))

from src import build_portfolio_data  # noqa: E402

PORTAL_URL = "http://localhost:8000/"
STARTUP_WAIT_SECONDS = 2.5


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def start_uvicorn(app_dir: Path, port: int, log_path: Path) -> subprocess.Popen:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_file = log_path.open("w")
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--app-dir",
            str(app_dir),
            "--port",
            str(port),
        ],
        cwd=REPO_ROOT,
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )


def _raise_keyboard_interrupt(signum, frame):
    raise KeyboardInterrupt


def main() -> None:
    # SIGTERM (a closed terminal, a process manager, `kill` without -9) has
    # no default Python handler that runs `finally` blocks -- without this,
    # every child server would be orphaned instead of cleanly stopped.
    signal.signal(signal.SIGTERM, _raise_keyboard_interrupt)

    log("Rebuilding data/portfolio.json from roadmap/ROADMAP.md...")
    build_portfolio_data.main()
    data = json.loads(build_portfolio_data.OUTPUT_PATH.read_text())

    servers: list[tuple[str, subprocess.Popen]] = []

    log("Starting the portal (EATP-027) on :8000...")
    servers.append(("EATP-027", start_uvicorn(PROJECT_DIR, 8000, LOG_DIR / "EATP-027.log")))

    for project in data["projects"]:
        if not project["has_app"] or project["id"] == "EATP-027":
            continue
        app_dir = REPO_ROOT / "projects" / project["id"]
        log(f"Starting {project['id']} ({project['name']}) on :{project['port']}...")
        servers.append(
            (
                project["id"],
                start_uvicorn(app_dir, project["port"], LOG_DIR / f"{project['id']}.log"),
            )
        )

    log(f"{len(servers)} servers starting -- logs in {LOG_DIR}/")
    time.sleep(STARTUP_WAIT_SECONDS)
    log(f"Opening {PORTAL_URL} ...")
    webbrowser.open(PORTAL_URL)
    log("Platform running. Press Ctrl+C to stop every server.")

    already_warned: set[str] = set()
    try:
        while True:
            time.sleep(1)
            for project_id, proc in servers:
                if proc.poll() is not None and project_id not in already_warned:
                    already_warned.add(project_id)
                    log(
                        f"WARNING: {project_id} exited early (code {proc.returncode}) -- "
                        f"see {LOG_DIR / f'{project_id}.log'}"
                    )
    except KeyboardInterrupt:
        pass
    finally:
        log("Stopping every server...")
        for _, proc in servers:
            proc.terminate()
        for project_id, proc in servers:
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                log(f"{project_id} did not stop in time -- killing it.")
                proc.kill()
        log("Stopped.")


if __name__ == "__main__":
    main()
