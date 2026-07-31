"""Turn scorecard breaches into projects/EATP-006/issue_log.md.

Regenerated wholesale on every scorecard run (Detect step, docs/engineering/
data-quality.md, "Issue handling") — not hand-edited. A breach that is fully
explained by one of the generator's deliberate defects (docs/engineering/
synthetic-data.md) or by a documented modelling default (docs/catalogs/
conformed-dimensions.md) is logged as `status: Accepted` with the documented
rate cited, not `status: Open` — the fix belongs to the owning project or
isn't a fix at all (EATP-006's charter explicitly puts "removing the
generator's deliberate defects" out of scope). Anything else is `status:
Open`, severity mapped from the breach: `fail` -> `error`, `warn` -> `warn`
(docs/engineering/data-quality.md, "Severity").
"""

from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[2]
ISSUE_LOG_PATH = PROJECT_DIR / "issue_log.md"

# (table, dimension) -> explanation, for breaches not attributable to a specific
# FK column (see KNOWN_FK_GAPS below for the referential_integrity case, which is
# graded per column since one table can mix a known gap with a genuine anomaly).
# Every entry here cites the doc that documents the gap — not a way to silence
# real anomalies.
KNOWN_CONDITIONS: dict[tuple[str, str], str] = {}

# (table, fk_column) -> explanation. A referential_integrity breach is Accepted
# only when every failing column in the breakdown is listed here; if even one
# column has no citation, the table stays Open (see collect_breaches) so a real
# anomaly can never hide behind an unrelated known gap on the same table.
KNOWN_FK_GAPS: dict[tuple[str, str], str] = {
    ("fact_sales_line", "promotion_key"): (
        "-1 (Unknown) whenever is_promotional is true (~14% of lines, matching the documented "
        "promotion rate in docs/engineering/synthetic-data.md) because dim_promotion has no real "
        "promotion records yet — docs/catalogs/conformed-dimensions.md, dim_promotion note: "
        "'no source system generates promotion records... holds only its special members'."
    ),
    ("fact_sales_line", "customer_key"): (
        "-1 for ~38% of lines by design — docs/engineering/synthetic-data.md, "
        "'Missing customer identification, 38%, POS transactions'."
    ),
    ("fact_sales_transaction", "customer_key"): (
        "Inherits fact_sales_line's ~38% missing-customer-identification rate "
        "(a transaction is unidentified iff all its lines are) — see fact_sales_line above."
    ),
    ("fact_return_line", "customer_key"): (
        "Inherits the original sale's customer_key — same root cause as fact_sales_line above."
    ),
    ("fact_shipment", "customer_key"): (
        "Inherits the original sale's customer_key for customer-destination legs "
        "(store/warehouse-destination legs carry -2, not -1) — same root cause as "
        "fact_sales_line above; the rate differs because it's measured over a different subset."
    ),
    ("fact_employee_snapshot", "store_key"): (
        "-1 for store_operations staff by design — docs/catalogs/conformed-dimensions.md and this "
        "model's own schema.yml: departments are grouped by country and format (86 groups), not by "
        "individual store (412), so the source cannot say which specific store an employee works at."
    ),
    ("fact_service_case", "sales_channel_key"): (
        "-1 for 'email' contacts — no canonical channel match. "
        "docs/catalogs/conformed-dimensions.md, fact_service_case.sales_channel_key."
    ),
}

SEVERITY_BY_STATUS = {"fail": "error", "warn": "warn"}


def _owner(domain: str) -> str:
    return domain or "Platform"


def _referential_integrity_explanation(
    table_name: str, breakdown: dict[str, float]
) -> tuple[str | None, str]:
    """Returns (known_condition_text_or_None, detail_for_open_issue).

    Accepted only when every column with a nonzero -1 rate is cited in
    KNOWN_FK_GAPS. If even one column has no citation, the whole breach stays
    Open — its detail lists which columns are known vs. unexplained so the
    genuine anomaly doesn't hide behind an unrelated documented gap.
    """
    explained = {}
    unexplained = {}
    for col, rate in breakdown.items():
        citation = KNOWN_FK_GAPS.get((table_name, col))
        if citation:
            explained[col] = citation
        else:
            unexplained[col] = rate

    if not unexplained:
        combined = " ".join(f"{col}: {text}" for col, text in explained.items())
        return combined, ""

    detail_parts = [
        f"{col} = -1 for {rate:.4f}% of rows, unexplained" for col, rate in unexplained.items()
    ]
    if explained:
        detail_parts.append(
            f"(also carries a documented gap in {', '.join(explained)}, already Accepted-grade on its own)"
        )
    return None, "; ".join(detail_parts)


def collect_breaches(snapshot: dict) -> list[dict]:
    breaches = []
    for table_name, result in snapshot["tables"].items():
        for dimension, status in result["statuses"].items():
            if status == "pass":
                continue
            detail = ""
            if dimension == "referential_integrity":
                breakdown = result.get("referential_integrity_breakdown", {})
                known, detail = _referential_integrity_explanation(table_name, breakdown)
            else:
                known = KNOWN_CONDITIONS.get((table_name, dimension))
            breaches.append(
                {
                    "table": table_name,
                    "domain": result["domain"],
                    "dimension": dimension,
                    "status": status,
                    "score": result["scores"][dimension],
                    "severity": SEVERITY_BY_STATUS[status],
                    "known_condition": known,
                    "issue_status": "Accepted" if known else "Open",
                    "detail": detail,
                }
            )
        change = result.get("row_count_change_pct")
        if change is not None and abs(change) > 20:
            breaches.append(
                {
                    "table": table_name,
                    "domain": result["domain"],
                    "dimension": "row_count_stability",
                    "status": "fail",
                    "score": 100 - abs(change),
                    "severity": "error",
                    "known_condition": None,
                    "issue_status": "Open",
                    "detail": f"row count moved {change:+.1f}% vs the previous scorecard run "
                    "(docs/engineering/data-quality.md, 'row count within +-20% of the previous load').",
                }
            )
    breaches.sort(key=lambda b: (b["severity"] != "error", b["table"], b["dimension"]))
    return breaches


def write_issue_log(snapshot: dict) -> list[dict]:
    breaches = collect_breaches(snapshot)
    computed_at = snapshot["computed_at"]

    lines = [
        "# EATP-006 — Issue Log",
        "",
        f"Regenerated automatically by `run_scorecard.py` — last run {computed_at}. "
        "Every threshold breach the scorecard finds is listed here; do not hand-edit, "
        "the next run overwrites this file. See docs/engineering/data-quality.md for "
        "the thresholds and docs/engineering/synthetic-data.md for the generator's "
        "documented defect rates.",
        "",
    ]

    open_issues = [b for b in breaches if b["issue_status"] == "Open"]
    accepted_issues = [b for b in breaches if b["issue_status"] == "Accepted"]

    lines.append(f"## Open ({len(open_issues)})")
    lines.append("")
    if not open_issues:
        lines.append("None.")
        lines.append("")
    else:
        lines.append("| Table | Domain | Dimension | Severity | Score | Owner | Detail |")
        lines.append("|---|---|---|---|---|---|---|")
        for b in open_issues:
            detail = b.get("detail", "")
            lines.append(
                f"| {b['table']} | {b['domain']} | {b['dimension']} | {b['severity']} "
                f"| {b['score']:.2f} | {_owner(b['domain'])} | {detail} |"
            )
        lines.append("")

    lines.append(f"## Accepted — known, out-of-scope defect ({len(accepted_issues)})")
    lines.append("")
    lines.append(
        "Fully explained by a documented, deliberate generator defect or modelling "
        "default. EATP-006's charter puts \"removing the generator's deliberate "
        'defects" and "fixing the underlying data" out of scope — these stay '
        "Accepted, not Open, until the owning project's charter changes."
    )
    lines.append("")
    if not accepted_issues:
        lines.append("None.")
        lines.append("")
    else:
        lines.append("| Table | Dimension | Severity | Score | Explanation |")
        lines.append("|---|---|---|---|---|")
        for b in accepted_issues:
            lines.append(
                f"| {b['table']} | {b['dimension']} | {b['severity']} | {b['score']:.2f} "
                f"| {b['known_condition']} |"
            )
        lines.append("")

    ISSUE_LOG_PATH.write_text("\n".join(lines) + "\n")

    import json

    issues_json_path = PROJECT_DIR / "outputs" / "issues.json"
    issues_json_path.write_text(
        json.dumps(
            {"computed_at": computed_at, "open": open_issues, "accepted": accepted_issues}, indent=2
        )
    )

    return open_issues


if __name__ == "__main__":
    import json

    snapshot_path = PROJECT_DIR / "outputs" / "scorecard_current.json"
    snapshot = json.loads(snapshot_path.read_text())
    write_issue_log(snapshot)
