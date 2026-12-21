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
"""
from __future__ import annotations

from typing import Optional

import db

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
        pass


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
