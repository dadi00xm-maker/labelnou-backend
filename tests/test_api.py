"""Les routes HTTP repondent et restent coherentes avec le cube."""
import pytest
from fastapi.testclient import TestClient

from main import app


@pytest.fixture
def client(seeded_db):
    return TestClient(app)


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_catalog(client):
    catalog = client.get("/cube/catalog").json()
    assert "month" in catalog["dimensions"]
    assert "net_sales" in catalog["measures"]


def test_status(client):
    status = client.get("/cube/status").json()
    assert status["rows"] > 0
    assert status["first_day"] <= status["last_day"]


def test_query_par_canal(client):
    response = client.get("/cube/query", params={
        "dimensions": "channel", "measures": "net_sales,orders", "limit": 10,
    })
    body = response.json()
    assert response.status_code == 200
    assert body["rows"]
    assert set(body["rows"][0]) == {"channel", "net_sales", "orders"}


def test_query_dimension_invalide(client):
    response = client.get("/cube/query", params={"dimensions": "prix_du_the"})
    assert response.status_code == 400
    assert "inconnue" in response.json()["detail"]


def test_kpi(client):
    body = client.get("/kpi").json()
    assert len(body["kpis"]) == 8
    assert body["period"]["from"] < body["period"]["to"]


def test_kpi_filtre_par_canal(client):
    total = client.get("/kpi", params={"compare": False}).json()
    web = client.get("/kpi", params={"compare": False, "channel": "web"}).json()
    valeur = {item["key"]: item["value"] for item in total["kpis"]}["net_sales"]
    valeur_web = {item["key"]: item["value"] for item in web["kpis"]}["net_sales"]
    assert 0 < valeur_web < valeur


def test_timeseries(client):
    body = client.get("/kpi/timeseries", params={"granularity": "month"}).json()
    assert body["measure"] == "net_sales"
    assert body["points"]


def test_top(client):
    body = client.get("/kpi/top", params={"dimension": "city", "limit": 3}).json()
    assert len(body["rows"]) == 3
    assert "share_pct" in body["rows"][0]
