"""Builds portfolio.json -- the single static registry every page of the
portal reads (master dashboard, the 4 group dashboards, and the port map
the launcher/frontend use to link out to each project's own interface) --
and that every OTHER project's own sidebar also reads to know its group
siblings (see platform/design/static/sidebar.js).

Deliberately static rather than queried live: this project's charter (see
"Notes") keeps the door open for a future static export of the portal onto
a static host (Kevin's Netlify-hosted portfolio) without committing to
building that export now -- a static, versioned JSON is exactly what such a
host would serve as-is, and it means this build step, not a live warehouse
query, is the single place project metadata is assembled. Same "pre-
authored, written during development" precedent as the AI projects' own
scenario libraries (ADR-016).

Output lives under platform/design/static/ -- not projects/EATP-027/data/ --
because that directory is the one physical location every project's own
FastAPI app already mounts at /design (docs/governance/design-system.md:
"No project defines its own colors, fonts, or chart styling", same rule
applied to shared data now). One file on disk, read by 24 different
servers on 24 different ports; nothing to keep in sync by hand.

Every field here is read straight from roadmap/ROADMAP.md and each
project's own charter -- never invented (hard rule 5).

    uv run python projects/EATP-027/src/build_portfolio_data.py
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = PROJECT_DIR.parents[1]
sys.path.insert(0, str(REPO_ROOT))

from bramvel_platform.lib import parameters  # noqa: E402

ROADMAP_PATH = REPO_ROOT / "roadmap" / "ROADMAP.md"
CHARTERS_DIR = REPO_ROOT / "roadmap" / "charters"
OUTPUT_PATH = REPO_ROOT / "platform" / "design" / "static" / "portfolio.json"

# Category order fixed by Kevin's own grouping (matches roadmap/ROADMAP.md's
# "Execution order" waves) -- this drives the master dashboard's section
# order and each category's slug for the group dashboard URLs.
CATEGORY_ORDER = (
    "Enterprise Data Platform",
    "Business Intelligence",
    "Advanced Analytics",
    "Artificial Intelligence",
)

# Projects with no interactive app (foundational data-layer projects --
# their "deliverable" is the warehouse/semantic layer/MDM pipeline itself,
# consumed by everything else, not a browsable UI). Confirmed by absence of
# an app/ directory, not guessed.
NO_APP_PROJECTS = {"EATP-001", "EATP-002", "EATP-005"}

# The portal's own port -- special-cased rather than following the EATP-0XX
# -> 800XX convention every other project uses, since this is the one
# memorable "front door" address (matches uvicorn's own default port).
PORTAL_ID = "EATP-027"
PORTAL_PORT = 8000

_ROADMAP_ROW_RE = re.compile(
    r"^\|\s*(EATP-\d+)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|$"
)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def parse_roadmap_projects() -> list[dict]:
    """Rows of the main `## Projects` table -- 5 columns (ID, Name,
    Category, Status, Depends on). Other tables in the file (Prerequisite,
    Recommended build order) have a different column count or don't start
    each row with the ID, so this regex naturally skips them."""
    rows = []
    for line in ROADMAP_PATH.read_text().splitlines():
        m = _ROADMAP_ROW_RE.match(line)
        if not m:
            continue
        project_id, name, category, status, depends_on = m.groups()
        if category not in CATEGORY_ORDER:
            continue  # guards against an incidental 5-column match elsewhere
        rows.append(
            {
                "id": project_id,
                "name": name,
                "category": category,
                "status": status,
                "depends_on": depends_on,
            }
        )
    return rows


def parse_objective(project_id: str) -> str:
    charter_path = CHARTERS_DIR / f"{project_id}.md"
    text = charter_path.read_text()
    match = re.search(r"## Objective\s*\n\n(.+?)\n\n##", text, re.DOTALL)
    if not match:
        raise ValueError(f"{charter_path} has no parseable ## Objective section")
    return " ".join(match.group(1).split())


def port_for(project_id: str) -> int | None:
    if project_id in NO_APP_PROJECTS:
        return None
    if project_id == PORTAL_ID:
        return PORTAL_PORT
    return 8000 + int(project_id.split("-")[1])


def category_slug(category: str) -> str:
    return category.lower().replace(" ", "-")


def build() -> dict:
    projects = []
    for row in parse_roadmap_projects():
        project_id = row["id"]
        projects.append(
            {
                **row,
                "objective": parse_objective(project_id),
                "port": port_for(project_id),
                "category_slug": category_slug(row["category"]),
                "has_app": project_id not in NO_APP_PROJECTS,
            }
        )

    groups = [
        {
            "category": category,
            "slug": category_slug(category),
            "projects": [p["id"] for p in projects if p["category"] == category],
        }
        for category in CATEGORY_ORDER
    ]

    platform_stats = {
        "total_projects": len(projects),
        "done_projects": sum(1 for p in projects if p["status"] == "Done"),
        "stores": parameters.TOTAL_STORES,
        "countries": len(parameters.COUNTRIES),
        "active_skus": parameters.ACTIVE_SKUS,
        "employees": parameters.EMPLOYEES,
        "net_revenue_eur": parameters.NET_REVENUE_EUR,
    }

    return {"projects": projects, "groups": groups, "platform_stats": platform_stats}


def main() -> None:
    data = build()
    OUTPUT_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    log(
        f"Wrote {len(data['projects'])} projects across {len(data['groups'])} groups to {OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
