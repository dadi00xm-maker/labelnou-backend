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
