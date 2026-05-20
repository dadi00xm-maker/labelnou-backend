import os
from fastapi import FastAPI
from dotenv import load_dotenv

load_dotenv()

app = FastAPI(title="Labelnou Backend", version="1.0.0")

SHOPIFY_SHOP_DOMAIN = os.getenv("SHOPIFY_SHOP_DOMAIN")
SHOPIFY_API_VERSION = os.getenv("SHOPIFY_API_VERSION")
PORT = int(os.getenv("PORT", 3457))


@app.get("/health")
def health_check():
    return {"status": "ok", "shop": SHOPIFY_SHOP_DOMAIN}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=PORT, reload=True)
