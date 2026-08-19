"""Configuration centralisee : tout ce qui vient des variables d'environnement."""
import os

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SHOPIFY_SHOP_DOMAIN = os.getenv("SHOPIFY_SHOP_DOMAIN")
SHOPIFY_API_VERSION = os.getenv("SHOPIFY_API_VERSION", "2026-04")
SHOPIFY_ACCESS_TOKEN = os.getenv("SHOPIFY_ACCESS_TOKEN")

# Fichier SQLite qui contient le cube (table de faits + historique des chargements).
CUBE_DB_PATH = os.getenv("CUBE_DB_PATH", os.path.join(BASE_DIR, "data", "cube.db"))

# Devise affichee dans les reponses KPI quand le cube est vide.
DEFAULT_CURRENCY = os.getenv("DEFAULT_CURRENCY", "TND")

PORT = int(os.getenv("PORT", 3457))


def _flag(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


# Le seed de donnees de demonstration est desactive par defaut : il ne doit jamais
# tourner en production. Mettre CUBE_DEMO_ENABLED=true en local pour l'autoriser.
CUBE_DEMO_ENABLED = _flag("CUBE_DEMO_ENABLED")
