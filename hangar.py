"""Le Hangar : la structure 3D de chaque pilote, entreprise ou école.

Le propriétaire (/espace/hangar) choisit le bâtiment, les couleurs et la
lumière, y voit ses appareils (pilot_drones, la même flotte que sa fiche),
range ses projets (hangar_items : drone, application, site web, formation,
autre) et passe de là à AubeCrew, AubeApp, AubeSite et aux outils de
config.HANGAR_TOOLS. S'il l'ouvre au public, la même scène se
visite sans rien pouvoir changer à /pilotes/<id>/hangar : seuls les projets
qu'il a cochés y paraissent, jamais un numéro de série ni une note privée.

Fermé tant que AUBEPILOT_HANGAR n'est pas à 1 (config.HANGAR_ENABLED).
Les codes ci-dessous sont aussi lus par static/js/hangar.js : ajouter un
bâtiment, une couleur ou un sol se fait dans les deux fichiers.
"""
from __future__ import annotations

import re
from typing import Optional

import db
from job_posts import clean_url

STYLES = ("arche", "atelier", "verriere")
WALLS = {"blanc": "#e4e8f0", "bleu": "#3f5f9c", "sable": "#d3bd92",
         "vert": "#4f7a63", "brique": "#a5523b", "graphite": "#3a404d"}
FLOORS = ("beton", "bois", "damier")
LIGHTS = ("aube", "jour", "nuit")
KINDS = ("drone", "app", "site", "course", "other")
STATUSES = ("idea", "building", "done")
DEFAULT = {"name": "", "style": "arche", "wall": "blanc", "floor": "beton",
           "light": "aube", "is_public": 0}

NAME_MAX, TITLE_MAX, NOTE_MAX = 40, 80, 600
MAX_ITEMS = 24


def _line(value, limit: int) -> str:
    return re.sub(r"\s+", " ", value or "").strip()[:limit]


def _pick(value, allowed, default):
    return value if value in allowed else default


# ---------------------------------------------------------------------------
# Décor
# ---------------------------------------------------------------------------

def get(user_id: int) -> dict:
    row = db.fetchone("SELECT name, style, wall, floor, light, is_public FROM hangars WHERE user_id=?",
                      (user_id,))
    return dict(row) if row else dict(DEFAULT)


def save_decor(user_id: int, form) -> dict:
    now = get(user_id)
    new = {
        "name": _line(form.get("name"), NAME_MAX) if "name" in form else now["name"],
        "style": _pick(form.get("style"), STYLES, now["style"]),
        "wall": _pick(form.get("wall"), WALLS, now["wall"]),
        "floor": _pick(form.get("floor"), FLOORS, now["floor"]),
        "light": _pick(form.get("light"), LIGHTS, now["light"]),
    }
    db.execute(
        "INSERT INTO hangars (user_id, name, style, wall, floor, light) VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET name=excluded.name, style=excluded.style, "
        "wall=excluded.wall, floor=excluded.floor, light=excluded.light, updated_at=datetime('now')",
        (user_id, *new.values()))
    return new


def set_public(user_id: int, public: bool) -> None:
    db.execute(
        "INSERT INTO hangars (user_id, is_public) VALUES (?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET is_public=excluded.is_public, updated_at=datetime('now')",
        (user_id, 1 if public else 0))


# ---------------------------------------------------------------------------
# Projets
# ---------------------------------------------------------------------------

def list_items(user_id: int, public_only: bool = False) -> list:
    return [dict(r) for r in db.fetchall(
        "SELECT * FROM hangar_items WHERE user_id=?" + (" AND is_public=1" if public_only else "")
        + " ORDER BY id", (user_id,))]


def validate_item(form) -> tuple:
    """(champs nettoyés, clé d'erreur ou None)."""
    url = (form.get("url") or "").strip()
    fields = {
        "kind": _pick(form.get("kind"), KINDS, "other"),
        "title": _line(form.get("title"), TITLE_MAX),
        "note": (form.get("note") or "").strip()[:NOTE_MAX],
        "url": clean_url(url),
        "status": _pick(form.get("status"), STATUSES, "idea"),
        "is_public": 1 if form.get("is_public") else 0,
    }
    if not fields["title"]:
        return fields, "hgr.err_title"
    if url and not fields["url"]:
        return fields, "hgr.err_url"
    return fields, None


def add_item(user_id: int, fields: dict) -> Optional[int]:
    """Identifiant du projet, ou None si le hangar est plein."""
    cur = db.execute(
        "INSERT INTO hangar_items (user_id, kind, title, note, url, status, is_public) "
        "SELECT ?, ?, ?, ?, ?, ?, ? WHERE (SELECT COUNT(*) FROM hangar_items WHERE user_id=?) < ?",
        (user_id, fields["kind"], fields["title"], fields["note"], fields["url"],
         fields["status"], fields["is_public"], user_id, MAX_ITEMS))
    return cur.lastrowid if cur.rowcount > 0 else None


def update_item(item_id: int, user_id: int, fields: dict) -> bool:
    return db.execute(
        "UPDATE hangar_items SET kind=?, title=?, note=?, url=?, status=?, is_public=?, "
        "updated_at=datetime('now') WHERE id=? AND user_id=?",
        (fields["kind"], fields["title"], fields["note"], fields["url"], fields["status"],
         fields["is_public"], item_id, user_id)).rowcount > 0


def delete_item(item_id: int, user_id: int) -> bool:
    return db.execute("DELETE FROM hangar_items WHERE id=? AND user_id=?",
                      (item_id, user_id)).rowcount > 0


# ---------------------------------------------------------------------------
# Cadeaux : 1 application (AubeApp) et 1 site (AubeSite), comptes vérifiés seulement
# ---------------------------------------------------------------------------

def gifts(profile: dict) -> str:
    """'open' (compte vérifié), 'pending' (justificatif en cours d'examen) ou 'locked'."""
    if profile.get("is_verified"):
        return "open"
    return "pending" if any(c.get("review_status") == "pending" and c.get("document_path")
                            for c in profile.get("certifications") or []) else "locked"


# ---------------------------------------------------------------------------
# Ce que lit la scène 3D
# ---------------------------------------------------------------------------

def scene(profile: dict, decor: dict, items: list, *, owner: bool, avatar: str = "",
          score: Optional[int] = None) -> dict:
    """Données de la scène. Rien ici qui ne soit déjà visible dans la page."""
    who = profile.get("business_name") or profile.get("full_name") or ""
    return {
        "owner": owner,
        "sign": decor["name"] or who,
        "who": who,
        "headline": profile.get("headline") or "",
        "avatar": avatar,
        "score": score if owner else None,
        "public": bool(decor["is_public"]),
        "decor": {k: decor[k] for k in ("style", "wall", "floor", "light")},
        "walls": WALLS,
        "drones": [{"id": d["id"], "category": d["category"],
                    "label": " ".join(x for x in (d.get("brand"), d.get("model")) if x)}
                   for d in profile.get("drones") or []],
        "items": [{k: i[k] for k in ("id", "kind", "title", "status")} for i in items],
    }
