# Labelnou Backend

FastAPI backend for Labelnou — Shopify + WhatsApp integration.

## Setup

### 1. Create and activate the virtual environment

```bash
# Windows
py -3 -m venv venv
venv\Scripts\activate

# macOS / Linux
python3 -m venv venv
source venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure environment variables

Fill in the values in `.env`:

| Variable | Description |
|---|---|
| `SHOPIFY_CLIENT_ID` | Shopify app client ID |
| `SHOPIFY_CLIENT_SECRET` | Shopify app client secret |
| `SHOPIFY_SHOP_DOMAIN` | `labelnou.myshopify.com` |
| `SHOPIFY_API_VERSION` | API version (e.g. `2026-04`) |
| `SHOPIFY_ACCESS_TOKEN` | Shopify Admin API access token |
| `WHATSAPP_TOKEN` | WhatsApp Cloud API token |
| `WHATSAPP_PHONE_ID` | WhatsApp Phone Number ID |
| `PORT` | Server port (default: `3457`) |
| `CUBE_DB_PATH` | SQLite file holding the data cube (default: `data/cube.db`) |
| `CUBE_DEMO_ENABLED` | `true` to allow `POST /cube/seed-demo` (default: `false`) |
| `DEFAULT_CURRENCY` | Currency shown when the cube is empty (default: `TND`) |

### 4. Run the server

```bash
py -3 main.py
```

Or with uvicorn directly:

```bash
uvicorn main:app --host 0.0.0.0 --port 3457 --reload
```

### API Docs

Once running, visit: http://localhost:3457/docs

## Data cube & KPI

Sales analytics built on top of the Shopify orders: a fact table (one row per
order line item) that can be sliced by any dimension, plus KPIs with
period-over-period comparison.

**New here? Read [`docs/DATA_CUBE_KPI.md`](docs/DATA_CUBE_KPI.md)** — it explains
what Data / Cube / KPI mean and how this implementation works, in French.

### Try it without Shopify

```bash
pip install -r requirements-dev.txt
python3 seed_demo.py 120     # 120 days of fake orders
python3 main.py              # then open http://localhost:3457/docs
```

### Load real Shopify data

```bash
curl -X POST "http://localhost:3457/cube/refresh?days=90"
```

Reloading the same window is safe — rows are replaced by their
`(order_id, line_id)` key, which is also how late refunds get picked up.

### Endpoints

| Endpoint | Description |
|---|---|
| `GET /cube/catalog` | Available dimensions, measures and filters |
| `GET /cube/status` | Row count, covered period, last refresh |
| `POST /cube/refresh?days=90` | Load Shopify orders into the cube |
| `POST /cube/seed-demo?days=120` | Fill with fake data (requires `CUBE_DEMO_ENABLED=true`) |
| `GET /cube/query` | Any dimensions × measures slice |
| `GET /kpi` | KPI dashboard with previous-period comparison |
| `GET /kpi/timeseries` | One measure over time (day/week/month/year) |
| `GET /kpi/top` | Ranking (top products, cities, channels…) |

```bash
curl "localhost:3457/cube/query?dimensions=month,channel&measures=net_sales,orders,aov"
curl "localhost:3457/kpi?date_from=2026-08-01&date_to=2026-08-31"
curl "localhost:3457/kpi/top?dimension=product&limit=10"
```

Filters (`channel`, `city`, `country`, `vendor`, `sku`, `product_id`, `customer`,
`financial_status`, `fulfillment_status`) work on every read endpoint.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

`test_shopify.py` at the repo root is a manual connectivity script, not a test —
`pytest.ini` limits collection to `tests/`.
