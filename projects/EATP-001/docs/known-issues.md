# EATP-001 — Known pending items

Not blocking, not scheduled — tracked here so they aren't lost.

## Full `source_systems` slow-test suite peaks close to available memory

`uv run pytest bramvel_platform/source_systems -q -m slow` (all ~14 files,
not `test_calibration.py` alone) has been observed climbing toward the
danger zone on this machine's ~9.7 GB of RAM before completing successfully
(no confirmed `oom-kill` in `journalctl -k` in the runs that got this deep
into an investigation, but the margin was uncomfortably thin).

Two duplication sources identified during that investigation, only the
first fixed so far:

1. **Fixed**: `conftest.py`'s `pipeline_context` (used by `test_generate.py`
   and `test_calibration.py`) used to run its own independent
   `generate.run_stage_1..12`, while every other fixture
   (`store_df`, `product_snapshots`, `customer_snapshots`, etc.) generated
   the *same* entities a second time from scratch. Both paths use the same
   default `rng_for(name)` seed (`parameters.MASTER_SEED`), so the two were
   byte-identical -- just computed and held in memory twice. Fixed by making
   every individual fixture read from `pipeline_context` instead of calling
   its own `entity.generate()`.
2. **Not fixed**: each of `test_gl_entry.py`, `test_inventory_movement.py`,
   `test_purchase_order.py`, `test_return.py`, `test_sales_transaction.py`,
   `test_service_case.py` and `test_shipment.py` still has its own
   module-scoped `purchase_order_generated`/`sales_generated` fixture that
   independently regenerates purchase orders and sales transactions --
   again byte-identical to what `pipeline_context` already computed in
   stages 5 and 7, just transient (freed at the end of each module) rather
   than session-long. This is the remaining source of peak-memory pressure
   when the full suite runs in one process.

Deferred rather than pursued immediately (EATP-003 loop, 2026-08-01): not
required to close that loop's Fase 3 (calibration audit), which only needed
`test_calibration.py` running on its own.

**When picked up**: the fix is the same pattern as (1) -- have those seven
modules' `purchase_order_generated`/`sales_generated` fixtures read the
relevant slice out of `pipeline_context` instead of calling
`purchase_order.generate()`/`sales_transaction.generate()` a second time.
