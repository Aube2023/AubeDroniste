"""Albums de réalisations (2026-12-29, demande de Nicolas : « au lieu d'avoir
toutes les photos en brut, que ce soit plus ordonné », puis : « pas à créer, ça
doit déjà faire l'album »).

Les photos et vidéos d'un pilote sont rangées en albums, toutes seules :
  - la galerie publique (/realisations) montre l'album en une seule carte ;
  - sa fiche montre ses albums d'abord, puis les pièces seules ;
  - chaque album a sa page (/pilotes/<id>/albums/<album>).

Albums automatiques (`arrange`, colonne auto=1) :
  - les pièces envoyées ensemble (moins de GAP entre deux) font un album ; une
    pièce envoyée seule rejoint l'album d'avant ;
  - le nom vient des titres que le pilote a écrits ; sans titre (IMG 3967…),
    « Réalisations, décembre 2026 » dans la langue de la page ;
  - dès que le pilote enregistre un album, il est à lui (auto=0) et n'est plus
    jamais refait ; une pièce qu'il sort d'un album reste seule (album_id=0).

Règles :
  - une pièce est dans un album au plus (pilot_portfolio_items.album_id) ;
  - l'ordre des pièces est celui du portfolio, la première sert de couverture ;
  - un album de moins de deux pièces n'a rien à regrouper : ses pièces
    s'affichent seules, l'album reste chez le pilote ;
  - supprimer un album ne supprime JAMAIS les photos ;
  - on ne range que ses propres pièces.
"""
import re
from collections import Counter
from datetime import datetime, timedelta
from typing import Optional

import autotranslate
import db
import i18n

TITLE_MAX, DESCRIPTION_MAX = 80, 1000
MIN_ITEMS = 2
GAP = timedelta(minutes=30)
ALONE = 0            # album_id d'une pièce que le pilote veut laisser seule

TABLES = ["""CREATE TABLE IF NOT EXISTS portfolio_albums (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    pilot_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title         TEXT NOT NULL,
    description   TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at    TEXT NOT NULL DEFAULT (datetime('now')),
    auto          INTEGER NOT NULL DEFAULT 0
)"""]
INDEXES = ["CREATE INDEX IF NOT EXISTS idx_portfolio_albums_pilot ON portfolio_albums(pilot_user_id)",
           "CREATE INDEX IF NOT EXISTS idx_portfolio_album ON pilot_portfolio_items(album_id)"]
COLUMNS = [("pilot_portfolio_items", "album_id", "INTEGER"),     # portfolio_albums.id ; NULL = à ranger, 0 = seule
           ("portfolio_albums", "auto", "INTEGER NOT NULL DEFAULT 0")]


def _clean(text: Optional[str], limit: int) -> str:
    return " ".join((text or "").split())[:limit].strip()


def _with_items(album: dict, items: list) -> dict:
    album["pieces"] = items      # pas « items » : méthode des dict dans les gabarits
    album["count"] = len(items)
    album["when"] = max((it["created_at"] or "" for it in items), default=album["created_at"])
    # La couverture : la première photo ; à défaut, la première vidéo.
    album["faces"] = ([it for it in items if it["kind"] == "image"] or items)[:3]
    album["cover"] = album["faces"][0] if items else None
    return album


# ---------------------------------------------------------------------------
# Noms de fichiers et titres
# ---------------------------------------------------------------------------

_CAMERA_WORDS = frozenset(
    "img image images photo photos foto fotos pic picture dsc dscn dscf dji pxl gopr gp gx gh mvi mov vid video "
    "whatsapp at am pm screenshot screen shot capture liveviewshot received signal fb copy copie edited jpg jpeg "
    "png heic mp untitled sans titre".split())


def raw_name(title: Optional[str]) -> bool:
    """Vrai pour un nom d'appareil ou de fichier (« IMG 3967 », « DJI 0022 (2) »,
    « liveviewshot 20261111-172850 », un chemin, un identifiant) : il ne dit rien
    au visiteur, on ne le montre pas."""
    s = (title or "").strip().lower()
    if re.search(r"(^|\s)(/[^/\s]+/|[a-z]:\\)", s) or re.fullmatch(r"[0-9a-f]{8}-[0-9a-f-]{20,}|[0-9a-f]{16,}", s):
        return True
    words = re.findall(r"[^\W\d_]+", s)
    return all(w in _CAMERA_WORDS or (len(w) == 1 and w.isascii()) for w in words)


def tidy(items: list) -> list:
    """Pages publiques : retire les noms d'appareil des titres."""
    for it in items:
        if raw_name(it.get("title")):
            it["title"] = None
    return items


def _auto_title(titles: list) -> str:
    """Nom d'un album automatique : les titres écrits par le pilote, dans l'ordre
    d'envoi. '' s'il n'en a écrit aucun."""
    names = {}
    for t in titles:
        if not raw_name(t):
            names.setdefault(_clean(t, 500).casefold(), _clean(t, 500))
    names = list(names.values())
    if not names:
        return ""
    out = names[0][0].upper() + names[0][1:]
    if len(out) > TITLE_MAX:
        return out[:TITLE_MAX - 1].rsplit(" ", 1)[0].rstrip(" ,;:-&") + "…"
    for n in names[1:]:
        if len(out) + len(n) + 3 > TITLE_MAX:
            return out + "…"
        out += ", " + n
    return out


def localize(albums: list, lang: str, src_lang: Optional[str] = None) -> list:
    """Titres d'albums dans la langue de la page (`title_shown`)."""
    autotranslate.localize_titles(albums, lang, src_lang)
    for a in albums:
        if not a["title_shown"]:
            a.update(title_shown=i18n.t("album.auto", lang, when=i18n.month_year(a["when"], lang)), title_lang=lang)
    return albums


# ---------------------------------------------------------------------------
# Rangement automatique
# ---------------------------------------------------------------------------

def _batches(pieces: list) -> list:
    """Découpe les pièces (par ordre d'envoi) en lots ; un lot d'une seule pièce
    rejoint celui d'avant, ou d'après s'il est le premier."""
    lots, last = [], None
    for p in pieces:
        when = datetime.fromisoformat(p["created_at"][:19])
        if last is None or when - last > GAP:
            lots.append([])
        lots[-1].append(p)
        last = when
    out = []
    for lot in lots:
        if out and (len(lot) < MIN_ITEMS or len(out[-1]) < MIN_ITEMS):
            out[-1] = out[-1] + lot
        else:
            out.append(lot)
    return [lot for lot in out if len(lot) >= MIN_ITEMS]


def arrange(user_id: int) -> int:
    """Range les pièces que le pilote n'a pas rangées lui-même. Rejouable : un
    album déjà fait garde son numéro (son adresse). Rend le nombre d'albums
    automatiques."""
    with db.transaction():
        pieces = [dict(r) for r in db.fetchall(
            "SELECT i.id, i.title, i.created_at, i.album_id FROM pilot_portfolio_items i "
            "LEFT JOIN portfolio_albums a ON a.id=i.album_id "
            "WHERE i.pilot_user_id=? AND (i.album_id IS NULL OR a.auto=1) ORDER BY i.created_at, i.id", (user_id,))]
        existing = {r["id"]: r["title"] for r in db.fetchall(
            "SELECT id, title FROM portfolio_albums WHERE pilot_user_id=? AND auto=1", (user_id,))}
        free, placed, lots = dict(existing), {}, _batches(pieces)
        for lot in lots:
            title = _auto_title([p["title"] for p in lot])
            known = [n for n, _ in Counter(p["album_id"] for p in lot if p["album_id"] in free).most_common(1)]
            if known:
                album_id = known[0]
                if free.pop(album_id) != title or any(p["album_id"] != album_id for p in lot):
                    db.execute("UPDATE portfolio_albums SET title=?, updated_at=datetime('now') WHERE id=?",
                               (title, album_id), commit=False)
            else:
                album_id = db.execute(
                    "INSERT INTO portfolio_albums (pilot_user_id, title, created_at, auto) VALUES (?, ?, ?, 1)",
                    (user_id, title, lot[0]["created_at"]), commit=False).lastrowid
            placed.update({p["id"]: album_id for p in lot})
        for p in pieces:
            if placed.get(p["id"]) != p["album_id"]:
                db.execute("UPDATE pilot_portfolio_items SET album_id=? WHERE id=?",
                           (placed.get(p["id"]), p["id"]), commit=False)
        for album_id in free:
            db.execute("DELETE FROM portfolio_albums WHERE id=? AND auto=1", (album_id,), commit=False)
    return len(lots)


def arrange_all() -> dict:
    """Range le portfolio de tous les pilotes (scripts/ranger_albums.py)."""
    return {r["u"]: arrange(r["u"]) for r in db.fetchall(
        "SELECT DISTINCT pilot_user_id AS u FROM pilot_portfolio_items ORDER BY 1")}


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
            db.execute("UPDATE portfolio_albums SET title=?, description=?, auto=0, updated_at=datetime('now') WHERE id=?",
                       (title, description or None, album_id), commit=False)
            db.execute("UPDATE pilot_portfolio_items SET album_id=? WHERE album_id=? AND pilot_user_id=?",
                       (ALONE, album_id, user_id), commit=False)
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
            db.execute("UPDATE portfolio_albums SET auto=0 WHERE id=?", (r["id"],))      # nommé par le pilote : à lui
            return r["id"]
    return db.execute("INSERT INTO portfolio_albums (pilot_user_id, title) VALUES (?, ?)", (user_id, title)).lastrowid


def drop_if_empty(album_id: Optional[int], user_id: int) -> None:
    """Un envoi entièrement refusé ne laisse pas d'album vide derrière lui."""
    if album_id:
        db.execute("DELETE FROM portfolio_albums WHERE id=? AND pilot_user_id=? AND NOT EXISTS "
                   "(SELECT 1 FROM pilot_portfolio_items WHERE album_id=portfolio_albums.id)", (album_id, user_id))


def delete(album_id: int, user_id: int) -> bool:
    """Supprime l'album ; ses photos redeviennent des pièces seules, et le restent."""
    if not get(album_id, user_id):
        return False
    with db.transaction():
        db.execute("UPDATE pilot_portfolio_items SET album_id=? WHERE album_id=? AND pilot_user_id=?",
                   (ALONE, album_id, user_id), commit=False)
        db.execute("DELETE FROM portfolio_albums WHERE id=? AND pilot_user_id=?", (album_id, user_id), commit=False)
    autotranslate.prune()
    return True


# ---------------------------------------------------------------------------
# Galerie publique
# ---------------------------------------------------------------------------

def group(pieces: list) -> list:
    """Remplace, dans les pièces de la galerie (services.public_portfolio, les
    plus récentes d'abord), celles d'un même album par une seule entrée : les
    albums d'abord, puis les pièces seules : [{'album': {...}} | pièce]."""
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
    return sorted(out, key=lambda e: "album" not in e)


def sitemap() -> list:
    """Albums publics, pour le plan du site."""
    return [dict(r) for r in db.fetchall(
        "SELECT a.id, a.pilot_user_id, a.updated_at AS lastmod FROM portfolio_albums a "
        "JOIN users u ON u.id=a.pilot_user_id WHERE u.role IN ('pilot','both') AND u.deleted_at IS NULL "
        "AND (SELECT COUNT(*) FROM pilot_portfolio_items i WHERE i.album_id=a.id) >= ? ORDER BY a.id", (MIN_ITEMS,))]
