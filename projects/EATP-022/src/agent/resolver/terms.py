"""Bilingual (ES/EN) business-phrase synonyms for every metric in the
semantic layer registry (`docs/catalogs/kpi-catalog.md`, 70 rows).

Every list always includes the metric's own `display_name` lower-cased, so a
question that simply names the metric exactly always matches even if this
file's hand-picked synonyms miss a paraphrase -- the paraphrases are what
`resolve.py`'s eval-measured accuracy actually depends on, not the exact
name.
"""

from __future__ import annotations

METRIC_TERMS: dict[str, dict[str, tuple[str, ...]]] = {
    # --- Sales -----------------------------------------------------------
    "gross_sales": {
        "en": ("gross sales", "sales before discount"),
        "es": ("ventas brutas", "ventas antes de descuento"),
    },
    "discount": {
        "en": ("discount", "discounts given"),
        "es": ("descuento", "descuentos"),
    },
    "net_sales": {
        "en": ("net sales", "sales", "revenue", "how much did we sell"),
        "es": ("ventas netas", "ventas", "ingresos", "cuánto vendimos", "cuanto vendimos"),
    },
    "units_sold": {
        "en": ("units sold", "units", "how many units", "quantity sold"),
        "es": ("unidades vendidas", "unidades", "cuántas unidades", "cuantas unidades"),
    },
    "cost_of_goods_sold": {
        "en": ("cost of goods sold", "cogs"),
        "es": ("costo de ventas", "coste de ventas", "costo de mercancía vendida"),
    },
    "gross_profit": {
        "en": ("gross profit",),
        "es": ("beneficio bruto", "utilidad bruta", "ganancia bruta"),
    },
    "gross_margin_pct": {
        "en": ("gross margin", "margin", "profit margin"),
        "es": ("margen bruto", "margen"),
    },
    "transactions": {
        "en": ("transactions", "number of transactions", "tickets", "how many transactions"),
        "es": ("transacciones", "número de transacciones", "tickets", "cuántas transacciones"),
    },
    "average_ticket": {
        "en": ("average ticket", "average basket", "average transaction value"),
        "es": ("ticket promedio", "ticket medio", "cesta promedio"),
    },
    "units_per_transaction": {
        "en": ("units per transaction",),
        "es": ("unidades por transacción", "unidades por ticket"),
    },
    "lines_per_transaction": {
        "en": ("lines per transaction", "items per basket"),
        "es": ("líneas por transacción", "productos por ticket"),
    },
    "discount_rate_pct": {
        "en": ("discount rate",),
        "es": ("tasa de descuento", "porcentaje de descuento"),
    },
    "promotional_sales_share_pct": {
        "en": ("promotional sales share", "share of sales on promotion"),
        "es": ("participación de ventas en promoción", "porcentaje de ventas en promoción"),
    },
    "sales_growth_pct": {
        "en": ("sales growth", "growth in sales", "how much did sales grow"),
        "es": ("crecimiento de ventas", "crecimiento en ventas"),
    },
    "like_for_like_sales_pct": {
        "en": ("like for like sales", "like-for-like sales", "comparable sales"),
        "es": ("ventas comparables", "ventas a superficie comparable"),
    },
    "sales_per_sqm": {
        "en": ("sales per square meter", "sales per m2"),
        "es": ("ventas por metro cuadrado", "ventas por m2"),
    },
    "return_rate_pct": {
        "en": ("return rate", "rate of returns"),
        "es": ("tasa de devolución", "tasa de devoluciones"),
    },
    # --- Inventory ---------------------------------------------------------
    "average_inventory_value": {
        "en": ("average inventory value",),
        "es": ("valor promedio de inventario",),
    },
    "days_of_inventory": {
        "en": ("days of inventory", "days of stock"),
        "es": ("días de inventario", "dias de inventario"),
    },
    "excess_inventory_value": {
        "en": ("excess inventory", "excess inventory value", "overstock"),
        "es": ("inventario excedente", "exceso de inventario"),
    },
    "in_stock_rate_pct": {
        "en": ("in-stock rate", "in stock rate"),
        "es": ("tasa de disponibilidad", "tasa en stock"),
    },
    "inventory_turnover": {
        "en": ("inventory turnover", "stock turnover"),
        "es": ("rotación de inventario", "rotacion de inventario"),
    },
    "inventory_value": {
        "en": ("inventory value", "value of stock", "how much inventory"),
        "es": ("valor de inventario", "valor del inventario"),
    },
    "on_hand_units": {
        "en": ("on hand units", "units on hand", "stock on hand", "how much stock"),
        "es": ("unidades en existencia", "unidades disponibles", "cuánto stock hay"),
    },
    "sell_through_pct": {
        "en": ("sell-through", "sell through rate"),
        "es": ("tasa de venta", "porcentaje de venta del stock recibido"),
    },
    "shrinkage_pct": {
        "en": ("shrinkage",),
        "es": ("mermas", "merma"),
    },
    "stockout_rate_pct": {
        "en": ("stockout rate", "out of stock rate"),
        "es": ("tasa de quiebre de stock", "tasa de rotura de stock"),
    },
    # --- Procurement --------------------------------------------------------
    "fill_rate_pct": {
        "en": ("fill rate",),
        "es": ("tasa de cumplimiento", "fill rate"),
    },
    "lead_time_variability": {
        "en": ("lead time variability",),
        "es": ("variabilidad del tiempo de entrega",),
    },
    "on_time_delivery_pct": {
        "en": ("on-time delivery", "on time delivery of purchase orders"),
        "es": ("entregas a tiempo", "entrega a tiempo de pedidos de compra"),
    },
    "otif_pct": {
        "en": ("otif", "on time in full"),
        "es": ("otif", "a tiempo y completo"),
    },
    "purchase_orders": {
        "en": ("purchase orders", "number of purchase orders", "pos issued"),
        "es": ("órdenes de compra", "ordenes de compra", "pedidos de compra"),
    },
    "purchase_price_variance": {
        "en": ("purchase price variance", "price variance"),
        "es": ("varianza de precio de compra",),
    },
    "purchase_spend": {
        "en": ("purchase spend", "how much did we spend on purchases", "procurement spend"),
        "es": ("gasto de compras", "gasto en compras"),
    },
    "supplier_concentration_pct": {
        "en": ("supplier concentration",),
        "es": ("concentración de proveedores", "concentracion de proveedores"),
    },
    "supplier_lead_time": {
        "en": ("supplier lead time", "lead time"),
        "es": ("tiempo de entrega del proveedor", "plazo de entrega"),
    },
    # --- Finance -------------------------------------------------------------
    "budget_variance": {
        "en": ("budget variance",),
        "es": ("desviación de presupuesto", "desviacion de presupuesto"),
    },
    "budget_variance_pct": {
        "en": ("budget variance percent", "budget variance %"),
        "es": ("porcentaje de desviación de presupuesto",),
    },
    "cash_conversion_cycle": {
        "en": ("cash conversion cycle",),
        "es": ("ciclo de conversión de efectivo", "ciclo de conversion de efectivo"),
    },
    "days_payable_outstanding": {
        "en": ("days payable outstanding", "dpo"),
        "es": ("días de cuentas por pagar", "dias de cuentas por pagar"),
    },
    "ebitda": {
        "en": ("ebitda",),
        "es": ("ebitda",),
    },
    "ebitda_margin_pct": {
        "en": ("ebitda margin",),
        "es": ("margen ebitda",),
    },
    "gross_margin_pct_finance": {
        "en": ("gross margin", "margin"),
        "es": ("margen bruto", "margen"),
    },
    "operating_expenses": {
        "en": ("operating expenses", "opex"),
        "es": ("gastos operativos", "gastos de operación"),
    },
    "revenue": {
        "en": ("revenue", "how much revenue"),
        "es": ("ingresos", "facturación", "facturacion"),
    },
    # --- Customer --------------------------------------------------------------
    "active_customers": {
        "en": ("active customers", "how many active customers"),
        "es": ("clientes activos", "cuántos clientes activos"),
    },
    "average_customer_value": {
        "en": ("average customer value",),
        "es": ("valor promedio de cliente", "valor promedio por cliente"),
    },
    "churn_rate_pct": {
        "en": ("churn rate", "customer churn"),
        "es": ("tasa de abandono", "tasa de fuga de clientes"),
    },
    "customer_lifetime_value": {
        "en": ("customer lifetime value", "clv", "ltv"),
        "es": ("valor de vida del cliente", "valor de por vida del cliente"),
    },
    "identification_rate_pct": {
        "en": ("identification rate", "identified transactions rate"),
        "es": ("tasa de identificación", "tasa de identificacion"),
    },
    "purchase_frequency": {
        "en": ("purchase frequency", "how often do customers buy"),
        "es": ("frecuencia de compra",),
    },
    "recency": {
        "en": ("recency", "days since last purchase"),
        "es": ("recencia", "días desde la última compra"),
    },
    "retention_rate_pct": {
        "en": ("retention rate", "customer retention"),
        "es": ("tasa de retención", "tasa de retencion"),
    },
    # --- Human Resources -------------------------------------------------------
    "absenteeism_rate_pct": {
        "en": ("absenteeism rate",),
        "es": ("tasa de absentismo", "tasa de ausentismo"),
    },
    "average_tenure": {
        "en": ("average tenure", "average seniority"),
        "es": ("antigüedad promedio", "antiguedad promedio"),
    },
    "full_time_equivalent": {
        "en": ("full-time equivalent", "fte"),
        "es": ("equivalente a tiempo completo", "fte"),
    },
    "headcount": {
        "en": ("headcount", "number of employees", "how many employees"),
        "es": ("plantilla", "número de empleados", "cuántos empleados"),
    },
    "labour_cost_ratio_pct": {
        "en": ("labour cost ratio", "labor cost ratio"),
        "es": ("ratio de costo laboral", "ratio de costo de personal"),
    },
    "sales_per_fte": {
        "en": ("sales per fte", "sales per employee"),
        "es": ("ventas por fte", "ventas por empleado"),
    },
    "turnover_rate_pct": {
        "en": ("employee turnover", "turnover rate", "staff turnover"),
        "es": ("rotación de personal", "rotacion de personal"),
    },
    "voluntary_turnover_pct": {
        "en": ("voluntary turnover",),
        "es": ("rotación voluntaria", "rotacion voluntaria"),
    },
    # --- Logistics ------------------------------------------------------------
    "cost_per_shipment": {
        "en": ("cost per shipment",),
        "es": ("costo por envío", "costo por envio"),
    },
    "cost_per_unit_shipped": {
        "en": ("cost per unit shipped",),
        "es": ("costo por unidad enviada",),
    },
    "on_time_delivery_pct_logistics": {
        "en": ("on-time delivery of shipments", "shipment on-time delivery"),
        "es": ("entregas a tiempo de envíos", "entrega a tiempo de envios"),
    },
    "perfect_order_rate_pct": {
        "en": ("perfect order rate",),
        "es": ("tasa de pedidos perfectos",),
    },
    "shipments": {
        "en": ("shipments", "how many shipments"),
        "es": ("envíos", "envios", "cuántos envíos"),
    },
    # --- Customer Service -------------------------------------------------------
    "average_resolution_time": {
        "en": ("average resolution time",),
        "es": ("tiempo promedio de resolución", "tiempo promedio de resolucion"),
    },
    "cases": {
        "en": ("cases", "service cases", "how many cases"),
        "es": ("casos", "casos de servicio", "cuántos casos"),
    },
    "cases_per_1000_transactions": {
        "en": ("cases per 1000 transactions", "cases per thousand transactions"),
        "es": ("casos por cada mil transacciones",),
    },
    "first_contact_resolution_pct": {
        "en": ("first contact resolution", "fcr"),
        "es": ("resolución en el primer contacto", "resolucion en el primer contacto"),
    },
}
