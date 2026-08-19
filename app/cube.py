"""Le cube : on choisit des DIMENSIONS (comment decouper) et des MESURES
(quoi calculer), et on obtient un tableau.

    dimensions = ["month", "channel"]   -> les axes du cube
    measures   = ["net_sales", "orders"]-> les nombres dans les cases

Tout est sur liste blanche : aucun texte de l'utilisateur n'entre dans le SQL,
seules des cles connues sont traduites en colonnes.
"""
import sqlite3

# --- Les axes du cube : cle publique -> colonne SQL -------------------------
DIMENSIONS: dict[str, str] = {
    # temps
    "day": "day",
    "week": "week",
    "month": "month",
    "year": "year",
    "weekday": "weekday",
    "hour": "hour",
    # produit
    "product": "product_title",
    "product_id": "product_id",
    "variant": "variant_title",
    "vendor": "vendor",
    "sku": "sku",
    # commande / client
    "channel": "channel",
    "country": "country",
    "city": "city",
    "customer": "customer_id",
    "financial_status": "financial_status",
    "fulfillment_status": "fulfillment_status",
}

# --- Les nombres du cube : cle publique -> expression d'agregation ----------
MEASURES: dict[str, str] = {
    "orders": "COUNT(DISTINCT order_id)",
    "customers": "COUNT(DISTINCT customer_id)",
    "units": "SUM(quantity - refunded_quantity)",
    "gross_sales": "SUM(gross_sales)",
    "discounts": "SUM(discounts)",
    "refunds": "SUM(refunds)",
    "taxes": "SUM(taxes)",
    "net_sales": "SUM(net_sales)",
    # panier moyen = CA net / nombre de commandes
    "aov": "SUM(net_sales) / NULLIF(COUNT(DISTINCT order_id), 0)",
    # prix moyen paye par unite vendue
    "avg_unit_price": "SUM(net_sales) / NULLIF(SUM(quantity - refunded_quantity), 0)",
}

# --- Les filtres autorises : cle publique -> colonne SQL -------------------
FILTERS: dict[str, str] = {
    "channel": "channel",
    "country": "country",
    "city": "city",
    "vendor": "vendor",
    "sku": "sku",
    "product_id": "product_id",
    "customer": "customer_id",
    "financial_status": "financial_status",
    "fulfillment_status": "fulfillment_status",
}

MONEY_MEASURES = {
    "gross_sales", "discounts", "refunds", "taxes", "net_sales",
    "aov", "avg_unit_price",
}

DEFAULT_MEASURES = ["net_sales", "orders", "units"]


class CubeError(ValueError):
    """Dimension, mesure ou filtre inconnu."""


def _check(names: list[str], catalog: dict[str, str], kind: str) -> list[str]:
    unknown = [n for n in names if n not in catalog]
    if unknown:
        raise CubeError(
            f"{kind} inconnue(s) : {', '.join(unknown)}. "
            f"Valeurs possibles : {', '.join(sorted(catalog))}"
        )
    return names


def parse_list(value: str | list[str] | None, default: list[str] | None = None) -> list[str]:
    """Accepte 'day,channel' ou ['day', 'channel']."""
    if value is None or value == "":
        return list(default or [])
    if isinstance(value, str):
        items = [v.strip() for v in value.split(",")]
    else:
        items = [str(v).strip() for v in value]
    return [i for i in items if i]


def _where(date_from: str | None, date_to: str | None,
           filters: dict | None, include_cancelled: bool) -> tuple[str, list]:
    clauses: list[str] = []
    params: list = []

    if date_from:
        clauses.append("day >= ?")
        params.append(date_from)
    if date_to:
        clauses.append("day <= ?")
        params.append(date_to)
    if not include_cancelled:
        clauses.append("is_cancelled = 0")

    for key, value in (filters or {}).items():
        if value in (None, ""):
            continue
        if key not in FILTERS:
            raise CubeError(
                f"Filtre inconnu : {key}. Filtres possibles : {', '.join(sorted(FILTERS))}"
            )
        clauses.append(f"{FILTERS[key]} = ?")
        params.append(str(value))

    return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


def _round(measure: str, value):
    if value is None:
        return 0 if measure not in MONEY_MEASURES else 0.0
    if measure in MONEY_MEASURES:
        return round(float(value), 3)
    return int(value)


def query(conn: sqlite3.Connection, *,
          dimensions: list[str] | None = None,
          measures: list[str] | None = None,
          date_from: str | None = None,
          date_to: str | None = None,
          filters: dict | None = None,
          order_by: str | None = None,
          order_dir: str = "desc",
          limit: int = 500,
          include_cancelled: bool = False) -> dict:
    """Interroge le cube et renvoie {dimensions, measures, rows, totals}."""
    dimensions = _check(list(dimensions or []), DIMENSIONS, "Dimension")
    measures = _check(list(measures or DEFAULT_MEASURES), MEASURES, "Mesure")

    select = [f"{DIMENSIONS[d]} AS {d}" for d in dimensions]
    select += [f"{MEASURES[m]} AS {m}" for m in measures]

    where_sql, params = _where(date_from, date_to, filters, include_cancelled)
    sql = f"SELECT {', '.join(select)} FROM fact_sales{where_sql}"

    if dimensions:
        sql += " GROUP BY " + ", ".join(DIMENSIONS[d] for d in dimensions)

        sort_key = order_by or measures[0]
        if sort_key not in MEASURES and sort_key not in DIMENSIONS:
            raise CubeError(f"Tri impossible sur '{sort_key}'")
        direction = "ASC" if str(order_dir).lower() in ("asc", "ascending") else "DESC"
        sql += f" ORDER BY {sort_key} {direction}"

    limit = max(1, min(int(limit), 5000))
    sql += f" LIMIT {limit}"

    rows = []
    for record in conn.execute(sql, params).fetchall():
        row = {d: record[d] for d in dimensions}
        row.update({m: _round(m, record[m]) for m in measures})
        rows.append(row)

    return {
        "dimensions": dimensions,
        "measures": measures,
        "filters": {k: v for k, v in (filters or {}).items() if v not in (None, "")},
        "period": {"from": date_from, "to": date_to},
        "row_count": len(rows),
        "rows": rows,
        "totals": totals(conn, measures=measures, date_from=date_from, date_to=date_to,
                         filters=filters, include_cancelled=include_cancelled),
    }


def totals(conn: sqlite3.Connection, *,
           measures: list[str] | None = None,
           date_from: str | None = None,
           date_to: str | None = None,
           filters: dict | None = None,
           include_cancelled: bool = False) -> dict:
    """Les memes mesures, mais sans decoupage : le total de la periode."""
    measures = _check(list(measures or DEFAULT_MEASURES), MEASURES, "Mesure")
    where_sql, params = _where(date_from, date_to, filters, include_cancelled)
    select = ", ".join(f"{MEASURES[m]} AS {m}" for m in measures)
    record = conn.execute(f"SELECT {select} FROM fact_sales{where_sql}", params).fetchone()
    return {m: _round(m, record[m]) for m in measures}


def catalog() -> dict:
    """Ce que le cube sait faire (utile pour construire une UI)."""
    return {
        "dimensions": sorted(DIMENSIONS),
        "measures": sorted(MEASURES),
        "filters": sorted(FILTERS),
    }
