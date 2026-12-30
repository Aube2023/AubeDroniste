"""Couche d'acces SQLite pour AubePilot.

Volontairement minimaliste : on garde les requetes pres du code metier,
sans ORM. Une connexion par requete Flask via `g`.

PRAGMAs appliques a chaque connexion :
  - foreign_keys=ON     -> integrite referentielle
  - journal_mode=WAL    -> writers et readers en parallele (already in schema.sql,
                            on le re-applique au cas ou)
  - synchronous=NORMAL  -> 2-3x plus rapide que FULL, safe avec WAL
  - cache_size=-64000   -> 64 MiB de cache page (negatif = KiB)
  - temp_store=MEMORY   -> tables temporaires en RAM
  - mmap_size=128MB     -> memory-mapped I/O pour lectures rapides
  - busy_timeout=30000  -> 30s avant 'database is locked' (vs 0 par defaut)
"""
import logging
import math
import os
import sqlite3
import time
from contextlib import contextmanager
from typing import Iterable, Optional

from flask import g

from config import DB_PATH

log = logging.getLogger("aubepilot.db")

# Au-dela de ce seuil, on log un warning (slow query)
SLOW_QUERY_MS = 200


def _connect() -> sqlite3.Connection:
    """Cree une connexion SQLite proprement configuree pour la prod.

    `check_same_thread=False` permet a gunicorn de partager la connexion
    entre les threads d'un meme worker — sqlite3 le supporte tant qu'on
    n'utilise pas la meme connexion depuis 2 threads en MEME TEMPS (ce qui
    ne se produit pas ici : 1 connexion par requete via flask.g).
    """
    conn = sqlite3.connect(
        DB_PATH,
        detect_types=sqlite3.PARSE_DECLTYPES,
        timeout=30.0,                      # attente avant 'database is locked'
        check_same_thread=False,           # safe pour gunicorn threads
    )
    conn.row_factory = sqlite3.Row
    # PRAGMAs : a executer a chaque ouverture (sauf journal_mode qui est
    # persistant). busy_timeout EN PREMIER : le passage en WAL demande un
    # verrou exclusif et, sans busy handler, echoue tout de suite en
    # « database is locked » quand un autre worker gunicorn initialise la
    # base en meme temps (premier demarrage). On reessaie quelques fois.
    script = """
        PRAGMA busy_timeout=30000;
        PRAGMA foreign_keys=ON;
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=NORMAL;
        PRAGMA cache_size=-64000;
        PRAGMA temp_store=MEMORY;
        PRAGMA mmap_size=134217728;
    """
    for attempt in range(40):
        try:
            conn.executescript(script)
            break
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower() or attempt == 39:
                conn.close()
                raise
            time.sleep(0.25)
    return conn


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = _connect()
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


@contextmanager
def standalone():
    """Connexion hors contexte Flask (scripts, fetcher)."""
    conn = _connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_schema(schema_path: str):
    if not os.path.exists(schema_path):
        raise FileNotFoundError(schema_path)
    with open(schema_path, encoding="utf-8") as f:
        sql = f.read()
    with standalone() as c:
        c.executescript(sql)


def _column_exists(conn, table: str, column: str) -> bool:
    cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]
    return column in cols


def _table_exists(conn, table: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone() is not None


def schema_ready(path: str = DB_PATH) -> bool:
    """True si la base existe ET contient le schema (table users). Un fichier
    vide cree par un autre worker en pleine initialisation compte pour NON."""
    if not os.path.exists(path):
        return False
    try:
        with standalone() as c:
            return _table_exists(c, "users")
    except sqlite3.Error:
        return False


# Migrations additives idempotentes : ajoutent les colonnes manquantes sur une
# base existante (CREATE TABLE IF NOT EXISTS ne modifie pas une table deja la).
_ADD_COLUMNS = [
    ("bookings", "delivered_at", "TEXT"),
    ("bookings", "delivery_file_id", "INTEGER"),
    ("bookings", "revision_note", "TEXT"),
    ("bookings", "stripe_pilot_account", "TEXT"),
    # Fil : reaction choisie (like, bravo, love, insight, support ; feed.REACTIONS), 2026-12-12.
    ("feed_likes", "reaction", "TEXT NOT NULL DEFAULT 'like'"),
    # Fil : annonce de la plateforme (publication d'un admin montrée partout :
    # bandeau sur tout le site + en tête du Fil, feed.ANNOUNCE_DAYS), 2026-12-27.
    ("feed_posts", "announced_at", "TEXT"),
    ("pilot_profiles", "business_name", "TEXT"),
    # Demande privee creee par le pilote depuis un premier contact (messagerie
    # directe de la fiche, 2026-09-27).
    ("missions", "from_contact", "INTEGER NOT NULL DEFAULT 0"),
    # Type de profil (onglets annuaire) + formations des ecoles.
    ("pilot_profiles", "kind", "TEXT NOT NULL DEFAULT 'pro'"),
    ("pilot_profiles", "school_programs", "TEXT"),
    # Courriel public de contact de la compagnie (pilotes pro / compagnies de drone).
    ("pilot_profiles", "business_email", "TEXT"),
    # Assurance RC pro : `insurance` reste la DECLARATION du pilote ; le
    # controle admin vit a cote (attestation + echeance + verdict), comme
    # pour les brevets. Le badge public ne suit que le verdict.
    ("pilot_profiles", "insurance_expires_at", "TEXT"),
    ("pilot_profiles", "insurance_document_path", "TEXT"),
    ("pilot_profiles", "insurance_status", "TEXT NOT NULL DEFAULT 'none'"),
    ("pilot_profiles", "insurance_note", "TEXT"),
    ("pilot_profiles", "insurance_reviewed_at", "TEXT"),
    ("pilot_profiles", "insurance_reviewed_by", "INTEGER"),
    # Commission degressive : taux applique a CE booking (NULL sur les anciens
    # bookings -> deduit de platform_fee / agreed_price, cf. services.booking_fee_pct).
    ("bookings", "platform_fee_pct", "REAL"),
    # Annulation : frais de service retenus par la plateforme + qui a annule.
    ("bookings", "cancellation_service_fee", "REAL NOT NULL DEFAULT 0"),
    ("bookings", "cancelled_by", "TEXT"),
    # Reglement convenu hors plateforme (tant que Connect n'est pas ouvert) :
    # ni sequestre, ni commission, aucun mouvement Stripe.
    ("bookings", "settled_offline", "INTEGER NOT NULL DEFAULT 0"),
    # Consentement a l'inscription (CGU art. 3) : version acceptee + date.
    ("users", "terms_version", "TEXT"),
    ("users", "terms_accepted_at", "TEXT"),
    ("bookings", "settled_offline_at", "TEXT"),
    # Palette d'accent choisie par le compte (cf. i18n.ACCENTS) ; NULL = « aube ».
    ("users", "accent", "TEXT"),
    # Connexion automatique : 1 = session de 30 jours prolongee a chaque visite,
    # 0 = session le temps du navigateur (case decochee a la connexion).
    ("sessions", "persistent", "INTEGER NOT NULL DEFAULT 1"),
    # Image de couverture : bandeau paysage en haut de la fiche publique,
    # a cote de la photo de profil (2026-09-20).
    ("users", "cover_path", "TEXT"),
    # Verrou metier additif pour serialiser les actions financieres Stripe
    # entre plusieurs workers sans modifier les comptes ou etats existants.
    ("bookings", "payment_action", "TEXT"),
    ("bookings", "payment_action_started_at", "TEXT"),
    # Revue des brevets document par document (cf. services.review_certification).
    ("pilot_certifications", "review_status", "TEXT NOT NULL DEFAULT 'pending'"),
    ("pilot_certifications", "review_note", "TEXT"),
    ("pilot_certifications", "reviewed_at", "TEXT"),
    ("pilot_certifications", "reviewed_by", "INTEGER"),
    # Parametres du compte (cf. /espace/parametres).
    ("users", "lang", "TEXT"),
    ("users", "notify_bids", "INTEGER NOT NULL DEFAULT 1"),
    ("users", "notify_messages", "INTEGER NOT NULL DEFAULT 1"),
    ("users", "notify_alerts", "INTEGER NOT NULL DEFAULT 1"),
    ("users", "notify_news", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "deleted_at", "TEXT"),
    # Numero public du profil pilote (1, 2, 3... dans l'ordre de creation des
    # profils), a la place de l'id SQLite qui ne repart pas a 1 apres une purge.
    ("pilot_profiles", "pilot_no", "INTEGER"),
    # Taxes de vente (cf. taxes.py, 2026-10-16) : numeros du pilote inscrit,
    # taxes ajoutees au devis puis a la reservation (JSON + total), part de
    # taxes comprise dans la commission.
    ("pilot_profiles", "gst_number", "TEXT"),
    # TVA ou taxe de vente d'un pilote hors du Canada (taxes.py, 4., 2026-12-24).
    ("pilot_profiles", "vat_number", "TEXT"),
    ("pilot_profiles", "vat_rate", "REAL"),
    ("pilot_profiles", "vat_country", "TEXT"),
    ("pilot_profiles", "qst_number", "TEXT"),
    ("bids", "taxes", "TEXT"),
    ("bids", "tax_amount", "REAL NOT NULL DEFAULT 0"),
    ("bookings", "taxes", "TEXT"),
    ("bookings", "tax_amount", "REAL NOT NULL DEFAULT 0"),
    ("bookings", "fee_taxes", "TEXT"),
    # Relance du client qui n'a pas paye (scripts/release_stale_bookings.py).
    ("bookings", "payment_reminded_at", "TEXT"),
    # Piece jointe d'un message (photo, plan, PDF), privee aux deux parties.
    ("messages", "attachment_path", "TEXT"),
    ("messages", "attachment_name", "TEXT"),
    ("messages", "attachment_mime", "TEXT"),
    ("messages", "attachment_size", "INTEGER"),
    ("direct_messages", "attachment_path", "TEXT"),
    ("direct_messages", "attachment_name", "TEXT"),
    ("direct_messages", "attachment_mime", "TEXT"),
    ("direct_messages", "attachment_size", "INTEGER"),
    # Demande reservee a un pilote (bouton « Réserver » / « Contacter ») :
    # invisible de l'annuaire des missions, de la carte et des alertes.
    ("missions", "is_private", "INTEGER NOT NULL DEFAULT 0"),
    # Opportunites : categorie d'approvisionnement (ajoutee apres la table).
    ("opportunities", "category", "TEXT NOT NULL DEFAULT ''"),
    ("opportunities", "i18n", "TEXT NOT NULL DEFAULT ''"),
    ("opportunities", "link_checked_at", "TEXT"),
    ("opportunities", "link_status", "INTEGER"),
    # Offres d'emploi deposees par les entreprises (cf. job_posts.py) : auteur,
    # fiche complete, candidature, type de poste, motif d'un refus ; le logo
    # est rattache au compte.
    ("opportunities", "posted_by", "INTEGER"),
    ("opportunities", "body", "TEXT NOT NULL DEFAULT ''"),
    ("opportunities", "apply_url", "TEXT NOT NULL DEFAULT ''"),
    ("opportunities", "apply_email", "TEXT NOT NULL DEFAULT ''"),
    ("opportunities", "employment_type", "TEXT NOT NULL DEFAULT ''"),
    ("opportunities", "salary", "TEXT NOT NULL DEFAULT ''"),
    ("opportunities", "review_note", "TEXT NOT NULL DEFAULT ''"),
    ("users", "org_logo_path", "TEXT"),
    # Code du lien d'inscription suivi (?src=..., 2026-12-07) : quelle
    # invitation ou campagne a amene le compte. NULL = arrivee directe.
    ("users", "signup_source", "TEXT"),
]

# Rattrapage de donnees idempotent, joue apres les colonnes : aligne les
# brevets deja verifies (ancien flag seul) et le badge profil users.is_verified
# (jamais pose par l'ancien code) sur le nouveau modele.
_POST_SQL = [
    "UPDATE pilot_certifications SET review_status='verified' "
    "WHERE is_verified=1 AND review_status='pending'",
    "UPDATE users SET is_verified=1 WHERE is_verified=0 AND id IN ("
    "  SELECT pilot_user_id FROM pilot_certifications WHERE is_verified=1 "
    "  AND (expires_at IS NULL OR expires_at='' OR expires_at >= date('now')))",
    # Un forfait publie vaut specialite (cf. services.add_pilot_specialty) :
    # rattrape les pilotes qui n'ont coche aucune specialite.
    """INSERT OR IGNORE INTO pilot_specialties (pilot_user_id, mission_type)
       SELECT pilot_user_id, mission_type FROM pilot_packages
       WHERE is_active = 1 AND mission_type IS NOT NULL AND mission_type != ''""",
    # Premiere version (2026-09-17) numerotait les COMPTES ; remplacee par le
    # numero de profil pilote. On retire l'ancien mecanisme.
    "DROP TRIGGER IF EXISTS trg_users_member_no",
    "DROP INDEX IF EXISTS idx_users_member_no",
]

# Index additifs idempotents. schema.sql n'est execute QUE sur une base neuve
# (bootstrap_db) ; sur la PROD existante, run_migrations() est le SEUL chemin
# rejoue a chaque demarrage. On y (re)cree donc les index manquants
# (CREATE INDEX IF NOT EXISTS = no-op si deja la). Tous ciblent des requetes
# chaudes : ratings replies (search_pilots/list_bids/featured_pilots), devis
# par mission, messagerie, classement de l'accueil.
_ADD_INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_bid_mission_price ON bids(mission_id, price)",
    "CREATE INDEX IF NOT EXISTS idx_blocks_blocked ON user_blocks(blocked_user_id)",
    "CREATE INDEX IF NOT EXISTS idx_reports_status ON reports(status, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_booking_bid ON bookings(bid_id)",
    "CREATE INDEX IF NOT EXISTS idx_review_target_rating ON reviews(target_user_id, rating)",
    "CREATE INDEX IF NOT EXISTS idx_msg_sender ON messages(sender_user_id)",
    "CREATE INDEX IF NOT EXISTS idx_msg_recip_read ON messages(mission_id, recipient_user_id, read_at)",
    "CREATE INDEX IF NOT EXISTS idx_users_last_seen ON users(last_seen_at)",
    "CREATE INDEX IF NOT EXISTS idx_visit_countries_day ON visit_countries(day)",
    "CREATE INDEX IF NOT EXISTS idx_visit_pages_day ON visit_pages(day)",
    "CREATE INDEX IF NOT EXISTS idx_visit_referrers_day ON visit_referrers(day)",
    "CREATE INDEX IF NOT EXISTS idx_profile_views_pilot ON profile_views(pilot_user_id, day)",
    "CREATE INDEX IF NOT EXISTS idx_profile_view_countries_pilot ON profile_view_countries(pilot_user_id, day)",
    "CREATE INDEX IF NOT EXISTS idx_profile_view_sources_pilot ON profile_view_sources(pilot_user_id, day)",
    "CREATE INDEX IF NOT EXISTS idx_pilot_links_user ON pilot_links(pilot_user_id)",
    "CREATE INDEX IF NOT EXISTS idx_campaign_pilot ON pilot_campaigns(pilot_user_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_contrib_campaign ON campaign_contributions(campaign_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_contrib_session ON campaign_contributions(stripe_session_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_pilot_profiles_no ON pilot_profiles(pilot_no)",
    "CREATE INDEX IF NOT EXISTS idx_opp_status_close ON opportunities(status, closes_at)",
    "CREATE INDEX IF NOT EXISTS idx_opp_posted_by ON opportunities(posted_by, status)",
    "CREATE INDEX IF NOT EXISTS idx_dm_pair ON direct_messages(client_user_id, pilot_user_id, id)",
    "CREATE INDEX IF NOT EXISTS idx_dm_pilot ON direct_messages(pilot_user_id, read_at)",
    "CREATE INDEX IF NOT EXISTS idx_dm_client ON direct_messages(client_user_id, read_at)",
    "CREATE INDEX IF NOT EXISTS idx_hangar_items_user ON hangar_items(user_id)",
    "CREATE INDEX IF NOT EXISTS idx_job_applications_user ON job_applications(user_id)",
    "CREATE INDEX IF NOT EXISTS idx_projects_owner ON projects(owner_id)",
    "CREATE INDEX IF NOT EXISTS idx_project_files_version ON project_files(version_id)",
    "CREATE INDEX IF NOT EXISTS idx_project_files_sha ON project_files(sha256)",
    "CREATE INDEX IF NOT EXISTS idx_project_comments_project ON project_comments(project_id)",
]


# Tables additives idempotentes (memes regles que les index : schema.sql ne
# tourne que sur une base neuve, la prod passe par run_migrations()).
_ADD_TABLES = [
    """CREATE TABLE IF NOT EXISTS stripe_commissions (
    reference TEXT PRIMARY KEY,
    currency TEXT NOT NULL,
    cents INTEGER NOT NULL,
    payout_id TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
)""",
    # Rappels d'echeance deja envoyes (reference.py) : un courriel par
    # brevet/attestation, par date d'echeance et par palier (30 j, 7 j).
    """CREATE TABLE IF NOT EXISTS expiry_reminders (
    kind        TEXT NOT NULL,                       -- cert | insurance
    ref_id      INTEGER NOT NULL,                    -- id du brevet, ou user_id pour l'assurance
    expires_at  TEXT NOT NULL,
    step        INTEGER NOT NULL,                    -- 30 | 7
    user_id     INTEGER REFERENCES users(id) ON DELETE CASCADE,
    sent_at     TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (kind, ref_id, expires_at, step)
)""",
    # Collectes « Soutenez ce pilote » + contributions (cf. services.campaign_*).
    """CREATE TABLE IF NOT EXISTS pilot_campaigns (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    pilot_user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title          TEXT NOT NULL,                    -- « Un drone thermique pour l'inspection »
    equipment      TEXT NOT NULL,                    -- ce que finance la collecte (modele, materiel)
    reason         TEXT NOT NULL,                    -- pourquoi, pour quelles missions, pour qui
    goal_amount    REAL NOT NULL,
    currency       TEXT NOT NULL DEFAULT 'CAD',
    raised_amount  REAL NOT NULL DEFAULT 0,          -- brut des contributions PAYEES
    contributors   INTEGER NOT NULL DEFAULT 0,
    status         TEXT NOT NULL DEFAULT 'active',   -- active | closed
    created_at     TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at     TEXT,
    closed_at      TEXT
)""",
    """CREATE TABLE IF NOT EXISTS campaign_contributions (
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id              INTEGER NOT NULL REFERENCES pilot_campaigns(id) ON DELETE CASCADE,
    supporter_user_id        INTEGER REFERENCES users(id) ON DELETE SET NULL,
    supporter_name           TEXT,                   -- affiche si is_public
    supporter_email          TEXT,
    amount                   REAL NOT NULL,          -- brut paye par le soutien
    platform_fee             REAL NOT NULL DEFAULT 0,-- part plateforme (CAMPAIGN_FEE_PCT)
    currency                 TEXT NOT NULL,
    message                  TEXT,
    is_public                INTEGER NOT NULL DEFAULT 1,
    status                   TEXT NOT NULL DEFAULT 'pending', -- pending | paid | transferred | refunded
    stripe_session_id        TEXT,
    stripe_payment_intent_id TEXT,
    stripe_transfer_id       TEXT,
    created_at               TEXT NOT NULL DEFAULT (datetime('now')),
    paid_at                  TEXT,
    transferred_at           TEXT
)""",
    # Livrables proposes par un pilote (ce que le client recoit).
    """CREATE TABLE IF NOT EXISTS pilot_deliverables (
    pilot_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    deliverable   TEXT NOT NULL,          -- code de config.DELIVERABLES
    PRIMARY KEY (pilot_user_id, deliverable)
)""",
    # Liens professionnels (site, avis Google, reseaux) : preuves hors plateforme.
    """CREATE TABLE IF NOT EXISTS pilot_links (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    pilot_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind          TEXT NOT NULL,          -- website | google | linkedin | ...
    url           TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
)""",
    # Partenaires geres par l'admin (section publique masquee tant qu'aucun
    # n'est actif).
    """CREATE TABLE IF NOT EXISTS partners (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'other',   -- insurance | training | shop | association | media | technology | institution | other
    url         TEXT,
    logo_path   TEXT,                             -- uploads/partner_<id>_<ts>.<ext> (servi par /media)
    blurb       TEXT,                             -- une phrase, en francais
    blurb_en    TEXT,
    blurb_es    TEXT,
    country     TEXT,
    city        TEXT,
    is_active   INTEGER NOT NULL DEFAULT 0,       -- 0 = prepare en coulisses, invisible du public
    sort_order  INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT
)""",
    # Premier contact : messages directs client -> pilote depuis la fiche,
    # avant toute mission (cf. services.contact_* ; bascule dans `messages`
    # quand le pilote propose un devis).
    """CREATE TABLE IF NOT EXISTS direct_messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    client_user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    pilot_user_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    sender_user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    body            TEXT NOT NULL,
    attachment_path TEXT,
    attachment_name TEXT,
    attachment_mime TEXT,
    attachment_size INTEGER,
    read_at         TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
)""",
    # Provenance des visiteurs, par jour et par pays. AUCUNE IP n'est stockee :
    # le pays est resolu a la volee (geoip.py) puis jete, seul l'agregat reste.
    """CREATE TABLE IF NOT EXISTS visit_countries (
    day     TEXT NOT NULL,                  -- 'AAAA-MM-JJ' (UTC)
    country TEXT NOT NULL,                  -- code ISO2, '??' si non localise
    kind    TEXT NOT NULL DEFAULT 'human',  -- human | unsure | bot (services.VISIT_KINDS)
    views   INTEGER NOT NULL DEFAULT 0,     -- pages vues (pas de visiteurs uniques :
                                            -- rien ne permet de les distinguer)
    PRIMARY KEY (day, country, kind)
)""",
    # Pages les plus vues et sites d'origine, par jour. Meme regle que
    # visit_countries : ni IP, ni cookie, ni visiteur unique. Du referent on ne
    # garde que le nom de domaine (jamais le chemin ni la requete), et rien
    # quand il vient de notre propre site.
    """CREATE TABLE IF NOT EXISTS visit_pages (
    day     TEXT NOT NULL,
    path    TEXT NOT NULL,                  -- chemin sans parametres, 120 car. max
    kind    TEXT NOT NULL DEFAULT 'human',  -- human | unsure | bot (services.VISIT_KINDS)
    views   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, path, kind)
)""",
    """CREATE TABLE IF NOT EXISTS visit_referrers (
    day     TEXT NOT NULL,
    host    TEXT NOT NULL,                  -- domaine d'origine, 'direct' sans referent
    views   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, host)
)""",
    # Vues d'une fiche pilote, par jour : montre au pilote que sa fiche vit.
    # Exclut ses propres passages et les robots ; aucun visiteur n'est retenu.
    """CREATE TABLE IF NOT EXISTS profile_views (
    day           TEXT NOT NULL,
    pilot_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    views         INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, pilot_user_id)
)""",
    # Pays des visites d'une fiche pilote, par jour (depuis 2026-10-11) : meme
    # filtre que profile_views ; pays resolu a la volee, IP jamais conservee.
    """CREATE TABLE IF NOT EXISTS profile_view_countries (
    day           TEXT NOT NULL,
    pilot_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    country       TEXT NOT NULL,                -- code ISO2, '??' si non localise
    views         INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, pilot_user_id, country)
)""",
    # Provenance des visites d'une fiche pilote, par jour (depuis 2026-10-11) :
    # nom de domaine d'origine seulement, ou rubrique d'AubePilot, jamais le chemin.
    """CREATE TABLE IF NOT EXISTS profile_view_sources (
    day           TEXT NOT NULL,
    pilot_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    source        TEXT NOT NULL,                -- domaine d'origine, 'direct', 'aubepilot:search|site'
    views         INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, pilot_user_id, source)
)""",
    # Compteur de visites du site (valeur cumulee ; affichee + config.SITE_VISIT_BASE).
    """CREATE TABLE IF NOT EXISTS site_counters (
        name  TEXT PRIMARY KEY,
        value INTEGER NOT NULL DEFAULT 0
    )""",
    # Boite de reception du formulaire /contact (cf. services.create_contact_message).
    """CREATE TABLE IF NOT EXISTS contact_messages (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        name          TEXT NOT NULL,
        email         TEXT NOT NULL,
        topic         TEXT NOT NULL,
        body          TEXT NOT NULL,
        user_id       INTEGER REFERENCES users(id) ON DELETE SET NULL,
        ip            TEXT,
        status        TEXT NOT NULL DEFAULT 'new',
        notified_at   TEXT,
        replied_at    TEXT,
        replied_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,
        reply_body    TEXT,
        reply_sent    INTEGER NOT NULL DEFAULT 0,
        created_at    TEXT NOT NULL DEFAULT (datetime('now'))
    )""",
    "CREATE INDEX IF NOT EXISTS idx_contact_status ON contact_messages(status)",
    # Cache de geocodage (code postal / adresse -> lat/lng), cf. geocode.py.
    # `found=0` memorise aussi les echecs pour ne pas re-solliciter Nominatim.
    """CREATE TABLE IF NOT EXISTS geocode_cache (
        q          TEXT PRIMARY KEY,
        lat        REAL,
        lng        REAL,
        label      TEXT,
        country    TEXT,
        found      INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    )""",
    # Titres des realisations traduits par MyMemory, cf. autotranslate.py.
    # `text` = l'original quand MyMemory n'a rien (pour ne pas redemander).
    """CREATE TABLE IF NOT EXISTS text_translations (
        src_lang   TEXT NOT NULL,              -- langue du pilote (users.lang, sinon fr)
        src_text   TEXT NOT NULL,              -- le titre tel qu'il l'a ecrit
        lang       TEXT NOT NULL,              -- langue de la page
        text       TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (src_lang, src_text, lang)
    )""",
    # Reglages que l'app pose elle-meme (ex. secret d'un webhook Stripe qu'elle
    # a cree) : DATA_DIR est le seul endroit inscriptible en prod, l'env root
    # ne l'est pas. Une variable d'environnement du meme nom a priorite.
    """CREATE TABLE IF NOT EXISTS app_settings (
        key        TEXT PRIMARY KEY,
        value      TEXT NOT NULL,
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    )""",
    # Blocages et signalements entre utilisateurs (Google Play, contenu UGC).
    """CREATE TABLE IF NOT EXISTS user_blocks (
    blocker_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    blocked_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (blocker_user_id, blocked_user_id)
)""",
    """CREATE TABLE IF NOT EXISTS reports (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    reporter_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    target_type      TEXT NOT NULL,
    target_id        INTEGER NOT NULL,
    target_user_id   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    reason           TEXT NOT NULL,
    details          TEXT,
    status           TEXT NOT NULL DEFAULT 'open',
    handled_at       TEXT,
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
)""",
    # Opportunites : appels d'offres publics (cf. opportunities.py).
    """CREATE TABLE IF NOT EXISTS opportunities (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    source        TEXT NOT NULL,                  -- canadabuys | seao
    source_ref    TEXT NOT NULL,                  -- identifiant chez la source
    kind          TEXT NOT NULL DEFAULT 'tender', -- tender | job
    title_fr      TEXT NOT NULL,
    title_en      TEXT NOT NULL,
    summary_fr    TEXT NOT NULL DEFAULT '',       -- 400 caracteres max, jamais l'avis complet
    summary_en    TEXT NOT NULL DEFAULT '',
    org           TEXT NOT NULL DEFAULT '',       -- organisme / donneur d'ouvrage
    country       TEXT NOT NULL DEFAULT 'Canada',
    region        TEXT NOT NULL DEFAULT 'Canada', -- province de reference ou 'Canada'
    regions_raw   TEXT NOT NULL DEFAULT '',
    city          TEXT NOT NULL DEFAULT '',
    url_fr        TEXT NOT NULL,                  -- lien vers l'avis d'origine
    url_en        TEXT,
    notice_type   TEXT NOT NULL DEFAULT '',
    category      TEXT NOT NULL DEFAULT '',       -- services | goods | construction
    i18n          TEXT NOT NULL DEFAULT '',       -- JSON {titles: {lang: titre}, urls: {lang: url}} (TED)
    link_checked_at TEXT,                          -- derniere verification du lien (verify_links)
    link_status   INTEGER,                        -- code HTTP obtenu
    specialties   TEXT NOT NULL DEFAULT '',       -- CSV codes MISSION_TYPES
    published_at  TEXT,
    closes_at     TEXT,
    status        TEXT NOT NULL DEFAULT 'published', -- published | closed | hidden (admin) | pending | rejected (offres deposees)
    first_seen_at TEXT NOT NULL,
    last_seen_at  TEXT NOT NULL,
    posted_by     INTEGER,                        -- offres deposees sur AubePilot (source 'aubepilot')
    body          TEXT NOT NULL DEFAULT '',       -- fiche complete d'une offre deposee
    apply_url     TEXT NOT NULL DEFAULT '',
    apply_email   TEXT NOT NULL DEFAULT '',
    employment_type TEXT NOT NULL DEFAULT '',     -- job_posts.EMPLOYMENT_TYPES
    salary        TEXT NOT NULL DEFAULT '',
    review_note   TEXT NOT NULL DEFAULT '',       -- motif d'un refus, montre a l'auteur
    UNIQUE(source, source_ref)
)""",
    # Numero de profil pose a la creation du profil pilote (cf. schema.sql).
    """CREATE TRIGGER IF NOT EXISTS trg_pilot_profiles_no AFTER INSERT ON pilot_profiles
WHEN NEW.pilot_no IS NULL
BEGIN
    UPDATE pilot_profiles SET pilot_no = (SELECT COALESCE(MAX(pilot_no), 0) + 1 FROM pilot_profiles)
    WHERE user_id = NEW.user_id;
END""",
    # Le Hangar (hangar.py) : décor choisi par le pilote et ses projets (2026-12-27).
    """CREATE TABLE IF NOT EXISTS hangars (
    user_id    INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    name       TEXT NOT NULL DEFAULT '',
    style      TEXT NOT NULL DEFAULT 'arche',
    wall       TEXT NOT NULL DEFAULT 'blanc',
    floor      TEXT NOT NULL DEFAULT 'beton',
    light      TEXT NOT NULL DEFAULT 'aube',
    is_public  INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
)""",
    """CREATE TABLE IF NOT EXISTS hangar_items (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,                    -- drone | app | site | course | other
    title      TEXT NOT NULL,
    note       TEXT NOT NULL DEFAULT '',         -- privée : jamais sur la page publique
    url        TEXT NOT NULL DEFAULT '',
    status     TEXT NOT NULL DEFAULT 'idea',     -- idea | building | done
    is_public  INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
)""",
    # Recrutement gratuit (job_posts.py) : candidatures et invitations (2026-12-29).
    """CREATE TABLE IF NOT EXISTS job_applications (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    opp_id     INTEGER NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    message    TEXT NOT NULL DEFAULT '',
    status     TEXT NOT NULL DEFAULT 'new',      -- new | shortlisted | declined | hired
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(opp_id, user_id)
)""",
    """CREATE TABLE IF NOT EXISTS job_invitations (
    opp_id     INTEGER NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    pilot_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (opp_id, pilot_id)
)""",
    # Projets de drones partagés (projects.py, 2026-12-29).
    """CREATE TABLE IF NOT EXISTS projects (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    summary     TEXT NOT NULL DEFAULT '',
    category    TEXT NOT NULL DEFAULT 'other',
    readme      TEXT NOT NULL DEFAULT '',         -- Markdown, sans HTML
    licence     TEXT NOT NULL DEFAULT 'cc-by-4.0',
    cover       TEXT NOT NULL DEFAULT '',
    is_public   INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT 'ok',       -- ok | hidden (retiré par l'équipe)
    copied_from INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
)""",
    """CREATE TABLE IF NOT EXISTS project_versions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    number     INTEGER NOT NULL,
    name       TEXT NOT NULL,
    notes      TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(project_id, number)
)""",
    """CREATE TABLE IF NOT EXISTS project_files (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id INTEGER NOT NULL REFERENCES project_versions(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    sha256     TEXT NOT NULL,                     -- DATA_DIR/projects/<ab>/<sha256>
    size       INTEGER NOT NULL
)""",
    """CREATE TABLE IF NOT EXISTS project_stars (
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (project_id, user_id)
)""",
    """CREATE TABLE IF NOT EXISTS project_comments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    body       TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
)""",
]

# AubeBeacon (balises de telemetrie) : le DDL vit dans beacon/schema.py, source
# unique reprise ici pour la prod existante et recopiee dans schema.sql.
from beacon.schema import TABLES as _BEACON_TABLES  # noqa: E402
_ADD_TABLES.extend(_BEACON_TABLES)
# Fil des pilotes (/fil, 2026-11-20) : DDL dans feed.py.
from feed import TABLES as _FEED_TABLES  # noqa: E402
_ADD_TABLES.extend(_FEED_TABLES)
# Suivi des missions (fermeture, questions publiques, relances, 2026-12-21) : mission_suivi.py.
from mission_suivi import TABLES as _SUIVI_TABLES, COLUMNS as _SUIVI_COLUMNS  # noqa: E402
_ADD_TABLES.extend(_SUIVI_TABLES)
_ADD_COLUMNS.extend(_SUIVI_COLUMNS)
# Diagnostic des envois de fichiers rates (2026-12-21) : diagnostic.py.
from diagnostic import TABLES as _DIAG_TABLES, COLUMNS as _DIAG_COLUMNS  # noqa: E402
_ADD_TABLES.extend(_DIAG_TABLES)
_ADD_COLUMNS.extend(_DIAG_COLUMNS)
# Forfaits à niveaux (Basique, Standard, Premium), délai de livraison et
# retouches (2026-12-28) : forfaits.py.
from forfaits import COLUMNS as _FORFAIT_COLUMNS  # noqa: E402
_ADD_COLUMNS.extend(_FORFAIT_COLUMNS)


def _site_preview_tables() -> list:
    """Aperçu du site web des membres (2026-12-29) : le DDL vit dans site_preview.py,
    qui importe db ; on le lit donc au moment de migrer."""
    from site_preview import TABLES
    return TABLES


def _album_ddl():
    """Albums de réalisations (2026-12-29) : le DDL vit dans albums.py, qui importe db."""
    import albums
    return albums


def _reclass_unconfirmed_visits(c) -> None:
    """Une seule fois (2026-12-24) : jusque-la « human » voulait dire « en-tetes
    credibles », sans preuve d'affichage. Ces lignes deviennent « unsure », et
    les arrivees « direct », gonflees par le collecteur, « ~direct » (masquees).
    Aucun nombre n'est perdu. Retour arriere : l'UPDATE inverse, pour les jours
    anterieurs a la date gardee dans app_settings."""
    key = "visits_confirmed_since"
    if c.execute("SELECT 1 FROM app_settings WHERE key=?", (key,)).fetchone():
        return
    c.execute("UPDATE visit_pages SET kind='unsure' WHERE kind='human'")
    c.execute("UPDATE visit_countries SET kind='unsure' WHERE kind='human'")
    c.execute("UPDATE visit_referrers SET host='~direct' WHERE host='direct'")
    c.execute("INSERT INTO app_settings (key, value, updated_at) VALUES (?, date('now'), datetime('now'))", (key,))


def run_migrations():
    """Applique les migrations additives manquantes (colonnes + index).
    Sûr et idempotent : a lancer a chaque demarrage.

    CONCURRENCE : gunicorn demarre plusieurs workers qui importent app.py en
    meme temps -> plusieurs run_migrations() simultanes. Sans verrou, deux
    workers voient la colonne absente, le second ALTER echoue en
    « duplicate column name » et le worker meurt (prod 502 le 2026-08-29).
    On prend donc un verrou d'ecriture (BEGIN IMMEDIATE, busy_timeout 30 s)
    AVANT de verifier les colonnes : le premier worker migre, les suivants
    attendent puis ne voient plus rien a faire. Ceinture et bretelles : un
    « duplicate column » residuel est ignore.
    """
    with standalone() as c:
        c.execute("BEGIN IMMEDIATE")
        for table, column, decl in _ADD_COLUMNS + _album_ddl().COLUMNS:
            if not _table_exists(c, table):
                # Base neuve en cours de creation par un autre worker : le
                # schema complet (colonne incluse) arrive via init_schema.
                log.info("migration: table %s absente, colonne %s ignoree", table, column)
                continue
            if _column_exists(c, table, column):
                continue
            try:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
                log.info("migration: %s.%s ajoutee", table, column)
            except sqlite3.OperationalError as exc:
                if "duplicate column" not in str(exc).lower():
                    raise
                log.info("migration: %s.%s deja presente (course)", table, column)
        for stmt in _ADD_TABLES + _site_preview_tables() + _album_ddl().TABLES:
            c.execute(stmt)
        if not _table_exists(c, "users"):
            # Schema pas encore la (course d'initialisation) : index et
            # rattrapages seront rejoues au prochain demarrage.
            return
        for stmt in _ADD_INDEXES + _album_ddl().INDEXES:
            c.execute(stmt)
        c.execute("CREATE INDEX IF NOT EXISTS idx_cert_review ON pilot_certifications(review_status)")
        for stmt in _POST_SQL:
            c.execute(stmt)
        _reclass_unconfirmed_visits(c)
        if _column_exists(c, "users", "member_no"):
            try:
                c.execute("ALTER TABLE users DROP COLUMN member_no")
            except sqlite3.OperationalError as exc:   # SQLite < 3.35 : colonne orpheline, sans effet
                log.warning("migration: users.member_no non supprimee (%s)", exc)
        _backfill_pilot_numbers(c)
        # commit par standalone() a la sortie du bloc


def _backfill_pilot_numbers(c) -> None:
    """Numerote les profils pilotes qui n'ont pas encore de numero, dans
    l'ordre de creation (user_id croissant), a la suite du plus grand numero
    deja attribue. Idempotent : ne touche jamais un numero existant."""
    rows = c.execute("SELECT user_id FROM pilot_profiles WHERE pilot_no IS NULL ORDER BY user_id").fetchall()
    if not rows:
        return
    nxt = (c.execute("SELECT COALESCE(MAX(pilot_no), 0) FROM pilot_profiles").fetchone()[0] or 0) + 1
    for r in rows:
        c.execute("UPDATE pilot_profiles SET pilot_no=? WHERE user_id=?", (nxt, r[0]))
        nxt += 1
    log.info("migration: %d numero(s) de profil attribue(s)", len(rows))


def _timed(query: str, params: Iterable, action):
    """Helper : execute `action()` et logue si > SLOW_QUERY_MS."""
    t0 = time.monotonic()
    try:
        return action()
    finally:
        ms = (time.monotonic() - t0) * 1000
        if ms > SLOW_QUERY_MS:
            log.warning("slow query %.0fms : %s", ms, query[:120].replace("\n", " "))


def fetchone(query: str, params: Iterable = ()) -> Optional[sqlite3.Row]:
    return _timed(query, params,
                  lambda: get_db().execute(query, tuple(params)).fetchone())


def fetchall(query: str, params: Iterable = ()) -> list:
    return _timed(query, params,
                  lambda: get_db().execute(query, tuple(params)).fetchall())


def execute(query: str, params: Iterable = (), commit: bool = True) -> sqlite3.Cursor:
    """INSERT / UPDATE / DELETE.

    `commit=True` (defaut) commit immediatement — usage classique.
    `commit=False` permet de batcher plusieurs ecritures dans 1 transaction
    (cf. context manager `transaction()` ci-dessous).
    """
    def _do():
        cur = get_db().execute(query, tuple(params))
        if commit:
            get_db().commit()
        return cur
    return _timed(query, params, _do)


def get_setting(key: str) -> Optional[str]:
    """Reglage pose par l'app (table app_settings), None s'il n'existe pas."""
    row = fetchone("SELECT value FROM app_settings WHERE key=?", (key,))
    return row["value"] if row else None


def set_setting(key: str, value: str) -> None:
    execute(
        "INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, datetime('now')) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
        (key, value),
    )


@contextmanager
def transaction():
    """Bloc atomique : tout ou rien.

    Utilisation :
        with db.transaction():
            db.execute("INSERT ...", commit=False)
            db.execute("UPDATE ...", commit=False)
        # commit auto a la sortie, rollback si exception

    Equivalent a un BEGIN/COMMIT explicite. Beaucoup plus rapide que 10
    appels execute() qui chacun commit (10 fsyncs vs 1).
    """
    conn = get_db()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Distance approximative en km entre deux coordonnees."""
    if None in (lat1, lng1, lat2, lng2):
        return float("inf")
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)
    a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlng / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))
