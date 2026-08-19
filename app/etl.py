"""ETL = Extract / Transform / Load.

Extract  : on recupere les commandes brutes de Shopify (app/shopify.py)
Transform: on les aplatit en lignes de faits (ce fichier)
Load     : on les ecrit dans SQLite (app/warehouse.py)
"""
from datetime import datetime, timezone

WEEKDAYS = {
    1: "1-lundi", 2: "2-mardi", 3: "3-mercredi", 4: "4-jeudi",
    5: "5-vendredi", 6: "6-samedi", 7: "7-dimanche",
}


def _to_float(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _to_int(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def parse_datetime(value: str) -> datetime:
    """Shopify renvoie '2026-08-19T12:34:56+01:00'. On normalise en UTC."""
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def time_dimensions(moment: datetime) -> dict:
    """Une date -> toutes les facons de la regarder (jour, semaine, mois...)."""
    iso_year, iso_week, iso_weekday = moment.isocalendar()
    return {
        "created_at": moment.isoformat(),
        "day": moment.strftime("%Y-%m-%d"),
        "week": f"{iso_year}-W{iso_week:02d}",
        "month": moment.strftime("%Y-%m"),
        "year": moment.strftime("%Y"),
        "weekday": WEEKDAYS[iso_weekday],
        "hour": moment.hour,
    }


def _address(order: dict) -> dict:
    for key in ("shipping_address", "billing_address"):
        address = order.get(key)
        if address:
            return address
    customer = order.get("customer") or {}
    return customer.get("default_address") or {}


def _refunds_by_line(order: dict) -> dict:
    """Agrege les remboursements par ligne d'article."""
    totals: dict[str, dict] = {}
    for refund in order.get("refunds") or []:
        for item in refund.get("refund_line_items") or []:
            line_id = str(item.get("line_item_id"))
            bucket = totals.setdefault(line_id, {"amount": 0.0, "quantity": 0})
            bucket["amount"] += _to_float(item.get("subtotal"))
            bucket["quantity"] += _to_int(item.get("quantity"))
    return totals


def _line_discount(line: dict) -> float:
    allocations = line.get("discount_allocations")
    if allocations:
        return sum(_to_float(a.get("amount")) for a in allocations)
    return _to_float(line.get("total_discount"))


def transform_order(order: dict) -> list[dict]:
    """Transforme UNE commande Shopify en N lignes de faits (1 par article)."""
    created_at = order.get("created_at") or order.get("processed_at")
    if not created_at:
        return []

    time_dims = time_dimensions(parse_datetime(created_at))
    address = _address(order)
    customer = order.get("customer") or {}
    refunds = _refunds_by_line(order)

    rows = []
    for line in order.get("line_items") or []:
        line_id = str(line.get("id"))
        quantity = _to_int(line.get("quantity"))
        gross_sales = _to_float(line.get("price")) * quantity
        discounts = _line_discount(line)
        taxes = sum(_to_float(t.get("price")) for t in line.get("tax_lines") or [])
        refund = refunds.get(line_id, {"amount": 0.0, "quantity": 0})

        rows.append({
            "order_id": str(order.get("id")),
            "line_id": line_id,
            "order_number": str(order.get("order_number") or order.get("name") or ""),
            **time_dims,
            "customer_id": str(customer.get("id")) if customer.get("id") else None,
            "product_id": str(line.get("product_id")) if line.get("product_id") else None,
            "variant_id": str(line.get("variant_id")) if line.get("variant_id") else None,
            "product_title": line.get("title") or "(sans titre)",
            "variant_title": line.get("variant_title") or "",
            "vendor": line.get("vendor") or order.get("vendor") or "(inconnu)",
            "sku": line.get("sku") or "",
            "channel": order.get("source_name") or "(inconnu)",
            "country": address.get("country") or "(inconnu)",
            "city": address.get("city") or "(inconnu)",
            "currency": order.get("currency") or "",
            "financial_status": order.get("financial_status") or "(inconnu)",
            "fulfillment_status": order.get("fulfillment_status") or "unfulfilled",
            "is_cancelled": 1 if order.get("cancelled_at") else 0,
            "quantity": quantity,
            "refunded_quantity": refund["quantity"],
            "gross_sales": round(gross_sales, 3),
            "discounts": round(discounts, 3),
            "refunds": round(refund["amount"], 3),
            "taxes": round(taxes, 3),
            "net_sales": round(gross_sales - discounts - refund["amount"], 3),
        })

    return rows


def transform_orders(orders: list[dict]) -> list[dict]:
    """Aplatit une liste de commandes en lignes de faits."""
    rows = []
    for order in orders:
        rows.extend(transform_order(order))
    return rows
