"""Largest-remainder integer allocation.

Splits a fixed total across categories by real-valued share, rounding so the
parts sum to exactly `total` — used wherever the generator must match a
documented aggregate without a documented breakdown.

`shares` must already be scaled to the target total (sum(shares) ~= total),
not relative weights — e.g. `[fraction * total for fraction in fractions]`,
or `[total / n] * n` for an even split. Passing raw weights like `[1.0] * n`
silently under-allocates: each share's own floor plus at most one extra unit
is all any category can ever receive.
"""


def largest_remainder(shares: list[float], total: int) -> list[int]:
    floors = [int(s) for s in shares]
    remainder = total - sum(floors)
    order = sorted(range(len(shares)), key=lambda i: shares[i] - floors[i], reverse=True)
    for i in order[:remainder]:
        floors[i] += 1
    return floors
