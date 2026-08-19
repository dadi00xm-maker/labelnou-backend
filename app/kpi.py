"""Les KPI : une mesure du cube + une periode + une comparaison.

Un KPI ce n'est pas juste un nombre : c'est
    "CA net du mois = 12 400 TND, soit +18 % vs le mois precedent".
Donc valeur + valeur precedente + variation + sens (monter c'est bien ? mal ?).
"""
import sqlite3
from datetime import date, timedelta

from app import cube
from app.config import DEFAULT_CURRENCY

# Les KPI de base viennent directement du cube...
BASE_MEASURES = ["net_sales", "gross_sales", "discounts", "refunds",
                 "orders", "units", "customers"]

# ...les autres se calculent a partir d'eux (ratios).
KPI_CATALOG = [
    {"key": "net_sales", "label": "Chiffre d'affaires net", "unit": "currency", "better": "up"},
    {"key": "orders", "label": "Commandes", "unit": "count", "better": "up"},
    {"key": "aov", "label": "Panier moyen", "unit": "currency", "better": "up"},
    {"key": "units", "label": "Articles vendus", "unit": "count", "better": "up"},
    {"key": "customers", "label": "Clients uniques", "unit": "count", "better": "up"},
    {"key": "units_per_order", "label": "Articles par commande", "unit": "ratio", "better": "up"},
    {"key": "discount_rate", "label": "Taux de remise", "unit": "percent", "better": "down"},
    {"key": "refund_rate", "label": "Taux de remboursement", "unit": "percent", "better": "down"},
]


def default_period(days: int = 30) -> tuple[str, str]:
    """Par defaut : les `days` derniers jours, aujourd'hui inclus."""
    today = date.today()
    return (today - timedelta(days=days - 1)).isoformat(), today.isoformat()


def previous_period(date_from: str, date_to: str) -> tuple[str, str]:
    """La periode de meme longueur, juste avant."""
    start = date.fromisoformat(date_from)
    end = date.fromisoformat(date_to)
    length = (end - start).days + 1
    previous_end = start - timedelta(days=1)
    return (previous_end - timedelta(days=length - 1)).isoformat(), previous_end.isoformat()


def _ratio(numerator: float, denominator: float, digits: int = 3) -> float:
    if not denominator:
        return 0.0
    return round(numerator / denominator, digits)


def _derive(values: dict) -> dict:
    """Ajoute les KPI calcules (ratios) aux mesures brutes."""
    enriched = dict(values)
    enriched["aov"] = _ratio(values["net_sales"], values["orders"])
    enriched["units_per_order"] = _ratio(values["units"], values["orders"], 2)
    enriched["discount_rate"] = round(_ratio(values["discounts"], values["gross_sales"], 5) * 100, 2)
    enriched["refund_rate"] = round(_ratio(values["refunds"], values["gross_sales"], 5) * 100, 2)
    return enriched


def _variation(value: float, previous: float | None) -> dict:
    if previous is None:
        return {"previous": None, "delta": None, "delta_pct": None, "is_better": None}
    delta = round(value - previous, 3)
    delta_pct = round((delta / previous) * 100, 2) if previous else None
    return {"previous": previous, "delta": delta, "delta_pct": delta_pct, "is_better": None}


def currency(conn: sqlite3.Connection) -> str:
    row = conn.execute(
        "SELECT currency, COUNT(*) AS n FROM fact_sales WHERE currency <> ''"
        " GROUP BY currency ORDER BY n DESC LIMIT 1"
    ).fetchone()
    return row["currency"] if row else DEFAULT_CURRENCY


def snapshot(conn: sqlite3.Connection, *,
             date_from: str | None = None,
             date_to: str | None = None,
             filters: dict | None = None,
             compare: bool = True) -> dict:
    """Tous les KPI d'une periode, avec comparaison a la periode precedente."""
    if not date_from or not date_to:
        date_from, date_to = default_period()

    current = _derive(cube.totals(conn, measures=BASE_MEASURES, date_from=date_from,
                                  date_to=date_to, filters=filters))

    previous_values = None
    comparison_period = None
    if compare:
        prev_from, prev_to = previous_period(date_from, date_to)
        comparison_period = {"from": prev_from, "to": prev_to}
        previous_values = _derive(cube.totals(conn, measures=BASE_MEASURES,
                                              date_from=prev_from, date_to=prev_to,
                                              filters=filters))

    kpis = []
    for definition in KPI_CATALOG:
        key = definition["key"]
        value = current[key]
        variation = _variation(value, previous_values[key] if previous_values else None)
        if variation["delta"] is not None:
            improving = variation["delta"] > 0 if definition["better"] == "up" else variation["delta"] < 0
            variation["is_better"] = improving if variation["delta"] != 0 else None
        kpis.append({**definition, "value": value, **variation})

    return {
        "period": {"from": date_from, "to": date_to},
        "comparison_period": comparison_period,
        "currency": currency(conn),
        "filters": {k: v for k, v in (filters or {}).items() if v not in (None, "")},
        "kpis": kpis,
    }


def _fill_gaps(rows: list[dict], granularity: str, date_from: str, date_to: str,
               measure: str) -> list[dict]:
    """Ajoute les periodes sans vente (a 0) pour que les graphiques soient continus."""
    if granularity not in ("day", "month"):
        return rows

    existing = {row[granularity]: row for row in rows}
    filled = []
    cursor = date.fromisoformat(date_from)
    end = date.fromisoformat(date_to)

    while cursor <= end:
        key = cursor.strftime("%Y-%m-%d" if granularity == "day" else "%Y-%m")
        filled.append(existing.get(key, {granularity: key, measure: 0}))
        if granularity == "day":
            cursor += timedelta(days=1)
        else:
            cursor = (cursor.replace(day=1) + timedelta(days=32)).replace(day=1)

    return filled


def timeseries(conn: sqlite3.Connection, *,
               measure: str = "net_sales",
               granularity: str = "day",
               date_from: str | None = None,
               date_to: str | None = None,
               filters: dict | None = None) -> dict:
    """Evolution d'une mesure dans le temps (pour tracer une courbe)."""
    if granularity not in ("day", "week", "month", "year"):
        raise cube.CubeError("granularity doit valoir day, week, month ou year")
    if not date_from or not date_to:
        date_from, date_to = default_period()

    result = cube.query(conn, dimensions=[granularity], measures=[measure],
                        date_from=date_from, date_to=date_to, filters=filters,
                        order_by=granularity, order_dir="asc", limit=5000)

    return {
        "measure": measure,
        "granularity": granularity,
        "period": {"from": date_from, "to": date_to},
        "total": result["totals"][measure],
        "points": _fill_gaps(result["rows"], granularity, date_from, date_to, measure),
    }


def top(conn: sqlite3.Connection, *,
        dimension: str = "product",
        measure: str = "net_sales",
        limit: int = 10,
        date_from: str | None = None,
        date_to: str | None = None,
        filters: dict | None = None) -> dict:
    """Classement (top produits, top villes, top canaux...) avec part du total."""
    if not date_from or not date_to:
        date_from, date_to = default_period()

    result = cube.query(conn, dimensions=[dimension], measures=[measure],
                        date_from=date_from, date_to=date_to, filters=filters,
                        order_by=measure, order_dir="desc", limit=limit)

    total = result["totals"][measure] or 0
    for row in result["rows"]:
        row["share_pct"] = round((row[measure] / total) * 100, 2) if total else 0.0

    return result
