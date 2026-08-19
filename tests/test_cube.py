"""Le cube doit rester coherent quel que soit le decoupage choisi."""
import pytest

from app import cube


def test_somme_des_jours_egale_le_total(conn):
    result = cube.query(conn, dimensions=["day"], measures=["net_sales"], limit=5000)
    somme = round(sum(row["net_sales"] for row in result["rows"]), 3)
    assert somme == pytest.approx(result["totals"]["net_sales"], abs=0.01)


def test_meme_total_quel_que_soit_l_axe(conn):
    par_canal = cube.query(conn, dimensions=["channel"], measures=["net_sales"])
    par_ville = cube.query(conn, dimensions=["city"], measures=["net_sales"])
    assert round(sum(r["net_sales"] for r in par_canal["rows"]), 2) == pytest.approx(
        round(sum(r["net_sales"] for r in par_ville["rows"]), 2), abs=0.01
    )


def test_commandes_comptees_sans_doublon(conn):
    total = cube.totals(conn, measures=["orders"])["orders"]
    lignes = conn.execute("SELECT COUNT(*) FROM fact_sales WHERE is_cancelled = 0").fetchone()[0]
    assert 0 < total <= lignes


def test_le_filtre_reduit_le_total(conn):
    total = cube.totals(conn, measures=["net_sales"])["net_sales"]
    web = cube.totals(conn, measures=["net_sales"], filters={"channel": "web"})["net_sales"]
    assert 0 < web < total


def test_les_commandes_annulees_sont_exclues_par_defaut(conn):
    sans = cube.totals(conn, measures=["orders"])["orders"]
    avec = cube.totals(conn, measures=["orders"], include_cancelled=True)["orders"]
    assert avec > sans


def test_panier_moyen_coherent(conn):
    valeurs = cube.totals(conn, measures=["net_sales", "orders", "aov"])
    assert valeurs["aov"] == pytest.approx(valeurs["net_sales"] / valeurs["orders"], abs=0.01)


def test_dimension_inconnue_rejetee(conn):
    with pytest.raises(cube.CubeError):
        cube.query(conn, dimensions=["couleur_preferee"], measures=["net_sales"])


def test_filtre_inconnu_rejete(conn):
    with pytest.raises(cube.CubeError):
        cube.totals(conn, filters={"'; DROP TABLE fact_sales; --": "x"})


def test_parse_list():
    assert cube.parse_list("day, channel ") == ["day", "channel"]
    assert cube.parse_list("", ["net_sales"]) == ["net_sales"]
