# Logistics Domain

Physically moving goods: from distribution centres to stores, and from fulfilment locations to customers.

Metric formulas: `docs/catalogs/kpi-catalog.md`. Table definitions:
`docs/catalogs/conformed-dimensions.md`. This file does not repeat them.

---

## Business processes

- **Route planning** — shipments are consolidated into routes by carrier and delivery window
- **Dispatch** — a shipment leaves an origin with a manifest and a promised delivery date
- **In transit** — the shipment is tracked between origin and destination
- **Delivery** — arrival is confirmed, discrepancies and damage recorded
- **Last mile** — e-commerce orders are delivered to a customer address or collection point

## Source systems

TMS (shipments, routes, carriers), WMS (dispatch and receipt confirmation), E-commerce platform (delivery promises).

## Fact tables

| Table | Grain |
|---|---|
| `fact_shipment` | One shipment leg, accumulating |

## Dimensions used

`date`, `product`, `customer`, `supplier`, `store`, `warehouse`, `geography`, `sales_channel`, `currency`

## Metrics owned

Shipments, On-Time Delivery %, Cost per Shipment, Cost per Unit Shipped, Perfect Order Rate %

## Business rules

- A shipment is one leg. A DC to store to customer journey is two shipment rows linked by `parent_shipment_id`.
- On time is measured against the promised delivery date communicated to the receiver, not the internal plan.
- Freight cost is allocated to lines by shipped weight, not by value or unit count.
- Perfect order requires on time, complete and undamaged, all three on the same delivery.
- Failed delivery attempts create a new shipment row; the original keeps `status = 'FAILED'` and both count in the denominator.
- In-transit inventory belongs to neither origin nor destination and is reported separately.

## Known issues

- Carrier tracking granularity varies. Two of six carriers provide only dispatch and delivery events, so transit-time analysis is partial.
- Freight cost arrives on a monthly carrier invoice, not per shipment, so per-shipment cost is an allocation.
- Last-mile delivery in Latin American markets uses third-party partners with weaker event reporting.

## Related projects

EATP-015 Operational Performance Analytics, EATP-021 Operational Forecasting
