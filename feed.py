"""Fil des pilotes (/fil, 2026-11-20) : un petit reseau entre pilotes.

Les pilotes publient un texte, une photo ou une video ; tout membre connecte
peut aimer et commenter. Lecture publique (comme les fiches). Les comptes
bloques (user_blocks) ne se voient plus et ne peuvent plus se commenter ;
signalement par /signaler (target_type 'post' / 'comment').
"""
import re
from typing import Optional

import db
import services

BODY_MAX = 3000
COMMENT_MAX = 1500
PAGE = 15
MEDIA_MAX = 10          # photos/videos par publication (carrousel)
# Reactions (2026-12-12, comme LinkedIn) : une seule par personne et par
# publication, rangee dans feed_likes.reaction. Libelles : feed.react.<code>.
REACTIONS = {"like": "👍", "bravo": "👏", "love": "❤️", "insight": "💡", "support": "🤝"}
# Annonce de la plateforme (demande de Nicolas du 2026-12-27) : une publication
# d'un admin cochée « Annonce » est montrée partout pendant ANNOUNCE_DAYS jours :
# bandeau en haut de chaque page (templates/base.html) et en tête du Fil. La
# plus récente seule ; feed_posts.announced_at = date de l'annonce, NULL sinon.
ANNOUNCE_DAYS = 30
ANNOUNCE_TITLE_MAX = 140

TABLES = [
    """CREATE TABLE IF NOT EXISTS feed_posts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    author_user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    body            TEXT NOT NULL DEFAULT '',
    media_path      TEXT,                 -- sous UPLOAD_DIR : feed_u<id>/<horodatage>_<nom>
    media_kind      TEXT,                 -- image | video
    media_mime      TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    deleted_at      TEXT
)""",
    "CREATE INDEX IF NOT EXISTS idx_feed_posts_created ON feed_posts(created_at)",
    """CREATE TABLE IF NOT EXISTS feed_comments (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id         INTEGER NOT NULL REFERENCES feed_posts(id) ON DELETE CASCADE,
    author_user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    body            TEXT NOT NULL,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    deleted_at      TEXT
)""",
    "CREATE INDEX IF NOT EXISTS idx_feed_comments_post ON feed_comments(post_id)",
    # Carrousel (2026-12-06) : toutes les photos/videos d'une publication, dans
    # l'ordre. La premiere est aussi copiee dans feed_posts.media_* (filtre
    # « photos et videos », anciens gabarits). Une publication d'avant n'a
    # pas de ligne ici : sa seule piece vient de feed_posts.
    """CREATE TABLE IF NOT EXISTS feed_media (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id     INTEGER NOT NULL REFERENCES feed_posts(id) ON DELETE CASCADE,
    path        TEXT NOT NULL,
    kind        TEXT NOT NULL,
    mime        TEXT,
    position    INTEGER NOT NULL DEFAULT 0
)""",
    "CREATE INDEX IF NOT EXISTS idx_feed_media_post ON feed_media(post_id)",
    # Abonnements entre membres (onglet « Abonnements » du fil).
    """CREATE TABLE IF NOT EXISTS feed_follows (
    follower_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    followed_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (follower_id, followed_id)
)""",
    "CREATE INDEX IF NOT EXISTS idx_feed_follows_followed ON feed_follows(followed_id)",
    # Notifications du fil : j'aime, commentaire, nouvel abonne.
    """CREATE TABLE IF NOT EXISTS feed_notifications (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    actor_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL,              -- like | comment | follow
    post_id     INTEGER REFERENCES feed_posts(id) ON DELETE CASCADE,
    comment_id  INTEGER,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    read_at     TEXT
)""",
    "CREATE INDEX IF NOT EXISTS idx_feed_notif_user ON feed_notifications(user_id, read_at)",
    """CREATE TABLE IF NOT EXISTS feed_likes (
    post_id     INTEGER NOT NULL REFERENCES feed_posts(id) ON DELETE CASCADE,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    reaction    TEXT NOT NULL DEFAULT 'like',   -- voir REACTIONS (2026-12-12)
    PRIMARY KEY (post_id, user_id)
)""",
]


def can_post(user: Optional[dict]) -> bool:
    return bool(user) and user.get("role") in ("pilot", "both")


_AUTHOR_COLS = ("u.id AS author_id, u.full_name, u.username, u.avatar_path, u.role, "
                "u.country, u.city, u.is_verified, p.kind, p.business_name")


def _hidden_clause(viewer_id: Optional[int], col: str) -> tuple:
    """Masque les auteurs bloques dans un sens ou dans l'autre."""
    if not viewer_id:
        return "", ()
    return (f" AND {col} NOT IN (SELECT blocked_user_id FROM user_blocks WHERE blocker_user_id=?)"
            f" AND {col} NOT IN (SELECT blocker_user_id FROM user_blocks WHERE blocked_user_id=?)",
            (viewer_id, viewer_id))


def _decorate(rows: list, viewer_id: Optional[int], comments_per_post: int) -> list:
    posts = []
    for r in rows:
        d = dict(r)
        d["author_name"] = services.public_name(d) or d.get("username") or "?"
        posts.append(d)
    if not posts:
        return posts
    ids = [p["id"] for p in posts]
    marks = ",".join("?" * len(ids))
    likes: dict = {}
    by_kind: dict = {}
    for r in db.fetchall(f"SELECT post_id, reaction, COUNT(*) AS n FROM feed_likes "
                         f"WHERE post_id IN ({marks}) GROUP BY post_id, reaction", ids):
        likes[r["post_id"]] = likes.get(r["post_id"], 0) + r["n"]
        by_kind.setdefault(r["post_id"], {})[r["reaction"]] = r["n"]
    mine: dict = {}
    if viewer_id:
        mine = {r["post_id"]: r["reaction"] for r in db.fetchall(
            f"SELECT post_id, reaction FROM feed_likes WHERE user_id=? AND post_id IN ({marks})", [viewer_id] + ids)}
    hid, hargs = _hidden_clause(viewer_id, "c.author_user_id")
    counts = {r["post_id"]: r["n"] for r in db.fetchall(
        f"SELECT c.post_id, COUNT(*) AS n FROM feed_comments c JOIN users u ON u.id = c.author_user_id "
        f"WHERE c.deleted_at IS NULL AND u.deleted_at IS NULL AND c.post_id IN ({marks}){hid} "
        f"GROUP BY c.post_id", ids + list(hargs))}
    media: dict = {}
    for r in db.fetchall(f"SELECT * FROM feed_media WHERE post_id IN ({marks}) ORDER BY position, id", ids):
        media.setdefault(r["post_id"], []).append({"path": r["path"], "kind": r["kind"], "mime": r["mime"]})
    following = set()
    if viewer_id:
        following = {r["followed_id"] for r in db.fetchall(
            "SELECT followed_id FROM feed_follows WHERE follower_id=?", (viewer_id,))}
    for p in posts:
        p["media"] = media.get(p["id"]) or (
            [{"path": p["media_path"], "kind": p["media_kind"], "mime": p["media_mime"]}]
            if p.get("media_path") else [])
        p["following"] = p["author_user_id"] in following
        p["likes"] = likes.get(p["id"], 0)
        p["liked"] = p["id"] in mine
        p["my_reaction"] = mine.get(p["id"])
        p["top_reactions"] = top_reactions(by_kind.get(p["id"], {}))
        p["comment_count"] = counts.get(p["id"], 0)
        p["comments"] = list_comments(p["id"], viewer_id, last=comments_per_post) if comments_per_post else []
    return posts


def list_posts(viewer_id: Optional[int] = None, *, before_id: Optional[int] = None,
               media_only: bool = False, author_id: Optional[int] = None,
               following_of: Optional[int] = None,
               limit: int = PAGE, comments_per_post: int = 2) -> list:
    q = (f"SELECT f.*, {_AUTHOR_COLS} FROM feed_posts f "
         "JOIN users u ON u.id = f.author_user_id "
         "LEFT JOIN pilot_profiles p ON p.user_id = u.id "
         "WHERE f.deleted_at IS NULL AND u.deleted_at IS NULL")
    args: list = []
    if before_id:
        q += " AND f.id < ?"
        args.append(before_id)
    if media_only:
        q += " AND f.media_path IS NOT NULL"
    if author_id:
        q += " AND f.author_user_id = ?"
        args.append(author_id)
    if following_of:
        q += " AND f.author_user_id IN (SELECT followed_id FROM feed_follows WHERE follower_id=?)"
        args.append(following_of)
    hid, hargs = _hidden_clause(viewer_id, "f.author_user_id")
    q += hid + " ORDER BY f.id DESC LIMIT ?"
    args += list(hargs) + [limit]
    return _decorate(db.fetchall(q, args), viewer_id, comments_per_post)


def get_post(post_id: int, viewer_id: Optional[int] = None, *, comments: bool = True) -> Optional[dict]:
    hid, hargs = _hidden_clause(viewer_id, "f.author_user_id")
    row = db.fetchone(
        f"SELECT f.*, {_AUTHOR_COLS} FROM feed_posts f JOIN users u ON u.id = f.author_user_id "
        f"LEFT JOIN pilot_profiles p ON p.user_id = u.id "
        f"WHERE f.id=? AND f.deleted_at IS NULL AND u.deleted_at IS NULL{hid}", [post_id] + list(hargs))
    if not row:
        return None
    post = _decorate([row], viewer_id, 0)[0]
    if comments:
        post["comments"] = list_comments(post_id, viewer_id)
    return post


def list_comments(post_id: int, viewer_id: Optional[int] = None, last: Optional[int] = None) -> list:
    hid, hargs = _hidden_clause(viewer_id, "c.author_user_id")
    q = (f"SELECT c.*, {_AUTHOR_COLS} FROM feed_comments c JOIN users u ON u.id = c.author_user_id "
         f"LEFT JOIN pilot_profiles p ON p.user_id = u.id "
         f"WHERE c.post_id=? AND c.deleted_at IS NULL AND u.deleted_at IS NULL{hid} ")
    args = [post_id] + list(hargs)
    if last:
        q = f"SELECT * FROM ({q} ORDER BY c.id DESC LIMIT ?) ORDER BY id ASC"
        args.append(last)
    else:
        q += "ORDER BY c.id ASC"
    out = []
    for r in db.fetchall(q, args):
        d = dict(r)
        # pilotes sous leur nom complet, clients masques (« Prenom N. »)
        name = services.public_name(d) if d.get("role") in ("pilot", "both") \
            else services.mask_full_name(d.get("full_name") or "")
        d["author_name"] = name or d.get("username") or "?"
        d["author_is_pilot"] = d.get("role") in ("pilot", "both")
        out.append(d)
    return out


def create_post(author_id: int, body: str, media_path: Optional[str] = None,
                media_kind: Optional[str] = None, media_mime: Optional[str] = None,
                medias: Optional[list] = None, announce: bool = False) -> int:
    """`medias` : [(chemin, type, mime), ...] pour un carrousel ; sinon une
    seule piece par media_path/media_kind/media_mime."""
    body = (body or "").strip()[:BODY_MAX]
    medias = [m for m in (medias or []) if m and m[0]][:MEDIA_MAX]
    if not medias and media_path:
        medias = [(media_path, media_kind, media_mime)]
    if not body and not medias:
        raise ValueError("empty")
    first = medias[0] if medias else (None, None, None)
    cur = db.execute(
        "INSERT INTO feed_posts (author_user_id, body, media_path, media_kind, media_mime) VALUES (?, ?, ?, ?, ?)",
        (author_id, body, first[0], first[1], first[2]))
    pid = int(cur.lastrowid or 0)
    if announce:
        set_announcement(pid, True)
    for pos, (path, kind, mime) in enumerate(medias):
        db.execute("INSERT INTO feed_media (post_id, path, kind, mime, position) VALUES (?, ?, ?, ?, ?)",
                   (pid, path, kind, mime, pos))
    return pid


def set_announcement(post_id: int, on: bool) -> None:
    """Fait d'une publication l'annonce de la plateforme (ou la retire). Le
    contrôle « admin » est fait par l'appelant ET à la lecture (current_announcement)."""
    db.execute("UPDATE feed_posts SET announced_at = CASE WHEN ? THEN datetime('now') ELSE NULL END "
               "WHERE id=? AND deleted_at IS NULL", (1 if on else 0, post_id))


def announcement_title(body: str) -> str:
    """Première ligne non vide du texte, coupée à un mot près."""
    line = next((ln.strip() for ln in (body or "").splitlines() if ln.strip()), "")
    if len(line) > ANNOUNCE_TITLE_MAX:
        line = line[:ANNOUNCE_TITLE_MAX].rsplit(" ", 1)[0].rstrip(" ,;:.") + "…"
    return line


# Langue d'une annonce, pour la traduire dans celle de chaque lecteur : mots
# courants de chaque langue (l'admin écrit en français ou en anglais le plus souvent).
_STOPWORDS = {
    "fr": {"le", "la", "les", "des", "et", "pour", "vous", "nous", "est", "une", "du", "sur", "avec", "pas", "que", "qui", "dans", "votre", "vos"},
    "en": {"the", "and", "for", "you", "your", "with", "is", "are", "to", "of", "on", "in", "we", "our", "now", "not", "it", "at"},
    "es": {"el", "los", "las", "y", "para", "usted", "con", "es", "una", "del", "que", "en", "por", "su", "sus", "nuestro"},
    "pt": {"o", "os", "as", "e", "para", "você", "com", "é", "uma", "do", "da", "que", "em", "seu", "sua", "não", "nosso"},
    "de": {"der", "die", "das", "und", "für", "sie", "mit", "ist", "eine", "den", "auf", "nicht", "wir", "ihr", "ihre", "jetzt"},
}


def guess_lang(text: str, fallback: str = "fr") -> str:
    words = re.findall(r"[a-zàâäçéèêëîïôöùûüñõãœ']+", (text or "").lower())
    scores = {lang: sum(1 for w in words if w in sw) for lang, sw in _STOPWORDS.items()}
    best = max(scores, key=scores.get)
    second = max(v for k, v in scores.items() if k != best)
    return best if scores[best] >= 3 and scores[best] > second * 1.3 else fallback


def current_announcement() -> Optional[dict]:
    """L'annonce en cours : publication non supprimée d'un admin, annoncée il y
    a moins de ANNOUNCE_DAYS jours ; la plus récente. {id, title, body} ou None."""
    r = db.fetchone(
        "SELECT f.id, f.body, f.announced_at FROM feed_posts f JOIN users u ON u.id = f.author_user_id "
        "WHERE f.announced_at IS NOT NULL AND f.deleted_at IS NULL AND u.is_admin = 1 "
        "AND f.announced_at > datetime('now', ?) ORDER BY f.announced_at DESC LIMIT 1",
        (f"-{ANNOUNCE_DAYS} days",))
    if not r:
        return None
    title = announcement_title(r["body"])
    return ({"id": r["id"], "title": title, "body": r["body"], "announced_at": r["announced_at"],
             "lang": guess_lang(r["body"])} if title else None)


def count_active_videos(user_id: int) -> int:
    """Videos du fil qui occupent de la place pour ce compte : pieces video
    des publications non supprimees, fichiers propres au fil (feed_u<id>/).
    Une realisation partagee depuis le portfolio garde son fichier dans le
    portfolio (deja plafonne) et ne compte pas. Les publications d'avant le
    carrousel n'ont que feed_posts.media_* : comptees aussi."""
    r = db.fetchone(
        "SELECT (SELECT COUNT(*) FROM feed_media m JOIN feed_posts f ON f.id = m.post_id "
        "        WHERE f.author_user_id=? AND f.deleted_at IS NULL AND m.kind='video' "
        "        AND m.path LIKE 'feed_u%') "
        "     + (SELECT COUNT(*) FROM feed_posts f WHERE f.author_user_id=? AND f.deleted_at IS NULL "
        "        AND f.media_kind='video' AND f.media_path LIKE 'feed_u%' "
        "        AND NOT EXISTS (SELECT 1 FROM feed_media m WHERE m.post_id = f.id)) AS n",
        (user_id, user_id))
    return int(r["n"]) if r else 0


def post_media_paths(post_id: int) -> list:
    """Tous les fichiers d'une publication (pour les effacer avec elle)."""
    paths = [r["path"] for r in db.fetchall("SELECT path FROM feed_media WHERE post_id=?", (post_id,))]
    p = db.fetchone("SELECT media_path FROM feed_posts WHERE id=?", (post_id,))
    if p and p["media_path"] and p["media_path"] not in paths:
        paths.append(p["media_path"])
    return paths


def raw_post(post_id: int) -> Optional[dict]:
    r = db.fetchone("SELECT * FROM feed_posts WHERE id=? AND deleted_at IS NULL", (post_id,))
    return dict(r) if r else None


def delete_post(post_id: int, user: dict) -> Optional[dict]:
    """Auteur ou admin. Retourne la publication (pour effacer son fichier)."""
    p = raw_post(post_id)
    if not p or (p["author_user_id"] != user["id"] and not user.get("is_admin")):
        return None
    db.execute("UPDATE feed_posts SET deleted_at=datetime('now') WHERE id=?", (post_id,))
    return p


def add_comment(post_id: int, author_id: int, body: str) -> int:
    body = (body or "").strip()[:COMMENT_MAX]
    if not body:
        raise ValueError("empty")
    p = raw_post(post_id)
    if not p:
        raise LookupError("post")
    if services.is_blocked_between(author_id, p["author_user_id"]):
        raise PermissionError("blocked")
    cur = db.execute("INSERT INTO feed_comments (post_id, author_user_id, body) VALUES (?, ?, ?)",
                     (post_id, author_id, body))
    cid = int(cur.lastrowid or 0)
    notify(p["author_user_id"], author_id, "comment", post_id, cid)
    return cid


def raw_comment(comment_id: int) -> Optional[dict]:
    r = db.fetchone("SELECT * FROM feed_comments WHERE id=? AND deleted_at IS NULL", (comment_id,))
    return dict(r) if r else None


def delete_comment(comment_id: int, user: dict) -> Optional[dict]:
    """Auteur du commentaire, auteur de la publication, ou admin."""
    c = raw_comment(comment_id)
    if not c:
        return None
    p = raw_post(c["post_id"]) or {}
    if user["id"] not in (c["author_user_id"], p.get("author_user_id")) and not user.get("is_admin"):
        return None
    db.execute("UPDATE feed_comments SET deleted_at=datetime('now') WHERE id=?", (comment_id,))
    return c


def top_reactions(counts: dict, n: int = 3) -> list:
    """Emojis des reactions les plus donnees (3 au plus), les plus nombreuses d'abord."""
    order = list(REACTIONS)
    ranked = sorted((k for k, v in counts.items() if v and k in REACTIONS),
                    key=lambda k: (-counts[k], order.index(k)))
    return [REACTIONS[k] for k in ranked[:n]]


def react(post_id: int, user_id: int, reaction: str = "like") -> dict:
    """Donne, change ou retire sa reaction. La meme reaction une 2e fois la
    retire (comme le bouton J'aime) ; une autre la remplace.
    Retourne {reaction (ou None), total, top}."""
    if reaction not in REACTIONS:
        reaction = "like"
    p = raw_post(post_id)
    if not p:
        raise LookupError("post")
    cur = db.fetchone("SELECT reaction FROM feed_likes WHERE post_id=? AND user_id=?", (post_id, user_id))
    if cur and cur["reaction"] == reaction:
        db.execute("DELETE FROM feed_likes WHERE post_id=? AND user_id=?", (post_id, user_id))
        mine = None
    else:
        if services.is_blocked_between(user_id, p["author_user_id"]):
            raise PermissionError("blocked")
        if cur:
            db.execute("UPDATE feed_likes SET reaction=? WHERE post_id=? AND user_id=?", (reaction, post_id, user_id))
        else:
            db.execute("INSERT OR IGNORE INTO feed_likes (post_id, user_id, reaction) VALUES (?, ?, ?)",
                       (post_id, user_id, reaction))
            notify(p["author_user_id"], user_id, "like", post_id)
        mine = reaction
    counts = {r["reaction"]: r["n"] for r in db.fetchall(
        "SELECT reaction, COUNT(*) AS n FROM feed_likes WHERE post_id=? GROUP BY reaction", (post_id,))}
    return {"reaction": mine, "total": sum(counts.values()), "top": top_reactions(counts)}


def toggle_like(post_id: int, user_id: int) -> tuple:
    """(aime_maintenant, total) : ancien bouton J'aime, garde pour les appels existants."""
    r = react(post_id, user_id, "like")
    return r["reaction"] is not None, r["total"]


# ---------------------------------------------------------------------------
# Abonnements et notifications (2026-12-06)
# ---------------------------------------------------------------------------

def is_following(follower_id: Optional[int], followed_id: int) -> bool:
    if not follower_id:
        return False
    return bool(db.fetchone("SELECT 1 FROM feed_follows WHERE follower_id=? AND followed_id=?",
                            (follower_id, followed_id)))


def toggle_follow(follower_id: int, followed_id: int) -> bool:
    """Suit ou ne suit plus. Retourne l'etat final (True = abonne)."""
    if follower_id == followed_id:
        raise ValueError("self")
    if is_following(follower_id, followed_id):
        db.execute("DELETE FROM feed_follows WHERE follower_id=? AND followed_id=?", (follower_id, followed_id))
        return False
    if services.is_blocked_between(follower_id, followed_id):
        raise PermissionError("blocked")
    db.execute("INSERT OR IGNORE INTO feed_follows (follower_id, followed_id) VALUES (?, ?)",
               (follower_id, followed_id))
    notify(followed_id, follower_id, "follow")
    return True


def follower_count(user_id: int) -> int:
    r = db.fetchone("SELECT COUNT(*) AS n FROM feed_follows WHERE followed_id=?", (user_id,))
    return int(r["n"]) if r else 0


def notify(user_id: int, actor_id: int, kind: str, post_id: Optional[int] = None,
           comment_id: Optional[int] = None) -> None:
    """Note une notification pour `user_id` (jamais pour soi-meme). Un j'aime
    retire puis remis ne cree pas de doublon non lu."""
    if not user_id or user_id == actor_id:
        return
    if kind in ("like", "follow") and db.fetchone(
            "SELECT 1 FROM feed_notifications WHERE user_id=? AND actor_id=? AND kind=? "
            "AND COALESCE(post_id, 0)=COALESCE(?, 0) AND read_at IS NULL",
            (user_id, actor_id, kind, post_id)):
        return
    db.execute("INSERT INTO feed_notifications (user_id, actor_id, kind, post_id, comment_id) "
               "VALUES (?, ?, ?, ?, ?)", (user_id, actor_id, kind, post_id, comment_id))


def unread_count(user_id: Optional[int]) -> int:
    if not user_id:
        return 0
    r = db.fetchone("SELECT COUNT(*) AS n FROM feed_notifications n JOIN users u ON u.id = n.actor_id "
                    "WHERE n.user_id=? AND n.read_at IS NULL AND u.deleted_at IS NULL", (user_id,))
    return int(r["n"]) if r else 0


def list_notifications(user_id: int, limit: int = 60) -> list:
    hid, hargs = _hidden_clause(user_id, "n.actor_id")
    rows = db.fetchall(
        f"SELECT n.*, {_AUTHOR_COLS}, f.body AS post_body, c.body AS comment_body "
        "FROM feed_notifications n JOIN users u ON u.id = n.actor_id "
        "LEFT JOIN pilot_profiles p ON p.user_id = u.id "
        "LEFT JOIN feed_posts f ON f.id = n.post_id "
        "LEFT JOIN feed_comments c ON c.id = n.comment_id "
        f"WHERE n.user_id=? AND u.deleted_at IS NULL{hid} "
        "AND (n.post_id IS NULL OR f.deleted_at IS NULL) "
        "ORDER BY n.id DESC LIMIT ?", [user_id] + list(hargs) + [limit])
    out = []
    for r in rows:
        d = dict(r)
        d["actor_name"] = (services.public_name(d) if d.get("role") in ("pilot", "both")
                           else services.mask_full_name(d.get("full_name") or "")) or d.get("username") or "?"
        out.append(d)
    return out


def mark_notifications_read(user_id: int) -> None:
    db.execute("UPDATE feed_notifications SET read_at=datetime('now') WHERE user_id=? AND read_at IS NULL",
               (user_id,))
