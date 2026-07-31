"""Customer attribute survivorship — how a matched cluster's conflicting
values resolve into the golden record.

Every attribute except `marketing_consent` survives structurally, not by a
value-level rule: `matching.customer_matching.build_crosswalk` elects the
earliest-registered cluster member as the golden customer, and the warehouse
(`bramvel_platform/transform/models/core/dimensions/dim_customer.sql`) builds
the golden record's Type 2 history from that member's own snapshots only —
so name, email, phone, address, country, registration channel and
registration date never need a separate merge rule; they are simply the
canonical member's values.

`marketing_consent` is the one attribute that does need a rule: the
generator draws it independently per registration (`entities/customer.py`),
so the canonical member's own value is not necessarily the one that
reflects every consent the merged individual actually gave.
"""

from __future__ import annotations

from collections.abc import Iterable


def resolve_marketing_consent(consents: Iterable[bool]) -> bool:
    """Conservative rule: consent survives only if every registration in the
    cluster gave it. One "no" anywhere in the merged identity means the
    golden record has no consent — the safer default for a compliance-
    sensitive flag (`docs/domains/customer.md`: consent gates campaign
    targeting), and the only rule that can't silently invent a "yes" a
    person never actually gave under a different registration.
    """
    return all(consents)
