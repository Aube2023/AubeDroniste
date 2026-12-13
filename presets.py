"""Images toutes faites des fiches : couvertures paysage et avatars (2026-12-12).

Les SVG sont dessinés par tools/papiers_peints.py dans static/img/preset/.
Un choix est rangé dans users.cover_path / users.avatar_path sous la forme
« preset/couvertures/<nom>.svg » ou « preset/avatars/<nom>.svg » : thumbs.url
les sert depuis /static, et _remove_upload ne les efface jamais (pas « uploads/ »).
Ajouter un dessin : le coder dans tools/papiers_peints.py, relancer, puis ajouter
son nom ici.
"""
from typing import Optional

COVERS = ("aube", "nuit", "montagnes", "lac", "foret", "desert", "ocean", "ville", "champs", "topo")
# Personnes : des icônes du métier. Organisations : des bâtiments.
AVATARS = ("drone", "helice", "camera", "montagne", "etoile", "boussole",
           "repere", "vent", "avion", "satellite", "soleil", "aurore")
ORG_AVATARS = ("immeuble", "bureaux", "usine", "hangar", "ecole", "boutique")

PREFIX = "preset/"


def cover_path(name: str) -> str:
    return f"preset/couvertures/{name}.svg"


def avatar_path(name: str) -> str:
    return f"preset/avatars/{name}.svg"


def is_preset(path: Optional[str]) -> bool:
    return bool(path) and path.startswith(PREFIX)


def default_cover(user_id: int) -> str:
    """Paysage affiché sur une fiche sans couverture : varie d'un pilote à l'autre."""
    return cover_path(COVERS[int(user_id or 0) % len(COVERS)])


def avatars_for(kind: Optional[str]) -> tuple:
    import config
    return ORG_AVATARS if kind in config.ORG_KINDS else AVATARS


def valid_cover(name: str) -> Optional[str]:
    return cover_path(name) if name in COVERS else None


def valid_avatar(name: str, kind: Optional[str]) -> Optional[str]:
    return avatar_path(name) if name in avatars_for(kind) else None
