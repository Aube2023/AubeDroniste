"""Image d'illustration des appareils sans photo (2026-12-28).

Un drone déclaré sans photo affiche l'image de sa famille (dessinée chez nous,
static/img/drones/<famille>.webp), marquée « Illustration » ; la vraie photo du
pilote la remplace dès qu'elle existe.
"""
import os

import pytest

import services

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.mark.parametrize("categorie, marque, modele, famille", [
    ("inspection", "DJI", "Matrice 4T", "compact"),
    ("rtk", "DJI", "Matrice 4E", "compact"),
    ("inspection", "DJI", "Matrice 300 RTK", "enterprise"),
    ("inspection", "DJI", "Matrice 350 RTK", "enterprise"),
    ("micro", "DJI", "Mini 5 Pro", "micro"),
    ("loisir", "DJI", "Avata 2", "cinewhoop"),
    ("loisir", "Axisflying", "Manta 5 SE", "fpv"),
    ("agri", "DJI", "Agras T40", "agri"),
    ("rtk", "DJI", "Phantom 4 RTK", "survey"),
    ("rtk", "Wingtra", "WingtraOne GEN II", "vtol"),
    ("cinema", "DJI", "Inspire 3", "cinema"),
    ("pro_camera", "DJI AIR 3S", "", "compact"),
    # Modèle inconnu ou vide : la catégorie décide.
    ("livraison", "", "", "cargo"),
    ("rtk", "Maison", "Prototype X", "survey"),
    ("loisir", "", "", "fpv"),
    ("", "", "", "compact"),
])
def test_famille_choisie(categorie, marque, modele, famille):
    assert services.drone_illustration({"category": categorie, "brand": marque, "model": modele}) == famille


def test_chaque_famille_a_son_image():
    for famille in services.DRONE_ILLUSTRATIONS:
        chemin = os.path.join(RACINE, "static", "img", "drones", famille + ".webp")
        assert os.path.getsize(chemin) > 5000, chemin


def test_fiche_publique_montre_l_illustration_puis_la_vraie_photo(client, pilot_user):
    uid = pilot_user["id"]
    did = services.add_drone(uid, category="inspection", brand="DJI", model="Matrice 4T")
    html = client.get(f"/pilotes/{uid}").get_data(as_text=True)
    assert "/static/img/drones/compact.webp" in html
    assert 'class="fleet-illu"' in html
    services.set_drone_photo(did, uid, "uploads/drones/vrai.jpg")
    html = client.get(f"/pilotes/{uid}").get_data(as_text=True)
    assert "/static/img/drones/compact.webp" not in html
    assert 'class="fleet-illu"' not in html
