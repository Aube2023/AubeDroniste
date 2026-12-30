"""Albums de réalisations (2026-12-29, demande de Nicolas : « au lieu d'avoir
toutes les photos en brut, que ce soit plus ordonné »).

Un pilote regroupe les photos et vidéos d'un même chantier dans un album :
  - la galerie publique (/realisations) montre l'album en une seule carte ;
  - sa fiche montre ses albums d'abord, puis les pièces seules ;
  - chaque album a sa page (/pilotes/<id>/albums/<album>).

Règles :
  - une pièce est dans un album au plus (pilot_portfolio_items.album_id) ;
  - l'ordre des pièces est celui du portfolio, la première sert de couverture ;
  - un album de moins de deux pièces n'a rien à regrouper : ses pièces
    s'affichent seules, l'album reste chez le pilote ;
  - supprimer un album ne supprime JAMAIS les photos ;
  - on ne range que ses propres pièces.
"""
from typing import Optional

import autotranslate
import db

TITLE_MAX, DESCRIPTION_MAX = 80, 1000
MIN_ITEMS = 2

TABLES = ["""CREATE TABLE IF NOT EXISTS portfolio_albums (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    pilot_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title         TEXT NOT NULL,
    description   TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at    TEXT NOT NULL DEFAULT (datetime('now'))
)"""]
INDEXES = ["CREATE INDEX IF NOT EXISTS idx_portfolio_albums_pilot ON portfolio_albums(pilot_user_id)",
           "CREATE INDEX IF NOT EXISTS idx_portfolio_album ON pilot_portfolio_items(album_id)"]
COLUMNS = [("pilot_portfolio_items", "album_id", "INTEGER")]     # portfolio_albums.id, NULL = pièce seule


def _clean(text: Optional[str], limit: int) -> str:
    return " ".join((text or "").split())[:limit].strip()


def _with_items(album: dict, items: list) -> dict:
    album["pieces"] = items      # pas « items » : méthode des dict dans les gabarits
    album["count"] = len(items)
    # La couverture : la première photo ; à défaut, la première vidéo.
    album["faces"] = ([it for it in items if it["kind"] == "image"] or items)[:3]
    album["cover"] = album["faces"][0] if items else None
    return album


# ---------------------------------------------------------------------------
# Côté pilote
# ---------------------------------------------------------------------------

def for_pilot(user_id: int, items: list) -> list:
    """Albums du pilote avec leurs pièces, le plus récent d'abord. `items` : son
    portfolio (services.list_portfolio_items), déjà lu par la page."""
    rows = [dict(r) for r in db.fetchall(
        "SELECT * FROM portfolio_albums WHERE pilot_user_id=? ORDER BY id DESC", (user_id,))]
    return [_with_items(a, [it for it in items if it.get("album_id") == a["id"]]) for a in rows]


def split(user_id: int, items: list) -> tuple:
    """(albums à montrer au public, pièces seules) pour la fiche."""
    albums = [a for a in for_pilot(user_id, items) if a["count"] >= MIN_ITEMS]
    ids = {a["id"] for a in albums}
    return albums, [it for it in items if it.get("album_id") not in ids]


def get(album_id: int, user_id: int) -> Optional[dict]:
    row = db.fetchone("SELECT * FROM portfolio_albums WHERE id=? AND pilot_user_id=?", (album_id, user_id))
    return dict(row) if row else None


def save(user_id: int, title: str, description: str, item_ids, album_id: Optional[int] = None) -> Optional[int]:
    """Crée ou modifie un album avec exactement les pièces `item_ids` (celles du
    pilote seulement). Rend son numéro, ou None s'il manque un nom ou des pièces."""
    title, description = _clean(title, TITLE_MAX), (description or "").strip()[:DESCRIPTION_MAX]
    mine = {r["id"] for r in db.fetchall("SELECT id FROM pilot_portfolio_items WHERE pilot_user_id=?", (user_id,))}
    ids = sorted(mine & {int(i) for i in item_ids if str(i).isdigit()})
    if not title or len(ids) < MIN_ITEMS or (album_id and not get(album_id, user_id)):
        return None
    with db.transaction():
        if album_id:
            db.execute("UPDATE portfolio_albums SET title=?, description=?, updated_at=datetime('now') WHERE id=?",
                       (title, description or None, album_id), commit=False)
            db.execute("UPDATE pilot_portfolio_items SET album_id=NULL WHERE album_id=? AND pilot_user_id=?",
                       (album_id, user_id), commit=False)
        else:
            album_id = db.execute("INSERT INTO portfolio_albums (pilot_user_id, title, description) VALUES (?, ?, ?)",
                                  (user_id, title, description or None), commit=False).lastrowid
        for i in ids:
            db.execute("UPDATE pilot_portfolio_items SET album_id=? WHERE id=? AND pilot_user_id=?",
                       (album_id, i, user_id), commit=False)
    autotranslate.prune()
    return album_id


def named(user_id: int, title: str) -> Optional[int]:
    """L'album de ce nom, créé s'il n'existe pas (champ « Album » à l'envoi des
    photos). None si le nom est vide."""
    title = _clean(title, TITLE_MAX)
    if not title:
        return None
    for r in db.fetchall("SELECT id, title FROM portfolio_albums WHERE pilot_user_id=? ORDER BY id DESC", (user_id,)):
        if r["title"].casefold() == title.casefold():
            return r["id"]
    return db.execute("INSERT INTO portfolio_albums (pilot_user_id, title) VALUES (?, ?)", (user_id, title)).lastrowid


def drop_if_empty(album_id: Optional[int], user_id: int) -> None:
    """Un envoi entièrement refusé ne laisse pas d'album vide derrière lui."""
    if album_id:
        db.execute("DELETE FROM portfolio_albums WHERE id=? AND pilot_user_id=? AND NOT EXISTS "
                   "(SELECT 1 FROM pilot_portfolio_items WHERE album_id=portfolio_albums.id)", (album_id, user_id))


def delete(album_id: int, user_id: int) -> bool:
    """Supprime l'album ; ses photos redeviennent des pièces seules."""
    if not get(album_id, user_id):
        return False
    with db.transaction():
        db.execute("UPDATE pilot_portfolio_items SET album_id=NULL WHERE album_id=? AND pilot_user_id=?",
                   (album_id, user_id), commit=False)
        db.execute("DELETE FROM portfolio_albums WHERE id=? AND pilot_user_id=?", (album_id, user_id), commit=False)
    autotranslate.prune()
    return True


# ---------------------------------------------------------------------------
# Galerie publique
# ---------------------------------------------------------------------------

def group(pieces: list) -> list:
    """Remplace, dans les pièces de la galerie (services.public_portfolio, les
    plus récentes d'abord), celles d'un même album par une seule entrée, à la
    place de la plus récente : [{'album': {...}} | pièce]."""
    by_album: dict = {}
    for it in pieces:
        if it.get("album_id"):
            by_album.setdefault(it["album_id"], []).append(it)
    by_album = {k: v for k, v in by_album.items() if len(v) >= MIN_ITEMS}
    if not by_album:
        return pieces
    marks = ",".join("?" * len(by_album))
    albums = {r["id"]: dict(r) for r in db.fetchall(
        f"SELECT * FROM portfolio_albums WHERE id IN ({marks})", tuple(by_album))}
    out, seen = [], set()
    for it in pieces:
        a = albums.get(it.get("album_id"))
        if not a or a["id"] not in by_album:
            out.append(it)
        elif a["id"] not in seen:
            seen.add(a["id"])
            # La couverture suit l'ordre choisi par le pilote, pas la date.
            _with_items(a, sorted(by_album[a["id"]], key=lambda x: (x["sort_order"], -x["id"])))
            a.update({k: it[k] for k in ("pilot_id", "pilot_name", "avatar_path", "city", "src_lang")})
            out.append({"album": a})
    return out


def sitemap() -> list:
    """Albums publics, pour le plan du site."""
    return [dict(r) for r in db.fetchall(
        "SELECT a.id, a.pilot_user_id, a.updated_at AS lastmod FROM portfolio_albums a "
        "JOIN users u ON u.id=a.pilot_user_id WHERE u.role IN ('pilot','both') AND u.deleted_at IS NULL "
        "AND (SELECT COUNT(*) FROM pilot_portfolio_items i WHERE i.album_id=a.id) >= ? ORDER BY a.id", (MIN_ITEMS,))]
