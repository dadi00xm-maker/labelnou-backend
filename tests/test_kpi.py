"""Les KPI : valeur, periode precedente, variation."""
from datetime import date, timedelta

import pytest

from app import kpi


def test_periode_precedente_de_meme_longueur():
    assert kpi.previous_period("2026-08-01", "2026-08-31") == ("2026-07-01", "2026-07-31")
    assert kpi.previous_period("2026-08-10", "2026-08-16") == ("2026-08-03", "2026-08-09")


def test_snapshot_contient_tous_les_kpi(conn):
    snapshot = kpi.snapshot(conn)
    cles = {item["key"] for item in snapshot["kpis"]}
    assert cles == {d["key"] for d in kpi.KPI_CATALOG}
    assert snapshot["comparison_period"] is not None
    assert snapshot["currency"] == "TND"


def test_snapshot_sans_comparaison(conn):
    snapshot = kpi.snapshot(conn, compare=False)
    assert snapshot["comparison_period"] is None
    assert all(item["previous"] is None for item in snapshot["kpis"])


def test_variation_calculee(conn):
    date_to = date.today()
    date_from = date_to - timedelta(days=13)
    snapshot = kpi.snapshot(conn, date_from=date_from.isoformat(), date_to=date_to.isoformat())
    ca = next(item for item in snapshot["kpis"] if item["key"] == "net_sales")
    assert ca["previous"] > 0
    attendu = (ca["value"] - ca["previous"]) / ca["previous"] * 100
    assert ca["delta_pct"] == pytest.approx(attendu, abs=0.01)


def test_timeseries_sans_trou(conn):
    date_to = date.today()
    date_from = date_to - timedelta(days=29)
    serie = kpi.timeseries(conn, granularity="day", date_from=date_from.isoformat(),
                           date_to=date_to.isoformat())
    assert len(serie["points"]) == 30
    assert serie["points"][0]["day"] == date_from.isoformat()
    assert serie["total"] == pytest.approx(
        round(sum(point["net_sales"] for point in serie["points"]), 3), abs=0.01
    )


def test_top_produits_trie_et_partage_100(conn):
    top = kpi.top(conn, dimension="product", measure="net_sales", limit=6)
    valeurs = [row["net_sales"] for row in top["rows"]]
    assert valeurs == sorted(valeurs, reverse=True)
    assert sum(row["share_pct"] for row in top["rows"]) == pytest.approx(100, abs=0.5)
