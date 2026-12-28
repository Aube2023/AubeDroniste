"""Vraies photos de modèles de drones pour les appareils sans photo du pilote.

Photos libres de Wikimedia Commons (CC0, domaine public, CC BY, CC BY-SA),
recadrées en 16:10 par tools/drones_photos_commons.py et rangées dans
static/img/drones/modeles/<slug>.webp. L'auteur et la licence sont affichés
sur la carte (obligation des licences CC BY et CC BY-SA ; recadrage signalé).
Jamais de photo de fabricant : elles ne sont pas libres.

Un modèle sans photo ici garde l'illustration 3D de sa famille
(services.drone_illustration).
"""
import re

# Ordre important : le plus précis d'abord (Mavic 3 Enterprise avant Mavic 3,
# Air 3S avant Air 3, Air 2S avant Mavic Air 2).
MOTIFS = [
    ("mavic-3-enterprise", r"mavic\s*3\s*(e|t|m|enterprise|entreprise|thermal|thermique|multispectral)\b|mavic\s*3[etm]\b|\bm3[etm]\b"),
    ("mavic-3-pro", r"mavic\s*3\s*pro"),
    ("mavic-3", r"mavic\s*3\b"),
    ("mavic-4-pro", r"mavic\s*4"),
    ("matrice-4", r"matrice\s*4\s*(t|e|td|enterprise|entreprise)?\b(?!\d)"),
    ("matrice-300", r"matrice\s*300|\bm300\b"),
    ("matrice-350", r"matrice\s*350|\bm350\b"),
    ("mini-4-pro", r"mini\s*4\s*pro"),
    ("mini-4k", r"mini\s*4\s*k\b"),
    ("mini-5-pro", r"mini\s*5"),
    ("avata-2", r"avata\s*2"),
    ("air-3s", r"\bair\s*3\s*s\b"),
    ("air-3", r"\bair\s*3\b"),
    ("air-2s", r"\bair\s*2\s*s\b"),
    ("mavic-air-2", r"\bair\s*2\b"),
]

# Crédits imprimés par tools/drones_photos_commons.py importer.
PHOTOS = {
    "matrice-4": {"auteur": "Blsar-sar", "licence": "CC BY-SA 4.0", "licence_url": "https://creativecommons.org/licenses/by-sa/4.0", "page": "https://commons.wikimedia.org/wiki/File:BLSAR-Matrice-4T_(cropped).jpg"},
    "mavic-4-pro": {"auteur": "Hayden Soloviev", "licence": "CC BY 4.0", "licence_url": "https://creativecommons.org/licenses/by/4.0", "page": "https://commons.wikimedia.org/wiki/File:DJI_Mavic_4_Pro_Drone_in_Flight_Napeague_New_York.jpg"},
    "matrice-300": {"auteur": "Natochannel", "licence": "Public domain", "licence_url": "", "page": "https://commons.wikimedia.org/wiki/File:Romanian_DJI_Matrice_300,_Eastern_Phoenix_2026_exercise.jpg"},
    "matrice-350": {"auteur": "Superbass", "licence": "CC BY-SA 4.0", "licence_url": "https://creativecommons.org/licenses/by-sa/4.0", "page": "https://commons.wikimedia.org/wiki/File:2025-07-10-Waldbrand%C3%BCbung-3625.jpg"},
    "mavic-3-pro": {"auteur": "A.BourgeoisP", "licence": "CC BY 4.0", "licence_url": "https://creativecommons.org/licenses/by/4.0", "page": "https://commons.wikimedia.org/wiki/File:2024-10-_DJI_Mavic_3_Pro_-_03.jpg"},
    "mavic-3": {"auteur": "C.Stadler/Bwag", "licence": "CC BY-SA 4.0", "licence_url": "https://creativecommons.org/licenses/by-sa/4.0", "page": "https://commons.wikimedia.org/wiki/File:DJI_-_Drohne_Mavic_3.JPG"},
    "mini-4-pro": {"auteur": "Jacek Halicki", "licence": "CC BY-SA 4.0", "licence_url": "https://creativecommons.org/licenses/by-sa/4.0", "page": "https://commons.wikimedia.org/wiki/File:2024_Dron_DJI_Mini_4_Pro_(13).jpg"},
    "mini-4k": {"auteur": "ZLEA", "licence": "CC BY-SA 4.0", "licence_url": "https://creativecommons.org/licenses/by-sa/4.0", "page": "https://commons.wikimedia.org/wiki/File:DJI_MT2PD_Mini_4K_(3-1-2026).jpg"},
    "mini-5-pro": {"auteur": "Zefke", "licence": "CC BY-SA 4.0", "licence_url": "https://creativecommons.org/licenses/by-sa/4.0", "page": "https://commons.wikimedia.org/wiki/File:DJI_Mini_5_Pro_in_de_lucht.jpg"},
    "avata-2": {"auteur": "Fumikas Sagisavas", "licence": "CC0", "licence_url": "https://creativecommons.org/publicdomain/zero/1.0/", "page": "https://commons.wikimedia.org/wiki/File:DJI_AVATA_2_cropped.jpg"},
    "air-3": {"auteur": "Jacek Halicki", "licence": "CC BY-SA 4.0", "licence_url": "https://creativecommons.org/licenses/by-sa/4.0", "page": "https://commons.wikimedia.org/wiki/File:2024_Dron_DJI_Air_3_(02).jpg"},
    "air-3s": {"auteur": "Jacek Halicki", "licence": "CC BY-SA 4.0", "licence_url": "https://creativecommons.org/licenses/by-sa/4.0", "page": "https://commons.wikimedia.org/wiki/File:2024_Dron_DJI_Air_3S_(3).jpg"},
    "mavic-air-2": {"auteur": "C.Stadler/Bwag", "licence": "CC BY-SA 4.0", "licence_url": "https://creativecommons.org/licenses/by-sa/4.0", "page": "https://commons.wikimedia.org/wiki/File:DJI_-_Drohne_Mavic_Air_2_(b).JPG"},
    "air-2s": {"auteur": "Bidgee", "licence": "CC BY-SA 3.0 AU", "licence_url": "https://creativecommons.org/licenses/by-sa/3.0/au/", "page": "https://commons.wikimedia.org/wiki/File:DJI_Air_2S_in_flight_(cropped).jpg"},
    "mavic-3-enterprise": {"auteur": "ZLEA", "licence": "CC BY-SA 4.0", "licence_url": "https://creativecommons.org/licenses/by-sa/4.0", "page": "https://commons.wikimedia.org/wiki/File:DJI_M3T_Mavic_3T_Thermal_(FA3TEKXHYY)_(4-9-2024).jpg"},
}

# Marques dont les noms de modèle pourraient croiser ceux de DJI (« Air 2 »…).
_AUTRES_MARQUES = re.compile(r"autel|parrot|skydio|hubsan|potensic|holy\s*stone|ryze|betafpv|axisflying|aeotic|fimi|xag|wingtra")


def photo_modele(drone: dict) -> "str | None":
    """Slug de la vraie photo du modèle déclaré, ou None."""
    marque = (drone.get("brand") or "").lower()
    texte = f"{marque} {drone.get('model') or ''}".lower()
    if not texte.strip() or _AUTRES_MARQUES.search(marque):
        return None
    for slug, motif in MOTIFS:
        if re.search(motif, texte):
            return slug
    return None
