"""Remplit le cube avec des donnees de demonstration, sans passer par l'API.

    python3 seed_demo.py            # 120 jours de commandes fictives
    python3 seed_demo.py 365        # 1 an
"""
import sys
from datetime import datetime, timezone

from app import etl, kpi, warehouse
from app.demo import generate_orders

days = int(sys.argv[1]) if len(sys.argv) > 1 else 120

started_at = datetime.now(timezone.utc).isoformat()
conn = warehouse.connect()
warehouse.clear(conn)

orders = generate_orders(days=days)
rows = etl.transform_orders(orders)
inserted = warehouse.upsert_rows(conn, rows)
warehouse.record_run(conn, source="demo", started_at=started_at, date_from=None,
                     date_to=None, orders=len(orders), rows=inserted)

print(f"✓ {len(orders)} commandes fictives -> {inserted} lignes de faits")
print(f"  Etat du cube : {warehouse.status(conn)}")

snapshot = kpi.snapshot(conn)
print(f"\n  KPI des 30 derniers jours ({snapshot['currency']}) :")
for item in snapshot["kpis"]:
    delta = f"{item['delta_pct']:+.1f} %" if item["delta_pct"] is not None else "n/a"
    print(f"    {item['label']:<26} {item['value']:>12}   vs periode precedente : {delta}")

conn.close()
