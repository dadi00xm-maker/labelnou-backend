"""Le stockage du cube : une base SQLite avec une seule table de faits.

Le "grain" de la table = 1 ligne = 1 article d'une commande.
C'est le niveau de detail le plus fin : tout le reste (CA du mois, top produits,
ventes par ville...) se calcule en agregeant ces lignes.
"""
import os
import sqlite3
from datetime import datetime, timezone
from typing import Iterable

from app.config import CUBE_DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS fact_sales (
    -- Cle : une ligne d'article dans une commande
    order_id            TEXT    NOT NULL,
    line_id             TEXT    NOT NULL,
    order_number        TEXT,

    -- Dimensions temps (pre-calculees pour pouvoir grouper sans calcul SQL)
    created_at          TEXT    NOT NULL,   -- ISO 8601 UTC
    day                 TEXT    NOT NULL,   -- 2026-08-19
    week                TEXT    NOT NULL,   -- 2026-W34
    month               TEXT    NOT NULL,   -- 2026-08
    year                TEXT    NOT NULL,   -- 2026
    weekday             TEXT    NOT NULL,   -- 1-lundi ... 7-dimanche
    hour                INTEGER NOT NULL,   -- 0..23

    -- Dimensions produit / client / canal
    customer_id         TEXT,
    product_id          TEXT,
    variant_id          TEXT,
    product_title       TEXT,
    variant_title       TEXT,
    vendor              TEXT,
    sku                 TEXT,
    channel             TEXT,
    country             TEXT,
    city                TEXT,
    currency            TEXT,
    financial_status    TEXT,
    fulfillment_status  TEXT,
    is_cancelled        INTEGER NOT NULL DEFAULT 0,

    -- Mesures (les nombres que l'on additionne)
    quantity            INTEGER NOT NULL DEFAULT 0,
    refunded_quantity   INTEGER NOT NULL DEFAULT 0,
    gross_sales         REAL    NOT NULL DEFAULT 0,  -- prix x quantite
    discounts           REAL    NOT NULL DEFAULT 0,
    refunds             REAL    NOT NULL DEFAULT 0,
    taxes               REAL    NOT NULL DEFAULT 0,
    net_sales           REAL    NOT NULL DEFAULT 0,  -- gross - discounts - refunds

    loaded_at           TEXT    NOT NULL,
    PRIMARY KEY (order_id, line_id)
);

CREATE INDEX IF NOT EXISTS idx_fact_sales_day     ON fact_sales(day);
CREATE INDEX IF NOT EXISTS idx_fact_sales_month   ON fact_sales(month);
CREATE INDEX IF NOT EXISTS idx_fact_sales_product ON fact_sales(product_id);
CREATE INDEX IF NOT EXISTS idx_fact_sales_channel ON fact_sales(channel);

-- Journal des chargements, pour savoir quand le cube a ete rafraichi.
CREATE TABLE IF NOT EXISTS etl_runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source      TEXT NOT NULL,      -- "shopify" ou "demo"
    started_at  TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    date_from   TEXT,
    date_to     TEXT,
    orders      INTEGER NOT NULL DEFAULT 0,
    rows        INTEGER NOT NULL DEFAULT 0
);
"""

FACT_COLUMNS = [
    "order_id", "line_id", "order_number",
    "created_at", "day", "week", "month", "year", "weekday", "hour",
    "customer_id", "product_id", "variant_id", "product_title", "variant_title",
    "vendor", "sku", "channel", "country", "city", "currency",
    "financial_status", "fulfillment_status", "is_cancelled",
    "quantity", "refunded_quantity", "gross_sales", "discounts", "refunds",
    "taxes", "net_sales", "loaded_at",
]


def connect(db_path: str | None = None) -> sqlite3.Connection:
    """Ouvre la base du cube (et la cree si elle n'existe pas)."""
    path = db_path or CUBE_DB_PATH
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def upsert_rows(conn: sqlite3.Connection, rows: Iterable[dict]) -> int:
    """Insere ou remplace des lignes de faits. Recharger la meme periode ne cree
    pas de doublons : la cle (order_id, line_id) ecrase l'ancienne version."""
    now = datetime.now(timezone.utc).isoformat()
    placeholders = ", ".join(f":{col}" for col in FACT_COLUMNS)
    sql = f"INSERT OR REPLACE INTO fact_sales ({', '.join(FACT_COLUMNS)}) VALUES ({placeholders})"

    payload = []
    for row in rows:
        record = {col: row.get(col) for col in FACT_COLUMNS}
        record["loaded_at"] = now
        payload.append(record)

    if not payload:
        return 0

    conn.executemany(sql, payload)
    conn.commit()
    return len(payload)


def record_run(conn: sqlite3.Connection, *, source: str, started_at: str,
               date_from: str | None, date_to: str | None,
               orders: int, rows: int) -> None:
    """Trace un chargement dans le journal etl_runs."""
    conn.execute(
        "INSERT INTO etl_runs (source, started_at, finished_at, date_from, date_to, orders, rows)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (source, started_at, datetime.now(timezone.utc).isoformat(),
         date_from, date_to, orders, rows),
    )
    conn.commit()


def status(conn: sqlite3.Connection) -> dict:
    """Etat du cube : volume, periode couverte, dernier chargement."""
    row = conn.execute(
        "SELECT COUNT(*) AS rows, COUNT(DISTINCT order_id) AS orders,"
        " MIN(day) AS first_day, MAX(day) AS last_day FROM fact_sales"
    ).fetchone()
    last = conn.execute(
        "SELECT source, finished_at, date_from, date_to, orders, rows"
        " FROM etl_runs ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return {
        "rows": row["rows"],
        "orders": row["orders"],
        "first_day": row["first_day"],
        "last_day": row["last_day"],
        "last_refresh": dict(last) if last else None,
    }


def clear(conn: sqlite3.Connection) -> None:
    """Vide completement le cube (utilise par le seed de demonstration)."""
    conn.execute("DELETE FROM fact_sales")
    conn.execute("DELETE FROM etl_runs")
    conn.commit()
