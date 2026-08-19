"""Jeu de donnees de demonstration.

Genere des commandes au format Shopify (les memes champs que l'API), pour
pouvoir tester le cube et les KPI sans token Shopify. Elles passent par le
meme ETL que les vraies commandes.

Les identifiants sont prefixes par DEMO- pour etre reconnaissables.
"""
import random
from datetime import date, datetime, time, timedelta, timezone

PRODUCTS = [
    {"id": "DEMO-P1", "title": "T-shirt Labelnou Blanc", "vendor": "Labelnou", "price": 49.0, "sku": "LBN-TS-W"},
    {"id": "DEMO-P2", "title": "T-shirt Labelnou Noir", "vendor": "Labelnou", "price": 49.0, "sku": "LBN-TS-B"},
    {"id": "DEMO-P3", "title": "Hoodie Oversize", "vendor": "Labelnou", "price": 139.0, "sku": "LBN-HD-O"},
    {"id": "DEMO-P4", "title": "Casquette Brodee", "vendor": "Labelnou", "price": 39.0, "sku": "LBN-CP"},
    {"id": "DEMO-P5", "title": "Tote Bag Coton", "vendor": "Labelnou", "price": 29.0, "sku": "LBN-TB"},
    {"id": "DEMO-P6", "title": "Sweat Zippe", "vendor": "Labelnou", "price": 159.0, "sku": "LBN-SW-Z"},
]

VARIANTS = ["S", "M", "L", "XL"]
CHANNELS = ["web", "instagram", "whatsapp", "pos"]
CHANNEL_WEIGHTS = [0.45, 0.25, 0.20, 0.10]
CITIES = ["Tunis", "Sfax", "Sousse", "Ariana", "Nabeul", "Bizerte", "Gabes"]
CITY_WEIGHTS = [0.35, 0.15, 0.15, 0.12, 0.10, 0.08, 0.05]


def generate_orders(days: int = 120, seed: int = 42) -> list[dict]:
    """Genere `days` jours de commandes fictives, avec une legere tendance
    haussiere et un pic le week-end (pour que les KPI aient du relief)."""
    rng = random.Random(seed)
    today = date.today()
    start = today - timedelta(days=days - 1)

    orders: list[dict] = []
    order_seq = 1000

    for offset in range(days):
        current_day = start + timedelta(days=offset)
        trend = 1 + (offset / max(days, 1)) * 0.6          # +60 % sur la periode
        weekend = 1.4 if current_day.isoweekday() >= 6 else 1.0
        daily_orders = max(0, int(rng.gauss(6 * trend * weekend, 2)))

        for _ in range(daily_orders):
            order_seq += 1
            moment = datetime.combine(
                current_day,
                time(hour=rng.choices(range(8, 24), k=1)[0], minute=rng.randrange(60)),
                tzinfo=timezone.utc,
            )
            customer_id = f"DEMO-C{rng.randrange(1, 260)}"
            channel = rng.choices(CHANNELS, weights=CHANNEL_WEIGHTS, k=1)[0]
            city = rng.choices(CITIES, weights=CITY_WEIGHTS, k=1)[0]

            line_items = []
            for index, product in enumerate(rng.sample(PRODUCTS, k=rng.randint(1, 3)), start=1):
                quantity = rng.choices([1, 2, 3], weights=[0.7, 0.22, 0.08], k=1)[0]
                price = product["price"]
                discount = round(price * quantity * rng.choice([0, 0, 0, 0.1, 0.15]), 3)
                line_items.append({
                    "id": f"DEMO-{order_seq}-{index}",
                    "product_id": product["id"],
                    "variant_id": f"{product['id']}-{rng.choice(VARIANTS)}",
                    "title": product["title"],
                    "variant_title": rng.choice(VARIANTS),
                    "vendor": product["vendor"],
                    "sku": product["sku"],
                    "quantity": quantity,
                    "price": f"{price:.3f}",
                    "total_discount": f"{discount:.3f}",
                    "tax_lines": [{"price": f"{price * quantity * 0.19:.3f}"}],
                })

            cancelled = rng.random() < 0.03
            refunds = []
            if not cancelled and rng.random() < 0.06:
                refunded_line = rng.choice(line_items)
                refunds.append({"refund_line_items": [{
                    "line_item_id": refunded_line["id"],
                    "quantity": 1,
                    "subtotal": refunded_line["price"],
                }]})

            orders.append({
                "id": f"DEMO-{order_seq}",
                "order_number": order_seq,
                "created_at": moment.isoformat(),
                "cancelled_at": moment.isoformat() if cancelled else None,
                "currency": "TND",
                "source_name": channel,
                "financial_status": "refunded" if refunds else ("voided" if cancelled else "paid"),
                "fulfillment_status": rng.choice(["fulfilled", "fulfilled", "unfulfilled"]),
                "customer": {"id": customer_id},
                "shipping_address": {"country": "Tunisia", "city": city},
                "line_items": line_items,
                "refunds": refunds,
            })

    return orders
