from __future__ import annotations

from datetime import date

import pandas as pd
from eatp018_src.clustering.stability import quarter_ends, stability_report


def test_quarter_ends_spans_the_full_history():
    ends = quarter_ends(date(2021, 1, 1), date(2025, 12, 31))
    assert len(ends) == 20  # 5 years x 4 quarters
    assert ends[0] == date(2021, 3, 31)
    assert ends[-1] == date(2025, 12, 31)


def test_stability_report_full_agreement_is_one():
    assignments = pd.DataFrame({date(2021, 3, 31): [0, 1, 0, 1], date(2021, 6, 30): [0, 1, 0, 1]})
    report = stability_report(assignments)
    assert len(report) == 1
    assert report.iloc[0]["pct_customers_unchanged"] == 1.0


def test_stability_report_partial_agreement():
    assignments = pd.DataFrame({date(2021, 3, 31): [0, 0, 1, 1], date(2021, 6, 30): [0, 1, 1, 1]})
    report = stability_report(assignments)
    assert report.iloc[0]["pct_customers_unchanged"] == 0.75


def test_stability_report_one_row_per_consecutive_pair():
    assignments = pd.DataFrame(
        {
            date(2021, 3, 31): [0, 1],
            date(2021, 6, 30): [0, 1],
            date(2021, 9, 30): [1, 1],
        }
    )
    report = stability_report(assignments)
    assert len(report) == 2
    assert list(report["quarter_from"]) == [date(2021, 3, 31), date(2021, 6, 30)]
