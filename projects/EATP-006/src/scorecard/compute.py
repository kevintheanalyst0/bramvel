"""Compute the full scorecard: current score + 12-week trend for every core
and mdm table, against a DuckDB warehouse already built by `dbt build`
(EATP-001). Writes projects/EATP-006/outputs/scorecard_current.json and
appends to outputs/scorecard_history.json.

Trend: the warehouse holds 5 years of history (2021-01-01 to 2025-12-31, see
EATP-001's README) but was built once, not incrementally week by week. The
12-week trend is 12 real measurements over real data subsets — each fact
table filtered to its own date column <= that week's cutoff, each Type 2
dimension filtered to valid_from <= that week's cutoff (a cumulative
"everything loaded by this date" view, not a full point-in-time is_current
replay) — not 12 invented numbers. Consistency, accuracy and timeliness are
computed once against the full table/warehouse and held constant across the
trend: reconciliation totals and "hours since last load" don't have a
meaningful partial-history or backfilled reading. See this project's README
for the full reasoning.
"""

import datetime as dt
import json
from pathlib import Path

import duckdb

from . import dimensions as dims
from .tables import ALL_TABLES, TableConfig
from .thresholds import THRESHOLDS, TIMELINESS_WARN_HOURS

SCHEMA = "core"
TREND_WEEKS = 12
# .../bramvel/projects/EATP-006/src/scorecard/compute.py
#   parents[0]=scorecard [1]=src [2]=EATP-006 [3]=projects [4]=bramvel (repo root)
_PROJECT_DIR = Path(__file__).resolve().parents[2]
_REPO_ROOT = Path(__file__).resolve().parents[4]
OUTPUT_DIR = _PROJECT_DIR / "outputs"
WAREHOUSE_PATH = _REPO_ROOT / "bramvel_platform" / "warehouse" / "bramvel.duckdb"
MANIFEST_PATH = _REPO_ROOT / "bramvel_platform" / "transform" / "target" / "manifest.json"


def _manifest_generated_at() -> dt.datetime:
    meta = json.loads(MANIFEST_PATH.read_text())
    ts = meta["metadata"]["generated_at"]
    return dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))


def _trend_cutoffs(con: duckdb.DuckDBPyConnection) -> list[dt.date]:
    # dim_date is a full 2020-2029 calendar spine (docs/catalogs/conformed-
    # dimensions.md) independent of the source history window — the real
    # cutoff has to come from the latest date actually loaded into a fact.
    max_date_key = con.sql("select max(date_key) from core.fact_sales_line").fetchone()[0]
    max_date = dt.datetime.strptime(str(max_date_key), "%Y%m%d").date()
    return [max_date - dt.timedelta(days=7 * i) for i in range(TREND_WEEKS - 1, -1, -1)]


def _cutoff_for(cfg: TableConfig, week_ending: dt.date):
    if cfg.as_of_column is None:
        return None
    if cfg.as_of_column == "valid_from":
        return week_ending
    return int(week_ending.strftime("%Y%m%d"))


def _score_table(
    con: duckdb.DuckDBPyConnection, cfg: TableConfig, cutoff, hours_since_load: float
) -> dict:
    scores: dict[str, float] = {
        "completeness": dims.completeness(con, SCHEMA, cfg, cutoff),
        "uniqueness": dims.uniqueness(con, SCHEMA, cfg, cutoff),
    }
    validity = dims.validity(con, SCHEMA, cfg, cutoff)
    scores["validity"] = 100.0 if validity is None else validity
    ref_integrity = dims.referential_integrity(con, SCHEMA, cfg, cutoff)
    scores["referential_integrity"] = 100.0 if ref_integrity is None else ref_integrity
    consistency = dims.consistency(con, SCHEMA, cfg)
    scores["consistency"] = 100.0 if consistency is None else consistency
    accuracy = dims.accuracy(con, SCHEMA, cfg)
    scores["accuracy"] = 100.0 if accuracy is None else accuracy
    scores["timeliness"] = dims.timeliness_score(hours_since_load, TIMELINESS_WARN_HOURS)

    statuses = {d: THRESHOLDS[d].status(s) for d, s in scores.items()}
    overall = sum(scores.values()) / len(scores)
    return {"scores": scores, "statuses": statuses, "overall_score": overall}


def compute_scorecard() -> dict:
    con = duckdb.connect(str(WAREHOUSE_PATH), read_only=True)
    hours_since_load = (dt.datetime.now(dt.UTC) - _manifest_generated_at()).total_seconds() / 3600
    cutoffs = _trend_cutoffs(con)

    history_path = OUTPUT_DIR / "scorecard_history.json"
    previous_row_counts: dict[str, int] = {}
    if history_path.exists():
        prior = json.loads(history_path.read_text())
        if prior:
            previous_row_counts = {t: r["row_count"] for t, r in prior[-1]["tables"].items()}

    tables_result: dict[str, dict] = {}
    for cfg in ALL_TABLES:
        current = _score_table(con, cfg, None, hours_since_load)
        current_row_count = dims.row_count(con, SCHEMA, cfg, None)
        fk_breakdown = dims.referential_integrity_breakdown(con, SCHEMA, cfg)

        trend = []
        for week_ending in cutoffs:
            cutoff = _cutoff_for(cfg, week_ending)
            week_result = _score_table(con, cfg, cutoff, hours_since_load)
            trend.append(
                {
                    "week_ending": week_ending.isoformat(),
                    "overall_score": week_result["overall_score"],
                    "scores": week_result["scores"],
                }
            )

        row_count_change_pct = None
        if cfg.kind == "fact" and cfg.name in previous_row_counts and previous_row_counts[cfg.name]:
            row_count_change_pct = (
                100.0
                * (current_row_count - previous_row_counts[cfg.name])
                / previous_row_counts[cfg.name]
            )

        tables_result[cfg.name] = {
            "kind": cfg.kind,
            "domain": cfg.domain,
            "row_count": current_row_count,
            "row_count_change_pct": row_count_change_pct,
            "referential_integrity_breakdown": fk_breakdown,
            **current,
            "trend": trend,
        }

    con.close()

    snapshot = {
        "computed_at": dt.datetime.now(dt.UTC).isoformat(),
        "hours_since_load": hours_since_load,
        "tables": tables_result,
    }

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / "scorecard_current.json").write_text(json.dumps(snapshot, indent=2))

    history = json.loads(history_path.read_text()) if history_path.exists() else []
    history.append(snapshot)
    history_path.write_text(json.dumps(history, indent=2))

    return snapshot


if __name__ == "__main__":
    result = compute_scorecard()
    n_fail = sum(
        1
        for t in result["tables"].values()
        for status in t["statuses"].values()
        if status == "fail"
    )
    n_warn = sum(
        1
        for t in result["tables"].values()
        for status in t["statuses"].values()
        if status == "warn"
    )
    print(f"Scored {len(result['tables'])} tables. {n_fail} fail, {n_warn} warn.")
