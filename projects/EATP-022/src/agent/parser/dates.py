"""ES/EN relative-period phrases -> (period_start, period_end), anchored at
`docs/business/parameters.md`'s `CURRENT_DATE_FOR_ANALYSIS` (2025-12-31) --
the synthetic warehouse's "today", not the real calendar date. A question
with no recognisable period phrase resolves to no period filter at all
(the metric's full "any"-grain history), which is the correct default for
"total X" style questions.
"""

from __future__ import annotations

import re
import unicodedata
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta

from bramvel_platform.lib.parameters import CURRENT_DATE_FOR_ANALYSIS

TODAY = CURRENT_DATE_FOR_ANALYSIS

_MONTH_NAMES_EN = [
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
]
_MONTH_NAMES_ES = [
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
]
_ORDINAL_QUARTER_ES = {
    "primer": 1,
    "primero": 1,
    "1er": 1,
    "segundo": 2,
    "2do": 2,
    "tercer": 3,
    "tercero": 3,
    "3er": 3,
    "cuarto": 4,
    "4to": 4,
}


@dataclass(frozen=True)
class Period:
    start: date
    end: date
    label: str


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    last_day = monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def _quarter_bounds(year: int, quarter: int) -> tuple[date, date]:
    start_month = (quarter - 1) * 3 + 1
    start, _ = _month_bounds(year, start_month)
    _, end = _month_bounds(year, start_month + 2)
    return start, end


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    index = (year * 12 + (month - 1)) + delta
    return index // 12, index % 12 + 1


def _shift_quarter(year: int, quarter: int, delta: int) -> tuple[int, int]:
    index = (year * 4 + (quarter - 1)) + delta
    return index // 4, index % 4 + 1


def parse_period(question: str) -> Period | None:
    text = _normalize(question)
    current_quarter = (TODAY.month - 1) // 3 + 1

    # "last N days" / "últimos N días"
    m = re.search(r"(?:last|ultimos?|ultimas?)\s+(\d+)\s+(?:days|dias)", text)
    if m:
        n = int(m.group(1))
        return Period(TODAY - timedelta(days=n - 1), TODAY, f"last {n} days")

    if re.search(r"\bytd\b|year to date|en lo que va del a[nñ]o", text):
        return Period(date(TODAY.year, 1, 1), TODAY, "year to date")

    if re.search(r"last year|a[nñ]o pasado", text):
        y = TODAY.year - 1
        return Period(date(y, 1, 1), date(y, 12, 31), f"{y}")

    if re.search(r"this year|este a[nñ]o", text):
        y = TODAY.year
        return Period(date(y, 1, 1), date(y, 12, 31), f"{y}")

    # Explicit quarter: "Q1 2025", "q1", or "<ordinal> trimestre (de <year>)"
    m = re.search(r"\bq([1-4])\s*(\d{4})?\b", text)
    if m:
        q = int(m.group(1))
        y = int(m.group(2)) if m.group(2) else TODAY.year
        start, end = _quarter_bounds(y, q)
        return Period(start, end, f"Q{q} {y}")

    m = re.search(r"(\w+)\s+trimestre(?:\s+de\s+(\d{4}))?", text)
    if m and m.group(1) in _ORDINAL_QUARTER_ES:
        q = _ORDINAL_QUARTER_ES[m.group(1)]
        y = int(m.group(2)) if m.group(2) else TODAY.year
        start, end = _quarter_bounds(y, q)
        return Period(start, end, f"Q{q} {y}")

    if re.search(r"last quarter|trimestre pasado|trimestre anterior", text):
        y, q = _shift_quarter(TODAY.year, current_quarter, -1)
        start, end = _quarter_bounds(y, q)
        return Period(start, end, f"Q{q} {y}")

    if re.search(r"this quarter|este trimestre", text):
        start, end = _quarter_bounds(TODAY.year, current_quarter)
        return Period(start, end, f"Q{current_quarter} {TODAY.year}")

    # Explicit month: "march 2024" / "marzo de 2024" / "in march" / "en marzo"
    for idx, name in enumerate(_MONTH_NAMES_EN, start=1):
        m = re.search(rf"\b{name}\b(?:\s+(\d{{4}}))?", text)
        if m:
            y = int(m.group(1)) if m.group(1) else TODAY.year
            start, end = _month_bounds(y, idx)
            return Period(start, end, f"{name.title()} {y}")
    for idx, name in enumerate(_MONTH_NAMES_ES, start=1):
        m = re.search(rf"\b{name}\b(?:\s+de\s+(\d{{4}}))?", text)
        if m:
            y = int(m.group(1)) if m.group(1) else TODAY.year
            start, end = _month_bounds(y, idx)
            return Period(start, end, f"{name.title()} {y}")

    if re.search(r"last month|mes pasado|mes anterior", text):
        y, mo = _shift_month(TODAY.year, TODAY.month, -1)
        start, end = _month_bounds(y, mo)
        return Period(start, end, f"{_MONTH_NAMES_EN[mo - 1].title()} {y}")

    if re.search(r"this month|este mes", text):
        start, end = _month_bounds(TODAY.year, TODAY.month)
        return Period(start, end, f"{_MONTH_NAMES_EN[TODAY.month - 1].title()} {TODAY.year}")

    if re.search(r"last week|semana pasada|semana anterior", text):
        end = TODAY - timedelta(days=7)
        return Period(end - timedelta(days=6), end, "last week")

    if re.search(r"this week|esta semana", text):
        return Period(TODAY - timedelta(days=6), TODAY, "this week")

    # Bare four-digit year, e.g. "in 2023" / "en 2023"
    m = re.search(r"\b(20[2-2]\d)\b", text)
    if m:
        y = int(m.group(1))
        return Period(date(y, 1, 1), date(y, 12, 31), f"{y}")

    return None
