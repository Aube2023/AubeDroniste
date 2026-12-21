"""Diagnostic des envois de fichiers (2026-12-21).

Chaque envoi refuse (format, poids, image illisible) et chaque envoi qui
echoue dans le navigateur (connexion coupee, erreur du serveur, delai depasse)
laisse une ligne dans upload_errors. Avant, un refus ne laissait aucune trace :
un pilote du Chili a abandonne trois envois de photos le 2026-12-16 et un autre
cinq photos de profil le 2026-12-17 sans qu'on sache pourquoi.

- `record` : une ligne (appele par app._upload_refused et par la route
  /api/diagnostic/envoi que static/js/upload.js appelle en cas d'echec) ;
- `recent_for_user` : les refus recents d'un compte, affiches dans son espace
  avec le motif en clair ;
- `recent` / `summary` : la page /admin/diagnostic.

Plantages du site (2026-12-21) : chaque erreur 500 laisse une ligne dans
app_errors (adresse, compte, type d'erreur, trace), via `record_crash`
appele par le gestionnaire d'erreurs d'app.py. Les plantages identiques
(meme endroit du code) sont regroupes : `count` augmente.

Alerte : scripts/alerte_diagnostic.py (minuterie aubepilot-alertes.timer,
toutes les 15 min) envoie a CONTACT_EMAIL un seul courriel qui regroupe les
envois rates et les plantages pas encore signales (`pending_alerts`, puis
`mark_alerted`). Rien de nouveau : aucun courriel.
"""
from __future__ import annotations

import os
from typing import Optional

import logging

import db

log = logging.getLogger("aubepilot")

TABLES = [
    """CREATE TABLE IF NOT EXISTS upload_errors (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER REFERENCES users(id) ON DELETE CASCADE,
    place       TEXT NOT NULL,      -- avatar | cover | portfolio | message | feed | autre
    filename    TEXT,
    ext         TEXT,
    size_bytes  INTEGER,
    reason      TEXT NOT NULL,      -- format | size | unreadable | network | server | timeout | video
    detail      TEXT,               -- code HTTP, pourcentage envoye, limite...
    user_agent  TEXT,
    side        TEXT NOT NULL DEFAULT 'server',   -- server | browser
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
)""",
    "CREATE INDEX IF NOT EXISTS idx_upload_errors_user ON upload_errors(user_id, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_upload_errors_date ON upload_errors(created_at)",
    """CREATE TABLE IF NOT EXISTS app_errors (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    signature   TEXT NOT NULL,      -- type d'erreur + fichier:ligne du code : regroupe les memes plantages
    method      TEXT,
    path        TEXT,
    endpoint    TEXT,
    user_id     INTEGER,
    exc_type    TEXT,
    message     TEXT,
    trace       TEXT,
    user_agent  TEXT,
    count       INTEGER NOT NULL DEFAULT 1,
    alerted     INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    last_at     TEXT NOT NULL DEFAULT (datetime('now'))
)""",
    "CREATE INDEX IF NOT EXISTS idx_app_errors_sig ON app_errors(signature, alerted)",
]

COLUMNS = [
    # Deja signale par courriel (scripts/alerte_diagnostic.py).
    ("upload_errors", "alerted", "INTEGER NOT NULL DEFAULT 0"),
]

PLACES = ("avatar", "cover", "portfolio", "message", "feed", "drone", "autre")
REASONS = ("format", "size", "unreadable", "network", "server", "timeout", "video")


def record(user_id: Optional[int], place: str, *, filename: str = "", ext: str = "",
           size: Optional[int] = None, reason: str = "server", detail: str = "",
           user_agent: str = "", side: str = "server") -> None:
    """Note un envoi rate. Ne leve jamais : le diagnostic ne doit pas casser l'envoi."""
    try:
        db.execute(
            "INSERT INTO upload_errors (user_id, place, filename, ext, size_bytes, reason, detail, user_agent, side) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (user_id, place if place in PLACES else "autre", (filename or "")[:200], (ext or "")[:12].lower(),
             int(size) if size is not None else None, reason if reason in REASONS else "server",
             (detail or "")[:300], (user_agent or "")[:300], "browser" if side == "browser" else "server"),
        )
    except Exception:  # noqa: BLE001
        log.warning("diagnostic.record a echoue", exc_info=True)


def recent_for_user(user_id: int, days: int = 14, limit: int = 5) -> list:
    rows = db.fetchall(
        "SELECT * FROM upload_errors WHERE user_id=? AND created_at >= datetime('now', ?) "
        "ORDER BY id DESC LIMIT ?",
        (user_id, f"-{int(days)} days", limit),
    )
    return [dict(r) for r in rows]


def recent(limit: int = 200) -> list:
    rows = db.fetchall(
        "SELECT e.*, u.full_name, u.username, u.country FROM upload_errors e "
        "LEFT JOIN users u ON u.id = e.user_id ORDER BY e.id DESC LIMIT ?",
        (limit,),
    )
    return [dict(r) for r in rows]


def summary(days: int = 30) -> dict:
    """Chiffres de la page admin : refus par motif, et fiches pilotes sans photo."""
    by_reason = {r["reason"]: r["n"] for r in db.fetchall(
        "SELECT reason, COUNT(*) AS n FROM upload_errors WHERE created_at >= datetime('now', ?) GROUP BY reason",
        (f"-{int(days)} days",))}
    pilots = db.fetchone(
        "SELECT COUNT(*) AS n, "
        "SUM(CASE WHEN u.avatar_path LIKE 'uploads/%' THEN 0 ELSE 1 END) AS no_avatar, "
        "SUM(CASE WHEN u.cover_path LIKE 'uploads/%' THEN 0 ELSE 1 END) AS no_cover, "
        "SUM(CASE WHEN EXISTS (SELECT 1 FROM pilot_portfolio_items i WHERE i.pilot_user_id = u.id) "
        "    THEN 0 ELSE 1 END) AS no_portfolio "
        "FROM users u JOIN pilot_profiles p ON p.user_id = u.id WHERE u.deleted_at IS NULL")
    return {"by_reason": by_reason, "pilots": dict(pilots) if pilots else {}}


def fmt_size(b: Optional[int], lang: str = "fr") -> str:
    if b is None:
        return "?"
    mo, ko = ("Mo", "Ko") if lang == "fr" else ("MB", "KB")
    if b >= 1048576:
        return f"{b / 1048576:.1f} {mo}"
    return f"{max(1, round(b / 1024))} {ko}"


def message(row: dict, lang: str) -> str:
    """Le motif d'un refus en clair, avec quoi faire (memes textes que le
    message affiche au moment de l'envoi)."""
    import i18n
    import json as _json
    try:
        d = _json.loads(row.get("detail") or "{}")
    except ValueError:
        d = {}
    reason = i18n.t(f"up.r_{row.get('reason') or 'server'}", lang, ext=row.get("ext") or "?",
                    formats=d.get("formats", ""), mb=d.get("mb", ""), pct=d.get("pct", "?"),
                    code=d.get("code", "?"))
    return i18n.t("up.refused", lang, name=row.get("filename") or "?",
                  size=fmt_size(row.get("size_bytes"), lang), reason=reason)


# ---------------------------------------------------------------------------
# Plantages du site et alertes
# ---------------------------------------------------------------------------

def record_crash(exc: BaseException, *, method: str = "", path: str = "", endpoint: str = "",
                 user_id: Optional[int] = None, user_agent: str = "") -> None:
    """Note un plantage (erreur 500). Le meme plantage pas encore signale
    n'ajoute pas de ligne : son compteur augmente. Ne leve jamais."""
    try:
        import traceback
        tb = traceback.extract_tb(exc.__traceback__)
        ours = [f for f in tb if "site-packages" not in f.filename] or tb
        where = f"{os.path.basename(ours[-1].filename)}:{ours[-1].lineno}" if ours else "?"
        sig = f"{type(exc).__name__}@{where}"
        trace = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))[-6000:]
        row = db.fetchone("SELECT id FROM app_errors WHERE signature=? AND alerted=0", (sig,))
        if row:
            db.execute("UPDATE app_errors SET count=count+1, last_at=datetime('now'), path=?, user_id=? WHERE id=?",
                       ((path or "")[:300], user_id, row["id"]))
            return
        db.execute(
            "INSERT INTO app_errors (signature, method, path, endpoint, user_id, exc_type, message, trace, user_agent) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (sig, method[:10], (path or "")[:300], (endpoint or "")[:100], user_id, type(exc).__name__,
             str(exc)[:500], trace, (user_agent or "")[:300]))
    except Exception:  # noqa: BLE001
        log.warning("diagnostic.record_crash a echoue", exc_info=True)


def recent_crashes(limit: int = 50) -> list:
    return [dict(r) for r in db.fetchall("SELECT * FROM app_errors ORDER BY last_at DESC LIMIT ?", (limit,))]


def pending_alerts() -> dict:
    """Ce qui n'a pas encore ete signale par courriel."""
    uploads = [dict(r) for r in db.fetchall(
        "SELECT e.*, u.full_name, u.username, u.country FROM upload_errors e "
        "LEFT JOIN users u ON u.id = e.user_id WHERE e.alerted=0 ORDER BY e.id")]
    crashes = [dict(r) for r in db.fetchall("SELECT * FROM app_errors WHERE alerted=0 ORDER BY id")]
    return {"uploads": uploads, "crashes": crashes}


def mark_alerted(pending: dict) -> None:
    for table, key in (("upload_errors", "uploads"), ("app_errors", "crashes")):
        ids = [r["id"] for r in pending.get(key) or []]
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            db.execute(f"UPDATE {table} SET alerted=1 WHERE id IN ({','.join('?' * len(chunk))})", tuple(chunk))
