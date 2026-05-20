import os
import secrets
import httpx
import uvicorn
from dotenv import load_dotenv, set_key
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse

load_dotenv()

SHOPIFY_CLIENT_ID = os.getenv("SHOPIFY_CLIENT_ID")
SHOPIFY_CLIENT_SECRET = os.getenv("SHOPIFY_CLIENT_SECRET")
SHOPIFY_SHOP_DOMAIN = os.getenv("SHOPIFY_SHOP_DOMAIN")

ENV_FILE = os.path.join(os.path.dirname(__file__), ".env")

SCOPES = ",".join([
    "read_products", "write_products",
    "read_orders", "write_orders",
    "read_customers", "write_customers",
    "read_inventory", "write_inventory",
    "read_discounts", "write_discounts",
    "read_analytics", "read_reports",
    "read_locations",
    "read_content", "write_content",
    "read_draft_orders", "write_draft_orders",
    "read_price_rules", "write_price_rules",
    "read_shipping",
])

REDIRECT_URI = "http://localhost:3457/callback"
state = "labelnou2026secure"

auth_url = (
    f"https://{SHOPIFY_SHOP_DOMAIN}/admin/oauth/authorize"
    f"?client_id={SHOPIFY_CLIENT_ID}"
    f"&scope={SCOPES}"
    f"&redirect_uri={REDIRECT_URI}"
    f"&state={state}"
)

print("\n=== Shopify OAuth Installation ===")
print(f"Nonce (state) : {state}")
print(f"\nOuvrez cette URL dans votre navigateur pour autoriser l'app :\n\n{auth_url}\n")

app = FastAPI()


@app.get("/callback", response_class=HTMLResponse)
async def callback(request: Request):
    params = request.query_params
    received_state = params.get("state")
    code = params.get("code")
    error = params.get("error")

    if error:
        return HTMLResponse(
            content=f"<h2>Erreur Shopify : {error}</h2>",
            status_code=400,
        )

    if received_state != state:
        return HTMLResponse(
            content="<h2>Erreur : state invalide (possible CSRF).</h2>",
            status_code=403,
        )

    if not code:
        return HTMLResponse(
            content="<h2>Erreur : parametre 'code' manquant.</h2>",
            status_code=400,
        )

    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"https://{SHOPIFY_SHOP_DOMAIN}/admin/oauth/access_token",
            json={
                "client_id": SHOPIFY_CLIENT_ID,
                "client_secret": SHOPIFY_CLIENT_SECRET,
                "code": code,
            },
        )

    if response.status_code != 200:
        return HTMLResponse(
            content=f"<h2>Erreur lors de l'echange du token : {response.text}</h2>",
            status_code=500,
        )

    data = response.json()
    access_token = data.get("access_token")

    set_key(ENV_FILE, "SHOPIFY_ACCESS_TOKEN", access_token)

    print(f"\n✓ Access token obtenu et sauvegarde dans .env")
    print(f"  SHOPIFY_ACCESS_TOKEN={access_token}\n")

    return HTMLResponse(content=f"""
<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8">
  <title>Installation réussie</title>
  <style>
    body {{ font-family: Arial, sans-serif; display: flex; justify-content: center;
           align-items: center; height: 100vh; margin: 0; background: #f4f6f8; }}
    .card {{ background: white; padding: 2rem 3rem; border-radius: 12px;
             box-shadow: 0 4px 20px rgba(0,0,0,.1); text-align: center; max-width: 500px; }}
    h1 {{ color: #008060; }}
    code {{ background: #f0f0f0; padding: .3rem .6rem; border-radius: 4px;
            font-size: .9rem; word-break: break-all; }}
    p {{ color: #555; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>✅ Installation réussie !</h1>
    <p>L'application a été autorisée sur <strong>{SHOPIFY_SHOP_DOMAIN}</strong>.</p>
    <p>Access token :</p>
    <code>{access_token}</code>
    <p style="margin-top:1.5rem;font-size:.85rem;color:#999;">
      Le token a été sauvegardé dans votre fichier <strong>.env</strong>.<br>
      Vous pouvez fermer cette fenêtre.
    </p>
  </div>
</body>
</html>
""")


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=3457)
