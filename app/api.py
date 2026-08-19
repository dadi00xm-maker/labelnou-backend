"""Les routes HTTP du cube et des KPI."""
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Generator

from fastapi import APIRouter, Depends, HTTPException, Query

from app import cube, etl, kpi, shopify, warehouse
from app.config import CUBE_DEMO_ENABLED
from app.demo import generate_orders

router = APIRouter()


def get_conn() -> Generator[sqlite3.Connection, None, None]:
    conn = warehouse.connect()
    try:
        yield conn
    finally:
        conn.close()


def collect_filters(
    channel: str | None = Query(None, description="web, instagram, whatsapp, pos..."),
    country: str | None = Query(None),
    city: str | None = Query(None),
    vendor: str | None = Query(None),
    sku: str | None = Query(None),
    product_id: str | None = Query(None),
    customer: str | None = Query(None),
    financial_status: str | None = Query(None),
    fulfillment_status: str | None = Query(None),
) -> dict:
    """Les filtres communs a toutes les routes (on ne garde que ceux remplis)."""
    values = {
        "channel": channel, "country": country, "city": city, "vendor": vendor,
        "sku": sku, "product_id": product_id, "customer": customer,
        "financial_status": financial_status, "fulfillment_status": fulfillment_status,
    }
    return {k: v for k, v in values.items() if v not in (None, "")}


# --------------------------------------------------------------------------
# Alimentation du cube
# --------------------------------------------------------------------------
@router.get("/cube/catalog", tags=["cube"], summary="Dimensions et mesures disponibles")
def cube_catalog() -> dict:
    return cube.catalog()


@router.get("/cube/status", tags=["cube"], summary="Volume et fraicheur du cube")
def cube_status(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return warehouse.status(conn)


@router.post("/cube/refresh", tags=["cube"], summary="Charger les commandes Shopify")
async def cube_refresh(
    days: int = Query(90, ge=1, le=730, description="Profondeur d'historique a recharger"),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    """Recharge les `days` derniers jours depuis Shopify.

    Relancer la meme periode ne cree pas de doublons : les lignes sont
    remplacees par leur cle (order_id, line_id). C'est ce qui permet de
    recuperer aussi les remboursements arrives apres coup.
    """
    started_at = datetime.now(timezone.utc).isoformat()
    date_from = (datetime.now(timezone.utc) - timedelta(days=days)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    try:
        orders = await shopify.fetch_orders(created_at_min=date_from.isoformat())
    except shopify.ShopifyNotConfigured as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # erreur reseau ou refus Shopify
        raise HTTPException(status_code=502, detail=f"Appel Shopify echoue : {exc}") from exc

    rows = etl.transform_orders(orders)
    inserted = warehouse.upsert_rows(conn, rows)
    warehouse.record_run(conn, source="shopify", started_at=started_at,
                         date_from=date_from.date().isoformat(),
                         date_to=datetime.now(timezone.utc).date().isoformat(),
                         orders=len(orders), rows=inserted)

    return {"source": "shopify", "orders": len(orders), "rows": inserted,
            "status": warehouse.status(conn)}


@router.post("/cube/seed-demo", tags=["cube"], summary="Remplir le cube avec des donnees fictives")
def cube_seed_demo(
    days: int = Query(120, ge=7, le=730),
    reset: bool = Query(True, description="Vider le cube avant d'inserer"),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    """Donnees de demonstration, pour tester sans Shopify.

    Desactive par defaut : mettre CUBE_DEMO_ENABLED=true dans .env pour l'activer.
    """
    if not CUBE_DEMO_ENABLED:
        raise HTTPException(
            status_code=403,
            detail="Seed de demonstration desactive. Mettre CUBE_DEMO_ENABLED=true dans .env.",
        )

    started_at = datetime.now(timezone.utc).isoformat()
    if reset:
        warehouse.clear(conn)

    orders = generate_orders(days=days)
    rows = etl.transform_orders(orders)
    inserted = warehouse.upsert_rows(conn, rows)
    warehouse.record_run(conn, source="demo", started_at=started_at,
                         date_from=None, date_to=None,
                         orders=len(orders), rows=inserted)

    return {"source": "demo", "orders": len(orders), "rows": inserted,
            "status": warehouse.status(conn)}


# --------------------------------------------------------------------------
# Lecture du cube
# --------------------------------------------------------------------------
@router.get("/cube/query", tags=["cube"], summary="Interroger le cube")
def cube_query(
    dimensions: str = Query("", description="Ex : month,channel (vide = total global)"),
    measures: str = Query("net_sales,orders,units", description="Ex : net_sales,orders"),
    date_from: str | None = Query(None, description="AAAA-MM-JJ"),
    date_to: str | None = Query(None, description="AAAA-MM-JJ"),
    order_by: str | None = Query(None),
    order_dir: str = Query("desc", pattern="^(asc|desc|ASC|DESC)$"),
    limit: int = Query(200, ge=1, le=5000),
    include_cancelled: bool = Query(False),
    filters: dict = Depends(collect_filters),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    if not date_from or not date_to:
        date_from, date_to = kpi.default_period()
    try:
        return cube.query(
            conn,
            dimensions=cube.parse_list(dimensions),
            measures=cube.parse_list(measures, cube.DEFAULT_MEASURES),
            date_from=date_from, date_to=date_to, filters=filters,
            order_by=order_by, order_dir=order_dir, limit=limit,
            include_cancelled=include_cancelled,
        )
    except cube.CubeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/kpi", tags=["kpi"], summary="Tableau de bord KPI avec comparaison")
def kpi_snapshot(
    date_from: str | None = Query(None, description="AAAA-MM-JJ (defaut : 30 derniers jours)"),
    date_to: str | None = Query(None, description="AAAA-MM-JJ"),
    compare: bool = Query(True, description="Comparer a la periode precedente"),
    filters: dict = Depends(collect_filters),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    try:
        return kpi.snapshot(conn, date_from=date_from, date_to=date_to,
                            filters=filters, compare=compare)
    except cube.CubeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/kpi/timeseries", tags=["kpi"], summary="Evolution d'une mesure dans le temps")
def kpi_timeseries(
    measure: str = Query("net_sales"),
    granularity: str = Query("day", pattern="^(day|week|month|year)$"),
    date_from: str | None = Query(None),
    date_to: str | None = Query(None),
    filters: dict = Depends(collect_filters),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    try:
        return kpi.timeseries(conn, measure=measure, granularity=granularity,
                              date_from=date_from, date_to=date_to, filters=filters)
    except cube.CubeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/kpi/top", tags=["kpi"], summary="Classement (top produits, villes, canaux...)")
def kpi_top(
    dimension: str = Query("product"),
    measure: str = Query("net_sales"),
    limit: int = Query(10, ge=1, le=100),
    date_from: str | None = Query(None),
    date_to: str | None = Query(None),
    filters: dict = Depends(collect_filters),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    try:
        return kpi.top(conn, dimension=dimension, measure=measure, limit=limit,
                       date_from=date_from, date_to=date_to, filters=filters)
    except cube.CubeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
