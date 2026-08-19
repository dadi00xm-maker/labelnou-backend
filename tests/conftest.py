"""Configuration des tests : le cube de test vit dans un fichier temporaire."""
import os
import tempfile

# Doit etre defini AVANT l'import de app.config (qui lit les variables d'env).
TEST_DB = os.path.join(tempfile.mkdtemp(prefix="labelnou-cube-"), "cube.db")
os.environ["CUBE_DB_PATH"] = TEST_DB
os.environ["CUBE_DEMO_ENABLED"] = "true"

import pytest  # noqa: E402

from app import etl, warehouse  # noqa: E402
from app.demo import generate_orders  # noqa: E402


@pytest.fixture(scope="session")
def seeded_db() -> str:
    """Un cube rempli de 60 jours de commandes fictives."""
    conn = warehouse.connect(TEST_DB)
    warehouse.clear(conn)
    warehouse.upsert_rows(conn, etl.transform_orders(generate_orders(days=60, seed=7)))
    conn.close()
    return TEST_DB


@pytest.fixture
def conn(seeded_db):
    connection = warehouse.connect(seeded_db)
    yield connection
    connection.close()
