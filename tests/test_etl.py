"""L'ETL doit transformer une commande Shopify en lignes de faits correctes."""
from app.etl import transform_order

ORDER = {
    "id": 1234,
    "order_number": 42,
    "created_at": "2026-08-15T14:30:00+01:00",
    "currency": "TND",
    "source_name": "web",
    "financial_status": "partially_refunded",
    "customer": {"id": 99},
    "shipping_address": {"country": "Tunisia", "city": "Tunis"},
    "line_items": [
        {"id": 1, "product_id": 10, "variant_id": 100, "title": "Hoodie",
         "vendor": "Labelnou", "sku": "HD-1", "quantity": 2, "price": "100.000",
         "total_discount": "20.000", "tax_lines": [{"price": "19.000"}]},
        {"id": 2, "product_id": 11, "variant_id": 110, "title": "Casquette",
         "vendor": "Labelnou", "sku": "CP-1", "quantity": 1, "price": "39.000",
         "total_discount": "0.000", "tax_lines": []},
    ],
    "refunds": [
        {"refund_line_items": [{"line_item_id": 1, "quantity": 1, "subtotal": "100.000"}]}
    ],
}


def test_une_ligne_par_article():
    assert len(transform_order(ORDER)) == 2


def test_mesures_de_la_premiere_ligne():
    line = transform_order(ORDER)[0]
    assert line["gross_sales"] == 200.0          # 100 x 2
    assert line["discounts"] == 20.0
    assert line["refunds"] == 100.0
    assert line["refunded_quantity"] == 1
    assert line["net_sales"] == 80.0             # 200 - 20 - 100


def test_dimensions_temps_normalisees_en_utc():
    line = transform_order(ORDER)[0]
    assert line["day"] == "2026-08-15"           # 14h30 +01:00 -> 13h30 UTC
    assert line["hour"] == 13
    assert line["month"] == "2026-08"
    assert line["week"] == "2026-W33"
    assert line["weekday"] == "6-samedi"


def test_dimensions_commande():
    line = transform_order(ORDER)[0]
    assert line["channel"] == "web"
    assert line["city"] == "Tunis"
    assert line["customer_id"] == "99"
    assert line["is_cancelled"] == 0


def test_commande_sans_date_ignoree():
    assert transform_order({"id": 1, "line_items": [{"id": 1}]}) == []
