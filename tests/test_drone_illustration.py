"""Image d'illustration des appareils sans photo (2026-12-28).

Un drone déclaré sans photo affiche l'image de sa famille (dessinée chez nous,
static/img/drones/<famille>.webp), marquée « Illustration » ; la vraie photo du
pilote la remplace dès qu'elle existe.
"""
import os

import pytest

import drone_photos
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


def test_fiche_publique_montre_la_photo_du_modele_puis_la_vraie_photo(client, pilot_user):
    uid = pilot_user["id"]
    did = services.add_drone(uid, category="inspection", brand="DJI", model="Matrice 4T")
    html = client.get(f"/pilotes/{uid}").get_data(as_text=True)
    assert "/static/img/drones/modeles/matrice-4.webp" in html
    assert 'class="fleet-illu"' in html
    # Crédit obligatoire (CC BY-SA) : auteur, licence et lien vers le fichier Commons.
    assert 'class="fleet-credit"' in html and "Blsar-sar · CC BY-SA 4.0" in html
    assert "commons.wikimedia.org/wiki/File:BLSAR-Matrice-4T" in html
    services.set_drone_photo(did, uid, "uploads/drones/vrai.jpg")
    html = client.get(f"/pilotes/{uid}").get_data(as_text=True)
    assert "modeles/matrice-4.webp" not in html
    assert 'class="fleet-illu"' not in html and 'class="fleet-credit"' not in html


def test_modele_sans_photo_libre_garde_l_illustration(client, pilot_user):
    uid = pilot_user["id"]
    services.add_drone(uid, category="rtk", brand="Autel", model="EVO II Pro RTK V3")
    html = client.get(f"/pilotes/{uid}").get_data(as_text=True)
    assert "/static/img/drones/compact.webp" in html
    assert 'class="fleet-illu"' in html and 'class="fleet-credit"' not in html


@pytest.mark.parametrize("marque,modele,slug", [
    ("DJI", "MATRICE 4T", "matrice-4"),
    ("DJI", "Matrice 4E", "matrice-4"),
    ("DJI", "Matrice 4 entreprise", "matrice-4"),
    ("DJI", "Matrice 400", None),
    ("DJI", "Matrice 5T RTK", None),
    ("DJI", "Matrice 300 RTK", "matrice-300"),
    ("DJI", "Matrice 350 RTK", "matrice-350"),
    ("", "Mavic 3 Entreprise", "mavic-3-enterprise"),
    ("DJI", "Mavic 3 Thermal", "mavic-3-enterprise"),
    ("DJI", "Mavic 3T con modulo RTK", "mavic-3-enterprise"),
    ("DJI", "Mavic 3 Pro", "mavic-3-pro"),
    ("DJI", "Mavic 3 Classic", "mavic-3"),
    ("DJI", "Mavic 4 pro", "mavic-4-pro"),
    ("DJI", "Mini 4 Pro", "mini-4-pro"),
    ("DJI", "Mini 4K", "mini-4k"),
    ("DJI", "Mini 5 Pro", "mini-5-pro"),
    ("DJI", "Avata 2", "avata-2"),
    ("DJI", "Avata", None),
    ("DJI AIR 3S", "", "air-3s"),
    ("DJI", "Mavic air 3s", "air-3s"),
    ("DJI", "Air 3", "air-3"),
    ("DJI", "mavic air 2s", "air-2s"),
    ("DJI", "mavic air 2", "mavic-air-2"),
    ("Autel", "EVO II Pro RTK V3 (6K)", None),
    ("BetaFPV", "Pavo 20 Pro II O4", None),
    ("", "", None),
])
def test_photo_du_modele(marque, modele, slug):
    assert drone_photos.photo_modele({"brand": marque, "model": modele}) == slug


def test_chaque_photo_de_modele_existe_et_a_son_credit():
    slugs = {slug for slug, _ in drone_photos.MOTIFS}
    assert slugs == set(drone_photos.PHOTOS)
    for slug, credit in drone_photos.PHOTOS.items():
        chemin = os.path.join(RACINE, "static", "img", "drones", "modeles", slug + ".webp")
        assert os.path.getsize(chemin) > 10000, chemin
        assert credit["auteur"] and credit["licence"] and credit["page"].startswith("https://commons.wikimedia.org/wiki/File:")
        assert "NC" not in credit["licence"] and "ND" not in credit["licence"]
