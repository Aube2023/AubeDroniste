"""Suivi des missions (2026-12-21).

Ce que le client et les pilotes voient et recoivent autour d'une mission :

- `stats` : « client vu il y a X jours » et nombre de pilotes qui ont repondu
  (devis ou message), affiches sur la page de la mission ;
- `close` / `reopen` : le client ferme sa mission (« J'ai trouve mon pilote »,
  statut 'filled', ou « Annuler », statut 'cancelled'). Une mission qui n'est
  plus ouverte n'accepte plus ni devis, ni premier message, ni question ; seuls
  le pilote choisi et un pilote qui a une reservation sur la mission gardent le
  fil avec le client (`may_keep_thread`, appele par services.can_message) ;
- `participants` : les pilotes a prevenir quand la mission est fermee ou
  attribuee (mailer.send_mission_notice) ;
- questions publiques (`ask`, `answer`, `questions`) : un pilote pose une
  question visible de tous, le client y repond une fois pour tout le monde ;
- relance du client (`reminders_due`, `mark_reminded`) : scripts/relance_clients.py,
  minuterie aubepilot-relances.timer, au plus 2 relances par mission, 4 jours
  d'ecart, quand un pilote attend une reponse depuis plus de 48 h ;
- adresse de notification facultative (`request_notify_email`,
  `confirm_notify_email`, `clear_notify_email`, `notify_address`) : les avis
  partent a une autre adresse que celle du compte, une fois confirmee par lien.

Les tables vivent ici (TABLES, COLUMNS), reprises par db.run_migrations.
"""
from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta
from typing import Optional

import db

TABLES = [
    """CREATE TABLE IF NOT EXISTS mission_questions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    mission_id    INTEGER NOT NULL REFERENCES missions(id) ON DELETE CASCADE,
    asker_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    body          TEXT NOT NULL,
    answer        TEXT,
    answered_at   TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
)""",
    "CREATE INDEX IF NOT EXISTS idx_mission_questions ON mission_questions(mission_id, created_at)",
    """CREATE TABLE IF NOT EXISTS mission_reminders (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    mission_id  INTEGER NOT NULL REFERENCES missions(id) ON DELETE CASCADE,
    waiting     INTEGER NOT NULL DEFAULT 0,
    sent_at     TEXT NOT NULL DEFAULT (datetime('now'))
)""",
    "CREATE INDEX IF NOT EXISTS idx_mission_reminders ON mission_reminders(mission_id)",
]

COLUMNS = [
    # Fermeture par le client : 'found' (pilote trouve) | 'cancelled', date, pilote choisi.
    ("missions", "closed_reason", "TEXT"),
    ("missions", "closed_at", "TEXT"),
    ("missions", "chosen_pilot_id", "INTEGER"),
    # Details de vol : exigences libres, qui fournit le drone, qui paie le deplacement.
    ("missions", "flight_requirements", "TEXT"),
    ("missions", "drone_provider", "TEXT"),
    ("missions", "travel_paid_by", "TEXT"),
    # Nombre de pilotes recherches (equipe, plusieurs sites en meme temps).
    ("missions", "pilots_needed", "INTEGER NOT NULL DEFAULT 1"),
    # Adresse de notification facultative : confirmee (notify_email) ou en attente.
    ("users", "notify_email", "TEXT"),
    ("users", "notify_email_pending", "TEXT"),
    ("users", "notify_email_token", "TEXT"),
]

DRONE_PROVIDERS = ("pilot", "client")
TRAVEL_PAYERS = ("client", "pilot", "included")
CLOSE_OUTCOMES = {"found": "filled", "cancelled": "cancelled"}
CLOSED_STATUSES = ("filled", "cancelled")

QUESTION_MAX = 1000
ANSWER_MAX = 2000
REMINDER_WAIT_HOURS = 48
REMINDER_MAX = 2
REMINDER_GAP_DAYS = 4
REMINDER_MAX_AGE_DAYS = 60

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _now() -> datetime:
    return datetime.utcnow()


def _fmt(d: datetime) -> str:
    return d.strftime("%Y-%m-%d %H:%M:%S")


def _parse(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).replace("T", " ")[:19])
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Page de la mission
# ---------------------------------------------------------------------------

def participants(mission_id: int) -> list:
    """Pilotes qui ont repondu a la mission : un devis, ou un message ecrit au
    client dans le fil de la mission. Comptes supprimes exclus."""
    m = db.fetchone("SELECT client_user_id FROM missions WHERE id=?", (mission_id,))
    if not m:
        return []
    rows = db.fetchall(
        "SELECT u.id, u.email, u.full_name, u.username FROM users u WHERE u.deleted_at IS NULL AND u.id != ? "
        "AND (u.id IN (SELECT pilot_user_id FROM bids WHERE mission_id=?) "
        "  OR u.id IN (SELECT sender_user_id FROM messages WHERE mission_id=? AND recipient_user_id=?)) "
        "ORDER BY u.id",
        (m["client_user_id"], mission_id, mission_id, m["client_user_id"]),
    )
    return [dict(r) for r in rows]


def days_since(ts: Optional[str]) -> Optional[int]:
    d = _parse(ts)
    if d is None:
        return None
    return max(0, (_now() - d).days)


def stats(mission: dict) -> dict:
    """{'pilots': nombre de pilotes qui ont repondu, 'client_seen_days': jours
    depuis la derniere visite du client (None si inconnue), 'questions': n}."""
    seen = db.fetchone("SELECT last_seen_at FROM users WHERE id=?", (mission["client_user_id"],))
    nq = db.fetchone("SELECT COUNT(*) AS n FROM mission_questions WHERE mission_id=?", (mission["id"],))
    acc = db.fetchone("SELECT COUNT(*) AS n FROM bids WHERE mission_id=? AND status='accepted'", (mission["id"],))
    return {
        "accepted": acc["n"] if acc else 0,
        "pilots": len(participants(mission["id"])),
        "client_seen_days": days_since(seen["last_seen_at"] if seen else None),
        "questions": nq["n"] if nq else 0,
    }


# ---------------------------------------------------------------------------
# Fermer / rouvrir
# ---------------------------------------------------------------------------

def close(mission_id: int, client_id: int, outcome: str,
          chosen_pilot_id: Optional[int] = None) -> dict:
    """Ferme une mission ouverte du client. outcome : 'found' ou 'cancelled'.
    Le pilote choisi (facultatif, 'found' seulement) doit avoir repondu a la
    mission. Les devis en attente passent a « refuse ». Retourne la mission
    a jour ; ValueError sinon."""
    if outcome not in CLOSE_OUTCOMES:
        raise ValueError("outcome")
    m = db.fetchone("SELECT * FROM missions WHERE id=?", (mission_id,))
    if not m or m["client_user_id"] != client_id:
        raise ValueError("not_owner")
    if m["status"] != "open":
        raise ValueError("not_open")
    chosen = None
    if outcome == "found" and chosen_pilot_id:
        if chosen_pilot_id not in {p["id"] for p in participants(mission_id)}:
            raise ValueError("chosen")
        chosen = chosen_pilot_id
    db.execute(
        "UPDATE missions SET status=?, closed_reason=?, closed_at=datetime('now'), chosen_pilot_id=?, "
        "updated_at=datetime('now') WHERE id=? AND status='open'",
        (CLOSE_OUTCOMES[outcome], outcome, chosen, mission_id),
    )
    db.execute(
        "UPDATE bids SET status='rejected', updated_at=datetime('now') "
        "WHERE mission_id=? AND status='pending' AND (? IS NULL OR pilot_user_id != ?)",
        (mission_id, chosen, chosen),
    )
    return dict(db.fetchone("SELECT * FROM missions WHERE id=?", (mission_id,)))


def reopen(mission_id: int, client_id: int) -> bool:
    """Le client rouvre une mission qu'il avait fermee (pas une mission
    attribuee par un devis accepte)."""
    cur = db.execute(
        "UPDATE missions SET status='open', closed_reason=NULL, closed_at=NULL, chosen_pilot_id=NULL, "
        "updated_at=datetime('now') WHERE id=? AND client_user_id=? AND status IN ('filled', 'cancelled')",
        (mission_id, client_id),
    )
    return cur.rowcount > 0


def may_keep_thread(mission: dict, pilot_id: int) -> bool:
    """Mission plus ouverte : le pilote garde le fil avec le client seulement
    s'il est le pilote choisi ou s'il a une reservation sur la mission."""
    if mission.get("status") == "open":
        return True
    if mission.get("chosen_pilot_id") and mission["chosen_pilot_id"] == pilot_id:
        return True
    return bool(db.fetchone(
        "SELECT 1 FROM bookings WHERE mission_id=? AND pilot_user_id=?", (mission["id"], pilot_id)))


# ---------------------------------------------------------------------------
# Questions publiques
# ---------------------------------------------------------------------------

def questions(mission_id: int) -> list:
    rows = db.fetchall(
        "SELECT q.*, u.full_name AS asker_name FROM mission_questions q "
        "JOIN users u ON u.id = q.asker_user_id WHERE q.mission_id=? "
        "ORDER BY q.created_at ASC, q.id ASC",
        (mission_id,),
    )
    return [dict(r) for r in rows]


def ask(mission_id: int, user_id: int, body: str) -> int:
    body = (body or "").strip()
    if len(body) < 5:
        raise ValueError("short")
    m = db.fetchone("SELECT client_user_id, status, is_private FROM missions WHERE id=?", (mission_id,))
    if not m or m["is_private"]:
        raise ValueError("mission")
    if m["status"] != "open":
        raise ValueError("closed")
    if m["client_user_id"] == user_id:
        raise ValueError("own")
    n = db.fetchone(
        "SELECT COUNT(*) AS n FROM mission_questions WHERE mission_id=? AND asker_user_id=?",
        (mission_id, user_id))
    if n and n["n"] >= 5:
        raise ValueError("too_many")
    cur = db.execute(
        "INSERT INTO mission_questions (mission_id, asker_user_id, body) VALUES (?,?,?)",
        (mission_id, user_id, body[:QUESTION_MAX]),
    )
    return cur.lastrowid


def answer(question_id: int, client_id: int, text: str) -> Optional[dict]:
    """Le client repond (ou corrige sa reponse). Retourne la question a jour,
    None si elle n'est pas sur une mission du client."""
    text = (text or "").strip()
    if not text:
        raise ValueError("empty")
    q = db.fetchone(
        "SELECT q.*, m.client_user_id FROM mission_questions q JOIN missions m ON m.id = q.mission_id "
        "WHERE q.id=?", (question_id,))
    if not q or q["client_user_id"] != client_id:
        return None
    db.execute("UPDATE mission_questions SET answer=?, answered_at=datetime('now') WHERE id=?",
               (text[:ANSWER_MAX], question_id))
    return dict(db.fetchone("SELECT * FROM mission_questions WHERE id=?", (question_id,)))


# ---------------------------------------------------------------------------
# Relance du client
# ---------------------------------------------------------------------------

def _waiting_pilots(mission_id: int, client_id: int, before: datetime) -> int:
    """Pilotes qui attendent le client depuis avant `before` : leur dernier
    message (ou leur devis en attente) est plus recent que la derniere reponse
    du client a ce pilote, et plus ancien que `before`."""
    cutoff = _fmt(before)
    n = 0
    for p in participants(mission_id):
        pid = p["id"]
        last_pilot = db.fetchone(
            "SELECT MAX(created_at) AS t FROM messages WHERE mission_id=? AND sender_user_id=? AND recipient_user_id=?",
            (mission_id, pid, client_id))["t"]
        bid = db.fetchone(
            "SELECT updated_at FROM bids WHERE mission_id=? AND pilot_user_id=? AND status='pending'",
            (mission_id, pid))
        pilot_t = max([t for t in (last_pilot, bid["updated_at"] if bid else None) if t] or [""])
        if not pilot_t:
            continue
        last_client = db.fetchone(
            "SELECT MAX(created_at) AS t FROM messages WHERE mission_id=? AND sender_user_id=? AND recipient_user_id=?",
            (mission_id, client_id, pid))["t"]
        if last_client and last_client >= pilot_t:
            continue
        if pilot_t <= cutoff:
            n += 1
    return n


def reminders_due(now: Optional[datetime] = None) -> list:
    """Missions ouvertes dont le client a des pilotes en attente depuis plus de
    48 h : [{'mission': dict, 'client': dict, 'waiting': n}]. Au plus
    REMINDER_MAX relances par mission, REMINDER_GAP_DAYS jours d'ecart, et rien
    sur une mission de plus de REMINDER_MAX_AGE_DAYS jours."""
    now = now or _now()
    oldest = _fmt(now - timedelta(days=REMINDER_MAX_AGE_DAYS))
    rows = db.fetchall(
        "SELECT m.*, u.email AS client_email, u.full_name AS client_name, u.username AS client_username "
        "FROM missions m JOIN users u ON u.id = m.client_user_id "
        "WHERE m.status='open' AND u.deleted_at IS NULL AND m.created_at >= ? ORDER BY m.id",
        (oldest,),
    )
    out = []
    for r in rows:
        m = dict(r)
        sent = db.fetchone(
            "SELECT COUNT(*) AS n, MAX(sent_at) AS last FROM mission_reminders WHERE mission_id=?", (m["id"],))
        if sent["n"] >= REMINDER_MAX:
            continue
        last = _parse(sent["last"])
        if last and now - last < timedelta(days=REMINDER_GAP_DAYS):
            continue
        waiting = _waiting_pilots(m["id"], m["client_user_id"], now - timedelta(hours=REMINDER_WAIT_HOURS))
        if waiting:
            client = {"id": m["client_user_id"], "email": m["client_email"],
                      "full_name": m["client_name"], "username": m["client_username"]}
            out.append({"mission": m, "client": client, "waiting": waiting})
    return out


def mark_reminded(mission_id: int, waiting: int) -> None:
    db.execute("INSERT INTO mission_reminders (mission_id, waiting) VALUES (?,?)", (mission_id, waiting))


# ---------------------------------------------------------------------------
# Adresse de notification facultative
# ---------------------------------------------------------------------------

def request_notify_email(user_id: int, email: str) -> str:
    """Pose une adresse en attente et rend le jeton du lien de confirmation."""
    email = (email or "").strip()
    if len(email) > 254 or not _EMAIL_RE.match(email):
        raise ValueError("email")
    token = secrets.token_urlsafe(24)
    db.execute("UPDATE users SET notify_email_pending=?, notify_email_token=? WHERE id=?",
               (email, token, user_id))
    return token


def confirm_notify_email(token: str) -> Optional[int]:
    """Confirme l'adresse en attente ; rend l'id du compte, None si le jeton
    est inconnu."""
    if not token or len(token) < 20:
        return None
    row = db.fetchone(
        "SELECT id, notify_email_pending FROM users WHERE notify_email_token=? AND deleted_at IS NULL", (token,))
    if not row or not row["notify_email_pending"]:
        return None
    db.execute("UPDATE users SET notify_email=?, notify_email_pending=NULL, notify_email_token=NULL WHERE id=?",
               (row["notify_email_pending"], row["id"]))
    return row["id"]


def clear_notify_email(user_id: int) -> None:
    db.execute("UPDATE users SET notify_email=NULL, notify_email_pending=NULL, notify_email_token=NULL WHERE id=?",
               (user_id,))


def notify_address(user: Optional[dict]) -> str:
    """Adresse ou envoyer les avis d'un compte : l'adresse de notification
    confirmee si elle existe, sinon celle du compte."""
    user = user or {}
    uid = user.get("id")
    if uid:
        try:
            row = db.fetchone("SELECT notify_email FROM users WHERE id=?", (uid,))
        except Exception:
            row = None
        if row and row["notify_email"]:
            return row["notify_email"]
    return user.get("email") or ""


# ---------------------------------------------------------------------------
# Details de vol
# ---------------------------------------------------------------------------

PILOTS_NEEDED_MAX = 20


def set_details(mission_id: int, *, flight_requirements: str = "", drone_provider: str = "",
                travel_paid_by: str = "", pilots_needed=1) -> None:
    """Exigences de vol (texte libre), qui fournit le drone, qui paie le
    deplacement. Une valeur hors liste est ignoree (NULL)."""
    try:
        needed = min(PILOTS_NEEDED_MAX, max(1, int(pilots_needed or 1)))
    except (TypeError, ValueError):
        needed = 1
    db.execute(
        "UPDATE missions SET flight_requirements=?, drone_provider=?, travel_paid_by=?, pilots_needed=? WHERE id=?",
        ((flight_requirements or "").strip()[:2000] or None,
         drone_provider if drone_provider in DRONE_PROVIDERS else None,
         travel_paid_by if travel_paid_by in TRAVEL_PAYERS else None,
         needed, mission_id),
    )
