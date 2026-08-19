"""Client Shopify : recuperation des commandes via l'Admin REST API."""
import re

import httpx

from app.config import (
    SHOPIFY_ACCESS_TOKEN,
    SHOPIFY_API_VERSION,
    SHOPIFY_SHOP_DOMAIN,
)

NEXT_LINK = re.compile(r'<([^>]+)>;\s*rel="next"')


class ShopifyNotConfigured(RuntimeError):
    """Levee quand le domaine ou le token Shopify manque dans le .env."""


def _headers() -> dict:
    return {
        "X-Shopify-Access-Token": SHOPIFY_ACCESS_TOKEN,
        "Content-Type": "application/json",
    }


def is_configured() -> bool:
    return bool(SHOPIFY_SHOP_DOMAIN and SHOPIFY_ACCESS_TOKEN)


async def fetch_orders(created_at_min: str, created_at_max: str | None = None,
                       max_pages: int = 50) -> list[dict]:
    """Recupere les commandes creees entre deux dates (ISO 8601).

    Shopify pagine par 250 : l'URL de la page suivante est dans l'en-tete Link.
    """
    if not is_configured():
        raise ShopifyNotConfigured(
            "SHOPIFY_SHOP_DOMAIN et SHOPIFY_ACCESS_TOKEN doivent etre definis dans .env"
        )

    url = (
        f"https://{SHOPIFY_SHOP_DOMAIN}/admin/api/{SHOPIFY_API_VERSION}/orders.json"
        f"?status=any&limit=250&created_at_min={created_at_min}"
    )
    if created_at_max:
        url += f"&created_at_max={created_at_max}"

    orders: list[dict] = []
    async with httpx.AsyncClient(timeout=30.0) as client:
        for _ in range(max_pages):
            response = await client.get(url, headers=_headers())
            response.raise_for_status()
            orders.extend(response.json().get("orders", []))

            match = NEXT_LINK.search(response.headers.get("Link", ""))
            if not match:
                break
            url = match.group(1)

    return orders
