import os
import httpx
from dotenv import load_dotenv

load_dotenv()

SHOPIFY_SHOP_DOMAIN = os.getenv("SHOPIFY_SHOP_DOMAIN")
SHOPIFY_API_VERSION = os.getenv("SHOPIFY_API_VERSION")
SHOPIFY_ACCESS_TOKEN = os.getenv("SHOPIFY_ACCESS_TOKEN")

url = f"https://{SHOPIFY_SHOP_DOMAIN}/admin/api/{SHOPIFY_API_VERSION}/products.json?limit=5"
headers = {
    "X-Shopify-Access-Token": SHOPIFY_ACCESS_TOKEN,
    "Content-Type": "application/json",
}

try:
    response = httpx.get(url, headers=headers)

    if response.status_code == 200:
        products = response.json().get("products", [])
        print("✅ Connexion Shopify réussie !")
        print(f"   Produits récupérés : {len(products)}\n")

        for p in products:
            first_variant = p.get("variants", [{}])[0]
            price = first_variant.get("price", "N/A")
            stock = sum(v.get("inventory_quantity", 0) for v in p.get("variants", []))
            print(f"  ID     : {p['id']}")
            print(f"  Titre  : {p['title']}")
            print(f"  Status : {p.get('status', 'N/A')}")
            print(f"  Prix   : {price} {p.get('variants', [{}])[0].get('currency', '')}")
            print(f"  Stock  : {stock}")
            print("  " + "-" * 40)
    else:
        print("❌ Erreur connexion Shopify")
        print(f"   Status : {response.status_code}")
        print(f"   Réponse : {response.text}")

except httpx.RequestError as e:
    print(f"❌ Erreur réseau : {e}")
