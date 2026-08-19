import os

from dotenv import load_dotenv
from fastapi import FastAPI

from app.api import router as cube_router

load_dotenv()

app = FastAPI(
    title="Labelnou Backend",
    version="1.1.0",
    description=(
        "Backend Labelnou : Shopify + WhatsApp, avec un data cube des ventes "
        "et des KPI. Voir docs/DATA_CUBE_KPI.md pour les explications."
    ),
)

SHOPIFY_SHOP_DOMAIN = os.getenv("SHOPIFY_SHOP_DOMAIN")
SHOPIFY_API_VERSION = os.getenv("SHOPIFY_API_VERSION")
PORT = int(os.getenv("PORT", 3457))

app.include_router(cube_router)


@app.get("/health")
def health_check():
    return {"status": "ok", "shop": SHOPIFY_SHOP_DOMAIN}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=PORT, reload=True)
