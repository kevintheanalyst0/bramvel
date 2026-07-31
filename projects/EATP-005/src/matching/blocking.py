"""Normalization helpers shared by every matching engine.

Pure string functions, no I/O — kept separate from the matching algorithms
that use them so each can be unit tested in isolation.
"""

from __future__ import annotations

import re

_NON_DIGITS = re.compile(r"\D+")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def normalize_phone(phone: str | None) -> str | None:
    """Digits only, so formatting (spaces, dashes, parens, country prefix
    punctuation) never blocks a true match on the same number."""
    if not phone:
        return None
    digits = _NON_DIGITS.sub("", phone)
    return digits or None


def normalize_email(email: str | None) -> str | None:
    """Lowercase, trimmed.

    Recovers two of the generator's three "messy" email variants
    (`docs/engineering/synthetic-data.md`'s inconsistent-formatting defect):
    an uppercased copy and a whitespace-padded copy. The third variant
    replaces `@` with `.`, destroying the address structure — not
    recoverable by normalization. Deterministic phone matching is the
    safety net for that case.
    """
    if not email:
        return None
    return email.strip().lower()


def normalize_text(value: str | None) -> str:
    """Lowercase, punctuation and extra whitespace collapsed — for
    similarity scoring and exact-after-cleanup comparison, not display."""
    if not value:
        return ""
    return _NON_ALNUM.sub(" ", value.lower()).strip()


class UnionFind:
    """Disjoint-set over record ids, shared by every entity's clustering
    step (customer, supplier) once pairwise matches are found."""

    def __init__(self) -> None:
        self._parent: dict[str, str] = {}

    def find(self, x: str) -> str:
        self._parent.setdefault(x, x)
        while self._parent[x] != x:
            self._parent[x] = self._parent[self._parent[x]]
            x = self._parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        root_a, root_b = self.find(a), self.find(b)
        if root_a != root_b:
            self._parent[root_a] = root_b
