"""Logique metier AubePilot : missions, pilotes, encheres, bookings.

Garde le code SQL ici pour ne pas alourdir app.py. Pas d'ORM, on prefere
voir les requetes a plat. Les fonctions retournent des dicts (sqlite3.Row
converti) pour rester serialisables JSON.
"""
import json
from urllib.parse import urlparse
import os
import logging
import math
import re
from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional

import autotranslate
import db
import forfaits
import i18n
import thumbs
from config import (
    CAMPAIGN_FEE_PCT,
    CAMPAIGN_GOAL_MAX,
    CAMPAIGN_GOAL_MIN,
    CONTRIBUTION_MAX,
    CONTRIBUTION_MIN,
    STRIPE_CONNECT_ENABLED,
    DELIVERABLES,
    MAX_PILOT_LINKS,
    PILOT_LINK_KINDS,
    PILOT_LINK_KIND_CODES,
    BID_STATUS,
    CURRENCIES,
    ORG_KINDS,
    BOOKING_STATUS,
    DEFAULT_CURRENCY,
    DEFAULT_SEARCH_RADIUS_KM,
    MAX_SEARCH_RADIUS_KM,
    MISSION_STATUS,
    MISSION_TYPES,
    MESSAGE_BANNED_PATTERNS,
    CANCELLATION_GRACE_HOURS,
    CANCELLATION_PILOT_FEE_CAP,
    CANCELLATION_PILOT_FEE_PCT,
    PLATFORM_FEE_PCT,
    PLATFORM_FEE_TIERS,
    PROFILE_KIND_CODES,
)

log = logging.getLogger("aubepilot.services")


def _csv(values: Optional[Iterable[str]]) -> Optional[str]:
    if not values:
        return None
    seen, out = set(), []
    for v in values:
        v = (v or "").strip()
        if v and v not in seen:
            seen.add(v)
            out.append(v)
    return ",".join(out) if out else None


def row_to_dict(row) -> Optional[dict]:
    return dict(row) if row is not None else None


# ---------------------------------------------------------------------------
# Profil pilote
# ---------------------------------------------------------------------------

def upsert_pilot_profile(user_id: int, **fields) -> Optional[dict]:
    existing = db.fetchone("SELECT 1 FROM pilot_profiles WHERE user_id=?", (user_id,))
    allowed = {
        "headline", "business_name", "years_experience", "hourly_rate", "daily_rate",
        "currency", "travel_radius_km", "accepts_remote", "insurance",
        "insurance_company", "insurance_policy", "is_available",
        "languages", "portfolio_url", "accepts_urgent",
        "kind", "school_programs", "business_email",
    }
    data = {k: fields[k] for k in fields if k in allowed and fields[k] is not None}
    if not existing:
        cols = ["user_id"] + list(data.keys())
        placeholders = ",".join("?" for _ in cols)
        db.execute(
            f"INSERT INTO pilot_profiles ({','.join(cols)}) VALUES ({placeholders})",
            [user_id] + [data[c] for c in data],
        )
    elif data:
        sets = ", ".join(f"{k}=?" for k in data)
        params = list(data.values()) + [user_id]
        db.execute(
            f"UPDATE pilot_profiles SET {sets}, updated_at=datetime('now') WHERE user_id=?",
            params,
        )
    return get_pilot_profile(user_id)


def mask_full_name(full_name: str) -> str:
    """Anonymise un nom complet en gardant le prenom et l'initiale du nom.

    "Amine Benali"   -> "Amine B."
    "Sophie Tremblay" -> "Sophie T."
    "Marie Dubois Pellerin" -> "Marie D."   (premier nom de famille)
    "Cher" / mononyme -> "Cher"             (rien a masquer)
    """
    name = (full_name or "").strip()
    if not name:
        return ""
    parts = name.split()
    if len(parts) < 2:
        return parts[0]
    return f"{parts[0]} {parts[1][0].upper()}."


def public_name(p: dict) -> str:
    """Nom affiche dans les listes/cartes : les organisations (entreprise,
    ecole, boutique) sous leur raison sociale, les pilotes sous leur nom
    complet. Decision du 2026-09-19 : un pilote pro veut etre trouve et
    reconnu, comme sur les annuaires concurrents ; le masquage
    « Prenom N. » ne s'applique plus qu'aux CLIENTS (mask_full_name)."""
    if (p.get("kind") in ORG_KINDS) and (p.get("business_name") or "").strip():
        return p["business_name"].strip()
    return (p.get("full_name") or "").strip()


def count_pilots_by_kind(only_available: bool = True) -> dict:
    """Effectifs par type de profil pour les onglets de l'annuaire."""
    q = ("SELECT COALESCE(p.kind, 'pro') AS kind, COUNT(*) AS n "
         "FROM users u JOIN pilot_profiles p ON p.user_id = u.id "
         "WHERE u.role IN ('pilot', 'both') AND u.deleted_at IS NULL ")
    if only_available:
        q += "AND p.is_available = 1 "
    q += "GROUP BY COALESCE(p.kind, 'pro')"
    out = {k: 0 for k in PROFILE_KIND_CODES}
    for r in db.fetchall(q):
        out[r["kind"] if r["kind"] in out else "pro"] += int(r["n"])
    out["all"] = sum(out[k] for k in PROFILE_KIND_CODES)
    return out


def has_funded_relation(viewer_user_id: int, pilot_user_id: int) -> bool:
    """True si le viewer (probablement un client) a au moins un booking
    paye en escrow avec ce pilote (funded / in_progress / completed /
    disputed). Utilise pour decider si on revele le nom complet, la
    ville exacte et le portfolio_url du pilote.

    Si viewer == pilote lui-meme, retourne True (il voit toujours sa propre
    fiche en clair).
    """
    if not viewer_user_id or not pilot_user_id:
        return False
    if viewer_user_id == pilot_user_id:
        return True
    row = db.fetchone(
        "SELECT 1 FROM bookings "
        "WHERE pilot_user_id=? AND client_user_id=? "
        "AND status IN ('funded','in_progress','completed','disputed') "
        "LIMIT 1",
        (pilot_user_id, viewer_user_id),
    )
    return bool(row)


# ---------------------------------------------------------------------------
# Compteur de visites du site (vanity metric publique). La valeur stockee est
# le cumul reel ; l'affichage ajoute config.SITE_VISIT_BASE.
# ---------------------------------------------------------------------------
def bump_visits() -> int:
    """Incremente le compteur de visites et retourne la nouvelle valeur brute."""
    db.execute(
        "INSERT INTO site_counters(name, value) VALUES('visits', 1) "
        "ON CONFLICT(name) DO UPDATE SET value = value + 1"
    )
    row = db.fetchone("SELECT value FROM site_counters WHERE name='visits'")
    return int(row["value"]) if row else 0


def get_visits() -> int:
    """Valeur brute du compteur de visites (0 si jamais incremente)."""
    row = db.fetchone("SELECT value FROM site_counters WHERE name='visits'")
    return int(row["value"]) if row else 0


# ---------------------------------------------------------------------------
# Provenance des visiteurs
#
# On compte des PAGES VUES par pays et par jour, pas des visiteurs uniques :
# sans cookie ni empreinte, deux visites ne peuvent pas etre rattachees a la
# meme personne, et c'est voulu. Aucune IP n'entre en base.
# ---------------------------------------------------------------------------

# Trois sortes de pages vues : « bot » (se nomme ou se trahit), « unsure »
# (en-tetes credibles, mais la page n'a pas confirme son affichage) et « human »
# (affichage confirme par visit-beacon.js). Voir confirm_visit.
VISIT_KINDS = ("human", "unsure", "bot")


def confirm_visit(day: str, path: str, country: Optional[str], referrer: Optional[str] = None) -> bool:
    """La page a ete affichee : une page vue passe de « unsure » a « human ».
    False si aucune page non confirmee n'attend ce jour-la pour ce chemin : un
    jeton rejoue ne peut donc jamais compter plus de pages que le serveur n'en
    a servi. `referrer` : domaine d'arrivee deja reduit, None si interne."""
    code = (country or "??").upper()[:2]
    p = (path or "/")[:120]
    with db.transaction():
        cur = db.execute("UPDATE visit_pages SET views = views - 1 "
                         "WHERE day=? AND path=? AND kind='unsure' AND views > 0", (day, p), commit=False)
        if cur.rowcount != 1:
            return False
        db.execute("INSERT INTO visit_pages(day, path, kind, views) VALUES(?, ?, 'human', 1) "
                   "ON CONFLICT(day, path, kind) DO UPDATE SET views = views + 1", (day, p), commit=False)
        db.execute("UPDATE visit_countries SET views = views - 1 "
                   "WHERE day=? AND country=? AND kind='unsure' AND views > 0", (day, code), commit=False)
        db.execute("INSERT INTO visit_countries(day, country, kind, views) VALUES(?, ?, 'human', 1) "
                   "ON CONFLICT(day, country, kind) DO UPDATE SET views = views + 1", (day, code), commit=False)
        if referrer:
            db.execute("INSERT INTO visit_referrers(day, host, views) VALUES(?, ?, 1) "
                       "ON CONFLICT(day, host) DO UPDATE SET views = views + 1", (day, referrer), commit=False)
    return True


def bump_country_visit(country: Optional[str], *, is_bot: bool = False) -> None:
    db.execute(
        "INSERT INTO visit_countries(day, country, kind, views) "
        "VALUES(date('now'), ?, ?, 1) "
        "ON CONFLICT(day, country, kind) DO UPDATE SET views = views + 1",
        ((country or "??").upper()[:2], "bot" if is_bot else "unsure"),
    )


def visits_by_country(days: int = 30, *, kind: str = "human") -> list:
    """[{country, views, share}] sur les N derniers jours, du plus visite au
    moins visite. `share` est le pourcentage du total."""
    rows = db.fetchall(
        "SELECT country, SUM(views) AS views FROM visit_countries "
        "WHERE kind = ? AND day >= date('now', ?) "
        "GROUP BY country ORDER BY views DESC, country",
        (kind, f"-{max(1, int(days))} days"),
    )
    out = [{"country": r["country"], "views": int(r["views"])} for r in rows]
    total = sum(r["views"] for r in out) or 1
    for r in out:
        r["share"] = round(100 * r["views"] / total, 1)
    return out


def visits_daily(days: int = 30, *, kind: str = "human") -> list:
    """[{day, views}] pour la courbe, jours sans visite compris."""
    rows = db.fetchall(
        "SELECT day, SUM(views) AS views FROM visit_countries "
        "WHERE kind = ? AND day >= date('now', ?) GROUP BY day ORDER BY day",
        (kind, f"-{max(1, int(days))} days"),
    )
    return [{"day": r["day"], "views": int(r["views"])} for r in rows]


SEARCH_ENGINE_HOSTS = ("google.", "bing.com", "duckduckgo.com", "yahoo.", "yandex.", "baidu.com",
                       "ecosia.org", "qwant.com", "brave.com", "startpage.com", "ask.com", "seznam.cz")
SOCIAL_HOSTS = ("linkedin.com", "lnkd.in", "facebook.com", "fb.com", "instagram.com", "t.co", "twitter.com",
                "x.com", "t.me", "reddit.com", "youtube.com", "youtu.be", "tiktok.com", "pinterest.",
                "threads.net", "whatsapp.com", "snapchat.com")


def referrer_host(referrer: Optional[str], own_host: str = "") -> Optional[str]:
    """Domaine d'origine d'une visite, ou 'direct'. None quand le referent est
    notre propre site (navigation interne, pas une arrivee). On retire le
    « www. » et on ne garde jamais le chemin : « google.com », pas la requete."""
    ref = (referrer or "").strip()
    if not ref:
        return "direct"
    try:
        from urllib.parse import urlsplit
        host = (urlsplit(ref).hostname or "").lower().strip(".")
    except ValueError:
        return None
    if not host:
        return "direct"
    if host.startswith("www."):
        host = host[4:]
    own = (own_host or "").lower().split(":")[0]
    if own.startswith("www."):
        own = own[4:]
    if own and (host == own or host.endswith("." + own)):
        return None
    return host[:120]


def _host_matches(host: str, patterns) -> bool:
    h = host.lower()
    for s in patterns:
        if s.endswith("."):                      # famille de domaines : google., yahoo.
            if h == s[:-1] or h.startswith(s) or ("." + s) in ("." + h):
                return True
        elif h == s or h.endswith("." + s):      # domaine exact ou sous-domaine
            return True
    return False


def referrer_family(host: str) -> str:
    """search | social | direct | site : pour regrouper la provenance."""
    if host == "direct":
        return "direct"
    if _host_matches(host, SEARCH_ENGINE_HOSTS):
        return "search"
    if _host_matches(host, SOCIAL_HOSTS):
        return "social"
    return "site"


# Noms parlants des sites d'origine les plus courants, pour le pilote.
SOURCE_NAMES = (
    ("google.", "Google"), ("bing.com", "Bing"), ("duckduckgo.com", "DuckDuckGo"), ("yahoo.", "Yahoo"),
    ("ecosia.org", "Ecosia"), ("qwant.com", "Qwant"), ("brave.com", "Brave"), ("yandex.", "Yandex"),
    ("baidu.com", "Baidu"), ("facebook.com", "Facebook"), ("fb.com", "Facebook"),
    ("instagram.com", "Instagram"), ("linkedin.com", "LinkedIn"), ("lnkd.in", "LinkedIn"),
    ("t.co", "X"), ("x.com", "X"), ("twitter.com", "X"), ("youtube.com", "YouTube"),
    ("youtu.be", "YouTube"), ("whatsapp.com", "WhatsApp"), ("reddit.com", "Reddit"),
    ("tiktok.com", "TikTok"), ("pinterest.", "Pinterest"), ("t.me", "Telegram"),
    ("threads.net", "Threads"), ("snapchat.com", "Snapchat"), ("chatgpt.com", "ChatGPT"),
    ("perplexity.ai", "Perplexity"),
)
# Pages d'AubePilot qui listent des pilotes (chemin sans prefixe de langue).
PILOT_LISTING_PATHS = ("/", "/pilotes", "/ecoles", "/part-107")


def profile_view_source(referrer: Optional[str], own_host: str = "") -> str:
    """Provenance d'une vue de fiche : domaine d'origine (« google.ca »),
    « direct », ou pour une navigation interne « aubepilot:search » (accueil
    et carte, annuaire, pays, specialites, ecoles, Part 107) ou
    « aubepilot:site » (toute autre page). Jamais le chemin lui-meme."""
    host = referrer_host(referrer, own_host)
    if host:
        return host
    try:
        from urllib.parse import urlsplit
        path = urlsplit(referrer or "").path or "/"
    except ValueError:
        return "aubepilot:site"
    rest = i18n.split_prefix(path)[1].rstrip("/") or "/"
    parts = rest.split("/")
    if rest in PILOT_LISTING_PATHS or (len(parts) > 2 and parts[1] == "pilotes" and not parts[2].isdigit()):
        return "aubepilot:search"
    return "aubepilot:site"


def source_label(source: str, lang: str) -> str:
    """Nom montre au pilote pour une provenance."""
    special = {"direct": "stats.source_direct", "aubepilot:search": "stats.source_search",
               "aubepilot:site": "stats.source_site"}
    if source in special:
        return i18n.t(special[source], lang)
    for pattern, name in SOURCE_NAMES:
        if _host_matches(source, (pattern,)):
            return name
    return source


def bump_page_visit(path: str, *, is_bot: bool = False) -> None:
    """Une page servie de plus pour ce chemin. Le visiteur et son site
    d'origine ne sont comptes qu'a la confirmation (confirm_visit)."""
    p = (path or "/").split("?", 1)[0][:120]
    kind = "bot" if is_bot else "unsure"
    db.execute(
        "INSERT INTO visit_pages(day, path, kind, views) VALUES(date('now'), ?, ?, 1) "
        "ON CONFLICT(day, path, kind) DO UPDATE SET views = views + 1", (p, kind),
    )


def visits_by_page(days: int = 30, *, kind: str = "human", limit: int = 25) -> list:
    rows = db.fetchall(
        "SELECT path, SUM(views) AS views FROM visit_pages WHERE kind = ? AND day >= date('now', ?) "
        "GROUP BY path ORDER BY views DESC, path LIMIT ?",
        (kind, f"-{max(1, int(days))} days", int(limit)),
    )
    out = [{"path": r["path"], "views": int(r["views"])} for r in rows]
    total = db.fetchone("SELECT COALESCE(SUM(views), 0) AS v FROM visit_pages WHERE kind = ? AND day >= date('now', ?)",
                        (kind, f"-{max(1, int(days))} days"))["v"] or 1
    for r in out:
        r["share"] = round(100 * r["views"] / total, 1)
    return out


def visits_by_referrer(days: int = 30, *, limit: int = 25) -> dict:
    """{rows: [{host, family, views, share}], families: {search, social, site, direct}}."""
    rows = db.fetchall(
        "SELECT host, SUM(views) AS views FROM visit_referrers WHERE day >= date('now', ?) "
        "AND host NOT LIKE '~%' GROUP BY host ORDER BY views DESC, host",
        (f"-{max(1, int(days))} days",),
    )
    out = [{"host": r["host"], "views": int(r["views"]), "family": referrer_family(r["host"])} for r in rows]
    total = sum(r["views"] for r in out) or 1
    fam = {"search": 0, "social": 0, "site": 0, "direct": 0}
    for r in out:
        r["share"] = round(100 * r["views"] / total, 1)
        fam[r["family"]] += r["views"]
    return {"rows": out[:limit], "families": fam, "total": total if out else 0}


def bump_profile_view(pilot_user_id: int, country: Optional[str] = None,
                      source: Optional[str] = None) -> None:
    """Une vue de fiche, son pays (ISO2 deja resolu, « ?? » s'il manque) et
    sa provenance (voir profile_view_source)."""
    db.execute(
        "INSERT INTO profile_views(day, pilot_user_id, views) VALUES(date('now'), ?, 1) "
        "ON CONFLICT(day, pilot_user_id) DO UPDATE SET views = views + 1", (int(pilot_user_id),),
    )
    db.execute(
        "INSERT INTO profile_view_countries(day, pilot_user_id, country, views) "
        "VALUES(date('now'), ?, ?, 1) "
        "ON CONFLICT(day, pilot_user_id, country) DO UPDATE SET views = views + 1",
        (int(pilot_user_id), (country or "??").upper()[:2]),
    )
    db.execute(
        "INSERT INTO profile_view_sources(day, pilot_user_id, source, views) "
        "VALUES(date('now'), ?, ?, 1) "
        "ON CONFLICT(day, pilot_user_id, source) DO UPDATE SET views = views + 1",
        (int(pilot_user_id), (source or "direct")[:120]),
    )


def profile_view_counts(pilot_user_id: int) -> dict:
    """{d7, d30, total} vues de la fiche (hors robots et hors le pilote)."""
    row = db.fetchone(
        "SELECT COALESCE(SUM(CASE WHEN day >= date('now', '-7 days') THEN views END), 0) AS d7, "
        "       COALESCE(SUM(CASE WHEN day >= date('now', '-30 days') THEN views END), 0) AS d30, "
        "       COALESCE(SUM(views), 0) AS total FROM profile_views WHERE pilot_user_id=?",
        (int(pilot_user_id),),
    )
    return {"d7": int(row["d7"]), "d30": int(row["d30"]), "total": int(row["total"])}


def most_viewed_profiles(days: int = 30, limit: int = 10) -> list:
    return [dict(r) for r in db.fetchall(
        "SELECT v.pilot_user_id AS user_id, u.username, u.full_name, SUM(v.views) AS views "
        "FROM profile_views v JOIN users u ON u.id = v.pilot_user_id "
        "WHERE v.day >= date('now', ?) GROUP BY v.pilot_user_id ORDER BY views DESC LIMIT ?",
        (f"-{max(1, int(days))} days", int(limit)),
    )]


# « Mes statistiques » du pilote (2026-10-11). Tout vient de l'activite reelle
# sur la plateforme (vues de fiche, demandes, devis, reservations payees) :
# rien n'est declare a la main, contrairement aux annuaires sans transaction.
STATS_PERIODS = ("30", "365", "all")
STATS_WEEKS = 12
STATS_TOP_COUNTRIES = 5
PROFILE_COUNTRIES_SINCE = "2026-10-11"   # premier jour de profile_view_countries
PROFILE_SOURCES_SINCE = "2026-10-11"     # premier jour de profile_view_sources


def _money_lines(rows) -> list:
    """[{currency, gross, net}] -> textes « 1 250 CAD » (espace fine)."""
    def fmt(x, cur):
        v = round(float(x or 0), 2)
        # Decimales seulement si le montant ne tombe pas juste : arrondi a
        # l'unite, 1,60 $ de part pilote s'affichait « 2 CAD ».
        out = f"{v:,.0f}" if v == int(v) else f"{v:,.2f}"
        return out.replace(",", " ") + f" {cur}"
    return [{"currency": r["currency"], "gross": fmt(r["gross"], r["currency"]),
             "net": fmt(r["net"], r["currency"])} for r in rows]


def _visit_countries(pilot_user_id: int, window: tuple, lang: str) -> list:
    """Pays des visites de la fiche : les 5 premiers, puis « autres pays » et
    « non localise » regroupes. [{code, flag, name, n, pct}]."""
    import geoip
    w, a = window
    rows = db.fetchall(
        "SELECT country, SUM(views) AS n FROM profile_view_countries "
        f"WHERE pilot_user_id=?{w} GROUP BY country ORDER BY n DESC, country",
        (int(pilot_user_id), *a))
    known = [(r["country"], int(r["n"])) for r in rows if r["country"] != "??"]
    unknown = sum(int(r["n"]) for r in rows if r["country"] == "??")
    total = sum(n for _c, n in known) + unknown
    if not total:
        return []
    out = [{"code": c, "flag": geoip.flag(c),
            "name": i18n.country_name(geoip.country_fr(c), lang), "n": n}
           for c, n in known[:STATS_TOP_COUNTRIES]]
    others = sum(n for _c, n in known[STATS_TOP_COUNTRIES:])
    if others:
        out.append({"code": "*", "flag": "", "name": i18n.t("stats.countries_other", lang), "n": others})
    if unknown:
        out.append({"code": "??", "flag": "🌐", "name": i18n.t("stats.countries_unknown", lang), "n": unknown})
    for r in out:
        r["pct"] = round(100 * r["n"] / total)
    return out


def _visit_sources(pilot_user_id: int, window: tuple, lang: str) -> list:
    """Provenance des visites de la fiche, regroupee par nom (google.com et
    google.ca -> Google) : les 5 premieres, puis « autres sites ».
    [{name, n, pct}]."""
    w, a = window
    by_name: dict = {}
    for r in db.fetchall(
            "SELECT source, SUM(views) AS n FROM profile_view_sources "
            f"WHERE pilot_user_id=?{w} GROUP BY source", (int(pilot_user_id), *a)):
        name = source_label(r["source"], lang)
        by_name[name] = by_name.get(name, 0) + int(r["n"])
    total = sum(by_name.values())
    if not total:
        return []
    ranked = sorted(by_name.items(), key=lambda kv: (-kv[1], kv[0]))
    out = [{"name": name, "n": n} for name, n in ranked[:STATS_TOP_COUNTRIES]]
    others = sum(n for _name, n in ranked[STATS_TOP_COUNTRIES:])
    if others:
        out.append({"name": i18n.t("stats.sources_other", lang), "n": others})
    for r in out:
        r["pct"] = round(100 * r["n"] / total)
    return out


def pilot_stats(pilot_user_id: int, period: str = "all", lang: str = "fr") -> dict:
    """Chiffres de la section « Mes statistiques » sur la periode demandee
    (30 jours, 12 mois ou depuis le debut).

    - visites : vues de fiche (hors robots et hors le pilote lui-meme) ;
    - demandes : missions qui le visent (« Réserver » / « Contacter »), hors
      celles qu'il cree lui-meme depuis un fil, + premiers messages directs
      (un fil par client, date du premier message) ;
    - devis envoyes / acceptes ;
    - mandats conclus : reservations payees (sequestre ou reglement en
      direct), ni annulees ni remboursees ; montants par devise, brut et net
      de la commission retenue ;
    - types de travaux de ces mandats ;
    - pays des visites (comptes depuis PROFILE_COUNTRIES_SINCE seulement) ;
    - provenance des visites (depuis PROFILE_SOURCES_SINCE seulement) ;
    - courbe des visites des 12 dernieres semaines (quelle que soit la periode).
    """
    uid = int(pilot_user_id)
    if period not in STATS_PERIODS:
        period = "all"
    since = {"30": "-30 days", "365": "-365 days"}.get(period)

    def window(col, is_day=False):
        if not since:
            return "", ()
        return (f" AND {col} >= date('now', ?)" if is_day
                else f" AND {col} >= datetime('now', ?)"), (since,)

    w, a = window("day", is_day=True)
    views = int(db.fetchone(
        f"SELECT COALESCE(SUM(views), 0) AS n FROM profile_views WHERE pilot_user_id=?{w}",
        (uid, *a))["n"])

    countries = _visit_countries(uid, (w, a), lang)
    sources = _visit_sources(uid, (w, a), lang)
    # Les pays ne sont releves que depuis PROFILE_COUNTRIES_SINCE : on le dit
    # tant que la periode commence avant, sinon leur total semblerait faux.
    period_start = (datetime.now(timezone.utc).date() - timedelta(days=int(period))).isoformat() \
        if since else ""
    countries_since = PROFILE_COUNTRIES_SINCE if period_start < PROFILE_COUNTRIES_SINCE else ""
    sources_since = PROFILE_SOURCES_SINCE if period_start < PROFILE_SOURCES_SINCE else ""

    w, a = window("created_at")
    req_missions = int(db.fetchone(
        f"SELECT COUNT(*) AS n FROM missions WHERE targeted_pilot_id=? AND from_contact=0{w}",
        (uid, *a))["n"])
    w, a = window("first_at")
    req_messages = int(db.fetchone(
        "SELECT COUNT(*) AS n FROM (SELECT MIN(created_at) AS first_at FROM direct_messages "
        f"WHERE pilot_user_id=? GROUP BY client_user_id) WHERE 1=1{w}",
        (uid, *a))["n"])
    requests = req_missions + req_messages

    w, a = window("created_at")
    bids = db.fetchone(
        "SELECT COUNT(*) AS n, COALESCE(SUM(status='accepted'), 0) AS accepted "
        f"FROM bids WHERE pilot_user_id=?{w}", (uid, *a))

    w, a = window("b.paid_at")
    concluded = (" FROM bookings b JOIN missions m ON m.id = b.mission_id "
                 "WHERE b.pilot_user_id=? AND b.paid_at IS NOT NULL "
                 f"AND b.status NOT IN ('cancelled', 'refunded'){w}")
    contracts = db.fetchone(
        "SELECT COUNT(*) AS n, COALESCE(SUM(b.status='completed'), 0) AS completed" + concluded,
        (uid, *a))
    money = _money_lines(db.fetchall(
        "SELECT b.currency, SUM(b.agreed_price) AS gross, "
        "       SUM(b.agreed_price - b.platform_fee) AS net" + concluded +
        " GROUP BY b.currency ORDER BY gross DESC", (uid, *a)))
    types = [{"code": r["code"], "n": int(r["n"])} for r in db.fetchall(
        "SELECT m.mission_type AS code, COUNT(*) AS n" + concluded +
        " GROUP BY m.mission_type ORDER BY n DESC, code", (uid, *a))]

    # Courbe : semaine 0 = les 7 derniers jours (aujourd'hui compris, UTC
    # comme date('now')), affichee de la plus ancienne a la plus recente.
    per_week = {int(r["w"]): int(r["n"]) for r in db.fetchall(
        "SELECT CAST((julianday(date('now')) - julianday(day)) / 7 AS INTEGER) AS w, "
        "SUM(views) AS n FROM profile_views WHERE pilot_user_id=? AND day > date('now', ?) "
        "GROUP BY w", (uid, f"-{7 * STATS_WEEKS} days"))}
    today = datetime.now(timezone.utc).date()
    top = max(per_week.values(), default=0)
    weeks = []
    for wk in range(STATS_WEEKS - 1, -1, -1):
        n = per_week.get(wk, 0)
        weeks.append({"n": n, "start": (today - timedelta(days=7 * wk + 6)).isoformat(),
                      "pct": round(100 * n / top) if top else 0})

    # Taux visite -> demande en pour cent entier (« < 1 » plutot qu'un 0
    # trompeur). Masque si une demande arrive sans visite comptee (lien direct
    # vers un forfait) : un taux au-dessus de 100 % ne voudrait rien dire.
    conversion = None
    if views and requests and requests <= views:
        pct = 100 * requests / views
        conversion = "< 1" if pct < 1 else str(round(pct))
    return {
        "period": period, "views": views,
        "requests": requests, "req_missions": req_missions, "req_messages": req_messages,
        "conversion": conversion,
        "bids": int(bids["n"]), "bids_accepted": int(bids["accepted"]),
        "contracts": int(contracts["n"]), "contracts_completed": int(contracts["completed"]),
        "money": money, "types": types,
        "countries": countries, "countries_since": countries_since,
        "sources": sources, "sources_since": sources_since,
        "weeks": weeks, "weeks_total": sum(x["n"] for x in weeks),
    }


def visits_daily_detail(days: int = 30) -> list:
    """Une ligne par jour (du plus recent au plus ancien) : pages vues
    humaines et robots, nombre de pays, premier pays, arrivees par moteur de
    recherche et par reseau social. Les jours sans visite n'apparaissent pas."""
    since = f"-{max(1, int(days))} days"
    by_day: dict = {}
    for r in db.fetchall(
        "SELECT day, kind, SUM(views) AS views, COUNT(DISTINCT country) AS countries "
        "FROM visit_countries WHERE day >= date('now', ?) GROUP BY day, kind", (since,)):
        d = by_day.setdefault(r["day"], {"day": r["day"], "human": 0, "unsure": 0, "bot": 0, "countries": 0,
                                         "top_country": None, "top_views": 0, "search": 0, "social": 0})
        d[r["kind"]] = int(r["views"])
        if r["kind"] == "human":
            d["countries"] = int(r["countries"])
    for r in db.fetchall(
        "SELECT day, country, views FROM visit_countries WHERE kind='human' AND day >= date('now', ?) "
        "ORDER BY day, views DESC", (since,)):
        d = by_day.get(r["day"])
        if d and int(r["views"]) > d["top_views"] and r["country"] != "??":
            d["top_country"], d["top_views"] = r["country"], int(r["views"])
    for r in db.fetchall(
        "SELECT day, host, views FROM visit_referrers WHERE day >= date('now', ?)", (since,)):
        d = by_day.get(r["day"])
        if d:
            fam = referrer_family(r["host"])
            if fam in ("search", "social"):
                d[fam] += int(r["views"])
    return [by_day[k] for k in sorted(by_day, reverse=True)]


def visits_export_rows(days: int = 30) -> list:
    """Lignes brutes (jour, pays, type, pages vues) pour un export CSV."""
    return [dict(r) for r in db.fetchall(
        "SELECT day, country, kind, views FROM visit_countries WHERE day >= date('now', ?) "
        "ORDER BY day DESC, kind, views DESC", (f"-{max(1, int(days))} days",))]


def signups_by_source(days: Optional[int] = None) -> list:
    """Inscriptions par code de lien suivi (users.signup_source, ?src=) :
    [{source, accounts, pilots}], les arrivees directes sous source=''.
    `days` restreint aux comptes crees depuis ce nombre de jours. Les comptes
    supprimes restent comptes : la question est « qui est venu par ou »."""
    q = ("SELECT COALESCE(signup_source, '') AS source, COUNT(*) AS accounts, "
         "SUM(CASE WHEN role IN ('pilot','both') THEN 1 ELSE 0 END) AS pilots FROM users ")
    args: list = []
    if days:
        q += "WHERE created_at >= datetime('now', ?) "
        args.append(f"-{int(days)} days")
    q += "GROUP BY COALESCE(signup_source, '') ORDER BY accounts DESC, source"
    return [dict(r) for r in db.fetchall(q, tuple(args))]


def visits_totals(days: int = 30) -> dict:
    rows = db.fetchall(
        "SELECT kind, SUM(views) AS views FROM visit_countries "
        "WHERE day >= date('now', ?) GROUP BY kind",
        (f"-{max(1, int(days))} days",),
    )
    by = {r["kind"]: int(r["views"]) for r in rows}
    return {k: by.get(k, 0) for k in VISIT_KINDS}


def get_pilot_profile(user_id: int) -> Optional[dict]:
    row = db.fetchone(
        "SELECT u.*, p.pilot_no, p.headline, p.business_name, p.business_email, p.kind, p.school_programs, "
        "p.years_experience, p.hourly_rate, p.daily_rate, "
        "p.currency AS p_currency, p.travel_radius_km, p.accepts_remote, p.insurance, "
        "p.insurance_company, p.insurance_policy, p.is_available, p.languages, "
        "p.insurance_expires_at, p.insurance_document_path, p.insurance_note, "
        "COALESCE(p.insurance_status, 'none') AS insurance_status, "
        "p.insurance_reviewed_at, "
        "p.portfolio_url, p.accepts_urgent, p.updated_at AS pilot_updated_at, "
        "COALESCE(p.stripe_charges_enabled, 0) AS stripe_charges_enabled, "
        "COALESCE(p.stripe_payouts_enabled, 0) AS stripe_payouts_enabled, p.stripe_account_id, "
        "p.gst_number, p.qst_number, p.vat_number, p.vat_rate, p.vat_country "
        "FROM users u LEFT JOIN pilot_profiles p ON p.user_id = u.id "
        "WHERE u.id=?",
        (user_id,),
    )
    if not row:
        return None
    out = dict(row)
    out["specialties"] = [
        r["mission_type"]
        for r in db.fetchall(
            "SELECT mission_type FROM pilot_specialties WHERE pilot_user_id=?",
            (user_id,),
        )
    ]
    out["territories"] = [
        dict(r)
        for r in db.fetchall(
            "SELECT country, region FROM pilot_territories WHERE pilot_user_id=?",
            (user_id,),
        )
    ]
    out["deliverables"] = list_pilot_deliverables(user_id)
    out["links"] = list_pilot_links(user_id)
    out["certifications"] = list_certifications(user_id)
    out["drones"] = list_drones(user_id)
    out["rating"] = pilot_rating(user_id)
    return out


# ---------------------------------------------------------------------------
# Visibilite d'un pilote : ce qui lui manque concretement pour etre trouve
#
# Deux pilotes sur quatre en production n'ont ni accroche, ni specialite, ni
# brevet : ils n'apparaitront jamais nulle part et ne sauront pas pourquoi.
# Chaque point ci-dessous correspond a un mecanisme reel du site (recherche
# par code postal, pages d'atterrissage par specialite, filtres de confiance),
# pas a un « score de profil » decoratif.
# ---------------------------------------------------------------------------

def pilot_visibility(user_id: int) -> dict:
    """{score, total, done, items:[{key, ok, weight, blocking}]}.

    `blocking` = sans ca, le pilote est absent d'un canal entier (recherche
    geographique, pages specialite) ou ne peut pas etre paye.
    """
    p = get_pilot_profile(user_id)
    if not p:
        return {"score": 0, "total": 0, "done": 0, "items": []}
    certs = p.get("certifications") or []
    ins = insurance_state(p)
    packages = list_pilot_packages(user_id, only_active=True)
    items = [
        # Sans coordonnees, le pilote n'existe pas pour « pres de chez moi »
        # ni pour les pages pays/ville : c'est le premier canal du site.
        ("location", p.get("lat") is not None and p.get("lng") is not None, 3, True),
        ("city", bool((p.get("city") or "").strip()), 2, True),
        # Une specialite = une page d'atterrissage ou le pilote apparait.
        ("specialties", bool(p.get("specialties")), 3, True),
        ("available", bool(p.get("is_available")), 3, True),
        ("headline", bool((p.get("headline") or "").strip()), 2, False),
        ("bio", len((p.get("bio") or "").strip()) >= 80, 2, False),
        ("avatar", (p.get("avatar_path") or "").startswith("uploads/"), 1, False),   # avatar tout fait : pas une vraie photo
        # Bandeau en haut de la fiche (2026-12-21) : 59 pilotes sur 71 n'en avaient pas.
        ("cover", (p.get("cover_path") or "").startswith("uploads/"), 1, False),
        ("certification", bool(certs), 2, False),
        # Un brevet sans justificatif reste declaratif : pas de badge.
        ("certification_document", any(c.get("document_path") for c in certs), 3, False),
        ("certification_verified", any(c.get("is_verified") and not c.get("is_expired")
                                       for c in certs), 2, False),
        ("insurance", ins["is_valid"], 2, False),
        ("drone", bool(p.get("drones")), 1, False),
        ("rate", bool(p.get("hourly_rate") or p.get("daily_rate") or packages), 2, False),
        ("portfolio", bool(list_portfolio_items(user_id)), 1, False),
        # Un client cherche « panorama 360 », pas « camera 8K ».
        ("deliverables", bool(p.get("deliverables")), 2, False),
        # Preuves hors plateforme : decisives tant que le reseau est jeune.
        ("links", bool(p.get("links")), 1, False),
    ]
    # Ne reclamer Stripe que si Connect est reellement ouvert cote plateforme
    # et dessert le pays du pilote : sinon on demanderait une demarche qui
    # n'aboutit pas.
    pay_state = pilot_payment_state(p)
    if pay_state != "na":
        items.append(("payouts", pay_state == "ok", 2, True))
    total = sum(w for _k, _ok, w, _b in items)
    done = sum(w for _k, ok, w, _b in items if ok)
    return {
        "score": round(100 * done / total) if total else 0,
        "total": total, "done": done,
        "items": [{"key": k, "ok": ok, "weight": w, "blocking": b} for k, ok, w, b in items],
        "missing_blocking": [k for k, ok, _w, b in items if b and not ok],
    }


def list_pilot_deliverables(pilot_user_id: int) -> list:
    """Codes des livrables proposes par un pilote, dans l'ordre de
    config.DELIVERABLES. A ne pas confondre avec `list_deliverables`, qui
    liste les fichiers remis sur UNE reservation."""
    rows = {r["deliverable"] for r in db.fetchall(
        "SELECT deliverable FROM pilot_deliverables WHERE pilot_user_id=?",
        (pilot_user_id,))}
    return [c for c in DELIVERABLES if c in rows]


def set_pilot_deliverables(user_id: int, codes: Iterable[str]):
    db.execute("DELETE FROM pilot_deliverables WHERE pilot_user_id=?", (user_id,))
    connus = set(DELIVERABLES)
    for code in {c for c in codes if c in connus}:
        db.execute(
            "INSERT OR IGNORE INTO pilot_deliverables (pilot_user_id, deliverable) "
            "VALUES (?, ?)", (user_id, code))


def _clean_url(raw: str) -> Optional[str]:
    """N'accepte qu'une adresse http(s) : un `javascript:` dans un lien
    affiche sur une page publique serait une injection."""
    url = (raw or "").strip()[:300]
    if not url:
        return None
    schema = re.match(r"^([a-zA-Z][a-zA-Z0-9+.\-]*):", url)
    if schema and schema.group(1).lower() not in ("http", "https"):
        return None
    if not schema:
        url = "https://" + url
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    return url


def list_pilot_links(pilot_user_id: int) -> list:
    """[{id, kind, url, label}] dans l'ordre de config.PILOT_LINK_KINDS."""
    labels = dict(PILOT_LINK_KINDS)
    ordre = {k: i for i, (k, _) in enumerate(PILOT_LINK_KINDS)}
    rows = [dict(r) for r in db.fetchall(
        "SELECT id, kind, url FROM pilot_links WHERE pilot_user_id=? ORDER BY id",
        (pilot_user_id,))]
    for r in rows:
        r["label"] = labels.get(r["kind"], r["kind"])
    rows.sort(key=lambda r: ordre.get(r["kind"], 99))
    return rows


def set_pilot_links(user_id: int, pairs: Iterable) -> int:
    """`pairs` = [(kind, url)]. Remplace la liste ; ignore les entrees vides
    ou dont l'adresse n'est pas http(s). Retourne le nombre conserve."""
    valides = []
    for kind, url in pairs:
        if kind not in PILOT_LINK_KIND_CODES:
            continue
        propre = _clean_url(url)
        if propre:
            valides.append((kind, propre))
        if len(valides) >= MAX_PILOT_LINKS:
            break
    db.execute("DELETE FROM pilot_links WHERE pilot_user_id=?", (user_id,))
    for kind, url in valides:
        db.execute("INSERT INTO pilot_links (pilot_user_id, kind, url) VALUES (?, ?, ?)",
                   (user_id, kind, url))
    return len(valides)


def set_pilot_specialties(user_id: int, codes: Iterable[str]):
    db.execute("DELETE FROM pilot_specialties WHERE pilot_user_id=?", (user_id,))
    known = {k for k, _ in MISSION_TYPES}
    for code in {c for c in codes if c in known}:
        db.execute(
            "INSERT OR IGNORE INTO pilot_specialties (pilot_user_id, mission_type) VALUES (?, ?)",
            (user_id, code),
        )


def activity_bucket(last_seen_at) -> Optional[str]:
    """Derniere activite d'un compte, en tranche volontairement grossiere
    (transparence pour le client, sans horodatage precis pour le pilote) :
    'today' | 'week' | 'month' | 'older', None si inconnue."""
    s = str(last_seen_at or "")[:19]
    if len(s) < 10:
        return None
    try:
        seen = datetime.strptime(s[:10], "%Y-%m-%d")
    except ValueError:
        return None
    days = (datetime.utcnow() - seen).days
    if days <= 0:
        return "today"
    if days <= 7:
        return "week"
    if days <= 31:
        return "month"
    return "older"


def add_pilot_specialty(user_id: int, code: Optional[str]) -> None:
    """Un forfait publie dans une specialite vaut declaration de cette
    specialite : le pilote apparait alors dans le filtre correspondant sans
    avoir a la cocher aussi dans son profil."""
    known = {k for k, _ in MISSION_TYPES}
    if code in known:
        db.execute(
            "INSERT OR IGNORE INTO pilot_specialties (pilot_user_id, mission_type) VALUES (?, ?)",
            (user_id, code),
        )


def set_pilot_territories(user_id: int, items: Iterable[dict]):
    db.execute("DELETE FROM pilot_territories WHERE pilot_user_id=?", (user_id,))
    for it in items:
        country = (it.get("country") or "").strip()
        region = (it.get("region") or "").strip()
        if country:
            db.execute(
                "INSERT OR IGNORE INTO pilot_territories (pilot_user_id, country, region) "
                "VALUES (?, ?, ?)",
                (user_id, country, region),
            )


# ---------------------------------------------------------------------------
# Certifications
# ---------------------------------------------------------------------------

def add_certification(pilot_user_id: int, *, authority: str, title: str,
                      reference: str = "", issued_at: str = "",
                      expires_at: str = "", document_path: str = "") -> int:
    cur = db.execute(
        "INSERT INTO pilot_certifications "
        "(pilot_user_id, authority, title, reference, issued_at, expires_at, document_path) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (pilot_user_id, authority, title, reference, issued_at or None,
         expires_at or None, document_path or None),
    )
    return cur.lastrowid


# Assurance verifiee et non echue : la meme condition qu'en SQL, cote Python.
INSURED_VERIFIED_SQL = (
    "p.insurance_status = 'verified' AND (p.insurance_expires_at IS NULL "
    "OR p.insurance_expires_at = '' OR p.insurance_expires_at >= date('now'))"
)


def cert_is_expired(expires_at) -> bool:
    """True si la date d'expiration (YYYY-MM-DD) est passee."""
    from datetime import date
    raw = str(expires_at or "").strip()[:10]
    return bool(raw) and raw < date.today().isoformat()


def _decorate_cert(row) -> dict:
    d = dict(row)
    d["is_expired"] = cert_is_expired(d.get("expires_at"))
    d.setdefault("review_status", "verified" if d.get("is_verified") else "pending")
    return d


def list_certifications(pilot_user_id: int) -> list:
    return [
        _decorate_cert(r) for r in db.fetchall(
            "SELECT * FROM pilot_certifications WHERE pilot_user_id=? ORDER BY issued_at DESC",
            (pilot_user_id,),
        )
    ]


def delete_certification(cert_id: int, owner_user_id: int) -> bool:
    cur = db.execute(
        "DELETE FROM pilot_certifications WHERE id=? AND pilot_user_id=?",
        (cert_id, owner_user_id),
    )
    if cur.rowcount > 0:
        # Supprimer un brevet verifie peut faire tomber le badge profil.
        refresh_user_verified(owner_user_id)
    return cur.rowcount > 0


def get_certification(cert_id: int) -> Optional[dict]:
    row = db.fetchone("SELECT * FROM pilot_certifications WHERE id=?", (cert_id,))
    return _decorate_cert(row) if row else None


CERT_REVIEW_STATUSES = ("pending", "verified", "rejected")

_CERT_REVIEW_SELECT = (
    "SELECT c.*, u.full_name AS pilot_full_name, u.username, "
    "       u.country AS pilot_country, u.city AS pilot_city, "
    "       u.is_verified AS pilot_is_verified, u.created_at AS pilot_since, "
    "       p.insurance AS pilot_insurance, p.insurance_company AS pilot_insurance_company, "
    "       p.insurance_policy AS pilot_insurance_policy, p.business_name AS pilot_business_name, "
    "       p.stripe_account_id AS pilot_stripe_account_id, "
    "       p.stripe_charges_enabled AS pilot_stripe_kyc, "
    "       (SELECT COUNT(*) FROM name_change_requests n "
    "         WHERE n.user_id=c.pilot_user_id AND n.status='pending') AS pilot_name_change_pending, "
    "       (SELECT COUNT(*) FROM pilot_certifications x "
    "         WHERE x.pilot_user_id=c.pilot_user_id AND x.is_verified=1) AS pilot_verified_certs, "
    "       (SELECT COUNT(*) FROM pilot_certifications x "
    "         WHERE x.pilot_user_id=c.pilot_user_id) AS pilot_total_certs, "
    "       a.full_name AS reviewed_by_name "
    "FROM pilot_certifications c "
    "JOIN users u ON u.id = c.pilot_user_id "
    "LEFT JOIN pilot_profiles p ON p.user_id = c.pilot_user_id "
    "LEFT JOIN users a ON a.id = c.reviewed_by "
)


def list_certifications_for_review(status: str = "pending", limit: int = 200) -> list:
    """File de revue admin. `pending` = a verifier ET justificatif present
    (sans document, rien a controler : le brevet reste declaratif) ;
    `verified` / `rejected` = historique ; `all`."""
    q = _CERT_REVIEW_SELECT
    args: list = []
    if status == "pending":
        q += ("WHERE c.review_status='pending' AND c.document_path IS NOT NULL "
              "AND c.document_path <> '' ORDER BY c.created_at ASC LIMIT ?")
    elif status in ("verified", "rejected"):
        q += "WHERE c.review_status=? ORDER BY c.reviewed_at DESC, c.id DESC LIMIT ?"
        args.append(status)
    else:
        q += "ORDER BY c.created_at DESC LIMIT ?"
    args.append(limit)
    return [_decorate_cert(r) for r in db.fetchall(q, args)]


def certification_document_twins(certs: list, upload_dir: str) -> dict:
    """{id du brevet: [brevets du même pilote au fichier identique]}.
    Un même document couvre souvent plusieurs catégories (le brevet DGAC
    porte A1/A3 et A2, le certificat CATS couvre STS-01 et STS-02) : la revue
    l'indique pour qu'on ne contrôle pas deux fois la même pièce."""
    import hashlib
    empreintes: dict = {}

    def empreinte(rel):
        if rel not in empreintes:
            chemin = os.path.join(upload_dir, rel[len("uploads/"):]) if rel and rel.startswith("uploads/") else ""
            try:
                with open(chemin, "rb") as f:
                    empreintes[rel] = hashlib.sha256(f.read()).hexdigest()
            except OSError:
                empreintes[rel] = None
        return empreintes[rel]

    out = {}
    for c in certs:
        h = empreinte(c.get("document_path") or "")
        if not h:
            continue
        freres = []
        for o in list_certifications(c["pilot_user_id"]):
            if o["id"] != c["id"] and o.get("document_path") and empreinte(o["document_path"]) == h:
                freres.append({"id": o["id"], "title": o.get("title") or "", "status": o.get("review_status") or ""})
        if freres:
            out[c["id"]] = freres
    return out


def list_pending_certifications() -> list:
    """Compat : brevets avec justificatif en attente de revue."""
    return list_certifications_for_review("pending")


def count_certifications_pending() -> int:
    row = db.fetchone(
        "SELECT COUNT(*) AS n FROM pilot_certifications "
        "WHERE review_status='pending' AND document_path IS NOT NULL AND document_path <> ''"
    )
    return int(row["n"]) if row else 0


# Brevet encore valide (pas de date d'échéance, ou échéance pas dépassée).
_CERT_VALID_SQL = "(expires_at IS NULL OR expires_at='' OR expires_at >= date('now'))"


def refresh_user_verified(user_id: int) -> bool:
    """Badge profil : users.is_verified = 1 ssi au moins un brevet verifie
    par l'admin et non expire. Recalcule a chaque revue / suppression /
    passage du cron (expirations)."""
    row = db.fetchone(
        "SELECT COUNT(*) AS n FROM pilot_certifications "
        "WHERE pilot_user_id=? AND is_verified=1 "
        "  AND " + _CERT_VALID_SQL,
        (user_id,),
    )
    flag = 1 if row and row["n"] else 0
    db.execute("UPDATE users SET is_verified=? WHERE id=?", (flag, user_id))
    return bool(flag)


# ---------------------------------------------------------------------------
# Assurance RC pro : declaration du pilote + attestation controlee par l'admin
#
# Meme regle que pour les brevets : sans justificatif il n'y a rien a
# controler, donc rien a promettre. Le badge public et le filtre « assuré »
# ne suivent que le verdict admin, et tombent a l'echeance.
# ---------------------------------------------------------------------------

INSURANCE_STATUSES = ("none", "pending", "verified", "rejected")


def insurance_state(profile) -> dict:
    """{status, is_expired, is_valid, declared} pour une ligne pilot_profiles."""
    p = dict(profile or {})
    status = p.get("insurance_status") or "none"
    expired = cert_is_expired(p.get("insurance_expires_at"))
    return {
        "status": status,
        "is_expired": expired,
        "is_valid": status == "verified" and not expired,
        "declared": bool(p.get("insurance")),
        "has_document": bool(p.get("insurance_document_path")),
    }


def submit_insurance(user_id: int, *, company: str = "", policy: str = "",
                     expires_at: str = "", document_path: str = "") -> None:
    """Le pilote depose ou met a jour son attestation : tout nouveau document
    repasse en attente, un controle ne vaut que pour la piece controlee."""
    # SQL explicite plutot qu'upsert_pilot_profile : il faut pouvoir REMETTRE
    # a NULL le verdict precedent, ce que l'upsert (qui ignore les None) ne
    # sait pas faire, et ces colonnes ne doivent pas etre modifiables depuis
    # le formulaire de profil.
    db.execute("INSERT OR IGNORE INTO pilot_profiles (user_id) VALUES (?)", (user_id,))
    champs = [
        ("insurance_company", (company or "").strip()[:120] or None),
        ("insurance_policy", (policy or "").strip()[:80] or None),
        ("insurance_expires_at", (expires_at or "").strip()[:10] or None),
    ]
    if document_path:
        champs.append(("insurance_document_path", document_path))
    sets = [f"{nom} = ?" for nom, _ in champs] + [
        "insurance = 1", "insurance_status = 'pending'", "insurance_note = NULL",
        "insurance_reviewed_at = NULL", "insurance_reviewed_by = NULL",
        "updated_at = datetime('now')",
    ]
    db.execute(f"UPDATE pilot_profiles SET {', '.join(sets)} WHERE user_id = ?",
               [v for _, v in champs] + [user_id])


def review_insurance(user_id: int, admin_user_id: Optional[int],
                     decision: str, note: str = "") -> Optional[dict]:
    """Verdict de l'admin sur l'attestation. Trace dans l'audit et notifie
    le pilote (best effort, comme pour les brevets)."""
    if decision not in ("verified", "rejected", "pending"):
        raise ValueError(f"decision invalide: {decision}")
    profile = db.fetchone("SELECT * FROM pilot_profiles WHERE user_id=?", (user_id,))
    if not profile:
        return None
    note = (note or "").strip()[:1000]
    db.execute(
        "UPDATE pilot_profiles SET insurance_status=?, insurance_note=?, "
        "insurance_reviewed_at=datetime('now'), insurance_reviewed_by=? WHERE user_id=?",
        (decision, note or None, admin_user_id, user_id),
    )
    db.execute(
        "INSERT INTO audit_log (user_id, action, target, payload) "
        "VALUES (?, 'insurance_review', ?, ?)",
        (admin_user_id, f"user:{user_id}",
         json.dumps({"decision": decision, "note": note})),
    )
    fresh = db.fetchone("SELECT * FROM pilot_profiles WHERE user_id=?", (user_id,))
    state = insurance_state(fresh)
    if decision in ("verified", "rejected"):
        try:
            import mailer
            pilot = db.fetchone("SELECT id, email, full_name FROM users WHERE id=?", (user_id,))
            if pilot and pilot["email"]:
                mailer.send_insurance_reviewed(
                    pilot=dict(pilot), decision=decision, note=note,
                    company=(fresh["insurance_company"] if fresh else "") or "",
                    is_valid=state["is_valid"],
                )
        except Exception as exc:
            log.warning("email insurance_reviewed failed for user=%s : %s", user_id, exc)
    return {"profile": dict(fresh) if fresh else {}, "state": state}


def list_insurances_for_review(status: str = "pending", limit: int = 200) -> list:
    """File de revue admin. `pending` = attestation deposee et pas encore
    controlee ; sans document il n'y a rien a examiner."""
    q = ("SELECT u.id AS user_id, u.full_name, u.username, u.country, u.city, "
         "       p.insurance, p.insurance_company, p.insurance_policy, "
         "       p.insurance_expires_at, p.insurance_document_path, "
         "       COALESCE(p.insurance_status,'none') AS insurance_status, "
         "       p.insurance_note, p.insurance_reviewed_at "
         "FROM pilot_profiles p JOIN users u ON u.id = p.user_id "
         "WHERE u.deleted_at IS NULL AND p.insurance_document_path IS NOT NULL "
         "  AND p.insurance_document_path <> '' ")
    args: list = []
    if status in ("pending", "verified", "rejected"):
        q += "AND COALESCE(p.insurance_status,'none') = ? "
        args.append(status)
    q += "ORDER BY p.insurance_reviewed_at IS NULL DESC, u.id LIMIT ?"
    args.append(limit)
    out = []
    for r in db.fetchall(q, args):
        d = dict(r)
        d["state"] = insurance_state(d)
        out.append(d)
    return out


def count_insurances_pending() -> int:
    row = db.fetchone(
        "SELECT COUNT(*) AS n FROM pilot_profiles p JOIN users u ON u.id = p.user_id "
        "WHERE u.deleted_at IS NULL AND COALESCE(p.insurance_status,'none') = 'pending' "
        "  AND p.insurance_document_path IS NOT NULL AND p.insurance_document_path <> ''"
    )
    return int(row["n"]) if row else 0


# ---------------------------------------------------------------------------
# Collectes « Soutenez ce pilote »
#
# Un pilote VERIFIE (au moins un brevet controle) dit quel materiel il veut
# financer et pourquoi. Financement souple : chaque contribution payee lui
# est versee aussitot, moins CAMPAIGN_FEE_PCT ; pas de tout-ou-rien, donc pas
# de remboursement automatique si l'objectif n'est pas atteint, et l'ecran
# le dit au soutien avant qu'il paie. Une seule collecte active par pilote.
# Le versement passe par Stripe Connect : sans compte connecte, pas de
# collecte (la verification vit dans app.py, qui connait l'etat de Connect).
# ---------------------------------------------------------------------------

CAMPAIGN_STATUSES = ("active", "closed")


def campaign_fee(amount: float) -> float:
    return round(float(amount) * CAMPAIGN_FEE_PCT / 100.0, 2)


def get_campaign(campaign_id: int) -> Optional[dict]:
    row = db.fetchone(
        "SELECT c.*, u.full_name AS pilot_full_name, u.username AS pilot_username, "
        "       u.is_verified AS pilot_is_verified "
        "FROM pilot_campaigns c JOIN users u ON u.id = c.pilot_user_id WHERE c.id=?",
        (campaign_id,),
    )
    return _decorate_campaign(row) if row else None


def active_campaign_for(pilot_user_id: int) -> Optional[dict]:
    row = db.fetchone(
        "SELECT c.*, u.full_name AS pilot_full_name, u.username AS pilot_username, "
        "       u.is_verified AS pilot_is_verified "
        "FROM pilot_campaigns c JOIN users u ON u.id = c.pilot_user_id "
        "WHERE c.pilot_user_id=? AND c.status='active' ORDER BY c.id DESC LIMIT 1",
        (pilot_user_id,),
    )
    return _decorate_campaign(row) if row else None


def _decorate_campaign(row) -> dict:
    d = dict(row)
    goal = float(d.get("goal_amount") or 0)
    raised = float(d.get("raised_amount") or 0)
    d["progress_pct"] = int(min(100, round(100 * raised / goal))) if goal else 0
    d["reached"] = goal > 0 and raised >= goal
    d["fee_pct"] = CAMPAIGN_FEE_PCT
    return d


def validate_campaign(*, title: str, equipment: str, reason: str, goal_amount) -> list:
    """Motifs de refus (vide = valide). Le titre, le materiel et le pourquoi
    sont obligatoires : une collecte sans explication n'a pas sa place."""
    erreurs = []
    if len((title or "").strip()) < 8:
        erreurs.append("title")
    if len((equipment or "").strip()) < 4:
        erreurs.append("equipment")
    if len((reason or "").strip()) < 80:
        erreurs.append("reason")
    try:
        goal = float(goal_amount)
    except (TypeError, ValueError):
        goal = 0.0
    if not (CAMPAIGN_GOAL_MIN <= goal <= CAMPAIGN_GOAL_MAX):
        erreurs.append("goal")
    return erreurs


def create_campaign(pilot_user_id: int, *, title: str, equipment: str, reason: str,
                    goal_amount, currency: str) -> Optional[int]:
    """None si le pilote a deja une collecte active ou si les champs sont
    invalides (a verifier en amont avec validate_campaign)."""
    if validate_campaign(title=title, equipment=equipment, reason=reason, goal_amount=goal_amount):
        return None
    if active_campaign_for(pilot_user_id):
        return None
    cur = db.execute(
        "INSERT INTO pilot_campaigns (pilot_user_id, title, equipment, reason, goal_amount, currency) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (pilot_user_id, title.strip()[:120], equipment.strip()[:160], reason.strip()[:3000],
         round(float(goal_amount), 2), (currency or "CAD").upper()[:3]),
    )
    return cur.lastrowid


def update_campaign(campaign_id: int, pilot_user_id: int, *, title: str, equipment: str,
                    reason: str, goal_amount) -> bool:
    if validate_campaign(title=title, equipment=equipment, reason=reason, goal_amount=goal_amount):
        return False
    cur = db.execute(
        "UPDATE pilot_campaigns SET title=?, equipment=?, reason=?, goal_amount=?, "
        "updated_at=datetime('now') WHERE id=? AND pilot_user_id=? AND status='active'",
        (title.strip()[:120], equipment.strip()[:160], reason.strip()[:3000],
         round(float(goal_amount), 2), campaign_id, pilot_user_id),
    )
    return cur.rowcount > 0


def close_campaign(campaign_id: int, pilot_user_id: int) -> bool:
    cur = db.execute(
        "UPDATE pilot_campaigns SET status='closed', closed_at=datetime('now') "
        "WHERE id=? AND pilot_user_id=? AND status='active'",
        (campaign_id, pilot_user_id),
    )
    return cur.rowcount > 0


def list_campaigns(limit: int = 12) -> list:
    """Collectes actives, les plus recentes d'abord (accueil, annuaire)."""
    rows = db.fetchall(
        "SELECT c.*, u.full_name AS pilot_full_name, u.username AS pilot_username, "
        "       u.is_verified AS pilot_is_verified, u.city AS pilot_city, u.country AS pilot_country "
        "FROM pilot_campaigns c JOIN users u ON u.id = c.pilot_user_id "
        "WHERE c.status='active' AND u.deleted_at IS NULL ORDER BY c.id DESC LIMIT ?",
        (limit,),
    )
    return [_decorate_campaign(r) for r in rows]


def create_contribution(campaign_id: int, *, amount, currency: str, supporter_user_id=None,
                        supporter_name: str = "", supporter_email: str = "",
                        message: str = "", is_public: bool = True) -> Optional[int]:
    """Contribution en attente de paiement. None si montant hors bornes ou
    collecte fermee."""
    try:
        amt = round(float(amount), 2)
    except (TypeError, ValueError):
        return None
    if not (CONTRIBUTION_MIN <= amt <= CONTRIBUTION_MAX):
        return None
    camp = get_campaign(campaign_id)
    if not camp or camp["status"] != "active":
        return None
    cur = db.execute(
        "INSERT INTO campaign_contributions (campaign_id, supporter_user_id, supporter_name, "
        "supporter_email, amount, platform_fee, currency, message, is_public) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (campaign_id, supporter_user_id, (supporter_name or "").strip()[:80] or None,
         (supporter_email or "").strip()[:160] or None, amt, campaign_fee(amt),
         (currency or camp["currency"]).upper()[:3], (message or "").strip()[:500] or None,
         1 if is_public else 0),
    )
    return cur.lastrowid


def get_contribution(contribution_id: int) -> Optional[dict]:
    row = db.fetchone("SELECT * FROM campaign_contributions WHERE id=?", (contribution_id,))
    return dict(row) if row else None


def attach_contribution_session(contribution_id: int, session_id: str) -> None:
    db.execute("UPDATE campaign_contributions SET stripe_session_id=? WHERE id=?",
               (session_id, contribution_id))


def mark_contribution_paid(contribution_id: int, payment_intent_id: Optional[str] = None) -> bool:
    """Paiement confirme (webhook ou mode fake). Idempotent : une seule fois
    depuis 'pending'. Met a jour le total et le nombre de soutiens, puis tente
    le versement au pilote ; s'il echoue, la contribution reste 'paid' et sera
    rejouee (transfer_pending_contributions)."""
    with db.transaction():
        cur = db.execute(
            "UPDATE campaign_contributions SET status='paid', paid_at=datetime('now'), "
            "stripe_payment_intent_id=COALESCE(?, stripe_payment_intent_id) "
            "WHERE id=? AND status='pending'",
            (payment_intent_id, contribution_id), commit=False,
        )
        if cur.rowcount == 0:
            return False
        c = get_contribution(contribution_id)
        db.execute(
            "UPDATE pilot_campaigns SET raised_amount = raised_amount + ?, "
            "contributors = contributors + 1, updated_at=datetime('now') WHERE id=?",
            (c["amount"], c["campaign_id"]), commit=False,
        )
    transfer_contribution(contribution_id)
    return True


def transfer_contribution(contribution_id: int) -> Optional[str]:
    """Verse au pilote le net (montant - part plateforme). Idempotent cote
    Stripe (cle contribution-<id>)."""
    c = get_contribution(contribution_id)
    if not c or c["status"] != "paid":
        return None
    camp = get_campaign(c["campaign_id"])
    if not camp:
        return None
    pilot_acc = get_pilot_stripe_account(camp["pilot_user_id"])
    if not pilot_acc:
        log.warning("contribution %s : pilote %s sans compte Connect, versement differe",
                    contribution_id, camp["pilot_user_id"])
        return None
    import payments
    net = round(float(c["amount"]) - float(c["platform_fee"]), 2)
    transfer_id = payments.release_to_pilot(
        booking_id=contribution_id, pilot_amount=net, currency=c["currency"],
        pilot_account_id=pilot_acc, kind="contribution",
        source_payment_intent=c.get("stripe_payment_intent_id"),
        commission=c["platform_fee"], record_commission=record_commission,
    )
    if not transfer_id:
        return None
    db.execute(
        "UPDATE campaign_contributions SET status='transferred', stripe_transfer_id=?, "
        "transferred_at=datetime('now') WHERE id=? AND status='paid'",
        (transfer_id, contribution_id),
    )
    return transfer_id


def transfer_pending_contributions() -> int:
    """Cron / rattrapage : contributions payees jamais versees (compte Connect
    arrive apres, Stripe indisponible sur le moment)."""
    rows = db.fetchall("SELECT id FROM campaign_contributions WHERE status='paid' ORDER BY id")
    return sum(1 for r in rows if transfer_contribution(r["id"]))


def list_contributions(campaign_id: int, limit: int = 50) -> list:
    """Soutiens confirmes, pour l'affichage public (anonymes masques)."""
    rows = db.fetchall(
        "SELECT id, supporter_name, amount, currency, message, is_public, paid_at "
        "FROM campaign_contributions WHERE campaign_id=? AND status IN ('paid','transferred') "
        "ORDER BY paid_at DESC, id DESC LIMIT ?",
        (campaign_id, limit),
    )
    out = []
    for r in rows:
        d = dict(r)
        if not d["is_public"]:
            d["supporter_name"] = None
            d["message"] = None
        out.append(d)
    return out


def refresh_all_user_verified() -> int:
    """Cron : recalcule le badge de tous les pilotes ayant des brevets
    (fait tomber le badge quand le dernier brevet verifie expire).
    Retourne le nombre de profils dont le badge a change."""
    changed = 0
    ids = [r["pilot_user_id"] for r in db.fetchall(
        "SELECT DISTINCT pilot_user_id FROM pilot_certifications")]
    for uid in ids:
        before = db.fetchone("SELECT is_verified FROM users WHERE id=?", (uid,))
        after = refresh_user_verified(uid)
        if before is not None and bool(before["is_verified"]) != after:
            changed += 1
    return changed


def review_certification(cert_id: int, admin_user_id: Optional[int],
                         decision: str, note: str = "") -> Optional[dict]:
    """Revue d'un justificatif : `decision` = verified | rejected | pending
    (pending = revocation / remise en attente). Met a jour le brevet, le
    badge profil, l'audit, et previent le pilote (best effort)."""
    if decision not in CERT_REVIEW_STATUSES:
        raise ValueError(f"decision invalide: {decision}")
    cert = get_certification(cert_id)
    if not cert:
        return None
    note = (note or "").strip()[:1000]
    db.execute(
        "UPDATE pilot_certifications SET is_verified=?, review_status=?, "
        "review_note=?, reviewed_at=datetime('now'), reviewed_by=? WHERE id=?",
        (1 if decision == "verified" else 0, decision, note or None,
         admin_user_id, cert_id),
    )
    profile_verified = refresh_user_verified(cert["pilot_user_id"])
    db.execute(
        "INSERT INTO audit_log (user_id, action, target, payload) "
        "VALUES (?, 'certification_review', ?, ?)",
        (admin_user_id, f"cert:{cert_id}",
         json.dumps({"pilot": cert["pilot_user_id"], "decision": decision,
                     "note": note, "profile_verified": profile_verified})),
    )
    if decision in ("verified", "rejected"):
        try:
            import mailer
            pilot = db.fetchone("SELECT id, email, full_name FROM users WHERE id=?",
                                (cert["pilot_user_id"],))
            if pilot:
                mailer.send_certification_reviewed(
                    pilot=dict(pilot), cert=cert, decision=decision, note=note,
                    profile_verified=profile_verified,
                )
        except Exception as exc:
            log.warning("email certification_reviewed failed for cert=%s : %s", cert_id, exc)
    return {"cert": get_certification(cert_id), "profile_verified": profile_verified}


def set_certification_verified(cert_id: int, verified: bool) -> bool:
    """Compat (tests / anciens appels) : verifie ou remet en attente."""
    return review_certification(cert_id, None, "verified" if verified else "pending") is not None


def has_verified_certifications(user_id: int) -> bool:
    """Au moins un brevet verifie : un changement de nom les remettra en attente."""
    return bool(db.fetchone(
        "SELECT 1 FROM pilot_certifications WHERE pilot_user_id=? AND review_status='verified' LIMIT 1", (user_id,)))


def is_identity_locked(user_id: int) -> bool:
    """True des qu'au moins un brevet/justificatif a ete uploade.
    Le nom officiel devient alors non modifiable sans demande validee
    par un admin (ref. name_change_requests)."""
    row = db.fetchone(
        "SELECT 1 FROM pilot_certifications "
        "WHERE pilot_user_id=? AND document_path IS NOT NULL AND document_path <> '' "
        "LIMIT 1",
        (user_id,),
    )
    return bool(row)


# ---------------------------------------------------------------------------
# Demandes de changement de nom
# ---------------------------------------------------------------------------

def create_name_change_request(*, user_id: int, current_name: str,
                               requested_name: str, reason: str = "",
                               justif_path: str = "") -> int:
    cur = db.execute(
        "INSERT INTO name_change_requests "
        "(user_id, current_name, requested_name, reason, justif_path) "
        "VALUES (?, ?, ?, ?, ?)",
        (user_id, current_name, requested_name, reason or None,
         justif_path or None),
    )
    return cur.lastrowid


def get_name_change_request(req_id: int) -> Optional[dict]:
    row = db.fetchone(
        "SELECT n.*, u.full_name AS user_full_name, u.username "
        "FROM name_change_requests n JOIN users u ON u.id = n.user_id "
        "WHERE n.id=?",
        (req_id,),
    )
    return dict(row) if row else None


def list_pending_name_changes() -> list:
    return [dict(r) for r in db.fetchall(
        "SELECT n.*, u.full_name AS user_full_name, u.username "
        "FROM name_change_requests n JOIN users u ON u.id = n.user_id "
        "WHERE n.status='pending' ORDER BY n.created_at ASC"
    )]


def list_name_change_requests_for_user(user_id: int) -> list:
    return [dict(r) for r in db.fetchall(
        "SELECT * FROM name_change_requests WHERE user_id=? ORDER BY created_at DESC",
        (user_id,),
    )]


def has_pending_name_change(user_id: int) -> bool:
    row = db.fetchone(
        "SELECT 1 FROM name_change_requests "
        "WHERE user_id=? AND status='pending' LIMIT 1",
        (user_id,),
    )
    return bool(row)


def approve_name_change(req_id: int, admin_id: int, note: str = "") -> bool:
    req = get_name_change_request(req_id)
    if not req or req["status"] != "pending":
        return False
    db.execute(
        "UPDATE users SET full_name=? WHERE id=?",
        (req["requested_name"], req["user_id"]),
    )
    db.execute(
        "UPDATE name_change_requests "
        "SET status='approved', reviewed_by=?, reviewed_at=datetime('now'), admin_note=? "
        "WHERE id=?",
        (admin_id, note or None, req_id),
    )
    return True


def reject_name_change(req_id: int, admin_id: int, note: str = "") -> bool:
    cur = db.execute(
        "UPDATE name_change_requests "
        "SET status='rejected', reviewed_by=?, reviewed_at=datetime('now'), admin_note=? "
        "WHERE id=? AND status='pending'",
        (admin_id, note or None, req_id),
    )
    return cur.rowcount > 0


def client_can_view_pilot_credentials(viewer_user_id: int, pilot_user_id: int) -> bool:
    """True si le viewer a une raison legitime de voir le PDF du brevet :
    - viewer == pilote lui-meme
    - relation funded en cours ou passee
    - viewer client a une mission sur laquelle le pilote a soumis une bid
      (le client envisage de retenir ce pilote)
    """
    if not viewer_user_id or not pilot_user_id:
        return False
    if viewer_user_id == pilot_user_id:
        return True
    if has_funded_relation(viewer_user_id, pilot_user_id):
        return True
    row = db.fetchone(
        "SELECT 1 FROM bids b "
        "JOIN missions m ON m.id = b.mission_id "
        "WHERE m.client_user_id=? AND b.pilot_user_id=? "
        "AND b.status IN ('pending','accepted') "
        "LIMIT 1",
        (viewer_user_id, pilot_user_id),
    )
    return bool(row)


# ---------------------------------------------------------------------------
# Drones
# ---------------------------------------------------------------------------

def add_drone(pilot_user_id: int, *, category: str, brand: str = "", model: str = "",
              serial_number: str = "", weight_g: Optional[int] = None,
              max_payload_g: Optional[int] = None, flight_time_min: Optional[int] = None,
              capabilities: Iterable[str] = (), notes: str = "",
              photo_path: str = "") -> int:
    cur = db.execute(
        "INSERT INTO pilot_drones "
        "(pilot_user_id, category, brand, model, serial_number, weight_g, max_payload_g, "
        " flight_time_min, capabilities, photo_path, notes) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (pilot_user_id, category, brand, model, serial_number, weight_g,
         max_payload_g, flight_time_min, _csv(capabilities), photo_path or None, notes),
    )
    return cur.lastrowid


def list_drones(pilot_user_id: int) -> list:
    rows = db.fetchall(
        "SELECT * FROM pilot_drones WHERE pilot_user_id=? ORDER BY created_at DESC",
        (pilot_user_id,),
    )
    out = []
    for r in rows:
        d = dict(r)
        d["capabilities"] = [c for c in (d.get("capabilities") or "").split(",") if c]
        out.append(d)
    return out


# Image d'illustration d'un appareil sans photo (2026-12-28) : 34 drones sur 43
# en production n'avaient pas de photo. Images dessinees chez nous en 3D
# (tools/drones_illustrations.py), sans marque : les photos des fabricants sont
# protegees. Le modele saisi choisit la famille ; a defaut, la categorie.
DRONE_ILLUSTRATIONS = ("micro", "compact", "enterprise", "survey", "cinema",
                       "agri", "cargo", "fpv", "cinewhoop", "vtol")
_ILLUSTRATION_PAR_MODELE = [
    # Du plus precis au plus general : « Matrice 300 » avant « Matrice 30 ».
    ("vtol", r"wingtra|ebee|trinity|vtol|dragonfish|quantix|scaneagle|integrator|\bpuma\b|jump ?20|\bvector\b"),
    ("cargo", r"flycart|cargo|delivery|livraison|\bfc ?30\b"),
    ("agri", r"agras|\bt(10|16|20|25|30|40|50|60|70|100)p?\b|mg-1|\bxag\b|\bp100\b|spray|fumig|epandage"),
    ("cinema", r"inspire|alta ?[x8]|cinema|\bastro\b"),
    ("enterprise", r"matrice ?(100|200|210|300|350|400|600)\b|\bm(200|210|300|350|400|600)\b|\bif ?(800|1200)\b|h520"),
    ("survey", r"phantom|\bp4\b"),
    ("cinewhoop", r"avata|whoop|meteor|pavo|\bo4\b|cinelog|\bduct"),
    ("fpv", r"\bfpv\b|manta|freestyle|nazgul|mark ?[45]|chimera|apex|source one|iflight|geprc|emax"),
    ("micro", r"\bmini\b|\bneo\b|\bflip\b|\bspark\b|tello|aeotic|holy ?stone|zino mini"),
    ("compact", r"mavic|\bair ?\d|matrice ?(3|4|5)\d?[a-z]*\b|\bm(30|3|4)[a-z]*\b|\bevo\b|anafi|skydio|zino|poweregg"),
]
_ILLUSTRATION_PAR_CATEGORIE = {
    "micro": "micro", "loisir": "fpv", "pro_camera": "compact", "cinema": "cinema",
    "rtk": "survey", "agri": "agri", "inspection": "enterprise", "livraison": "cargo", "vtol": "vtol",
}


def drone_illustration(drone: dict) -> str:
    """Famille d'image a montrer pour un appareil sans photo
    (static/img/drones/<famille>.webp)."""
    texte = f"{drone.get('brand') or ''} {drone.get('model') or ''}".lower()
    if texte.strip():
        for famille, motif in _ILLUSTRATION_PAR_MODELE:
            if re.search(motif, texte):
                return famille
    return _ILLUSTRATION_PAR_CATEGORIE.get(drone.get("category") or "", "compact")


def set_drone_photo(drone_id: int, owner_user_id: int, photo_path: str) -> bool:
    """Pose ou remplace la photo d'un appareil (proprietaire seulement)."""
    cur = db.execute(
        "UPDATE pilot_drones SET photo_path=? WHERE id=? AND pilot_user_id=?",
        (photo_path or None, drone_id, owner_user_id),
    )
    return cur.rowcount > 0


def delete_drone(drone_id: int, owner_user_id: int) -> bool:
    cur = db.execute(
        "DELETE FROM pilot_drones WHERE id=? AND pilot_user_id=?",
        (drone_id, owner_user_id),
    )
    return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Recherche pilotes
# ---------------------------------------------------------------------------

# Specialites d'un pilote en une colonne (« photo,toiture,… »), pour les puces
# des cartes de l'annuaire : un client voit ce que fait le pilote sans ouvrir
# la fiche. Sous-requete correlee sur la cle primaire de pilot_specialties.
_SPECIALTY_CODES_SQL = (
    "(SELECT GROUP_CONCAT(s.mission_type) FROM pilot_specialties s "
    " WHERE s.pilot_user_id = u.id)"
)
_MISSION_ORDER = {code: i for i, (code, _label) in enumerate(MISSION_TYPES)}


def _specialty_list(codes: Optional[str]) -> list:
    """« toiture,photo » -> ['photo', 'toiture'] dans l'ordre du catalogue
    (MISSION_TYPES), codes inconnus ecartes."""
    found = {c for c in (codes or "").split(",") if c in _MISSION_ORDER}
    return sorted(found, key=_MISSION_ORDER.__getitem__)


# Tris proposes dans l'annuaire. Pas de tri par prix : les tarifs sont dans des
# devises differentes, l'ordre serait faux. Python trie de facon stable : a
# egalite, l'ordre habituel (distance, sinon numero de profil) est garde.
PILOT_SORTS = {
    "trust": lambda p: -(2 * bool(p["is_verified"] or p["certs_verified"]) + bool(p["insured_verified"])),
    "rating": lambda p: (-p["rating"]["avg"], -p["rating"]["count"]),
    "active": lambda p: {"today": 0, "week": 1, "month": 2, "older": 3}.get(activity_bucket(p["last_seen_at"]), 4),
}


def compare_pilots(ids: list) -> tuple:
    """(pilotes, lignes identiques) pour /pilotes/comparer. Des faits publics de
    la fiche ; « verifie » et « declare » restent toujours distincts."""
    pilots = []
    for uid in ids:
        p = get_pilot_profile(uid)
        if not p or p.get("deleted_at") or p.get("role") not in ("pilot", "both"):
            continue
        ins = insurance_state(p)
        certs = {}
        for c in p["certifications"]:
            if c.get("is_expired"):
                continue
            certs[c["authority"]] = certs.get(c["authority"], False) or bool(c.get("is_verified"))
        p.update(
            kind=p.get("kind") or "pro",
            active=activity_bucket(p.get("last_seen_at")),
            completed=pilot_completed_count(uid),
            insured="verified" if ins["is_valid"] else "declared" if ins["declared"] else "",
            cert_facts=[{"authority": a, "ok": ok} for a, ok in sorted(certs.items(), key=lambda x: (not x[1], x[0]))],
            specialties=_specialty_list(",".join(p["specialties"])),
            fleet=[" ".join(x for x in (d.get("brand"), d.get("model")) if x) for d in p["drones"]][:6],
            pays_online=pilot_payment_state(p) == "ok",
        )
        pilots.append(p)
    facts = {
        "place": lambda p: (p["country"], p["city"]), "available": lambda p: bool(p["is_available"]),
        "active": lambda p: p["active"], "rating": lambda p: (p["rating"]["avg"], p["rating"]["count"]),
        "completed": lambda p: p["completed"], "certs": lambda p: p["cert_facts"],
        "insurance": lambda p: p["insured"], "rate": lambda p: p["hourly_rate"] and (p["hourly_rate"], p["p_currency"]),
        "day": lambda p: p["daily_rate"] and (p["daily_rate"], p["p_currency"]),
        "payment": lambda p: p["pays_online"], "specialties": lambda p: p["specialties"],
        "fleet": lambda p: p["fleet"], "radius": lambda p: p["travel_radius_km"], "languages": lambda p: p["languages"],
    }
    same = {k for k, f in facts.items() if len(pilots) > 1 and all((f(p) or None) == (f(pilots[0]) or None) for p in pilots)}
    return pilots, same


def search_pilots(*, country: str = "", city: str = "", mission_type: str = "",
                  capability: str = "", text: str = "", lat: Optional[float] = None,
                  lng: Optional[float] = None, radius_km: int = DEFAULT_SEARCH_RADIUS_KM,
                  min_rating: float = 0, only_available: bool = True,
                  only_verified: bool = False, only_insured: bool = False,
                  authority: str = "", kind: str = "", deliverable: str = "",
                  strict_radius: bool = False, limit: int = 50, sort: str = "") -> list:
    """Annuaire pilotes.

    Filtres « confiance » (facon annuaire pro) :
      only_verified -> au moins un brevet controle par l'admin (ou compte verifie)
      only_insured  -> attestation RC pro verifiee par l'admin et non echue
      authority     -> detient un brevet de cette autorite (ex. Transport Canada)
    Chaque resultat expose `verified_authorities` (codes des autorites dont un
    brevet est verifie) et `certs_verified` pour les badges des cartes.
    """
    # PERF : on JOIN un agregat de reviews + un agregat de brevets dans la
    # requete principale au lieu d'appeler pilot_rating() / list_certifications()
    # N fois en Python (1 seule requete).
    _text = (text or "").strip().lower()   # recherche libre (search box / ?q=)
    q = [
        "SELECT u.id, p.pilot_no, u.username, u.full_name, u.country, u.city, u.lat, u.lng, "
        "       u.is_verified, u.avatar_path, u.cover_path, u.bio, u.last_seen_at, "
        "       p.headline, p.hourly_rate, p.daily_rate, p.currency AS p_currency, "
        "       p.travel_radius_km, p.is_available, p.insurance, p.languages, "
        "       COALESCE(p.insurance_status, 'none') AS insurance_status, "
        "       p.insurance_expires_at, "
        f"       CASE WHEN {INSURED_VERIFIED_SQL} THEN 1 ELSE 0 END AS insured_verified, "
        "       COALESCE(p.kind, 'pro') AS kind, p.business_name, p.school_programs, "
        "       COALESCE(r.avg_rating, 0.0) AS rating_avg, "
        "       COALESCE(r.review_count, 0) AS rating_count, "
        "       COALESCE(c.n_certs, 0) AS certs_total, "
        "       COALESCE(c.n_verified, 0) AS certs_verified, "
        "       c.verified_auths AS verified_auths, "
        f"       {_SPECIALTY_CODES_SQL} AS specialty_codes, "
        # « À partir de » sur la carte : le plus petit prix d'un forfait actif
        # (niveaux Standard et Premium compris, forfaits.py), 2026-12-28.
        "       (SELECT MIN(x.v) FROM (SELECT NULLIF(pk.price, 0) AS v, pk.pilot_user_id AS uid FROM pilot_packages pk WHERE pk.is_active=1 "
        "          UNION ALL SELECT NULLIF(pk.std_price, 0), pk.pilot_user_id FROM pilot_packages pk WHERE pk.is_active=1 "
        "          UNION ALL SELECT NULLIF(pk.pre_price, 0), pk.pilot_user_id FROM pilot_packages pk WHERE pk.is_active=1) x "
        "        WHERE x.uid = u.id) AS pkg_from, "
        "       (SELECT pk.currency FROM pilot_packages pk WHERE pk.pilot_user_id = u.id AND pk.is_active=1 "
        "        ORDER BY (pk.price > 0) DESC, pk.price LIMIT 1) AS pkg_currency "
        "FROM users u "
        "JOIN pilot_profiles p ON p.user_id = u.id "
        "LEFT JOIN ("
        "  SELECT target_user_id, AVG(rating) AS avg_rating, "
        "         COUNT(*) AS review_count "
        "  FROM reviews GROUP BY target_user_id"
        ") r ON r.target_user_id = u.id "
        "LEFT JOIN ("
        # Un brevet vérifié mais expiré ne compte plus : ni pastille d'autorité
        # (« ✓ FAA »), ni filtre « vérifiés » (CGU art. 8, même règle que
        # refresh_user_verified).
        "  SELECT pilot_user_id, COUNT(*) AS n_certs, "
        "         SUM(CASE WHEN is_verified=1 AND " + _CERT_VALID_SQL + " THEN 1 ELSE 0 END) AS n_verified, "
        "         GROUP_CONCAT(DISTINCT CASE WHEN is_verified=1 AND " + _CERT_VALID_SQL + " THEN authority END) "
        "           AS verified_auths "
        "  FROM pilot_certifications GROUP BY pilot_user_id"
        ") c ON c.pilot_user_id = u.id "
        "WHERE u.role IN ('pilot', 'both') AND u.deleted_at IS NULL",
    ]
    args: list = []
    if only_available:
        q.append("AND p.is_available = 1")
    if kind in PROFILE_KIND_CODES:
        q.append("AND COALESCE(p.kind, 'pro') = ?")
        args.append(kind)
    if only_verified:
        q.append("AND (u.is_verified = 1 OR COALESCE(c.n_verified, 0) > 0)")
    if only_insured:
        # « Assuré » filtre sur une attestation CONTROLEE et non echue : une
        # case cochee par le pilote ne suffit pas a le promettre a un client.
        q.append(f"AND {INSURED_VERIFIED_SQL}")
    if authority:
        q.append(
            "AND EXISTS (SELECT 1 FROM pilot_certifications pc "
            "             WHERE pc.pilot_user_id=u.id AND pc.authority=?)"
        )
        args.append(authority)
    if country:
        q.append(
            "AND (u.country = ? OR EXISTS ("
            "  SELECT 1 FROM pilot_territories t WHERE t.pilot_user_id=u.id AND t.country=?"
            "))"
        )
        args.extend([country, country])
    if city:
        q.append("AND lower(u.city) LIKE ?")
        args.append(f"%{city.lower()}%")
    if mission_type:
        q.append(
            "AND EXISTS (SELECT 1 FROM pilot_specialties s "
            "             WHERE s.pilot_user_id=u.id AND s.mission_type=?)"
        )
        args.append(mission_type)
    if deliverable:
        q.append(
            "AND EXISTS (SELECT 1 FROM pilot_deliverables d0 "
            "             WHERE d0.pilot_user_id=u.id AND d0.deliverable=?)"
        )
        args.append(deliverable)
    if capability:
        q.append(
            "AND EXISTS (SELECT 1 FROM pilot_drones d "
            "             WHERE d.pilot_user_id=u.id AND ',' || d.capabilities || ',' LIKE ?)"
        )
        args.append(f"%,{capability},%")
    if _text:
        like = f"%{_text}%"
        q.append(
            "AND (lower(u.full_name) LIKE ? OR lower(u.city) LIKE ? "
            "OR lower(u.country) LIKE ? OR lower(COALESCE(p.headline,'')) LIKE ? "
            "OR lower(COALESCE(p.business_name,'')) LIKE ?)"
        )
        args.extend([like, like, like, like, like])
    if min_rating > 0:
        # filtre note minimum directement en SQL (LEFT JOIN garantit 0 si pas de reviews)
        q.append("AND COALESCE(r.avg_rating, 0.0) >= ?")
        args.append(float(min_rating))
    # Annuaire trie par numero de profil (1, 2, 3...), comme l'accueil.
    q.append("ORDER BY p.pilot_no, u.id")
    # La distance est calculee en Python. Avec des coordonnees, limiter en SQL
    # avant ce tri pouvait eliminer les pilotes les plus proches.
    if lat is None or lng is None:
        q.append("LIMIT ?")
        args.append(limit)
    rows = [dict(r) for r in db.fetchall(" ".join(q), args)]
    radius = max(1, min(radius_km, MAX_SEARCH_RADIUS_KM))
    enriched = []
    for r in rows:
        if (lat is not None and lng is not None
                and r.get("lat") is not None and r.get("lng") is not None):
            d = db.haversine_km(lat, lng, r["lat"], r["lng"])
            r["distance_km"] = round(d, 1)
            # NON-EXCLUSION par defaut : on calcule la distance (pour le tri)
            # mais on n'exclut que si strict_radius. Un pilote 'de partout'
            # (ou une mission specialisee lointaine) reste donc visible.
            if strict_radius and d > radius:
                continue
        else:
            r["distance_km"] = None
            if strict_radius and lat is not None and lng is not None:
                continue
        # rating est deja dans r["rating_avg"] / r["rating_count"] — on
        # construit l'objet attendu par les callers.
        r["rating"] = {
            "avg": round(float(r.pop("rating_avg") or 0.0), 2),
            "count": int(r.pop("rating_count") or 0),
        }
        auths = r.pop("verified_auths", None) or ""
        r["verified_authorities"] = [a for a in auths.split(",") if a]
        r["specialties"] = _specialty_list(r.pop("specialty_codes", None))
        enriched.append(r)
    if lat is not None and lng is not None:
        enriched.sort(key=lambda x: (x["distance_km"] is None, x["distance_km"] or 0, x.get("pilot_no") or 1e9))
    if sort in PILOT_SORTS:
        enriched.sort(key=PILOT_SORTS[sort])
    return enriched[:limit]


# ---------------------------------------------------------------------------
# Missions
# ---------------------------------------------------------------------------

def create_mission(client_user_id: int, **f) -> int:
    title = str(f.get("title") or "").strip()
    description = str(f.get("description") or "").strip()
    mission_type = str(f.get("mission_type") or "")
    # Alias historique accepte par les anciens clients/API.
    mission_type = {"evenementiel": "evenement"}.get(mission_type, mission_type)
    currency = str(f.get("currency") or DEFAULT_CURRENCY).upper()
    if not title or not description:
        raise ValueError("titre et description requis")
    if mission_type not in {code for code, _label in MISSION_TYPES}:
        raise ValueError("type de mission invalide")
    if currency not in CURRENCIES:
        raise ValueError("devise invalide")

    numeric: dict[str, Optional[float]] = {}
    for name in ("budget_min", "budget_max", "duration_hours", "lat", "lng"):
        raw = f.get(name)
        if raw is None or raw == "":
            numeric[name] = None
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{name} invalide") from exc
        if not math.isfinite(value):
            raise ValueError(f"{name} invalide")
        numeric[name] = value
    for name in ("budget_min", "budget_max", "duration_hours"):
        if numeric[name] is not None and numeric[name] < 0:
            raise ValueError(f"{name} ne peut pas être négatif")
    if (numeric["budget_min"] is not None and numeric["budget_max"] is not None
            and numeric["budget_min"] > numeric["budget_max"]):
        raise ValueError("le budget minimum dépasse le budget maximum")
    if (numeric["lat"] is None) != (numeric["lng"] is None):
        raise ValueError("latitude et longitude requises ensemble")
    if numeric["lat"] is not None and not -90 <= numeric["lat"] <= 90:
        raise ValueError("latitude invalide")
    if numeric["lng"] is not None and not -180 <= numeric["lng"] <= 180:
        raise ValueError("longitude invalide")

    cur = db.execute(
        "INSERT INTO missions "
        "(client_user_id, title, description, mission_type, country, region, city, "
        " lat, lng, address, budget_min, budget_max, currency, duration_hours, "
        " start_date, end_date, is_urgent, requires_insurance, "
        " requires_certifications, requires_capabilities, from_package_id, "
        " targeted_pilot_id, is_private) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            client_user_id,
            title,
            description,
            mission_type,
            f.get("country") or "",
            f.get("region"),
            f.get("city"),
            numeric["lat"],
            numeric["lng"],
            f.get("address"),
            numeric["budget_min"],
            numeric["budget_max"],
            currency,
            numeric["duration_hours"],
            f.get("start_date"),
            f.get("end_date"),
            1 if f.get("is_urgent") else 0,
            1 if f.get("requires_insurance") else 0,
            _csv(f.get("requires_certifications") or []),
            _csv(f.get("requires_capabilities") or []),
            f.get("from_package_id"),
            f.get("targeted_pilot_id"),
            int(bool(f.get("is_private"))),
        ),
    )
    return cur.lastrowid


def pilots_for_mission_alert(mission: dict, exclude_user_id: int = 0) -> list:
    """Pilotes disponibles a prevenir qu'une mission vient d'etre publiee
    dans leur rayon de deplacement. Inclut les pilotes acceptant les
    missions hors zone (accepts_remote) quelle que soit la distance, et,
    a defaut de coordonnees, ceux de la meme ville. Chaque pilote renvoye
    porte un champ distance_km (None si la distance est inconnue), trie du
    plus proche au plus loin."""
    rows = db.fetchall(
        "SELECT u.id, u.email, u.full_name, u.city, u.lat, u.lng, "
        "       p.travel_radius_km, p.accepts_remote "
        "FROM users u JOIN pilot_profiles p ON p.user_id = u.id "
        "WHERE u.role IN ('pilot', 'both') AND p.is_available = 1 "
        "  AND u.deleted_at IS NULL AND COALESCE(u.notify_alerts, 1) = 1 "
        "  AND u.id != ?",
        (exclude_user_id,),
    )
    m_lat, m_lng = mission.get("lat"), mission.get("lng")
    m_city = (mission.get("city") or "").strip().lower()
    out: list = []
    for raw in rows:
        r = dict(raw)
        if not r.get("email"):
            continue
        dist = None
        if (m_lat is not None and m_lng is not None
                and r.get("lat") is not None and r.get("lng") is not None):
            dist = round(db.haversine_km(m_lat, m_lng, r["lat"], r["lng"]), 1)
        if r.get("accepts_remote"):
            r["distance_km"] = dist
            out.append(r)
        elif dist is not None:
            radius = r.get("travel_radius_km") or DEFAULT_SEARCH_RADIUS_KM
            if dist <= radius:
                r["distance_km"] = dist
                out.append(r)
        elif m_city and (r.get("city") or "").strip().lower() == m_city:
            r["distance_km"] = None
            out.append(r)
    out.sort(key=lambda x: x["distance_km"] if x["distance_km"] is not None else 1e9)
    return out


def update_mission_status(mission_id: int, status: str, commit: bool = True):
    if status not in MISSION_STATUS:
        raise ValueError(f"statut invalide: {status}")
    db.execute(
        "UPDATE missions SET status=?, updated_at=datetime('now') WHERE id=?",
        (status, mission_id), commit=commit,
    )


# --------------------------------------------------------------------------- #
# Sitemap : URLs publiques indexables (profils pilotes + missions ouvertes)
# --------------------------------------------------------------------------- #

def sitemap_pilots(limit: int = 5000) -> list:
    rows = db.fetchall(
        "SELECT u.id, COALESCE(p.updated_at, u.created_at) AS lastmod "
        "FROM users u JOIN pilot_profiles p ON p.user_id = u.id "
        "WHERE u.role IN ('pilot', 'both') AND u.deleted_at IS NULL ORDER BY u.id LIMIT ?",
        (limit,),
    )
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Pages d'atterrissage de l'annuaire (pays, ville, specialite)
#
# Ce sont les requetes que les gens tapent vraiment (« pilote de drone
# Montréal », « inspection de toiture par drone »). On ne cree une page que
# pour ce qui existe en base : une liste vide indexee nuit a tout le site.
# Memes criteres que la recherche par defaut (pilote disponible, compte actif).
# ---------------------------------------------------------------------------

_LANDING_BASE = (
    "FROM users u JOIN pilot_profiles p ON p.user_id = u.id "
    "WHERE u.role IN ('pilot','both') AND u.deleted_at IS NULL AND p.is_available = 1 "
)


def _group_by_slug(rows, key: str) -> list:
    """« Montréal », « Montreal » et « montréal » sont une seule page : on
    regroupe par slug, l'orthographe la plus frequente sert d'affichage et
    `names` garde toutes les variantes pour retrouver les pilotes."""
    import seo
    groups: dict = {}
    for r in rows:
        slug = seo.slugify(r[key])
        g = groups.setdefault(slug, {"slug": slug, "n": 0, "names": [], "_best": 0,
                                     **{k: v for k, v in r.items() if k not in (key, "n")}})
        g["n"] += r["n"]
        g["names"].append(r[key])
        g.setdefault("legacy", []).append(seo.legacy_slug(r[key]))
        if r["n"] > g["_best"]:
            g["_best"], g["name"] = r["n"], r[key]
    out = sorted(groups.values(), key=lambda g: (-g["n"], g["name"]))
    for g in out:
        g.pop("_best")
        # « NAIROBI » saisi en majuscules : affiche « Nairobi » (titre de la page)
        if len(g["name"]) > 3 and g["name"].isupper():
            g["name"] = g["name"].title()
    return out


def landing_countries() -> list:
    """[{name, names, slug, n}] tries par nombre de pilotes puis nom."""
    rows = db.fetchall(
        "SELECT u.country AS name, COUNT(*) AS n " + _LANDING_BASE +
        "AND u.country IS NOT NULL AND u.country <> '' GROUP BY u.country"
    )
    return _group_by_slug([dict(r) for r in rows], "name")


# Famille de chaque type de fiche pour le reseau mondial (/pays, accueil).
NETWORK_FAMILY = {"pro": "pilots", "recreational": "pilots",
                  "company": "companies", "shop": "companies", "school": "schools"}


def network_totals(rows: Optional[list] = None) -> dict:
    """Totaux du reseau mondial : {countries, pilots, companies, schools, total}."""
    rows = covered_countries() if rows is None else rows
    return {
        "countries": len(rows),
        "pilots": sum(r["pilots"] for r in rows),
        "companies": sum(r["companies"] for r in rows),
        "schools": sum(r["schools"] for r in rows),
        "total": sum(r["n"] for r in rows),
    }


def covered_countries() -> list:
    """Page publique « Pays couverts » (/pays) : les pays qui ont au moins un
    pilote VISIBLE (meme filtre que l'annuaire et ses pages par pays), avec
    [{name, names, slug, n, pilots, companies, schools, iso, lat, lng}]. lat/lng = centre des positions
    publiques de ces pilotes, arrondi au dixieme de degre (une dizaine de km),
    pour poser un rond par pays sur la carte ; None sans position connue.
    Aucun nom, aucun compte : seulement des comptes par pays."""
    import geoip
    groups = landing_countries()
    if not groups:
        return []
    pos = {}
    for r in db.fetchall(
        "SELECT u.country AS name, AVG(u.lat) AS lat, AVG(u.lng) AS lng, COUNT(*) AS n " + _LANDING_BASE +
        "AND u.country IS NOT NULL AND u.country <> '' AND u.lat IS NOT NULL AND u.lng IS NOT NULL "
        "GROUP BY u.country"
    ):
        pos[r["name"]] = (r["lat"], r["lng"], r["n"])
    iso_of = {v: k for k, v in geoip._NAMES.items() if len(k) == 2 and k.isalpha()}
    # Reseau mondial (2026-12-20) : chaque pays compte a part ses pilotes,
    # ses entreprises (entreprises de services et boutiques) et ses ecoles.
    by_kind: dict = {}
    for r in db.fetchall(
        "SELECT u.country AS name, p.kind AS kind, COUNT(*) AS n " + _LANDING_BASE +
        "AND u.country IS NOT NULL AND u.country <> '' GROUP BY u.country, p.kind"
    ):
        fam = NETWORK_FAMILY.get(r["kind"] or "pro", "pilots")
        by_kind.setdefault(r["name"], {}).setdefault(fam, 0)
        by_kind[r["name"]][fam] += r["n"]
    out = []
    for grp in groups:
        fams = {"pilots": 0, "companies": 0, "schools": 0}
        for name in grp["names"]:
            for fam, n in by_kind.get(name, {}).items():
                fams[fam] += n
        grp = {**grp, **fams}
        lat_sum = lng_sum = weight = 0.0
        for name in grp["names"]:
            if name in pos:
                la, ln, n = pos[name]
                lat_sum += la * n
                lng_sum += ln * n
                weight += n
        iso = next((iso_of[n] for n in grp["names"] if n in iso_of), "")
        out.append({
            **grp, "iso": iso,
            "lat": round(lat_sum / weight, 1) if weight else None,
            "lng": round(lng_sum / weight, 1) if weight else None,
        })
    return out


def landing_cities(country: Optional[str] = None) -> list:
    """[{name, names, country, slug, n}] ; `country` (nom en base) restreint."""
    import seo
    q = ("SELECT u.city AS name, u.country AS country, COUNT(*) AS n " + _LANDING_BASE +
         "AND u.city IS NOT NULL AND u.city <> '' AND u.country IS NOT NULL AND u.country <> '' ")
    args: list = []
    if country:
        q += "AND u.country = ? "
        args.append(country)
    q += "GROUP BY u.country, u.city"
    rows = [dict(r) for r in db.fetchall(q, tuple(args))]
    # la ville est identifiee par (pays, slug) : on porte le slug du pays
    for r in rows:
        r["country_slug"] = seo.slugify(r["country"])
    out = []
    by_country: dict = {}
    for r in rows:
        by_country.setdefault(r["country_slug"], []).append(r)
    for cs, group in by_country.items():
        out.extend(_group_by_slug(group, "name"))
    out.sort(key=lambda g: (-g["n"], g["name"]))
    return out


def landing_specialties() -> list:
    """[{code, n}] pour chaque specialite connue ayant au moins un pilote."""
    known = {k for k, _ in MISSION_TYPES}
    rows = db.fetchall(
        "SELECT s.mission_type AS code, COUNT(DISTINCT u.id) AS n "
        "FROM pilot_specialties s "
        "JOIN users u ON u.id = s.pilot_user_id "
        "JOIN pilot_profiles p ON p.user_id = u.id "
        "WHERE u.role IN ('pilot','both') AND u.deleted_at IS NULL AND p.is_available = 1 "
        "GROUP BY s.mission_type ORDER BY n DESC, s.mission_type"
    )
    return [{"code": r["code"], "n": r["n"]} for r in rows if r["code"] in known]


def city_slug_from_legacy(country_slug: str, slug: str) -> str:
    """Ancienne adresse hachee d'une ville -> adresse actuelle ('' si inconnue)."""
    for c in landing_cities():
        if c["country_slug"] == country_slug and slug in c.get("legacy", ()):
            return c["slug"]
    return ""


def specialties_of(pilot_ids) -> list:
    """[{code, n}] : specialites proposees par ces pilotes, les plus courantes d'abord."""
    ids = [int(i) for i in pilot_ids]
    if not ids:
        return []
    known = {k for k, _ in MISSION_TYPES}
    rows = db.fetchall(
        "SELECT mission_type AS code, COUNT(DISTINCT pilot_user_id) AS n FROM pilot_specialties "
        f"WHERE pilot_user_id IN ({','.join('?' * len(ids))}) "
        "GROUP BY mission_type ORDER BY n DESC, mission_type", tuple(ids))
    return [{"code": r["code"], "n": r["n"]} for r in rows if r["code"] in known]


def resolve_country_slug(slug: str) -> Optional[dict]:
    """Slug d'URL -> groupe {name, names, slug, n} (None si aucun pilote)."""
    for c in landing_countries():
        if c["slug"] == slug:
            return c
    return None


def resolve_city_slug(country_slug: str, slug: str) -> Optional[dict]:
    for c in landing_cities():
        if c["country_slug"] == country_slug and c["slug"] == slug:
            return c
    return None


def pilots_in_place(*, country_names, city_slug: str = "", limit: int = 200) -> list:
    """Pilotes d'un pays (toutes orthographes) et, si `city_slug`, de cette
    ville : filtre exact par slug, pas de LIKE (« laval » ne prend pas
    « Lavaltrie »)."""
    import seo
    out: list = []
    for name in country_names:
        out.extend(search_pilots(country=name, limit=limit))
    seen = set()
    uniq = []
    for p in out:
        if p["id"] in seen:
            continue
        seen.add(p["id"])
        if city_slug and seo.slugify(p.get("city") or "") != city_slug:
            continue
        uniq.append(p)
    return uniq


def sitemap_missions(limit: int = 5000) -> list:
    rows = db.fetchall(
        "SELECT id, COALESCE(updated_at, created_at) AS lastmod "
        "FROM missions WHERE status = 'open' AND is_private = 0 ORDER BY id LIMIT ?",
        (limit,),
    )
    return [dict(r) for r in rows]


def get_mission(mission_id: int) -> Optional[dict]:
    row = db.fetchone(
        "SELECT m.*, u.full_name AS client_name, u.username AS client_username "
        "FROM missions m JOIN users u ON u.id = m.client_user_id "
        "WHERE m.id=?",
        (mission_id,),
    )
    if not row:
        return None
    out = dict(row)
    out["bids"] = list_bids(mission_id)
    return out


def search_missions(*, country: str = "", city: str = "", mission_type: str = "",
                    status: str = "open", lat: Optional[float] = None,
                    lng: Optional[float] = None,
                    radius_km: int = DEFAULT_SEARCH_RADIUS_KM,
                    only_urgent: bool = False, strict_radius: bool = False,
                    limit: int = 100) -> list:
    q = [
        "SELECT m.*, u.full_name AS client_name "
        "FROM missions m JOIN users u ON u.id=m.client_user_id "
        "WHERE m.is_private = 0",
    ]
    args: list = []
    if status:
        q.append("AND m.status=?")
        args.append(status)
    if country:
        q.append("AND m.country=?")
        args.append(country)
    if city:
        q.append("AND lower(m.city) LIKE ?")
        args.append(f"%{city.lower()}%")
    if mission_type:
        q.append("AND m.mission_type=?")
        args.append(mission_type)
    if only_urgent:
        q.append("AND m.is_urgent=1")
    q.append("ORDER BY m.is_urgent DESC, m.created_at DESC, m.id DESC")
    if lat is None or lng is None:
        q.append("LIMIT ?")
        args.append(limit)
    rows = [dict(r) for r in db.fetchall(" ".join(q), args)]
    radius = max(1, min(radius_km, MAX_SEARCH_RADIUS_KM))
    out = []
    for r in rows:
        if (lat is not None and lng is not None
                and r.get("lat") is not None and r.get("lng") is not None):
            d = db.haversine_km(lat, lng, r["lat"], r["lng"])
            r["distance_km"] = round(d, 1)
            if strict_radius and d > radius:
                continue
        else:
            r["distance_km"] = None
            if strict_radius and lat is not None and lng is not None:
                continue
        out.append(r)
    if lat is not None and lng is not None:
        # Recherche « autour de » : du plus proche au plus lointain (les
        # missions sans coordonnees passent en fin de liste).
        out.sort(key=lambda x: (x.get("distance_km") is None,
                                x.get("distance_km") or 0, -x["is_urgent"]))
    return out[:limit]


def list_missions_by_client(client_user_id: int) -> list:
    rows = db.fetchall(
        "SELECT m.*, "
        "  (SELECT COUNT(*) FROM bids b WHERE b.mission_id=m.id) AS bid_count "
        "FROM missions m WHERE m.client_user_id=? ORDER BY m.created_at DESC",
        (client_user_id,),
    )
    return [dict(r) for r in rows]


def list_requests_for_pilot(pilot_user_id: int) -> list:
    """Demandes ouvertes adressees a ce pilote (« Réserver » / « Contacter »)
    auxquelles il n'a pas encore repondu par un devis."""
    rows = db.fetchall(
        "SELECT m.* FROM missions m "
        "WHERE m.targeted_pilot_id=? AND m.status='open' "
        "  AND NOT EXISTS (SELECT 1 FROM bids b WHERE b.mission_id=m.id AND b.pilot_user_id=?) "
        "ORDER BY m.created_at DESC",
        (pilot_user_id, pilot_user_id),
    )
    return [dict(r) for r in rows]


def list_missions_by_pilot(pilot_user_id: int) -> list:
    """Missions auxquelles le pilote a soumissionne ou est assigne."""
    rows = db.fetchall(
        "SELECT m.*, b.price AS my_bid_price, b.status AS my_bid_status "
        "FROM missions m JOIN bids b ON b.mission_id=m.id "
        "WHERE b.pilot_user_id=? ORDER BY m.created_at DESC",
        (pilot_user_id,),
    )
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Encheres
# ---------------------------------------------------------------------------

def min_quote_label(currency: str) -> str:
    """« 60 CAD » : prix minimum d'un devis dans cette devise."""
    import config
    cur = (currency or DEFAULT_CURRENCY).upper()
    return f"{config.MIN_QUOTE_PRICE.get(cur, 60)} {cur}"


def require_min_quote(price, currency: str, lang: str = "fr"):
    """Refuser un prix dont la commission ne couvre pas les frais Stripe
    (solde de la plateforme negatif sinon). ValueError prete a afficher."""
    import config
    cur = (currency or DEFAULT_CURRENCY).upper()
    if not float(price or 0) >= config.MIN_QUOTE_PRICE.get(cur, 60):
        raise ValueError(i18n.t("pay.min_quote", lang, min=min_quote_label(cur)))


def place_bid(mission_id: int, pilot_user_id: int, *, price: float,
              currency: str = DEFAULT_CURRENCY, eta_hours: Optional[float] = None,
              message: str = "", description: str = "",
              deliverables: str = "", terms: str = "", lang: str = "fr",
              own_vat: Optional[bool] = None) -> int:
    """Cree ou revise un devis pour une mission.

    - Premier devis : INSERT avec revision_no=1, statut 'pending'.
    - Revision (apres refus client) : snapshot l'ancien devis dans
      bid_revisions, incremente revision_no et repasse en 'pending'.
    - Mise a jour simple d'un devis 'pending' : on ecrase sans creer
      d'entree d'historique (le pilote retouche son brouillon).
    - Refuse (ValueError) tant que Stripe ne peut pas payer le pilote, ou
      sous le prix minimum.
    """
    require_pilot_payment_ready(pilot_user_id, lang)
    require_min_quote(price, currency, lang)
    mission = db.fetchone(
        "SELECT client_user_id, status, country, region, city, address, lat, lng, mission_type "
        "FROM missions WHERE id=?", (mission_id,)
    )
    if not mission:
        raise LookupError("mission introuvable")
    if mission["client_user_id"] == pilot_user_id:
        raise ValueError("vous ne pouvez pas soumissionner sur votre propre mission")
    if mission["status"] != "open":
        raise ValueError("cette mission n'accepte plus de devis")
    # Taxes du pilote inscrit et TVP percue par la plateforme, figees sur le
    # devis : ce que le client voit est ce qu'il paiera (cf. taxes.py).
    import taxes
    tx = taxes.mission_taxes(price, pilot_tax_party(pilot_user_id), dict(mission),
                             pilot_tax_party(mission["client_user_id"]), own_vat=own_vat)
    tax_json, tax_amount = taxes.dumps(tx["lines"]), tx["total"]
    existing = db.fetchone(
        "SELECT id, revision_no, price, currency, eta_hours, message, "
        "       description, deliverables, terms, status, client_response "
        "FROM bids WHERE mission_id=? AND pilot_user_id=?",
        (mission_id, pilot_user_id),
    )
    is_new = existing is None
    is_revision = bool(existing and existing["status"] in ("rejected", "withdrawn"))

    if is_revision:
        assert existing is not None  # garanti par is_revision (narrowing)
        # Snapshot de la version refusee avant ecrasement
        db.execute(
            "INSERT INTO bid_revisions "
            "(bid_id, revision_no, price, currency, eta_hours, message, "
            " description, deliverables, terms, status, client_response) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (existing["id"], existing["revision_no"], existing["price"],
             existing["currency"], existing["eta_hours"], existing["message"],
             existing["description"], existing["deliverables"],
             existing["terms"], existing["status"], existing["client_response"]),
        )
        new_rev = int(existing["revision_no"] or 1) + 1
        db.execute(
            "UPDATE bids SET price=?, currency=?, eta_hours=?, message=?, "
            "  description=?, deliverables=?, terms=?, taxes=?, tax_amount=?, "
            "  status='pending', client_response=NULL, "
            "  revision_no=?, updated_at=datetime('now') "
            "WHERE id=?",
            (price, currency, eta_hours, message, description, deliverables,
             terms, tax_json, tax_amount, new_rev, existing["id"]),
        )
        bid_id = existing["id"]
    else:
        cur = db.execute(
            "INSERT INTO bids (mission_id, pilot_user_id, price, currency, "
            "  eta_hours, message, description, deliverables, terms, taxes, tax_amount) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(mission_id, pilot_user_id) DO UPDATE SET "
            "  price=excluded.price, currency=excluded.currency, "
            "  eta_hours=excluded.eta_hours, message=excluded.message, "
            "  description=excluded.description, "
            "  deliverables=excluded.deliverables, terms=excluded.terms, "
            "  taxes=excluded.taxes, tax_amount=excluded.tax_amount, "
            "  status='pending', updated_at=datetime('now')",
            (mission_id, pilot_user_id, price, currency, eta_hours, message,
             description, deliverables, terms, tax_json, tax_amount),
        )
        bid_id = cur.lastrowid or (existing["id"] if existing else 0)

    if is_new or is_revision:
        try:
            import mailer
            client = db.fetchone(
                "SELECT u.id, u.email, u.full_name FROM users u "
                "JOIN missions m ON m.client_user_id=u.id WHERE m.id=?",
                (mission_id,),
            )
            mission = db.fetchone(
                "SELECT id, title, country, city FROM missions WHERE id=?",
                (mission_id,),
            )
            pilot = db.fetchone(
                "SELECT id, full_name FROM users WHERE id=?",
                (pilot_user_id,),
            )
            bid_payload = {
                "id": bid_id,
                "price": price, "currency": currency,
                "eta_hours": eta_hours, "message": message,
                "description": description, "deliverables": deliverables,
                "terms": terms, "taxes": tax_json, "tax_amount": tax_amount,
                "revision_no": (int(existing["revision_no"] or 1) + 1) if is_revision else 1,
            }
            if client and mission and pilot:
                if is_revision:
                    mailer.send_bid_revised(
                        client=dict(client), mission=dict(mission),
                        bid=bid_payload, pilot=dict(pilot),
                    )
                else:
                    mailer.send_new_bid(
                        client=dict(client), mission=dict(mission),
                        bid=bid_payload, pilot=dict(pilot),
                    )
        except Exception as exc:
            log.warning("email new/revised bid failed for mission=%s : %s",
                        mission_id, exc)
    return bid_id


def reject_bid(mission_id: int, bid_id: int, client_user_id: int,
               reason: str = "") -> bool:
    """Le client refuse un devis specifique. La mission reste 'open' :
    le pilote peut soumettre une revision. Retourne True si refus
    applique, False sinon."""
    bid = db.fetchone(
        "SELECT b.*, m.client_user_id AS m_client "
        "FROM bids b JOIN missions m ON m.id=b.mission_id "
        "WHERE b.id=? AND b.mission_id=?",
        (bid_id, mission_id),
    )
    if not bid:
        return False
    if bid["m_client"] != client_user_id:
        return False
    if bid["status"] != "pending":
        return False
    db.execute(
        "UPDATE bids SET status='rejected', client_response=?, "
        "  updated_at=datetime('now') WHERE id=?",
        ((reason or "").strip()[:1000], bid_id),
    )
    db.execute(
        "INSERT INTO audit_log (user_id, action, target, payload) "
        "VALUES (?, 'reject_bid', ?, ?)",
        (client_user_id, f"bid:{bid_id}",
         json.dumps({"reason": (reason or "")[:200]})),
    )
    try:
        import mailer
        pilot = db.fetchone(
            "SELECT id, email, full_name FROM users WHERE id=?",
            (bid["pilot_user_id"],),
        )
        mission = db.fetchone(
            "SELECT id, title, country, city FROM missions WHERE id=?",
            (mission_id,),
        )
        client = db.fetchone(
            "SELECT id, full_name FROM users WHERE id=?",
            (client_user_id,),
        )
        if pilot and mission and client:
            mailer.send_bid_rejected(
                pilot=dict(pilot), mission=dict(mission),
                bid={"id": bid_id, "price": bid["price"],
                     "currency": bid["currency"],
                     "revision_no": bid["revision_no"]},
                client=dict(client),
                reason=(reason or "").strip(),
            )
    except Exception as exc:
        log.warning("email bid_rejected failed for bid=%s : %s", bid_id, exc)
    return True


def list_bid_revisions(bid_id: int) -> list:
    """Historique des versions precedentes d'un devis, plus recent d'abord."""
    rows = db.fetchall(
        "SELECT * FROM bid_revisions WHERE bid_id=? "
        "ORDER BY revision_no DESC, id DESC",
        (bid_id,),
    )
    return [dict(r) for r in rows]


def list_bids(mission_id: int) -> list:
    # PERF : on replie le rating dans la requete principale (LEFT JOIN sur
    # l'agregat reviews) au lieu d'appeler pilot_rating() une fois par devis.
    # Avant : 1 + N requetes sur la page mission la plus chaude ; apres : 1.
    rows = db.fetchall(
        "SELECT b.*, u.full_name AS pilot_name, u.username AS pilot_username, "
        "       u.is_verified, u.city AS pilot_city, u.country AS pilot_country, "
        "       COALESCE(r.avg_rating, 0.0) AS rating_avg, "
        "       COALESCE(r.review_count, 0) AS rating_count "
        "FROM bids b JOIN users u ON u.id=b.pilot_user_id "
        "LEFT JOIN ("
        "  SELECT target_user_id, AVG(rating) AS avg_rating, "
        "         COUNT(*) AS review_count "
        "  FROM reviews GROUP BY target_user_id"
        ") r ON r.target_user_id = b.pilot_user_id "
        "WHERE b.mission_id=? ORDER BY b.price ASC, b.created_at ASC",
        (mission_id,),
    )
    out = []
    for r in rows:
        d = dict(r)
        d["pilot_rating"] = {
            "avg": round(float(d.pop("rating_avg") or 0.0), 2),
            "count": int(d.pop("rating_count") or 0),
        }
        out.append(d)
    return out


def completed_missions_between(client_user_id: int, pilot_user_id: int) -> int:
    """Nombre de missions deja TERMINEES (completed) entre ce client et ce
    pilote : base de la commission degressive."""
    row = db.fetchone(
        "SELECT COUNT(*) AS n FROM bookings "
        "WHERE client_user_id=? AND pilot_user_id=? AND status='completed'",
        (client_user_id, pilot_user_id),
    )
    return int(row["n"]) if row else 0


def platform_fee_pct_for(prior_completed: int) -> float:
    """Taux de commission selon PLATFORM_FEE_TIERS [(seuil, taux), ...] :
    le dernier palier dont le seuil est atteint s'applique."""
    pct = float(PLATFORM_FEE_TIERS[0][1])
    for threshold, rate in PLATFORM_FEE_TIERS:
        if prior_completed >= threshold:
            pct = float(rate)
    return pct


def booking_fee_pct(booking: dict) -> float:
    """Taux effectivement applique a un booking. Les bookings anterieurs a la
    commission degressive n'ont pas de colonne renseignee : on le deduit du
    montant stocke (jamais du taux courant, qui a pu changer)."""
    pct = booking.get("platform_fee_pct")
    if pct is not None:
        return float(pct)
    price = float(booking.get("agreed_price") or 0)
    fee = float(booking.get("platform_fee") or 0)
    return round(fee * 100.0 / price, 1) if price else PLATFORM_FEE_PCT


def pilot_tax_party(pilot_user_id: int) -> dict:
    """Ce qu'il faut a taxes.py pour un pilote (ou un client : son adresse
    fixe le lieu de fourniture) : pays, ville, coordonnees, numeros de
    TPS/TVH et de TVQ."""
    row = db.fetchone(
        "SELECT u.country, u.city, u.lat, u.lng, p.gst_number, p.qst_number, "
        "       p.vat_number, p.vat_rate, p.vat_country "
        "FROM users u LEFT JOIN pilot_profiles p ON p.user_id=u.id WHERE u.id=?",
        (pilot_user_id,),
    )
    return dict(row) if row else {}


def set_pilot_tax_numbers(user_id: int, gst_number: str, qst_number: str):
    """Numeros deja normalises (taxes.normalize_gst / normalize_qst) ; vides
    = non inscrit. Valent pour les devis deposes ensuite."""
    db.execute("INSERT OR IGNORE INTO pilot_profiles (user_id) VALUES (?)", (user_id,))
    db.execute(
        "UPDATE pilot_profiles SET gst_number=?, qst_number=?, updated_at=datetime('now') "
        "WHERE user_id=?",
        (gst_number or None, qst_number or None, user_id),
    )


def set_pilot_vat(user_id: int, number: str, rate: Optional[float], country: str):
    """TVA (ou taxe de vente) d'un pilote hors du Canada, deja normalisee
    (taxes.normalize_vat) ; numero vide = non inscrit."""
    db.execute("INSERT OR IGNORE INTO pilot_profiles (user_id) VALUES (?)", (user_id,))
    db.execute(
        "UPDATE pilot_profiles SET vat_number=?, vat_rate=?, vat_country=?, updated_at=datetime('now') "
        "WHERE user_id=?",
        (number or None, rate if number else None, country if number else None, user_id),
    )


def booking_total(booking: dict) -> float:
    """Ce que le client paie : prix convenu + taxes (du pilote et TVP)."""
    return round(float(booking.get("agreed_price") or 0)
                 + float(booking.get("tax_amount") or 0), 2)


def booking_amount_cents(booking: dict) -> int:
    """Montant de la session Checkout en cents : la ligne de la mission plus
    une ligne par taxe, arrondies comme payments.create_checkout_session les
    envoie. Le webhook compare le paiement recu a ce montant."""
    import taxes
    return int(round(float(booking.get("agreed_price") or 0) * 100)) + sum(
        int(round(float(l["amount"]) * 100)) for l in taxes.loads(booking.get("taxes")))


def pilot_net(booking: dict) -> float:
    """Ce qui est vire au pilote : prix - commission (taxes comprises) + ses
    taxes, qu'il remet lui-meme. La TVP percue par la plateforme reste a
    L'Aube Etoilee, qui la remet."""
    import taxes
    return round(booking_total(booking) - float(booking.get("platform_fee") or 0)
                 - taxes.platform_collected(booking.get("taxes")), 2)


def accept_bid(mission_id: int, bid_id: int, client_user_id: int, lang: str = "fr") -> int:
    """Accepte une enchere : cree booking, ferme les autres encheres,
    passe la mission en 'assigned'. Retourne booking_id. Refuse
    (ValueError) quand les paiements sont en pause.

    Atomic : si 2 clients du meme compte (ou refresh en double-clic)
    acceptent simultanement, l'UPDATE conditionnel ne reussit qu'une
    seule fois — le 2e appel leve ValueError.
    """
    import config
    if config.PAYMENTS_PAUSED:
        raise ValueError(i18n.t("pay.paused_p", lang))
    bid = db.fetchone("SELECT * FROM bids WHERE id=? AND mission_id=?", (bid_id, mission_id))
    mission = db.fetchone(
        "SELECT * FROM missions WHERE id=? AND client_user_id=?",
        (mission_id, client_user_id),
    )
    if not bid or not mission:
        raise LookupError("enchere ou mission introuvable")
    if mission["status"] != "open":
        raise ValueError(f"mission deja {mission['status']}")
    if bid["status"] != "pending":
        raise ValueError("ce devis n'est plus disponible")
    if bid["pilot_user_id"] == client_user_id:
        raise ValueError("vous ne pouvez pas accepter votre propre devis")
    require_min_quote(bid["price"], bid["currency"], lang)
    # Commission degressive : selon les missions deja terminees entre les deux.
    # Calculee sur le prix AVANT les taxes du pilote, et taxes comprises
    # (part declaree par la plateforme, cf. taxes.commission_taxes).
    prior = completed_missions_between(client_user_id, bid["pilot_user_id"])
    fee_pct = platform_fee_pct_for(prior)
    fee = round(bid["price"] * fee_pct / 100.0, 2)
    import taxes
    fee_tax_json = taxes.dumps(taxes.commission_taxes(
        fee, pilot_tax_party(bid["pilot_user_id"]), dict(mission),
        pilot_tax_party(client_user_id))["lines"])
    # Tout-ou-rien : verrou conditionnel + creation booking + cloture des
    # autres devis dans UNE transaction. Si le verrou echoue (rowcount=0),
    # une autre acceptation a deja eu lieu -> rollback complet + ValueError.
    # Plusieurs pilotes recherches (missions.pilots_needed, 2026-12-21) : la
    # mission reste ouverte tant qu'il manque des pilotes ; les autres devis
    # restent en attente jusqu'au dernier pilote retenu.
    needed = max(1, int(mission["pilots_needed"] or 1)) if "pilots_needed" in mission.keys() else 1
    with db.transaction():
        accepted_before = db.fetchone(
            "SELECT COUNT(*) AS n FROM bids WHERE mission_id=? AND status='accepted'", (mission_id,))["n"]
        full = accepted_before + 1 >= needed
        cur_lock = db.execute(
            "UPDATE missions SET status=?, updated_at=datetime('now') "
            "WHERE id=? AND client_user_id=? AND status='open'",
            ("assigned" if full else "open", mission_id, client_user_id), commit=False,
        )
        if cur_lock.rowcount == 0:
            raise ValueError("mission deja attribuee (race detectee)")
        cur = db.execute(
            "INSERT INTO bookings "
            "(mission_id, bid_id, client_user_id, pilot_user_id, agreed_price, currency, "
            " platform_fee, platform_fee_pct, taxes, tax_amount, fee_taxes, scheduled_at, status) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_payment')",
            (
                mission_id, bid_id, client_user_id, bid["pilot_user_id"],
                bid["price"], bid["currency"], fee, fee_pct,
                bid["taxes"], float(bid["tax_amount"] or 0), fee_tax_json,
                mission["start_date"],
            ), commit=False,
        )
        booking_id = cur.lastrowid
        db.execute("UPDATE bids SET status='accepted' WHERE id=?", (bid_id,),
                   commit=False)
        if full:
            db.execute(
                "UPDATE bids SET status='rejected' WHERE mission_id=? AND id<>? AND status='pending'",
                (mission_id, bid_id), commit=False,
            )
        db.execute(
            "INSERT INTO audit_log (user_id, action, target, payload) "
            "VALUES (?, 'accept_bid', ?, ?)",
            (client_user_id, f"mission:{mission_id}",
             json.dumps({"booking": booking_id, "bid": bid_id,
                         "fee_pct": fee_pct, "prior_completed": prior})), commit=False,
        )
    # Notification email au pilote choisi
    try:
        import mailer
        pilot = db.fetchone(
            "SELECT id, email, full_name FROM users WHERE id=?",
            (bid["pilot_user_id"],),
        )
        client = db.fetchone(
            "SELECT id, full_name FROM users WHERE id=?", (client_user_id,),
        )
        if pilot and client:
            mailer.send_bid_accepted(
                pilot=dict(pilot),
                mission={"id": mission_id, "title": mission["title"],
                         "country": mission["country"], "city": mission["city"]},
                booking={"id": booking_id, "agreed_price": bid["price"],
                         "currency": bid["currency"], "platform_fee": fee,
                         "platform_fee_pct": fee_pct, "taxes": bid["taxes"],
                         "tax_amount": float(bid["tax_amount"] or 0)},
                client=dict(client),
            )
    except Exception as exc:
        log.warning("email bid_accepted failed for booking=%s : %s", booking_id, exc)
    return booking_id


def withdraw_bid(bid_id: int, pilot_user_id: int):
    db.execute(
        "UPDATE bids SET status='withdrawn' WHERE id=? AND pilot_user_id=? AND status='pending'",
        (bid_id, pilot_user_id),
    )


# ---------------------------------------------------------------------------
# Bookings
# ---------------------------------------------------------------------------

def get_booking(booking_id: int) -> Optional[dict]:
    row = db.fetchone(
        "SELECT b.*, m.title AS mission_title, m.mission_type, m.country, m.city, "
        "       m.start_date AS mission_start_date, m.end_date AS mission_end_date, "
        "       m.description AS mission_description, "
        "       cu.full_name AS client_name, cu.city AS client_city, "
        "       cu.country AS client_country, "
        "       pu.full_name AS pilot_name, pu.avatar_path AS pilot_avatar, "
        "       pu.email AS pilot_email, pu.phone AS pilot_phone, "
        "       pp.business_name AS pilot_business_name, pp.headline AS pilot_headline, "
        "       pp.portfolio_url AS pilot_portfolio_url, "
        "       bd.description AS bid_description, bd.deliverables AS bid_deliverables, "
        "       bd.terms AS bid_terms, bd.eta_hours AS bid_eta_hours, "
        "       bd.message AS bid_message "
        "FROM bookings b "
        "JOIN missions m ON m.id=b.mission_id "
        "JOIN users cu ON cu.id=b.client_user_id "
        "JOIN users pu ON pu.id=b.pilot_user_id "
        "LEFT JOIN pilot_profiles pp ON pp.user_id=b.pilot_user_id "
        "LEFT JOIN bids bd ON bd.id=b.bid_id "
        "WHERE b.id=?",
        (booking_id,),
    )
    return dict(row) if row else None


def get_booking_by_bid(bid_id: int) -> Optional[dict]:
    """Reservation issue d'un devis (None si le devis n'a pas encore donne
    lieu a une reservation)."""
    row = db.fetchone(
        "SELECT id, status FROM bookings WHERE bid_id=? LIMIT 1", (bid_id,)
    )
    return dict(row) if row else None


def _parse_db_datetime(value) -> Optional["datetime"]:
    """'YYYY-MM-DD' ou 'YYYY-MM-DD HH:MM:SS' (SQLite, UTC) -> datetime aware.
    None si vide ou illisible."""
    from datetime import datetime, timezone
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        if len(raw) <= 10:
            return datetime.strptime(raw, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        dt = datetime.fromisoformat(raw.replace(" ", "T"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


def compute_cancellation_fee(booking: dict) -> dict:
    """Calcule ce qui se passe si le CLIENT annule maintenant (CGU v2.2,
    art. 14.1). Tout ce qui est retenu va au PILOTE ; la plateforme ne garde
    rien sur une annulation.

      - fenetre de grace (CANCELLATION_GRACE_HOURS apres le paiement) :
        remboursement integral, quelle que soit la date de la mission ;
      - ensuite, a moins de LATE_CANCELLATION_HOURS de la mission :
        dedommagement pilote LATE_CANCELLATION_FEE_PCT ;
      - ensuite, plus tot : dedommagement pilote CANCELLATION_PILOT_FEE_PCT,
        plafonne a CANCELLATION_PILOT_FEE_CAP.
    Les deux dedommagements ne se cumulent pas. Sans `paid_at` (simulation
    avant paiement), seule la regle du preavis est montree ; l'annulation
    d'une reservation non payee ne retient rien (cancel_booking_by_client).

    Renvoie : {
      "is_late", "fee_pct", "fee_amount",            # part pilote (taxes comprises)
      "platform_tax_amount",                         # dont taxe gardee par la plateforme
      "service_fee_pct", "service_fee_amount",       # part plateforme : toujours 0
      "within_grace", "grace_h", "grace_hours_left",
      "refund_amount",                               # rendu au client
      "hours_until", "preavis_h",
    }
    """
    from datetime import datetime, timezone
    from config import LATE_CANCELLATION_HOURS, LATE_CANCELLATION_FEE_PCT

    import taxes
    now = datetime.now(timezone.utc)
    # Sur ce que le client a paye, taxes du pilote comprises : un
    # dedommagement retenu est repute taxes incluses (LTA art. 182), le
    # pilote inscrit en remet la part ; pour une TPS/TVQ dont la plateforme
    # est reputee fournisseur, c'est elle qui garde et remet la sienne
    # (platform_tax_amount, LTA art. 182, LTVQ art. 318). La TVP ne porte que
    # sur une vente faite : rendue en entier au client.
    total = booking_total(booking)
    price = round(total - taxes.platform_collected(booking.get("taxes"), codes=("PST", "RST")), 2)
    start_dt = _parse_db_datetime(
        (booking.get("scheduled_at") or booking.get("mission_start_date") or "")
    )
    hours_until = ((start_dt - now).total_seconds() / 3600.0) if start_dt else None

    is_late = hours_until is not None and hours_until < LATE_CANCELLATION_HOURS
    fee_pct = LATE_CANCELLATION_FEE_PCT if is_late else 0.0
    fee_amount = round(price * fee_pct / 100.0, 2)

    paid_dt = _parse_db_datetime(booking.get("paid_at"))
    within_grace = False
    grace_hours_left = None
    if paid_dt is not None:
        elapsed_h = (now - paid_dt).total_seconds() / 3600.0
        within_grace = elapsed_h < CANCELLATION_GRACE_HOURS
        grace_hours_left = round(max(0.0, CANCELLATION_GRACE_HOURS - elapsed_h), 1)
        if within_grace:
            is_late = False
            fee_pct = 0.0
            fee_amount = 0.0
        elif not is_late:
            # Disponibilite du pilote reservee : dedommagement plafonne.
            fee_pct = CANCELLATION_PILOT_FEE_PCT
            fee_amount = round(min(price * fee_pct / 100.0, CANCELLATION_PILOT_FEE_CAP), 2)
    refund_amount = round(max(0.0, total - fee_amount), 2)
    platform_tax = round(sum(l["amount"] for l in taxes.deemed_tax_in(fee_amount, booking.get("taxes"))), 2)
    return {
        "is_late": is_late,
        "fee_pct": fee_pct,
        "fee_amount": fee_amount,
        "platform_tax_amount": platform_tax,          # comprise dans fee_amount, gardee
        "service_fee_pct": 0.0,
        "service_fee_amount": 0.0,
        "within_grace": within_grace,
        "grace_h": CANCELLATION_GRACE_HOURS,
        "grace_hours_left": grace_hours_left,
        "refund_amount": refund_amount,
        "hours_until": round(hours_until, 1) if hours_until is not None else None,
        "preavis_h": LATE_CANCELLATION_HOURS,
    }


_PAYMENT_ACTIONS = frozenset({"cancel_client", "cancel_pilot", "complete", "refund", "expire", "checkout"})


def _claim_payment_action(booking_id: int, action: str,
                          allowed_statuses: tuple[str, ...]) -> bool:
    """Reserve atomiquement une action Stripe pour un seul worker."""
    if action not in _PAYMENT_ACTIONS or not allowed_statuses:
        raise ValueError("action de paiement invalide")
    placeholders = ",".join("?" for _ in allowed_statuses)
    cur = db.execute(
        "UPDATE bookings SET payment_action=?, "
        "payment_action_started_at=datetime('now') "
        f"WHERE id=? AND status IN ({placeholders}) AND payment_action IS NULL",
        (action, booking_id, *allowed_statuses),
    )
    return cur.rowcount == 1


def _clear_payment_action(booking_id: int, action: str) -> None:
    db.execute(
        "UPDATE bookings SET payment_action=NULL, payment_action_started_at=NULL "
        "WHERE id=? AND payment_action=?",
        (booking_id, action),
    )


def cancel_booking_by_client(booking_id: int, by_user: int,
                             reason: str = "") -> dict:
    """Annule une reservation a la demande du client. Applique la regle
    de preavis (LATE_CANCELLATION_HOURS / LATE_CANCELLATION_FEE_PCT).

    Renvoie le dict de calcul (compute_cancellation_fee) augmente de
    {"ok": bool, "reason": str|None}.
    """
    booking = get_booking(booking_id)
    if not booking:
        return {"ok": False, "reason": "booking introuvable"}
    if booking["client_user_id"] != by_user:
        return {"ok": False, "reason": "seul le client peut annuler"}
    if booking["status"] not in ("pending_payment", "funded", "in_progress"):
        return {"ok": False,
                "reason": f"statut {booking['status']} non annulable"}
    action = "cancel_client"
    if not _claim_payment_action(
        booking_id, action, ("pending_payment", "funded", "in_progress"),
    ):
        return {"ok": False, "reason": "une opération financière est déjà en cours"}

    # Une ancienne page Checkout ne doit pas rester payable une fois la
    # reservation annulee. En cas de doute, on conserve la reservation.
    if booking["status"] == "pending_payment" and booking.get("stripe_session_id"):
        try:
            import payments
            expired = payments.expire_checkout_session(booking["stripe_session_id"])
        except Exception as exc:
            log.warning("expiration Checkout a echoue : %s", exc)
            expired = False
        if not expired:
            _clear_payment_action(booking_id, action)
            return {"ok": False, "reason": "paiement en cours de vérification; annulation non effectuée"}

    calc = compute_cancellation_fee(booking)
    paid = bool(booking.get("stripe_payment_intent_id")) and \
        booking["status"] in ("funded", "in_progress")
    if not paid:
        # Rien n'a ete encaisse : aucune retenue possible, aucun remboursement.
        calc.update({"fee_amount": 0.0, "service_fee_amount": 0.0, "platform_tax_amount": 0.0,
                     "service_fee_pct": 0.0, "refund_amount": 0.0})

    # 1) Refund Stripe partiel au client. Le reste (dedommagement pilote)
    #    part ensuite vers le pilote.
    refund_done = True
    if paid and calc["refund_amount"] > 0:
        try:
            import payments
            refund_done = bool(payments.refund_payment(
                booking["stripe_payment_intent_id"],
                amount=calc["refund_amount"],
                currency=booking.get("currency", "EUR"),
                reason=f"booking:{booking_id}:cancel_client:late={calc['is_late']}",
            ))
        except Exception as exc:
            log.warning("refund Stripe a echoue : %s", exc)
            refund_done = False
        if not refund_done:
            _clear_payment_action(booking_id, action)
            return {"ok": False, "reason": "le remboursement a échoué; réservation inchangée"}

    # 2) Dedommagement pilote : Transfer immediat vers son compte Connect,
    #    cle d'idempotence distincte de la liberation.
    transfer_id = None
    if paid and calc["fee_amount"] > 0:
        pilot_acc = booking.get("stripe_pilot_account") or get_pilot_stripe_account(booking["pilot_user_id"])
        if pilot_acc:
            try:
                import payments
                transfer_id = payments.release_to_pilot(
                    booking_id=booking_id,
                    pilot_amount=round(calc["fee_amount"] - calc.get("platform_tax_amount", 0), 2),
                    currency=booking.get("currency", "EUR"),
                    pilot_account_id=pilot_acc, kind="cancel-compensation",
                    source_payment_intent=booking.get("stripe_payment_intent_id"),
                )
            except Exception as exc:
                log.warning("transfer dedommagement a echoue : %s", exc)
        if not transfer_id:
            log.error("dedommagement pilote NON vire pour booking=%s (%.2f) : "
                      "a traiter manuellement", booking_id, calc["fee_amount"])
            # Le refund a pu etre accepte. Garder le verrou evite qu'un autre
            # worker execute une action contradictoire avant reconciliation.
            db.execute(
                "INSERT INTO audit_log (user_id, action, target, payload) "
                "VALUES (?, 'booking_reconciliation_required', ?, ?)",
                (by_user, f"booking:{booking_id}", json.dumps({
                    "payment_action": action,
                    "refund_amount": calc["refund_amount"],
                    "missing_transfer_amount": calc["fee_amount"],
                })),
            )
            return {"ok": False, "reason": "remboursement à vérifier; annulation bloquée pour contrôle"}

    with db.transaction():
        cur = db.execute(
            "UPDATE bookings SET status='cancelled', cancelled_by='client', "
            "cancelled_at=datetime('now'), cancellation_fee=?, "
            "cancellation_service_fee=?, "
            "stripe_transfer_id=COALESCE(?, stripe_transfer_id), "
            "payment_action=NULL, payment_action_started_at=NULL "
            "WHERE id=? AND status IN ('pending_payment', 'funded', 'in_progress') "
            "AND payment_action=?",
            (calc["fee_amount"], calc["service_fee_amount"], transfer_id,
             booking_id, action),
            commit=False,
        )
        if cur.rowcount == 0:
            raise ValueError("reservation modifiee pendant l'annulation")
        update_mission_status(booking["mission_id"], "cancelled", commit=False)

    db.execute(
        "INSERT INTO audit_log (user_id, action, target, payload) "
        "VALUES (?, 'booking_cancel_client', ?, ?)",
        (by_user, f"booking:{booking_id}",
         json.dumps({
             "reason": (reason or "")[:200],
             "paid": paid,
             "is_late": calc["is_late"],
             "fee_pct": calc["fee_pct"],
             "fee_amount": calc["fee_amount"],
             "service_fee_pct": calc["service_fee_pct"],
             "service_fee_amount": calc["service_fee_amount"],
             "within_grace": calc["within_grace"],
             "refund_amount": calc["refund_amount"],
             "hours_until": calc["hours_until"],
             "stripe_refund_done": refund_done,
             "compensation_transfer": transfer_id,
         })),
    )
    return {"ok": True, "reason": None, "paid": paid, **calc,
            "stripe_refund_done": refund_done,
            "compensation_transfer": transfer_id}


# Reservations acceptees mais jamais payees : relance du client au bout de
# PAYMENT_REMIND_DAYS, expiration au bout de PAYMENT_EXPIRE_DAYS (le pilote ne
# reste pas bloque indefiniment, la demande est close). Cron quotidien.
PAYMENT_REMIND_DAYS = 3
PAYMENT_EXPIRE_DAYS = 14


def _online_payment_open() -> bool:
    """Le paiement en ligne est-il ouvert ? Sinon le client regle le pilote en
    direct et confirme quand il veut : rien a relancer ni a clore."""
    try:
        import config
        import payments
        return bool(config.STRIPE_CONNECT_ENABLED and payments.is_available())
    except Exception:
        return False


def payment_expiry_date(booking: dict) -> Optional[str]:
    """Date (AAAA-MM-JJ) a laquelle une reservation non payee sera close."""
    if not booking or booking.get("status") != "pending_payment" or booking.get("settled_offline"):
        return None
    if not _online_payment_open():
        return None
    created = (booking.get("created_at") or "")[:10]
    try:
        d = datetime.strptime(created, "%Y-%m-%d").date() + timedelta(days=PAYMENT_EXPIRE_DAYS)
    except ValueError:
        return None
    return d.isoformat()


def unpaid_bookings_to_remind(days: int = PAYMENT_REMIND_DAYS) -> list:
    if not _online_payment_open():
        return []
    rows = db.fetchall(
        "SELECT id FROM bookings WHERE status='pending_payment' AND COALESCE(settled_offline, 0)=0 "
        "AND payment_reminded_at IS NULL AND payment_action IS NULL "
        "AND created_at <= datetime('now', ?)", (f"-{int(days)} days",))
    return [r["id"] for r in rows]


def unpaid_bookings_to_expire(days: int = PAYMENT_EXPIRE_DAYS) -> list:
    if not _online_payment_open():
        return []
    rows = db.fetchall(
        "SELECT id FROM bookings WHERE status='pending_payment' AND COALESCE(settled_offline, 0)=0 "
        "AND payment_action IS NULL AND created_at <= datetime('now', ?)", (f"-{int(days)} days",))
    return [r["id"] for r in rows]


def remind_unpaid_booking(booking_id: int) -> bool:
    booking = get_booking(booking_id)
    if not booking or booking["status"] != "pending_payment":
        return False
    cur = db.execute("UPDATE bookings SET payment_reminded_at=datetime('now') "
                     "WHERE id=? AND payment_reminded_at IS NULL", (booking_id,))
    if not cur.rowcount:
        return False
    try:
        import mailer
        client = db.fetchone("SELECT id, email, full_name FROM users WHERE id=?", (booking["client_user_id"],))
        pilot = db.fetchone("SELECT id, full_name FROM users WHERE id=?", (booking["pilot_user_id"],))
        if client and pilot:
            mailer.send_payment_reminder(client=dict(client), pilot=dict(pilot), booking=booking,
                                         expire_days=PAYMENT_EXPIRE_DAYS)
    except Exception as exc:
        log.warning("relance paiement booking=%s : %s", booking_id, exc)
    return True


def expire_unpaid_booking(booking_id: int) -> bool:
    """Clot une reservation jamais payee : session Checkout expiree, reservation
    annulee (cancelled_by='expired'), devis retire, demande close. Rien n'a ete
    encaisse : aucun remboursement. Les deux parties sont prevenues."""
    booking = get_booking(booking_id)
    if not booking or booking["status"] != "pending_payment":
        return False
    action = "expire"
    if not _claim_payment_action(booking_id, action, ("pending_payment",)):
        return False
    if booking.get("stripe_session_id"):
        try:
            import payments
            expired = payments.expire_checkout_session(booking["stripe_session_id"])
        except Exception as exc:
            log.warning("expiration Checkout a echoue : %s", exc)
            expired = False
        if not expired:   # un paiement est peut-etre en cours : on reessaiera demain
            _clear_payment_action(booking_id, action)
            return False
    with db.transaction():
        cur = db.execute(
            "UPDATE bookings SET status='cancelled', cancelled_by='expired', cancelled_at=datetime('now'), "
            "cancellation_fee=0, cancellation_service_fee=0, payment_action=NULL, payment_action_started_at=NULL "
            "WHERE id=? AND status='pending_payment' AND payment_action=?", (booking_id, action), commit=False)
        if cur.rowcount == 0:
            raise ValueError("reservation modifiee pendant l'expiration")
        db.execute("UPDATE bids SET status='withdrawn', updated_at=datetime('now') WHERE id=?",
                   (booking["bid_id"],), commit=False)
        update_mission_status(booking["mission_id"], "cancelled", commit=False)
    db.execute("INSERT INTO audit_log (user_id, action, target, payload) VALUES (NULL, 'booking_expired_unpaid', ?, ?)",
               (f"booking:{booking_id}", json.dumps({"days": PAYMENT_EXPIRE_DAYS})))
    try:
        import mailer
        client = db.fetchone("SELECT id, email, full_name FROM users WHERE id=?", (booking["client_user_id"],))
        pilot = db.fetchone("SELECT id, email, full_name FROM users WHERE id=?", (booking["pilot_user_id"],))
        if client and pilot:
            mailer.send_booking_expired(client=dict(client), pilot=dict(pilot), booking=booking,
                                        days=PAYMENT_EXPIRE_DAYS)
    except Exception as exc:
        log.warning("courriel expiration booking=%s : %s", booking_id, exc)
    return True


def cancel_booking_by_pilot(booking_id: int, by_user: int,
                            reason: str = "") -> dict:
    """Le PILOTE se desiste. Ne coute jamais rien au client : remboursement
    integral s'il a paye, devis retire, mission remise en ligne (le client
    peut choisir un autre devis). Trace en audit (desistements repetes ->
    suspension manuelle)."""
    booking = get_booking(booking_id)
    if not booking:
        return {"ok": False, "reason": "booking introuvable"}
    if booking["pilot_user_id"] != by_user:
        return {"ok": False, "reason": "seul le pilote peut se desister"}
    if booking["status"] not in ("pending_payment", "funded", "in_progress"):
        return {"ok": False,
                "reason": f"statut {booking['status']} non annulable"}
    action = "cancel_pilot"
    if not _claim_payment_action(
        booking_id, action, ("pending_payment", "funded", "in_progress"),
    ):
        return {"ok": False, "reason": "une opération financière est déjà en cours"}

    if booking["status"] == "pending_payment" and booking.get("stripe_session_id"):
        try:
            import payments
            expired = payments.expire_checkout_session(booking["stripe_session_id"])
        except Exception as exc:
            log.warning("expiration Checkout a echoue : %s", exc)
            expired = False
        if not expired:
            _clear_payment_action(booking_id, action)
            return {"ok": False, "reason": "paiement en cours de vérification; désistement non effectué"}

    price = booking_total(booking)   # remboursement integral, taxes comprises
    paid = bool(booking.get("stripe_payment_intent_id")) and \
        booking["status"] in ("funded", "in_progress")
    refund_done = True
    if paid and price > 0:
        try:
            import payments
            refund_done = bool(payments.refund_payment(
                booking["stripe_payment_intent_id"], amount=None,
                currency=booking.get("currency", "EUR"),
                reason=f"booking:{booking_id}:cancel_pilot",
            ))
        except Exception as exc:
            log.warning("refund Stripe (desistement pilote) a echoue : %s", exc)
            refund_done = False
        if not refund_done:
            _clear_payment_action(booking_id, action)
            return {"ok": False, "reason": "le remboursement a échoué; réservation inchangée"}

    with db.transaction():
        cur = db.execute(
            "UPDATE bookings SET status='cancelled', cancelled_by='pilot', "
            "cancelled_at=datetime('now'), cancellation_fee=0, "
            "cancellation_service_fee=0, payment_action=NULL, "
            "payment_action_started_at=NULL "
            "WHERE id=? AND status IN ('pending_payment', 'funded', 'in_progress') "
            "AND payment_action=?",
            (booking_id, action), commit=False,
        )
        if cur.rowcount == 0:
            raise ValueError("reservation deja cloturee")
        db.execute(
            "UPDATE bids SET status='withdrawn', updated_at=datetime('now') WHERE id=?",
            (booking["bid_id"],), commit=False,
        )
        # La mission redevient ouverte : nouveaux devis possibles, et les
        # pilotes refuses peuvent resoumettre (revision).
        update_mission_status(booking["mission_id"], "open", commit=False)

    db.execute(
        "INSERT INTO audit_log (user_id, action, target, payload) "
        "VALUES (?, 'booking_cancel_pilot', ?, ?)",
        (by_user, f"booking:{booking_id}",
         json.dumps({"reason": (reason or "")[:200], "paid": paid,
                     "refund_amount": price if paid else 0.0,
                     "stripe_refund_done": refund_done})),
    )
    try:
        import mailer
        client = db.fetchone("SELECT id, email, full_name FROM users WHERE id=?",
                             (booking["client_user_id"],))
        pilot = db.fetchone("SELECT id, full_name FROM users WHERE id=?",
                            (booking["pilot_user_id"],))
        if client and pilot:
            mailer.send_booking_cancelled_by_pilot(
                client=dict(client), pilot=dict(pilot), booking=booking,
                refund_amount=price if paid else 0.0, reason=reason or "",
            )
    except Exception as exc:
        log.warning("email booking_cancelled_by_pilot failed : %s", exc)
    return {"ok": True, "reason": None, "paid": paid,
            "refund_amount": price if paid else 0.0,
            "stripe_refund_done": refund_done}


def list_bookings_for(user_id: int) -> list:
    rows = db.fetchall(
        "SELECT b.*, m.title AS mission_title, m.mission_type, "
        "       cu.full_name AS client_name, pu.full_name AS pilot_name "
        "FROM bookings b "
        "JOIN missions m ON m.id=b.mission_id "
        "JOIN users cu ON cu.id=b.client_user_id "
        "JOIN users pu ON pu.id=b.pilot_user_id "
        "WHERE b.client_user_id=? OR b.pilot_user_id=? "
        "ORDER BY b.created_at DESC",
        (user_id, user_id),
    )
    return [dict(r) for r in rows]


def update_booking_status(booking_id: int, status: str, by_user: int):
    """Machine a etats STRICTE et role-based.

    La SEULE transition autorisee par cette voie est : le pilote signale le
    debut de l'operation (funded -> in_progress). Toutes les autres
    transitions sensibles passent par des fonctions dediees money-safe :
      - funded     : webhook Stripe (mark_booking_funded)
      - completed  : confirm_completion (declenche le Transfer au pilote)
      - cancelled  : cancel_booking_by_client (regle de preavis + refund)
      - refunded   : refund_booking (admin)
      - disputed   : open_dispute
    Empeche un client ou un pilote de forcer un statut et de contourner
    l'escrow (ex: passer 'completed' sans Transfer, ou 'funded' sans payer).
    """
    if status not in BOOKING_STATUS:
        raise ValueError(f"statut booking invalide: {status}")
    booking = get_booking(booking_id)
    if not booking or by_user not in (booking["client_user_id"], booking["pilot_user_id"]):
        raise ValueError("reservation introuvable")
    if status != "in_progress":
        raise ValueError("transition non autorisee par cette voie")
    if by_user != booking["pilot_user_id"]:
        raise ValueError("seul le pilote peut demarrer la mission")
    with db.transaction():
        cur = db.execute(
            "UPDATE bookings SET status='in_progress' "
            "WHERE id=? AND status='funded' AND payment_action IS NULL",
            (booking_id,), commit=False,
        )
        if cur.rowcount == 0:
            raise ValueError("la mission doit etre financee pour pouvoir demarrer")
        update_mission_status(booking["mission_id"], "in_progress", commit=False)


# ---------------------------------------------------------------------------
# Avis & rating
# ---------------------------------------------------------------------------

def add_review(*, booking_id: int, author_user_id: int, target_user_id: int,
               rating: int, comment: str = ""):
    booking = get_booking(booking_id)
    if not booking or booking["status"] != "completed":
        raise ValueError("Un avis ne peut être publié qu'après la mission terminée.")
    parties = {booking["client_user_id"], booking["pilot_user_id"]}
    if {author_user_id, target_user_id} != parties or author_user_id == target_user_id:
        raise ValueError("Participants de l'avis invalides.")
    rating = max(1, min(5, int(rating)))
    db.execute(
        "INSERT INTO reviews (booking_id, author_user_id, target_user_id, rating, comment) "
        "VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(booking_id, author_user_id) DO UPDATE SET "
        "  rating=excluded.rating, comment=excluded.comment",
        (booking_id, author_user_id, target_user_id, rating, comment),
    )


# Reactivite : delai de PREMIERE reponse du pilote par conversation (une
# mission x un interlocuteur), mesure sur les messages. Il faut assez de
# conversations repondues pour que ca veuille dire quelque chose, et un
# pilote qui laisse un tiers des gens sans reponse n'a pas de badge.
RESPONSE_WINDOW_DAYS = 180
RESPONSE_MIN_ANSWERED = 3
RESPONSE_MIN_RATE = 0.7
RESPONSE_UNANSWERED_AFTER_H = 48
RESPONSE_BUCKETS_H = (1, 3, 12, 24, 72)      # affiche « moins de N h »


def _parse_dt(s: str):
    from datetime import datetime
    return datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S")


def pilot_response_time(pilot_user_id: int) -> Optional[dict]:
    """{under_h, median_h, answered, rate} ou None si pas assez de donnees,
    taux de reponse trop bas, ou mediane au-dela de 72 h (pas de badge
    negatif : l'absence de badge suffit)."""
    from datetime import datetime
    rows = db.fetchall(
        "SELECT mission_id, sender_user_id, recipient_user_id, created_at FROM messages "
        "WHERE (sender_user_id=? OR recipient_user_id=?) AND created_at >= datetime('now', ?) "
        "ORDER BY created_at, id",
        (pilot_user_id, pilot_user_id, f"-{RESPONSE_WINDOW_DAYS} days"),
    )
    # Premiers contacts (fiche pilote) : un fil par client, cle ('contact', client).
    direct = db.fetchall(
        "SELECT client_user_id, sender_user_id, created_at FROM direct_messages "
        "WHERE pilot_user_id=? AND created_at >= datetime('now', ?) ORDER BY created_at, id",
        (pilot_user_id, f"-{RESPONSE_WINDOW_DAYS} days"),
    )
    events = [(r["mission_id"], r["sender_user_id"], r["recipient_user_id"], r["created_at"]) for r in rows]
    events += [("contact", r["sender_user_id"],
                pilot_user_id if r["sender_user_id"] != pilot_user_id else r["client_user_id"],
                r["created_at"]) for r in direct]
    events.sort(key=lambda e: e[3])
    first_in, reply = {}, {}
    for scope, sender, recipient, at in events:
        if recipient == pilot_user_id:
            first_in.setdefault((scope, sender), at)
        else:
            key = (scope, recipient)
            if key in first_in and key not in reply:
                reply[key] = at
    delays = []
    for key, t0 in first_in.items():
        if key in reply:
            delays.append((_parse_dt(reply[key]) - _parse_dt(t0)).total_seconds() / 3600.0)
    now = datetime.utcnow()
    unanswered = sum(1 for key, t0 in first_in.items()
                     if key not in reply and (now - _parse_dt(t0)).total_seconds() / 3600.0 > RESPONSE_UNANSWERED_AFTER_H)
    answered = len(delays)
    if answered < RESPONSE_MIN_ANSWERED:
        return None
    rate = answered / float(answered + unanswered)
    if rate < RESPONSE_MIN_RATE:
        return None
    delays.sort()
    mid = len(delays) // 2
    median = delays[mid] if len(delays) % 2 else (delays[mid - 1] + delays[mid]) / 2.0
    under = next((b for b in RESPONSE_BUCKETS_H if median <= b), None)
    if under is None:
        return None
    return {"under_h": under, "median_h": round(median, 1), "answered": answered, "rate": round(rate, 2)}


def pilot_completed_count(pilot_user_id: int) -> int:
    row = db.fetchone("SELECT COUNT(*) AS n FROM bookings WHERE pilot_user_id=? AND status='completed'",
                      (pilot_user_id,))
    return int(row["n"]) if row else 0


def pilot_rating(user_id: int) -> dict:
    row = db.fetchone(
        "SELECT AVG(rating) AS avg, COUNT(*) AS n "
        "FROM reviews WHERE target_user_id=?",
        (user_id,),
    )
    avg = float(row["avg"]) if row and row["avg"] is not None else 0.0
    n = int(row["n"]) if row else 0
    return {"avg": round(avg, 2), "count": n}


def reviews_for(user_id: int, limit: int = 20) -> list:
    rows = db.fetchall(
        "SELECT r.*, u.full_name AS author_name "
        "FROM reviews r JOIN users u ON u.id=r.author_user_id "
        "WHERE r.target_user_id=? ORDER BY r.created_at DESC LIMIT ?",
        (user_id, limit),
    )
    return [dict(r) for r in rows]


def latest_reviews(limit: int = 3) -> list:
    """Derniers avis ecrits, pour l'accueil. Que des avis reels : chacun est
    rattache a une reservation payee (reviewable_booking_for), et la section
    reste cachee tant qu'il n'y en a aucun. Toutes les notes, pas un tri des
    meilleures ; auteur et pilote encore inscrits."""
    rows = db.fetchall(
        "SELECT r.rating, r.comment, r.created_at, a.full_name AS author_name, "
        "       t.id AS pilot_id, t.full_name, COALESCE(p.kind, 'pro') AS kind, p.business_name "
        "FROM reviews r "
        "JOIN users a ON a.id = r.author_user_id "
        "JOIN users t ON t.id = r.target_user_id "
        "LEFT JOIN pilot_profiles p ON p.user_id = t.id "
        "WHERE TRIM(COALESCE(r.comment, '')) <> '' "
        "  AND a.deleted_at IS NULL AND t.deleted_at IS NULL "
        "ORDER BY r.created_at DESC, r.id DESC LIMIT ?",
        (limit,),
    )
    return [{**dict(r), "pilot_name": public_name(dict(r))} for r in rows]


def reviewable_booking_for(client_user_id: int, pilot_user_id: int) -> Optional[dict]:
    """Retourne une reservation reelle (escrow finance) entre ce client et ce
    pilote, sur laquelle le client peut deposer/modifier un avis — sinon None.

    Le seul fait de pouvoir commenter prouve qu'on a deja travaille avec le
    pilote. On privilegie une reservation pas encore notee ; si toutes le sont
    deja, on renvoie la plus recente avec l'avis existant (rating/comment) pour
    permettre la modification.
    """
    if not client_user_id or not pilot_user_id or client_user_id == pilot_user_id:
        return None
    row = db.fetchone(
        "SELECT b.id, b.status, r.rating AS my_rating, r.comment AS my_comment "
        "FROM bookings b "
        "LEFT JOIN reviews r ON r.booking_id=b.id AND r.author_user_id=? "
        "WHERE b.pilot_user_id=? AND b.client_user_id=? "
        "  AND b.status='completed' "
        "ORDER BY (r.id IS NOT NULL), b.created_at DESC LIMIT 1",
        (client_user_id, pilot_user_id, client_user_id),
    )
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# Messagerie
# ---------------------------------------------------------------------------

def send_message(*, mission_id: int, sender_user_id: int,
                 recipient_user_id: int, body: str, attachment: Optional[dict] = None):
    """`attachment` : {path, name, mime, size} d'une piece jointe deja
    enregistree (app._save_message_attachment), ou None."""
    body = (body or "").strip()
    att = attachment or {}
    if not body and not att.get("path"):
        return
    db.execute(
        "INSERT INTO messages (mission_id, sender_user_id, recipient_user_id, body, "
        " attachment_path, attachment_name, attachment_mime, attachment_size) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (mission_id, sender_user_id, recipient_user_id, body or "📎",
         att.get("path"), att.get("name"), att.get("mime"), att.get("size")),
    )
    # Notification email — throttle simple : pas plus d'un par destinataire
    # toutes les 5 minutes pour la meme mission, sinon on spamme.
    try:
        recent = db.fetchone(
            "SELECT 1 FROM messages WHERE mission_id=? AND recipient_user_id=? "
            "AND read_at IS NULL "
            "AND datetime(created_at) > datetime('now', '-5 minutes') "
            "AND id <> last_insert_rowid()",
            (mission_id, recipient_user_id),
        )
        if recent:
            return  # un message lui a deja ete envoye recemment, on n'en notifie pas un autre
        import mailer
        sender = db.fetchone(
            "SELECT id, full_name FROM users WHERE id=?", (sender_user_id,),
        )
        recipient = db.fetchone(
            "SELECT id, email, full_name FROM users WHERE id=?",
            (recipient_user_id,),
        )
        mission = db.fetchone(
            "SELECT id, title FROM missions WHERE id=?", (mission_id,),
        )
        if sender and recipient and mission:
            mailer.send_new_message(
                recipient=dict(recipient), sender=dict(sender),
                mission=dict(mission), body=body,
            )
    except Exception as exc:
        log.warning("email hook failed: %s", exc)


def can_message(mission_id: int, sender_user_id: int, peer_id: int) -> bool:
    """Autorise la messagerie uniquement entre le client d'une mission et un
    pilote ayant depose un devis sur CETTE mission (peu importe le sens).
    Depuis le 2026-12-16, un pilote peut aussi ecrire SANS devis au client
    d'une mission ouverte a tous (can_write_first) : hors des pays payables par Stripe, il n'a
    pas d'autre moyen de se manifester. Le client lui repond dans ce fil, mais
    ne peut pas l'ouvrir lui-meme ; un tiers reste dehors."""
    mission = db.fetchone(
        "SELECT id, client_user_id, status, is_private, chosen_pilot_id FROM missions WHERE id=?", (mission_id,)
    )
    if not mission:
        return False
    client_id = mission["client_user_id"]
    parties = {sender_user_id, peer_id}
    if client_id not in parties:
        return False
    others = parties - {client_id}
    if not others:
        return False  # client seul (lui-meme) : pas de fil
    pilot_id = others.pop()
    # Mission fermee ou attribuee (2026-12-21) : plus personne ne recontacte le
    # client, sauf le pilote choisi et un pilote qui a une reservation dessus.
    import mission_suivi
    if not mission_suivi.may_keep_thread(dict(mission), pilot_id):
        return False
    if db.fetchone("SELECT 1 FROM bids WHERE mission_id=? AND pilot_user_id=?", (mission_id, pilot_id)):
        return True
    if mission["is_private"]:
        return False
    # Fil deja ouvert par ce pilote : il continue tant que la mission est ouverte.
    if db.fetchone("SELECT 1 FROM messages WHERE mission_id=? AND sender_user_id=? AND recipient_user_id=?",
                   (mission_id, pilot_id, client_id)):
        return True
    return False


def can_write_first(mission_id: int, pilot_id: int, client_id: int) -> bool:
    """Premier message d'un pilote, sans devis, au client d'une mission ouverte
    a tous et encore ouverte."""
    return pilot_id != client_id and bool(db.fetchone(
        "SELECT 1 FROM missions WHERE id=? AND client_user_id=? AND status='open' AND is_private=0",
        (mission_id, client_id))) and bool(db.fetchone(
        "SELECT 1 FROM users WHERE id=? AND role IN ('pilot', 'both') AND deleted_at IS NULL", (pilot_id,)))


def thread(mission_id: int, user_id: int, peer_id: int) -> list:
    rows = db.fetchall(
        "SELECT msg.*, u.full_name AS sender_name, u.username AS sender_username "
        "FROM messages msg LEFT JOIN users u ON u.id = msg.sender_user_id "
        "WHERE msg.mission_id=? "
        "AND ((msg.sender_user_id=? AND msg.recipient_user_id=?) OR "
        "     (msg.sender_user_id=? AND msg.recipient_user_id=?)) "
        "ORDER BY msg.created_at ASC, msg.id ASC",
        (mission_id, user_id, peer_id, peer_id, user_id),
    )
    db.execute(
        "UPDATE messages SET read_at=datetime('now') "
        "WHERE mission_id=? AND recipient_user_id=? AND read_at IS NULL",
        (mission_id, user_id),
    )
    return [dict(r) for r in rows]


def list_conversations(user_id: int) -> list:
    """Boite de reception : une ligne par (mission, interlocuteur), la plus
    recente d'abord, avec le dernier message, le nombre de non-lus, le titre
    de la mission, le nom de l'autre partie et son role dans la mission.
    Ne liste que les fils deja commences : un fil s'ouvre depuis la page de
    la mission (devis), de la reservation, ou de la fiche d'un pilote
    (premier contact, cf. list_contact_conversations : ces fils-la sont
    fusionnes ici, `kind` = 'contact' au lieu de 'mission')."""
    rows = db.fetchall(
        "SELECT m.mission_id, "
        "       CASE WHEN m.sender_user_id=? THEN m.recipient_user_id ELSE m.sender_user_id END AS peer_id, "
        "       MAX(m.id) AS last_id, MAX(m.created_at) AS last_at, "
        "       SUM(CASE WHEN m.recipient_user_id=? AND m.read_at IS NULL THEN 1 ELSE 0 END) AS unread "
        "FROM messages m WHERE m.sender_user_id=? OR m.recipient_user_id=? "
        "GROUP BY m.mission_id, peer_id ORDER BY last_at DESC LIMIT 200",
        (user_id, user_id, user_id, user_id),
    )
    out = []
    for r in rows:
        last = db.fetchone("SELECT body, sender_user_id, created_at FROM messages WHERE id=?", (r["last_id"],))
        peer = db.fetchone("SELECT id, full_name, username, avatar_path, role FROM users WHERE id=?", (r["peer_id"],))
        mission = db.fetchone("SELECT id, title, status, client_user_id FROM missions WHERE id=?", (r["mission_id"],))
        if not (last and peer and mission):
            continue
        booking = db.fetchone(
            "SELECT id, status FROM bookings WHERE mission_id=? AND client_user_id IN (?, ?) "
            "AND pilot_user_id IN (?, ?) ORDER BY id DESC LIMIT 1",
            (r["mission_id"], user_id, r["peer_id"], user_id, r["peer_id"]),
        )
        out.append({
            "kind": "mission",
            "mission_id": r["mission_id"], "mission_title": mission["title"],
            "mission_status": mission["status"],
            "peer_id": peer["id"], "peer_name": peer["full_name"] or peer["username"],
            "peer_avatar": peer["avatar_path"],
            "peer_is_client": mission["client_user_id"] == peer["id"],
            # Le nom du client reste « Prenom N. » tant qu'aucune reservation
            # n'est payee ; le pilote, lui, est toujours en clair.
            "peer_funded": bool(booking and booking["status"] in ("funded", "in_progress", "completed", "disputed")),
            "last_body": last["body"], "last_at": last["created_at"],
            "last_mine": last["sender_user_id"] == user_id,
            "unread": int(r["unread"] or 0),
            "booking_id": booking["id"] if booking else None,
            "booking_status": booking["status"] if booking else None,
        })
    out.extend(list_contact_conversations(user_id))
    out.sort(key=lambda c: c["last_at"] or "", reverse=True)
    return out


def thread_after(mission_id: int, user_id: int, peer_id: int, after_id: int) -> list:
    """Messages du fil plus recents que `after_id` (rafraichissement sans
    rechargement), marques lus au passage."""
    rows = db.fetchall(
        "SELECT * FROM messages WHERE mission_id=? AND id>? "
        "AND ((sender_user_id=? AND recipient_user_id=?) OR (sender_user_id=? AND recipient_user_id=?)) "
        "ORDER BY id ASC",
        (mission_id, after_id, user_id, peer_id, peer_id, user_id),
    )
    if rows:
        db.execute(
            "UPDATE messages SET read_at=datetime('now') WHERE mission_id=? AND recipient_user_id=? "
            "AND sender_user_id=? AND read_at IS NULL",
            (mission_id, user_id, peer_id),
        )
    return [dict(r) for r in rows]


def thread_is_funded(mission_id: int, user_id: int, peer_id: int) -> bool:
    """Vrai si une reservation payee lie ces deux personnes sur cette
    mission : le filtre anti-contournement de la messagerie est alors leve."""
    row = db.fetchone(
        "SELECT status FROM bookings WHERE mission_id=? AND client_user_id IN (?, ?) "
        "AND pilot_user_id IN (?, ?) ORDER BY id DESC LIMIT 1",
        (mission_id, user_id, peer_id, user_id, peer_id),
    )
    return bool(row and row["status"] in ("funded", "in_progress", "completed", "disputed"))


def contacts_allowed(pilot_id: int) -> bool:
    """Coordonnees externes permises des le depart avec ce pilote (decision de
    Nicolas, 2026-12-16) : son pays ne peut pas recevoir de versement Stripe,
    aucun paiement par AubePilot n'est donc possible entre lui et le client.
    Pays vide ou inconnu : non. Compte Stripe deja actif : non, meme si le
    pilote declare ensuite un autre pays."""
    import config
    import payments
    row = db.fetchone(
        "SELECT u.country, COALESCE(p.stripe_payouts_enabled, 0) AS payouts "
        "FROM users u LEFT JOIN pilot_profiles p ON p.user_id = u.id "
        "WHERE u.id=? AND u.role IN ('pilot', 'both')", (pilot_id,))
    country = ((row["country"] if row else "") or "").strip()
    return bool(country in config.COUNTRIES and not row["payouts"] and not payments.country_is_payable(country))


def unread_count(user_id: int) -> int:
    row = db.fetchone(
        "SELECT COUNT(*) AS n FROM messages WHERE recipient_user_id=? AND read_at IS NULL",
        (user_id,),
    )
    return (int(row["n"]) if row else 0) + contact_unread_count(user_id)


# ---------------------------------------------------------------------------
# Premier contact : message direct au pilote depuis sa fiche, avant tout devis
# ---------------------------------------------------------------------------
# Comme sur Fiverr : le client ecrit au pilote depuis sa fiche (pas de
# formulaire de mission), le pilote repond, et quand le besoin lui convient il
# propose un devis depuis la conversation. A ce moment une demande privee est
# creee au nom du client (missions.from_contact=1, reservee au pilote) avec
# le devis dedans, et les messages echanges basculent dans `messages` sous
# cette mission : le client accepte, paie et retrouve tout (PDF, livrables,
# avis) comme pour un devis classique. Un fil = (client, pilote).

def contact_pilot_ok(client_id: int, pilot_id: int) -> Optional[dict]:
    """Le pilote que `client_id` peut contacter (compte actif avec une fiche),
    ou None : fiche inexistante, compte supprime, ou soi-meme."""
    if not client_id or not pilot_id or client_id == pilot_id:
        return None
    row = db.fetchone(
        "SELECT u.id, u.full_name, u.username, u.avatar_path, u.country, u.city, p.kind "
        "FROM users u JOIN pilot_profiles p ON p.user_id=u.id "
        "WHERE u.id=? AND u.deleted_at IS NULL AND u.role IN ('pilot', 'both')",
        (pilot_id,),
    )
    return dict(row) if row else None


def contact_thread_exists(client_id: int, pilot_id: int) -> bool:
    return bool(db.fetchone(
        "SELECT 1 FROM direct_messages WHERE client_user_id=? AND pilot_user_id=? LIMIT 1",
        (client_id, pilot_id),
    ))


def can_open_contact(client_id: int, pilot_id: int, user_id: int) -> bool:
    """Le client peut toujours ouvrir le fil avec un pilote valide (c'est lui
    qui commence) ; le pilote n'y accede que si le client lui a deja ecrit ;
    un tiers jamais."""
    if user_id == client_id:
        return contact_pilot_ok(client_id, pilot_id) is not None
    if user_id == pilot_id:
        return contact_thread_exists(client_id, pilot_id)
    return False


def pair_is_funded(a: int, b: int) -> bool:
    """Vrai si une reservation payee a deja lie ces deux personnes (dans un
    sens ou l'autre) : le filtre anti-contournement des coordonnees est
    alors leve, comme sur un fil de mission."""
    return bool(db.fetchone(
        "SELECT 1 FROM bookings WHERE ((client_user_id=? AND pilot_user_id=?) "
        "   OR (client_user_id=? AND pilot_user_id=?)) "
        "AND status IN ('funded', 'in_progress', 'completed', 'disputed') LIMIT 1",
        (a, b, b, a),
    ))


def send_contact_message(*, client_id: int, pilot_id: int, sender_id: int,
                         body: str, attachment: Optional[dict] = None) -> Optional[int]:
    """Ajoute un message au fil (client, pilote) et previent l'autre par
    courriel (au plus un courriel par 5 minutes tant qu'il n'a pas lu)."""
    body = (body or "").strip()
    att = attachment or {}
    if (not body and not att.get("path")) or sender_id not in (client_id, pilot_id):
        return None
    cur = db.execute(
        "INSERT INTO direct_messages (client_user_id, pilot_user_id, sender_user_id, body, "
        " attachment_path, attachment_name, attachment_mime, attachment_size) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (client_id, pilot_id, sender_id, body or "📎",
         att.get("path"), att.get("name"), att.get("mime"), att.get("size")),
    )
    msg_id = cur.lastrowid
    recipient_id = pilot_id if sender_id == client_id else client_id
    try:
        recent = db.fetchone(
            "SELECT 1 FROM direct_messages WHERE client_user_id=? AND pilot_user_id=? "
            "AND sender_user_id=? AND read_at IS NULL AND id<>? "
            "AND datetime(created_at) > datetime('now', '-5 minutes')",
            (client_id, pilot_id, sender_id, msg_id),
        )
        if not recent:
            import mailer
            sender = db.fetchone("SELECT id, full_name FROM users WHERE id=?", (sender_id,))
            recipient = db.fetchone("SELECT id, email, full_name FROM users WHERE id=?", (recipient_id,))
            if sender and recipient:
                mailer.send_new_contact_message(
                    recipient=dict(recipient), sender=dict(sender), body=body,
                    thread_path=f"/messages/contact/{client_id}/{pilot_id}",
                )
    except Exception as exc:
        log.warning("courriel premier contact non envoye : %s", exc)
    return msg_id


def contact_thread(client_id: int, pilot_id: int, user_id: int) -> list:
    """Le fil complet, marque lu pour `user_id`."""
    rows = db.fetchall(
        "SELECT * FROM direct_messages WHERE client_user_id=? AND pilot_user_id=? ORDER BY id ASC",
        (client_id, pilot_id),
    )
    db.execute(
        "UPDATE direct_messages SET read_at=datetime('now') WHERE client_user_id=? AND pilot_user_id=? "
        "AND sender_user_id<>? AND read_at IS NULL",
        (client_id, pilot_id, user_id),
    )
    return [dict(r) for r in rows]


def contact_thread_after(client_id: int, pilot_id: int, user_id: int, after_id: int) -> list:
    rows = db.fetchall(
        "SELECT * FROM direct_messages WHERE client_user_id=? AND pilot_user_id=? AND id>? ORDER BY id ASC",
        (client_id, pilot_id, after_id),
    )
    if rows:
        db.execute(
            "UPDATE direct_messages SET read_at=datetime('now') WHERE client_user_id=? AND pilot_user_id=? "
            "AND sender_user_id<>? AND read_at IS NULL",
            (client_id, pilot_id, user_id),
        )
    return [dict(r) for r in rows]


def contact_unread_count(user_id: int) -> int:
    row = db.fetchone(
        "SELECT COUNT(*) AS n FROM direct_messages WHERE (client_user_id=? OR pilot_user_id=?) "
        "AND sender_user_id<>? AND read_at IS NULL",
        (user_id, user_id, user_id),
    )
    return int(row["n"]) if row else 0


def list_contact_conversations(user_id: int) -> list:
    """Les fils « premier contact » du compte, au meme format que
    list_conversations (kind='contact', pas de mission ni de reservation)."""
    rows = db.fetchall(
        "SELECT client_user_id, pilot_user_id, MAX(id) AS last_id, MAX(created_at) AS last_at, "
        "       SUM(CASE WHEN sender_user_id<>? AND read_at IS NULL THEN 1 ELSE 0 END) AS unread "
        "FROM direct_messages WHERE client_user_id=? OR pilot_user_id=? "
        "GROUP BY client_user_id, pilot_user_id ORDER BY last_at DESC LIMIT 200",
        (user_id, user_id, user_id),
    )
    out = []
    for r in rows:
        peer_id = r["pilot_user_id"] if user_id == r["client_user_id"] else r["client_user_id"]
        last = db.fetchone("SELECT body, sender_user_id, created_at FROM direct_messages WHERE id=?", (r["last_id"],))
        peer = db.fetchone("SELECT id, full_name, username, avatar_path FROM users WHERE id=?", (peer_id,))
        if not (last and peer):
            continue
        out.append({
            "kind": "contact",
            "client_id": r["client_user_id"], "pilot_id": r["pilot_user_id"],
            "mission_id": None, "mission_title": None, "mission_status": None,
            "peer_id": peer["id"], "peer_name": peer["full_name"] or peer["username"],
            "peer_avatar": peer["avatar_path"],
            "peer_is_client": peer_id == r["client_user_id"],
            "peer_funded": pair_is_funded(r["client_user_id"], r["pilot_user_id"]),
            "last_body": last["body"], "last_at": last["created_at"],
            "last_mine": last["sender_user_id"] == user_id,
            "unread": int(r["unread"] or 0),
            "booking_id": None, "booking_status": None,
        })
    return out


def latest_contact_mission(client_id: int, pilot_id: int, open_only: bool = False) -> Optional[int]:
    """La derniere demande privee nee de la conversation entre ces deux
    personnes (pour rediriger vers le fil de la mission une fois le devis
    propose). `open_only` : seulement si elle est encore ouverte."""
    row = db.fetchone(
        "SELECT id FROM missions WHERE client_user_id=? AND targeted_pilot_id=? AND from_contact=1 "
        + ("AND status='open' " if open_only else "") + "ORDER BY id DESC LIMIT 1",
        (client_id, pilot_id),
    )
    return int(row["id"]) if row else None


def propose_quote_from_contact(client_id: int, pilot_id: int, *, mission: dict,
                               bid: dict, lang: str = "fr") -> int:
    """Le pilote transforme la conversation en demande privee + devis.

    1. la mission est creee AU NOM DU CLIENT (privee, reservee au pilote,
       from_contact=1) avec ce que le pilote a decrit ;
    2. le devis est depose dessus (place_bid : courriel « nouveau devis »
       au client) ;
    3. les messages du premier contact basculent sous la mission, suivis
       d'une ligne « Devis propose » dans le fil.
    Retourne l'id de la mission. LookupError sans conversation, ValueError
    si un champ est invalide (message pret a afficher)."""
    if not contact_thread_exists(client_id, pilot_id):
        raise LookupError("aucune conversation avec ce client")
    if is_blocked_between(client_id, pilot_id):
        raise ValueError("conversation fermée")
    price = bid.get("price")
    if not price or float(price) <= 0:
        raise ValueError("tarif invalide")
    if len((bid.get("description") or "").strip()) < 30:
        raise ValueError("décrivez votre devis en au moins 30 caractères")
    # Avant de creer la demande au nom du client : sinon elle resterait
    # orpheline, sans devis.
    require_pilot_payment_ready(pilot_id, lang)
    require_min_quote(price, bid.get("currency") or mission.get("currency"), lang)
    mission_id = create_mission(client_id, **mission)
    db.execute(
        "UPDATE missions SET targeted_pilot_id=?, is_private=1, from_contact=1, from_package_id=? WHERE id=?",
        (pilot_id, mission.get("from_package_id") or None, mission_id),
    )
    place_bid(
        mission_id, pilot_id,
        price=float(price), currency=str(bid.get("currency") or mission.get("currency") or DEFAULT_CURRENCY).upper(),
        eta_hours=bid.get("eta_hours"), message=(bid.get("message") or "").strip(),
        description=(bid.get("description") or "").strip(),
        deliverables=(bid.get("deliverables") or "").strip(),
        terms=(bid.get("terms") or "").strip(), lang=lang, own_vat=bid.get("own_vat"),
    )
    import i18n
    note = i18n.t("contact.quote_posted", lang, title=mission.get("title") or "",
                  price=f"{float(price):g}", currency=str(bid.get("currency") or mission.get("currency") or DEFAULT_CURRENCY).upper())
    with db.transaction():
        db.execute(
            "INSERT INTO messages (mission_id, sender_user_id, recipient_user_id, body, read_at, created_at, "
            " attachment_path, attachment_name, attachment_mime, attachment_size) "
            "SELECT ?, sender_user_id, CASE WHEN sender_user_id=? THEN ? ELSE ? END, body, read_at, created_at, "
            " attachment_path, attachment_name, attachment_mime, attachment_size "
            "FROM direct_messages WHERE client_user_id=? AND pilot_user_id=? ORDER BY id",
            (mission_id, client_id, pilot_id, client_id, client_id, pilot_id), commit=False,
        )
        db.execute("DELETE FROM direct_messages WHERE client_user_id=? AND pilot_user_id=?",
                   (client_id, pilot_id), commit=False)
        # Sans passer par send_message : le client recoit deja le courriel
        # « nouveau devis », inutile d'en ajouter un second.
        db.execute(
            "INSERT INTO messages (mission_id, sender_user_id, recipient_user_id, body) VALUES (?, ?, ?, ?)",
            (mission_id, pilot_id, client_id, note), commit=False,
        )
    return mission_id


# ---------------------------------------------------------------------------
# Forfaits pilote (catalogue de packages)
# ---------------------------------------------------------------------------

def list_pilot_packages(pilot_user_id: int, only_active: bool = False) -> list:
    q = ["SELECT * FROM pilot_packages WHERE pilot_user_id=?"]
    args: list = [pilot_user_id]
    if only_active:
        q.append("AND is_active=1")
    q.append("ORDER BY sort_order ASC, id ASC")
    rows = db.fetchall(" ".join(q), args)
    return [dict(r) for r in rows]


def get_pilot_package(package_id: int) -> Optional[dict]:
    row = db.fetchone(
        "SELECT p.*, u.full_name AS pilot_name, u.country AS pilot_country, "
        "       u.city AS pilot_city "
        "FROM pilot_packages p JOIN users u ON u.id=p.pilot_user_id "
        "WHERE p.id=?",
        (package_id,),
    )
    return dict(row) if row else None


def create_pilot_package(pilot_user_id: int, *, title: str, description: str,
                         price: float, currency: str = DEFAULT_CURRENCY,
                         mission_type: Optional[str] = None,
                         duration_hours: Optional[float] = None,
                         deliverables: str = "", capabilities: str = "",
                         is_active: bool = True, extra: Optional[dict] = None) -> int:
    cur = db.execute(
        "INSERT INTO pilot_packages (pilot_user_id, title, description, "
        "  mission_type, price, currency, duration_hours, deliverables, "
        "  capabilities, is_active) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (pilot_user_id, title.strip()[:160], description.strip()[:4000],
         mission_type or None, price, currency, duration_hours,
         deliverables.strip()[:2000], capabilities.strip()[:500],
         1 if is_active else 0),
    )
    add_pilot_specialty(pilot_user_id, mission_type)
    # Niveaux Standard / Premium, délai et retouches (forfaits.py).
    if extra and cur.lastrowid:
        update_pilot_package(cur.lastrowid, pilot_user_id, **extra)
    return cur.lastrowid or 0


def update_pilot_package(package_id: int, pilot_user_id: int, **fields) -> bool:
    pkg = db.fetchone(
        "SELECT id FROM pilot_packages WHERE id=? AND pilot_user_id=?",
        (package_id, pilot_user_id),
    )
    if not pkg:
        return False
    allowed = {"title", "description", "mission_type", "price", "currency",
               "duration_hours", "deliverables", "capabilities", "is_active",
               "sort_order", *forfaits.FIELDS}
    sets, args = [], []
    for k, v in fields.items():
        if k not in allowed:
            continue
        sets.append(f"{k}=?")
        args.append(v)
    if not sets:
        return False
    sets.append("updated_at=datetime('now')")
    args.append(package_id)
    db.execute(f"UPDATE pilot_packages SET {', '.join(sets)} WHERE id=?", args)
    if fields.get("mission_type"):
        add_pilot_specialty(pilot_user_id, fields["mission_type"])
    return True


def delete_pilot_package(package_id: int, pilot_user_id: int) -> bool:
    cur = db.execute(
        "DELETE FROM pilot_packages WHERE id=? AND pilot_user_id=?",
        (package_id, pilot_user_id),
    )
    autotranslate.prune()   # traductions du forfait retire
    return cur.rowcount > 0


def toggle_pilot_package(package_id: int, pilot_user_id: int) -> bool:
    cur = db.execute(
        "UPDATE pilot_packages SET is_active = 1 - is_active, "
        "  updated_at=datetime('now') WHERE id=? AND pilot_user_id=?",
        (package_id, pilot_user_id),
    )
    return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Livrables booking
# ---------------------------------------------------------------------------

_DELIVERABLE_KIND_BY_EXT = {
    "jpg": "image", "jpeg": "image", "png": "image", "webp": "image",
    "heic": "image", "tif": "image", "tiff": "image",
    "raw": "image", "dng": "image", "cr2": "image", "cr3": "image",
    "nef": "image", "arw": "image", "rw2": "image", "orf": "image",
    "mp4": "video", "mov": "video", "mkv": "video", "avi": "video", "m4v": "video",
    "zip": "archive", "7z": "archive", "tar": "archive", "gz": "archive",
    "pdf": "doc", "txt": "doc", "csv": "doc",
    "las": "data", "laz": "data", "obj": "data", "ply": "data",
    "kml": "data", "kmz": "data", "geojson": "data",
}


def deliverable_kind_from_ext(ext: str) -> str:
    return _DELIVERABLE_KIND_BY_EXT.get((ext or "").lower().lstrip("."), "file")


def add_deliverable(*, booking_id: int, uploaded_by_user_id: int,
                    label: str, original_filename: str,
                    stored_filename: str, mime_type: Optional[str],
                    size_bytes: int, kind: str = "file") -> int:
    return add_deliverables(
        booking_id=booking_id, uploaded_by_user_id=uploaded_by_user_id,
        files=[dict(label=label, original_filename=original_filename, stored_filename=stored_filename,
                    mime_type=mime_type, size_bytes=size_bytes, kind=kind)],
    )


def add_deliverables(*, booking_id: int, uploaded_by_user_id: int, files: list,
                     expected_delivery=None) -> int:
    """Un dépôt = une seule version, identifiée par le dernier fichier du lot."""
    if not files or any(f["size_bytes"] <= 0 for f in files):
        return 0
    with db.transaction() as conn:
        # Sérialiser le dépôt avec une validation, une correction ou le versement.
        conn.execute("BEGIN IMMEDIATE")
        booking = conn.execute(
            "SELECT b.*, u.lang AS client_lang FROM bookings b JOIN users u ON u.id=b.client_user_id "
            "WHERE b.id=? AND b.pilot_user_id=? AND b.status IN ('funded','in_progress','completed') "
            "AND b.payment_action IS NULL", (booking_id, uploaded_by_user_id),
        ).fetchone()
        if not booking:
            return 0
        if expected_delivery is not None and expected_delivery != (
                booking["status"], booking["delivery_file_id"], booking["delivered_at"]):
            return 0
        for f in files:
            cur = conn.execute(
                "INSERT INTO booking_deliverables "
                "(booking_id, uploaded_by_user_id, label, original_filename, "
                " stored_filename, mime_type, size_bytes, kind) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (booking_id, uploaded_by_user_id, f["label"].strip()[:200] or None,
                 f["original_filename"][:255], f["stored_filename"][:255],
                 f["mime_type"], f["size_bytes"], f["kind"]),
            )
            version = cur.lastrowid
            conn.execute(
                "INSERT INTO audit_log (user_id, action, target, payload) "
                "VALUES (?, 'upload_deliverable', ?, ?)",
                (uploaded_by_user_id, f"booking:{booking_id}",
                 json.dumps({"filename": f["original_filename"], "size": f["size_bytes"]})),
            )
        if booking["status"] == "completed":
            return version  # Ajout d’archives sans rouvrir la réservation.
        conn.execute(
            "UPDATE bookings SET delivered_at=datetime('now'), delivery_file_id=?, revision_note=NULL "
            "WHERE id=?", (version, booking_id),
        )

    import config
    try:
        key = "bk.delivery_offline" if booking["settled_offline"] else "bk.delivery_notice"
        send_message(mission_id=booking["mission_id"], sender_user_id=uploaded_by_user_id,
                     recipient_user_id=booking["client_user_id"],
                     body=i18n.t(key, booking["client_lang"] or "fr", days=config.AUTO_RELEASE_DAYS))
    except Exception:
        log.exception("Notification de livraison impossible, réservation %s", booking_id)
    return version


def list_deliverables(booking_id: int) -> list:
    rows = db.fetchall(
        "SELECT d.*, u.full_name AS uploader_name "
        "FROM booking_deliverables d "
        "LEFT JOIN users u ON u.id=d.uploaded_by_user_id "
        "WHERE d.booking_id=? ORDER BY d.created_at ASC",
        (booking_id,),
    )
    return [dict(r) for r in rows]


def get_deliverable(deliverable_id: int) -> Optional[dict]:
    row = db.fetchone(
        "SELECT * FROM booking_deliverables WHERE id=?",
        (deliverable_id,),
    )
    return dict(row) if row else None


def delete_deliverable(deliverable_id: int, user_id: int) -> Optional[dict]:
    """Suppression autorisee uniquement par l'uploader (pilote).
    Retourne le dict du livrable supprime pour que la route puisse
    enlever le fichier disque."""
    d = db.fetchone(
        "SELECT * FROM booking_deliverables WHERE id=? AND uploaded_by_user_id=?",
        (deliverable_id, user_id),
    )
    if not d:
        return None
    cur = db.execute(
        "DELETE FROM booking_deliverables WHERE id=? AND EXISTS ("
        "SELECT 1 FROM bookings b WHERE b.id=booking_deliverables.booking_id "
        "AND b.status IN ('funded','in_progress') AND b.payment_action IS NULL "
        "AND b.delivered_at IS NULL AND booking_deliverables.id>COALESCE(b.delivery_file_id,0))",
        (deliverable_id,))
    return dict(d) if cur.rowcount else None


# ---------------------------------------------------------------------------
# Conformite linguistique des contrats (Loi 101 / Loi 96 du Quebec)
# ---------------------------------------------------------------------------

# Villes quebecoises principales (suffit pour le matching grossier ;
# si l'utilisateur saisit une ville hors-liste, on retombe sur la
# detection par region/code).
_QUEBEC_CITIES = {
    "montreal", "montréal", "quebec", "québec", "laval", "gatineau",
    "longueuil", "sherbrooke", "saguenay", "levis", "lévis",
    "trois-rivieres", "trois-rivières", "terrebonne", "brossard",
    "saint-jean-sur-richelieu", "repentigny", "drummondville",
    "saint-jerome", "saint-jérôme", "granby", "blainville",
    "saint-hyacinthe", "shawinigan", "rimouski", "chateauguay",
    "châteauguay", "joliette", "rouyn-noranda", "victoriaville",
    "salaberry-de-valleyfield", "sept-iles", "sept-îles",
    "alma", "boucherville", "saint-eustache", "mascouche",
    "mirabel", "dollard-des-ormeaux", "pointe-claire", "kirkland",
    "westmount", "outremont", "verdun", "lasalle", "anjou",
    "saint-leonard", "saint-léonard", "ahuntsic", "rosemont",
    "plateau-mont-royal", "ville-marie", "cote-saint-luc",
    "côte-saint-luc", "hampstead", "mount royal", "mont-royal",
}

_CANADA_CODES = {"ca", "canada"}
_QC_REGION_CODES = {"qc", "quebec", "québec", "province de quebec",
                    "province de québec"}


def is_party_in_quebec(country: Optional[str], city: Optional[str] = None,
                       region: Optional[str] = None) -> bool:
    """True si la partie reside au Quebec (Charte de la langue francaise).

    Heuristique :
      - region/province en {QC, Quebec, Québec} = oui (le plus fiable)
      - country=Canada + city dans la liste des villes quebecoises = oui
      - autres cas = non
    Ne fait jamais de geoloc IP, on travaille sur ce qui est saisi.
    """
    c = (country or "").strip().lower()
    r = (region or "").strip().lower()
    v = (city or "").strip().lower()
    if r in _QC_REGION_CODES:
        return True
    if c in _CANADA_CODES and v in _QUEBEC_CITIES:
        return True
    return False


def contract_french_only(parties: list) -> bool:
    """True si AU MOINS une partie est au Quebec, donc le contrat
    doit etre en francais (Loi 101 + Loi 96).

    `parties` est une liste de dicts user-like avec country/city/region.
    """
    for p in parties or []:
        if not p:
            continue
        if is_party_in_quebec(p.get("country"), p.get("city"),
                              p.get("region")):
            return True
    return False


# ---------------------------------------------------------------------------
# Avatar pilote
# ---------------------------------------------------------------------------

def set_user_avatar(user_id: int, relative_path: str) -> None:
    """relative_path = chemin relatif au repertoire data/ (ex.
    'uploads/avatar_42.jpg'). Stocke dans users.avatar_path."""
    db.execute(
        "UPDATE users SET avatar_path=? WHERE id=?",
        (relative_path, user_id),
    )


def clear_user_avatar(user_id: int) -> Optional[str]:
    """Vide users.avatar_path et retourne l'ancien chemin (pour
    suppression sur disque)."""
    row = db.fetchone("SELECT avatar_path FROM users WHERE id=?", (user_id,))
    if not row or not row["avatar_path"]:
        return None
    old = row["avatar_path"]
    db.execute("UPDATE users SET avatar_path=NULL WHERE id=?", (user_id,))
    return old


# ---------------------------------------------------------------------------
# Image de couverture (bandeau paysage de la fiche, a cote de la photo)
# ---------------------------------------------------------------------------

def set_user_cover(user_id: int, relative_path: str) -> None:
    """relative_path = 'uploads/cover_u<id>_<ts>.jpg'. Stocke dans users.cover_path."""
    db.execute("UPDATE users SET cover_path=? WHERE id=?", (relative_path, user_id))


def clear_user_cover(user_id: int) -> Optional[str]:
    """Vide users.cover_path et retourne l'ancien chemin (pour suppression
    sur disque)."""
    row = db.fetchone("SELECT cover_path FROM users WHERE id=?", (user_id,))
    if not row or not row["cover_path"]:
        return None
    old = row["cover_path"]
    db.execute("UPDATE users SET cover_path=NULL WHERE id=?", (user_id,))
    return old


# ---------------------------------------------------------------------------
# Partenaires (section publique geree par l'admin)
# ---------------------------------------------------------------------------

PARTNER_KINDS = ("insurance", "training", "shop", "association", "media",
                 "technology", "institution", "other")


def list_partners(active_only: bool = True) -> list:
    q = "SELECT * FROM partners "
    if active_only:
        q += "WHERE is_active=1 "
    q += "ORDER BY sort_order ASC, name COLLATE NOCASE ASC, id ASC"
    return [dict(r) for r in db.fetchall(q)]


def partners_visible() -> bool:
    """La section publique (page, pied de page, accueil, sitemap) n'existe
    qu'a partir du premier partenaire actif : on prepare en coulisses, rien
    ne s'affiche avant."""
    return db.fetchone("SELECT 1 FROM partners WHERE is_active=1 LIMIT 1") is not None


def get_partner(partner_id: int) -> Optional[dict]:
    row = db.fetchone("SELECT * FROM partners WHERE id=?", (partner_id,))
    return dict(row) if row else None


def _partner_fields(data: dict) -> dict:
    kind = (data.get("kind") or "other").strip()
    url = (data.get("url") or "").strip()
    if url and not url.lower().startswith(("http://", "https://")):
        url = "https://" + url
    try:
        order = int(data.get("sort_order") or 0)
    except (TypeError, ValueError):
        order = 0
    return {
        "name": (data.get("name") or "").strip()[:120],
        "kind": kind if kind in PARTNER_KINDS else "other",
        "url": url[:300] or None,
        "blurb": (data.get("blurb") or "").strip()[:240] or None,
        "blurb_en": (data.get("blurb_en") or "").strip()[:240] or None,
        "blurb_es": (data.get("blurb_es") or "").strip()[:240] or None,
        "country": (data.get("country") or "").strip()[:80] or None,
        "city": (data.get("city") or "").strip()[:80] or None,
        "is_active": 1 if data.get("is_active") in (1, "1", True, "on") else 0,
        "sort_order": order,
    }


def create_partner(data: dict) -> Optional[int]:
    f = _partner_fields(data)
    if not f["name"]:
        return None
    cur = db.execute(
        "INSERT INTO partners (name, kind, url, blurb, blurb_en, blurb_es, country, city, "
        "is_active, sort_order) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (f["name"], f["kind"], f["url"], f["blurb"], f["blurb_en"], f["blurb_es"],
         f["country"], f["city"], f["is_active"], f["sort_order"]),
    )
    return cur.lastrowid


def update_partner(partner_id: int, data: dict) -> bool:
    f = _partner_fields(data)
    if not f["name"]:
        return False
    db.execute(
        "UPDATE partners SET name=?, kind=?, url=?, blurb=?, blurb_en=?, blurb_es=?, "
        "country=?, city=?, is_active=?, sort_order=?, updated_at=datetime('now') WHERE id=?",
        (f["name"], f["kind"], f["url"], f["blurb"], f["blurb_en"], f["blurb_es"],
         f["country"], f["city"], f["is_active"], f["sort_order"], partner_id),
    )
    return True


def set_partner_logo(partner_id: int, relative_path: Optional[str]) -> Optional[str]:
    """Pose (ou retire, avec None) le logo ; retourne l'ancien chemin."""
    row = db.fetchone("SELECT logo_path FROM partners WHERE id=?", (partner_id,))
    if not row:
        return None
    db.execute("UPDATE partners SET logo_path=?, updated_at=datetime('now') WHERE id=?",
               (relative_path, partner_id))
    return row["logo_path"]


def delete_partner(partner_id: int) -> Optional[str]:
    """Supprime le partenaire ; retourne le chemin du logo a effacer du disque."""
    row = db.fetchone("SELECT logo_path FROM partners WHERE id=?", (partner_id,))
    if not row:
        return None
    db.execute("DELETE FROM partners WHERE id=?", (partner_id,))
    return row["logo_path"]


def partner_blurb(p: dict, lang: str) -> str:
    """Phrase du partenaire dans la langue de la page : en/es si renseignees,
    sinon le francais (les fiches sont ecrites par l'admin, pas traduites)."""
    if lang == "en" and p.get("blurb_en"):
        return p["blurb_en"]
    if lang == "es" and p.get("blurb_es"):
        return p["blurb_es"]
    return p.get("blurb") or p.get("blurb_en") or ""


# ---------------------------------------------------------------------------
# Portfolio pilote (showreel)
# ---------------------------------------------------------------------------

_PORTFOLIO_VIDEO_EXT = {"mp4", "mov", "webm", "m4v"}


def portfolio_kind_from_ext(ext: str) -> str:
    return "video" if (ext or "").lower().lstrip(".") in _PORTFOLIO_VIDEO_EXT else "image"


def list_portfolio_items(pilot_user_id: int) -> list:
    rows = db.fetchall(
        "SELECT * FROM pilot_portfolio_items WHERE pilot_user_id=? "
        "ORDER BY sort_order ASC, id DESC",
        (pilot_user_id,),
    )
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Mes photos : historique des photos de profil et des couvertures (2026-12-12)
# ---------------------------------------------------------------------------
# Regle de Nicolas : une photo televersee n'est jamais effacee quand on en met
# une autre (photo AubeMail, avatar tout fait, nouvelle photo). Elle reste dans
# « Mes photos » et se remet en un clic ; seule la personne la supprime (bouton
# dedie) ou la suppression du compte (_remove_user_uploads). Au-dela de
# PHOTO_HISTORY_MAX par sorte, les plus anciennes non affichees partent (disque).
PHOTO_KINDS = {"avatar": "avatar_u{}_", "cover": "cover_u{}_"}
PHOTO_HISTORY_MAX = 20
_PHOTO_NAME_RE = re.compile(r"^(avatar|cover)_u(\d+)_(\d+)\.(jpg|jpeg|png|webp)$")


def photo_history(user_id: int, kind: str) -> list:
    """Photos televersees de la personne pour `kind` ('avatar' ou 'cover'),
    chemins 'uploads/...' de la plus recente a la plus ancienne."""
    from config import UPLOAD_DIR
    prefix = PHOTO_KINDS[kind].format(int(user_id))
    try:
        names = [n for n in os.listdir(UPLOAD_DIR)
                 if n.startswith(prefix) and _PHOTO_NAME_RE.match(n)
                 and os.path.isfile(os.path.join(UPLOAD_DIR, n))]
    except OSError:
        return []
    names.sort(key=lambda n: int(_PHOTO_NAME_RE.match(n).group(3)), reverse=True)
    return ["uploads/" + n for n in names]


def own_photo(user_id: int, kind: str, rel: str) -> Optional[str]:
    """`rel` s'il fait bien partie des photos de la personne, sinon None
    (jamais le fichier de quelqu'un d'autre ni un chemin fabrique)."""
    return rel if rel in photo_history(user_id, kind) else None


def _current_photo(user_id: int, kind: str) -> Optional[str]:
    col = "avatar_path" if kind == "avatar" else "cover_path"
    row = db.fetchone(f"SELECT {col} FROM users WHERE id=?", (user_id,))
    return row[col] if row else None


def trim_photo_history(user_id: int, kind: str) -> int:
    """Garde les PHOTO_HISTORY_MAX plus recentes (et toujours celle affichee)."""
    from config import UPLOAD_DIR
    current = _current_photo(user_id, kind)
    removed = 0
    for rel in photo_history(user_id, kind)[PHOTO_HISTORY_MAX:]:
        if rel == current:
            continue
        try:
            os.remove(os.path.join(UPLOAD_DIR, rel[len("uploads/"):]))
            thumbs.remove(rel)
            removed += 1
        except OSError:
            pass
    return removed


def delete_own_photo(user_id: int, kind: str, rel: str) -> bool:
    """Supprime pour de bon une photo de la personne (bouton « Supprimer »).
    Si c'etait la photo affichee, la fiche revient a l'initiale / au paysage."""
    from config import UPLOAD_DIR
    if not own_photo(user_id, kind, rel):
        return False
    if _current_photo(user_id, kind) == rel:
        (clear_user_avatar if kind == "avatar" else clear_user_cover)(user_id)
    try:
        os.remove(os.path.join(UPLOAD_DIR, rel[len("uploads/"):]))
    except OSError:
        return False
    thumbs.remove(rel)
    return True


def portfolio_cover(pilot_user_id: int) -> Optional[str]:
    """Chemin media de la premiere PHOTO du portfolio, ou None.

    Sert d'image d'apercu (og:image) quand le pilote n'a pas d'avatar : une
    vraie image aerienne partagee sur LinkedIn vaut mieux que notre logo. On
    ignore les videos, qu'aucun reseau ne sait afficher en apercu."""
    row = db.fetchone(
        "SELECT stored_filename FROM pilot_portfolio_items "
        "WHERE pilot_user_id=? AND kind='image' AND stored_filename <> '' "
        "ORDER BY sort_order ASC, id DESC LIMIT 1",
        (pilot_user_id,),
    )
    return row["stored_filename"] if row else None


def count_portfolio_items(pilot_user_id: int,
                          kind: Optional[str] = None) -> int:
    """Nombre de pieces du portfolio, filtrable par kind ('video' / 'image')."""
    if kind:
        row = db.fetchone(
            "SELECT COUNT(*) AS n FROM pilot_portfolio_items "
            "WHERE pilot_user_id=? AND kind=?",
            (pilot_user_id, kind),
        )
    else:
        row = db.fetchone(
            "SELECT COUNT(*) AS n FROM pilot_portfolio_items WHERE pilot_user_id=?",
            (pilot_user_id,),
        )
    return int(row["n"]) if row else 0


# Galerie publique /realisations : les pieces de portfolio de tous les pilotes.
# Ce sont les fichiers que chaque fiche publique montre deja ; la galerie les
# rassemble pour qu'un client compare le travail avant de demander un devis.
# Un compte supprime (ou qui n'est plus pilote) n'y figure plus.
_PUBLIC_PORTFOLIO_FROM = (
    "FROM pilot_portfolio_items i "
    "JOIN users u ON u.id = i.pilot_user_id "
    "LEFT JOIN pilot_profiles p ON p.user_id = u.id "
    "WHERE u.role IN ('pilot', 'both') AND u.deleted_at IS NULL "
    "  AND COALESCE(i.stored_filename, '') <> '' "
)


def public_portfolio(kind: str = "", limit: int = 120) -> list:
    """Pieces de portfolio de tous les pilotes, les plus recentes d'abord.
    `kind` : 'image', 'video' ou '' (tout)."""
    sql = (
        "SELECT i.id, i.title, i.kind, i.stored_filename, i.mime_type, i.album_id, i.sort_order, i.created_at, "
        "       u.id AS pilot_id, u.full_name, u.avatar_path, u.city, u.lang AS src_lang, "
        "       COALESCE(p.kind, 'pro') AS pilot_kind, p.business_name "
        + _PUBLIC_PORTFOLIO_FROM
    )
    args: list = []
    if kind in ("image", "video"):
        sql += "AND i.kind = ? "
        args.append(kind)
    sql += "ORDER BY i.created_at DESC, i.id DESC LIMIT ?"
    args.append(max(1, int(limit)))
    out = []
    for r in db.fetchall(sql, args):
        d = dict(r)
        d["pilot_name"] = public_name({"full_name": d["full_name"], "kind": d["pilot_kind"],
                                       "business_name": d["business_name"]})
        out.append(d)
    return out


def public_portfolio_counts() -> dict:
    """Effectifs de la galerie pour ses onglets : {'all', 'image', 'video'}."""
    rows = db.fetchall("SELECT i.kind, COUNT(*) AS n " + _PUBLIC_PORTFOLIO_FROM + "GROUP BY i.kind")
    counts = {"image": 0, "video": 0}
    for r in rows:
        if r["kind"] in counts:
            counts[r["kind"]] = int(r["n"])
    counts["all"] = counts["image"] + counts["video"]
    return counts


def get_portfolio_item(item_id: int) -> Optional[dict]:
    row = db.fetchone(
        "SELECT * FROM pilot_portfolio_items WHERE id=?", (item_id,),
    )
    return dict(row) if row else None


def get_message(kind: str, msg_id: int) -> Optional[dict]:
    """Message de mission ('m') ou de premier contact ('d')."""
    table = {"m": "messages", "d": "direct_messages"}.get(kind)
    if not table:
        return None
    row = db.fetchone(f"SELECT * FROM {table} WHERE id=?", (msg_id,))
    return dict(row) if row else None


def get_user(user_id) -> Optional[dict]:
    """Compte par identifiant (None si absent ou supprime)."""
    if not user_id:
        return None
    row = db.fetchone("SELECT * FROM users WHERE id=? AND deleted_at IS NULL", (user_id,))
    return dict(row) if row else None


# Piece « a la une » : toujours premiere, meme quand on en ajoute d'autres.
PORTFOLIO_FEATURED = -1000000


def move_portfolio_item(item_id: int, pilot_user_id: int, direction: str) -> bool:
    """Change la place d'une piece : 'haut', 'bas' ou 'une' (premiere place).
    Renumerote tout le portfolio du pilote (0, 1, 2...) dans l'ordre affiche."""
    items = list_portfolio_items(pilot_user_id)
    ids = [it["id"] for it in items]
    if item_id not in ids:
        return False
    featured = items[0]["id"] if items[0]["sort_order"] <= PORTFOLIO_FEATURED else None
    i = ids.index(item_id)
    if direction == "une":
        ids.insert(0, ids.pop(i))
        featured = item_id
    elif direction == "haut" and i > 0:
        ids[i - 1], ids[i] = ids[i], ids[i - 1]
    elif direction == "bas" and i < len(ids) - 1:
        ids[i + 1], ids[i] = ids[i], ids[i + 1]
    if featured is not None and ids[0] != featured:
        featured = None   # la piece a la une a ete deplacee : plus a la une
    for pos, iid in enumerate(ids):
        db.execute("UPDATE pilot_portfolio_items SET sort_order=? WHERE id=? AND pilot_user_id=?",
                   (PORTFOLIO_FEATURED if iid == featured else pos, iid, pilot_user_id))
    return True


def add_portfolio_item(*, pilot_user_id: int, title: str, description: str,
                       kind: str, original_filename: str,
                       stored_filename: str, mime_type: Optional[str],
                       size_bytes: int,
                       thumb_filename: Optional[str] = None,
                       album_id: Optional[int] = None) -> int:
    cur = db.execute(
        "INSERT INTO pilot_portfolio_items "
        "(pilot_user_id, title, description, kind, original_filename, "
        " stored_filename, mime_type, size_bytes, thumb_filename, album_id, sort_order) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
        " (SELECT COALESCE(MIN(sort_order), 0) - 1 FROM pilot_portfolio_items "
        "  WHERE pilot_user_id=? AND sort_order > -1000000))",
        (pilot_user_id, title.strip()[:200] or None,
         description.strip()[:2000] or None,
         kind, original_filename[:255], stored_filename[:255],
         mime_type, int(size_bytes), thumb_filename, album_id, pilot_user_id),
    )
    return cur.lastrowid or 0


def update_portfolio_item(item_id: int, pilot_user_id: int,
                          title: str, description: str) -> bool:
    cur = db.execute(
        "UPDATE pilot_portfolio_items SET title=?, description=? "
        "WHERE id=? AND pilot_user_id=?",
        (title.strip()[:200] or None, description.strip()[:2000] or None,
         item_id, pilot_user_id),
    )
    autotranslate.prune()
    return cur.rowcount > 0


def delete_portfolio_item(item_id: int, pilot_user_id: int) -> Optional[dict]:
    item = db.fetchone(
        "SELECT * FROM pilot_portfolio_items WHERE id=? AND pilot_user_id=?",
        (item_id, pilot_user_id),
    )
    if not item:
        return None
    db.execute("DELETE FROM pilot_portfolio_items WHERE id=?", (item_id,))
    autotranslate.prune()
    return dict(item)


def mark_deliverable_pushed(deliverable_id: int, service: str,
                            url: Optional[str]) -> None:
    if service == "aubedrive":
        db.execute(
            "UPDATE booking_deliverables SET aubedrive_url=?, "
            "  aubedrive_sent_at=datetime('now') WHERE id=?",
            (url, deliverable_id),
        )
    elif service == "aubephotos":
        db.execute(
            "UPDATE booking_deliverables SET aubephotos_url=?, "
            "  aubephotos_sent_at=datetime('now') WHERE id=?",
            (url, deliverable_id),
        )


# ---------------------------------------------------------------------------
# Stats / homepage
# ---------------------------------------------------------------------------

def public_stats() -> dict:
    pilots = db.fetchone(
        "SELECT COUNT(*) AS n FROM users WHERE role IN ('pilot', 'both') AND deleted_at IS NULL"
    )["n"]
    missions = db.fetchone("SELECT COUNT(*) AS n FROM missions WHERE status='open' AND is_private=0")["n"]
    countries = db.fetchone(
        "SELECT COUNT(DISTINCT country) AS n FROM users "
        "WHERE country IS NOT NULL AND country<>'' AND deleted_at IS NULL"
    )["n"]
    completed = db.fetchone(
        "SELECT COUNT(*) AS n FROM bookings WHERE status='completed'"
    )["n"]
    return {
        "pilots": pilots,
        "open_missions": missions,
        "countries": countries,
        "completed_bookings": completed,
    }


def featured_pilots(limit: int = 6) -> list:
    """Pilotes vedettes, avec rating folde dans la requete principale (1 query)."""
    rows = db.fetchall(
        "SELECT u.id, p.pilot_no, u.full_name, u.country, u.city, u.is_verified, u.avatar_path, "
        "       u.cover_path, p.headline, p.hourly_rate, p.currency AS p_currency, "
        "       COALESCE(p.kind, 'pro') AS kind, p.business_name, p.travel_radius_km, "
        f"       {_SPECIALTY_CODES_SQL} AS specialty_codes, "
        "       COALESCE(r.avg_rating, 0.0) AS rating_avg, "
        "       COALESCE(r.review_count, 0) AS rating_count "
        "FROM users u JOIN pilot_profiles p ON p.user_id=u.id "
        "LEFT JOIN ("
        "  SELECT target_user_id, AVG(rating) AS avg_rating, COUNT(*) AS review_count "
        "  FROM reviews GROUP BY target_user_id"
        ") r ON r.target_user_id = u.id "
        "WHERE u.role IN ('pilot','both') AND p.is_available=1 AND u.deleted_at IS NULL "
        # Les fiches les plus completes d'abord (avis, verification, photos, phrase
        # d'accroche), puis les plus recentes : les nouveaux inscrits remontent
        # au lieu de rester sous les 12 premiers numeros.
        "ORDER BY COALESCE(r.review_count, 0) DESC, u.is_verified DESC, "
        # Seules les vraies photos comptent (pas les images toutes faites de presets.py).
        "  (u.cover_path LIKE 'uploads/%') "
        "  + (u.avatar_path LIKE 'uploads/%') "
        "  + (p.headline IS NOT NULL AND p.headline<>'') DESC, "
        "  u.id DESC LIMIT ?",
        (limit,),
    )
    out = []
    for r in rows:
        d = dict(r)
        d["rating"] = {
            "avg": round(float(d.pop("rating_avg") or 0.0), 2),
            "count": int(d.pop("rating_count") or 0),
        }
        d["specialties"] = _specialty_list(d.pop("specialty_codes", None))
        out.append(d)
    return out


def latest_missions(limit: int = 8) -> list:
    return [
        dict(r) for r in db.fetchall(
            "SELECT id, title, mission_type, country, city, budget_min, budget_max, "
            "       currency, is_urgent, created_at, client_user_id, is_private "
            "FROM missions WHERE status='open' AND is_private=0 ORDER BY created_at DESC LIMIT ?",
            (limit,),
        )
    ]


def country_breakdown(limit: int = 12) -> list:
    """Compte par pays : nb pilotes + nb missions ouvertes. Trie par activité totale."""
    pilots_by = {
        r["country"]: r["n"]
        for r in db.fetchall(
            "SELECT country, COUNT(*) AS n FROM users "
            "WHERE country IS NOT NULL AND country<>'' "
            "AND role IN ('pilot','both') "
            "GROUP BY country"
        )
    }
    missions_by = {
        r["country"]: r["n"]
        for r in db.fetchall(
            "SELECT country, COUNT(*) AS n FROM missions "
            "WHERE country IS NOT NULL AND country<>'' "
            "AND status='open' AND is_private=0 "
            "GROUP BY country"
        )
    }
    countries = set(pilots_by) | set(missions_by)
    rows = [
        {
            "country": c,
            "pilots": pilots_by.get(c, 0),
            "missions": missions_by.get(c, 0),
            "total": pilots_by.get(c, 0) + missions_by.get(c, 0),
        }
        for c in countries
    ]
    rows.sort(key=lambda r: (-r["total"], -r["pilots"], r["country"]))
    return rows[:limit]


def near_geo(lat: float, lng: float, radius_km: int = 100, limit: int = 10) -> dict:
    """Recherche combinée pilotes + missions dans un rayon."""
    pilots = search_pilots(
        lat=lat, lng=lng, radius_km=radius_km, only_available=True,
        strict_radius=True, limit=limit,
    )
    missions = search_missions(
        lat=lat, lng=lng, radius_km=radius_km, status="open",
        strict_radius=True, limit=limit,
    )
    return {"pilots": pilots[:limit], "missions": missions[:limit]}


def _fuzz_coord(value: Optional[float], decimals: int) -> Optional[float]:
    """Arrondit une coordonnee a une grille.

    Pilotes : decimals=3 -> ~100 m (depuis le 2026-09-20 ; le flou de ~11 km
    d'avant posait le marqueur a plusieurs km du pilote, decision user : une
    bonne localisation). Le pilote choisit lui-meme sa position (ville ou GPS)
    et l'arrondi evite juste de publier la porte exacte.
    Missions : decimals=2 -> ~1 km, l'adresse du chantier reste privee.
    """
    if value is None:
        return None
    return round(float(value), decimals)


def map_markers(*, country: str = "", mission_type: str = "", kind: str = "",
                city: str = "", only_urgent: bool = False, lat=None, lng=None,
                radius_km: int = DEFAULT_SEARCH_RADIUS_KM, strict_radius: bool = False,
                pilot_filters=None, limit: int = 500) -> dict:
    """Même zone et mêmes filtres que les listes, positions publiques arrondies."""
    common = dict(country=country, city=city, mission_type=mission_type, lat=lat, lng=lng,
                  radius_km=radius_km, strict_radius=strict_radius, limit=limit)
    pilots = search_pilots(**common, kind=kind, **(pilot_filters or {}))
    missions = search_missions(**common, status="open", only_urgent=only_urgent)
    p_out = []
    for p in pilots:
        if p.get("lat") is None or p.get("lng") is None:
            continue
        p_out.append({
            "id": p["id"],
            "lat": _fuzz_coord(p["lat"], 3),
            "lng": _fuzz_coord(p["lng"], 3),
            "country": p.get("country"),
            "rating": p.get("rating", {}),
            "verified": bool(p.get("is_verified")),
            "headline": (p.get("headline") or "")[:90],
            "kind": p.get("kind") or "pro",
            # Une ecole est une organisation : son nom n'est pas une donnee
            # personnelle, on l'affiche tel quel sur la carte.
            "name": public_name(p),
            "no": p.get("pilot_no"),
            "city": p.get("city") or "",
            # Tarif horaire affiche, ou rien (« sur devis » se lit sur la fiche).
            "rate": (f"{int(p['hourly_rate'])} {p.get('p_currency') or ''}/h".strip()
                     if p.get("hourly_rate") else ""),
            # Photo publique, en miniature WebP (thumbs.py) : la bulle l'affiche en 46 px.
            "avatar": (thumbs.url(p["avatar_path"], 160)
                       if (p.get("avatar_path") or "").startswith(("uploads/", "preset/")) else None),
            # Image de couverture (bandeau paysage de 84 px de haut dans la bulle).
            "cover": (thumbs.url(p["cover_path"], 640)
                      if (p.get("cover_path") or "").startswith(("uploads/", "preset/")) else None),
        })
    m_out = []
    for m in missions:
        if m.get("lat") is None or m.get("lng") is None:
            continue
        m_out.append({
            "id": m["id"],
            "lat": _fuzz_coord(m["lat"], 2),
            "lng": _fuzz_coord(m["lng"], 2),
            "title": (m.get("title") or "")[:90],
            "city": m.get("city"),
            "country": m.get("country"),
            "mission_type": m.get("mission_type"),
            "is_urgent": bool(m.get("is_urgent")),
            "budget_min": m.get("budget_min"),
            "budget_max": m.get("budget_max"),
            "currency": m.get("currency"),
        })
    return {"pilots": p_out, "missions": m_out}


# Validation des statuts pour les vues
ALL_MISSION_STATUS = MISSION_STATUS
ALL_BID_STATUS = BID_STATUS
ALL_BOOKING_STATUS = BOOKING_STATUS


# ===========================================================================
# Stripe / Paiement / Escrow
# ===========================================================================

_BANNED_RX = [re.compile(p, re.IGNORECASE) for p in MESSAGE_BANNED_PATTERNS]


# ---------------------------------------------------------------------------
# Blocages et signalements (exigence Google Play pour le contenu utilisateur :
# pouvoir bloquer une personne et signaler un contenu depuis l'appli).
# ---------------------------------------------------------------------------

REPORT_REASONS = ("spam", "scam", "harassment", "inappropriate", "fake", "other")
REPORT_TARGETS = ("user", "mission", "thread", "job", "post", "comment", "project")   # job : offre d'emploi déposée (job_posts.py)


def block_user(blocker_id: int, blocked_id: int) -> bool:
    """Bloque `blocked_id` pour `blocker_id`. False si identique ou inconnu."""
    if not blocked_id or blocker_id == blocked_id:
        return False
    if not db.fetchone("SELECT 1 FROM users WHERE id=? AND deleted_at IS NULL", (blocked_id,)):
        return False
    db.execute(
        "INSERT OR IGNORE INTO user_blocks (blocker_user_id, blocked_user_id) VALUES (?, ?)",
        (blocker_id, blocked_id),
    )
    return True


def unblock_user(blocker_id: int, blocked_id: int) -> None:
    db.execute("DELETE FROM user_blocks WHERE blocker_user_id=? AND blocked_user_id=?",
               (blocker_id, blocked_id))


def has_blocked(blocker_id: int, blocked_id: int) -> bool:
    """`blocker_id` a-t-il bloque `blocked_id` (dans ce sens seulement) ?"""
    if not blocker_id or not blocked_id:
        return False
    return bool(db.fetchone(
        "SELECT 1 FROM user_blocks WHERE blocker_user_id=? AND blocked_user_id=?",
        (blocker_id, blocked_id),
    ))


def is_blocked_between(a: int, b: int) -> bool:
    """Vrai si l'un des deux a bloque l'autre : plus de messages ni de devis."""
    return bool(db.fetchone(
        "SELECT 1 FROM user_blocks WHERE (blocker_user_id=? AND blocked_user_id=?) "
        "OR (blocker_user_id=? AND blocked_user_id=?)",
        (a, b, b, a),
    ))


def list_blocked_users(blocker_id: int) -> list:
    rows = db.fetchall(
        "SELECT u.id, u.full_name, u.username, u.role, b.created_at "
        "FROM user_blocks b JOIN users u ON u.id = b.blocked_user_id "
        "WHERE b.blocker_user_id=? ORDER BY b.created_at DESC",
        (blocker_id,),
    )
    return [dict(r) for r in rows]


def create_report(*, reporter_id: int, target_type: str, target_id: int,
                  target_user_id: Optional[int], reason: str, details: str = "") -> Optional[int]:
    """Enregistre un signalement. None si le meme auteur a deja signale la
    meme cible depuis 24 h (on evite les doublons, pas les recidives)."""
    if target_type not in REPORT_TARGETS or reason not in REPORT_REASONS:
        return None
    dup = db.fetchone(
        "SELECT id FROM reports WHERE reporter_user_id=? AND target_type=? AND target_id=? "
        "AND created_at > datetime('now', '-1 day')",
        (reporter_id, target_type, target_id),
    )
    if dup:
        return None
    cur = db.execute(
        "INSERT INTO reports (reporter_user_id, target_type, target_id, target_user_id, reason, details) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (reporter_id, target_type, target_id, target_user_id, reason, (details or "").strip()[:2000] or None),
    )
    return cur.lastrowid


def list_reports(status: str = "open", limit: int = 200) -> list:
    rows = db.fetchall(
        "SELECT r.*, rep.username AS reporter_username, rep.full_name AS reporter_name, "
        "tgt.username AS target_username, tgt.full_name AS target_name "
        "FROM reports r JOIN users rep ON rep.id = r.reporter_user_id "
        "LEFT JOIN users tgt ON tgt.id = r.target_user_id "
        "WHERE r.status=? ORDER BY r.created_at DESC LIMIT ?",
        (status, limit),
    )
    return [dict(r) for r in rows]


def count_reports_open() -> int:
    row = db.fetchone("SELECT COUNT(*) AS n FROM reports WHERE status='open'")
    return int(row["n"]) if row else 0


def set_report_status(report_id: int, status: str) -> None:
    if status not in ("open", "handled", "dismissed"):
        return
    db.execute(
        "UPDATE reports SET status=?, handled_at=CASE WHEN ?='open' THEN NULL ELSE datetime('now') END WHERE id=?",
        (status, status, report_id),
    )


def message_passes_filter(body: str, booking_funded: bool) -> tuple:
    """Si la mission n'est pas encore fundee, on bloque les coordonnees externes.

    Retourne (ok: bool, reason: str|None).
    """
    if booking_funded:
        return (True, None)
    for rx in _BANNED_RX:
        if rx.search(body or ""):
            return (False, "Coordonnees externes interdites avant paiement de la mission.")
    return (True, None)


def set_pilot_stripe_account(user_id: int, account_id: str,
                             charges_enabled: bool = False,
                             payouts_enabled: bool = False):
    db.execute(
        "UPDATE pilot_profiles SET stripe_account_id=?, "
        "stripe_charges_enabled=?, stripe_payouts_enabled=? WHERE user_id=?",
        (account_id, 1 if charges_enabled else 0,
         1 if payouts_enabled else 0, user_id),
    )


def update_pilot_stripe_status(user_id: int, charges_enabled: bool,
                               payouts_enabled: bool):
    db.execute(
        "UPDATE pilot_profiles SET stripe_charges_enabled=?, "
        "stripe_payouts_enabled=? WHERE user_id=?",
        (1 if charges_enabled else 0, 1 if payouts_enabled else 0, user_id),
    )


def sync_pilot_stripe_status(user_id: int) -> Optional[dict]:
    """Relit chez Stripe l'etat du compte connecte d'un pilote et le recopie
    en base. Complement du webhook Connect (account.updated) : utile quand
    ce webhook n'est pas encore branche, ou pour rattraper un evenement
    manque. Retourne le statut, None sans compte ou sans Stripe."""
    acc = get_pilot_stripe_account(user_id)
    if not acc:
        return None
    import payments
    if not payments.is_available():
        return None
    st = payments.get_pilot_status(acc)
    update_pilot_stripe_status(user_id, st["charges_enabled"], st["payouts_enabled"])
    return st


def sync_pending_pilot_stripe_status() -> int:
    """Cron : resynchronise les pilotes dont le compte n'est pas encore
    entierement actif (virements en attente de verification chez Stripe).
    Retourne le nombre de comptes passes a « virements actifs »."""
    rows = db.fetchall(
        "SELECT user_id FROM pilot_profiles WHERE stripe_account_id IS NOT NULL "
        "AND stripe_account_id != '' AND stripe_account_id NOT LIKE 'acct_fake_%' "
        "AND NOT (stripe_charges_enabled=1 AND stripe_payouts_enabled=1)"
    )
    changed = 0
    for r in rows:
        st = sync_pilot_stripe_status(r["user_id"])
        if st and st["payouts_enabled"]:
            changed += 1
    return changed


def get_pilot_stripe_account(user_id: int) -> Optional[str]:
    row = db.fetchone(
        "SELECT stripe_account_id FROM pilot_profiles WHERE user_id=?",
        (user_id,),
    )
    return row["stripe_account_id"] if row else None


def pilot_payment_state(profile: Optional[dict]) -> str:
    """Ou en est un pilote avec son compte de paiement Stripe (profil de
    get_pilot_profile) :
    - "na"      rien a verifier : Connect ferme, ou pays que Stripe ne
                dessert pas (le pilote propose des devis, le client ne peut
                pas encore le payer en ligne, cf. CGU) ;
    - "none"    pas encore de compte ;
    - "pending" compte cree, mais Stripe attend encore des informations
                (piece d'identite, selfie, adresse...) et n'envoie rien vers
                sa banque : cas du 2026-10-16, transfert recu mais bloque ;
    - "ok"      versements actifs.
    Le pilote doit recevoir des transferts et pouvoir les verser à sa banque."""
    import config
    if not config.STRIPE_CONNECT_ENABLED or not profile:
        return "na"
    import payments
    if not payments.country_is_payable(profile.get("country") or ""):
        return "na"
    if not profile.get("stripe_account_id"):
        return "none"
    return "ok" if profile.get("stripe_payouts_enabled") else "pending"


def require_pilot_payment_ready(pilot_user_id: int, lang: str = "fr"):
    """Verrou avant tout devis : un pilote dont Stripe ne peut pas encore
    verser l'argent a sa banque ne s'engage sur aucune mission ; aucun devis
    non plus quand les paiements sont en pause (config.PAYMENTS_PAUSED).
    ValueError (message pret a afficher) sinon."""
    import config
    if config.PAYMENTS_PAUSED:
        raise ValueError(i18n.t("pay.paused_p", lang))
    profile = get_pilot_profile(pilot_user_id)
    # Pays ou Stripe ne verse pas depuis le Canada (2026-11-19) : pas de devis,
    # donc pas de reservation impayable ; le pilote echange avec le client par
    # la messagerie de la plateforme.
    if config.STRIPE_CONNECT_ENABLED and profile is not None:
        import payments
        if not payments.country_is_payable(profile.get("country") or ""):
            raise ValueError(i18n.t("nav.payouts_country", lang))
    state = pilot_payment_state(profile)
    if state in ("none", "pending"):
        raise ValueError(i18n.t(f"pay.bid_locked_{state}", lang))


def start_checkout(booking_id, account_id, **fields):
    """Un seul Checkout par réservation, sérialisé avec les annulations."""
    import payments
    if not _claim_payment_action(booking_id, "checkout", ("pending_payment",)):
        raise payments.PaymentUnavailableError("Paiement en cours.")
    try:
        booking = get_booking(booking_id)
        if not account_id or (booking.get("stripe_pilot_account") or account_id) != account_id:
            raise payments.PaymentUnavailableError("Compte pilote modifié.")
        if booking["currency"].upper() in ("XOF", "TND"):
            raise payments.PaymentUnavailableError("Devise sans prise en charge des centimes.")
        session_id, url = payments.create_checkout_session(
            booking_id=booking_id, amount=booking["agreed_price"], currency=booking["currency"],
            previous_session=booking.get("stripe_session_id"), **fields)
        attach_payment_session(booking_id, session_id, account_id)
        return url
    finally:
        _clear_payment_action(booking_id, "checkout")


def attach_payment_session(booking_id: int, session_id: str, account_id=None):
    db.execute(
        "UPDATE bookings SET stripe_session_id=?, stripe_pilot_account=? "
        "WHERE id=? AND status='pending_payment'",
        (session_id, account_id, booking_id),
    )


def mark_booking_funded(booking_id: int, payment_intent_id: Optional[str] = None) -> bool:
    """Le client a paye. Booking en escrow (`funded`).

    Idempotent : ne s'applique qu'une fois, depuis 'pending_payment'. Renvoie
    True si la transition a eu lieu, False si deja traite (rejeu de webhook
    Stripe ou double-clic). Bloque ainsi une double-capture / double-notif.
    """
    cur = db.execute(
        "UPDATE bookings SET status='funded', paid_at=datetime('now'), "
        "stripe_payment_intent_id=COALESCE(?, stripe_payment_intent_id) "
        "WHERE id=? AND status='pending_payment' AND payment_action IS NULL",
        (payment_intent_id, booking_id),
    )
    if cur.rowcount == 0:
        return False
    # Notifie le pilote que la mission est financée (une seule fois)
    booking = get_booking(booking_id)
    if booking:
        try:
            import mailer
            pilot = db.fetchone("SELECT id, email, full_name FROM users WHERE id=?",
                                (booking["pilot_user_id"],))
            client = db.fetchone("SELECT id, full_name FROM users WHERE id=?",
                                 (booking["client_user_id"],))
            if pilot and client:
                mailer.send(
                    to=pilot["email"],
                    subject="Mission financée — vous pouvez décoller",
                    template="booking_funded",
                    context={"pilot": dict(pilot), "client": dict(client),
                             "booking": booking},
                )
        except Exception:
            pass
    return True


def mark_booking_settled_offline(booking_id: int, by_user: int) -> bool:
    """Le CLIENT declare avoir regle le pilote en direct.

    Tant que Stripe Connect n'est pas ouvert, une reservation acceptee reste
    bloquee en 'pending_payment' pour toujours : pas de sequestre possible,
    donc pas de mission terminee, pas d'avis. Cette porte de sortie la fait
    avancer, en assumant ce qu'elle coute : **aucune commission** pour la
    plateforme, **aucune protection** pour le client. Rien ne transite par
    Stripe, donc `stripe_payment_intent_id` reste vide et les chemins
    d'annulation et de remboursement n'y toucheront pas.

    Idempotent : ne s'applique que depuis 'pending_payment'.
    """
    booking = get_booking(booking_id)
    if not booking or booking["client_user_id"] != by_user:
        return False
    cur = db.execute(
        "UPDATE bookings SET status='funded', settled_offline=1, "
        "settled_offline_at=datetime('now'), paid_at=datetime('now'), "
        "platform_fee=0, platform_fee_pct=0, fee_taxes=NULL "
        "WHERE id=? AND status='pending_payment' AND payment_action IS NULL",
        (booking_id,),
    )
    if cur.rowcount == 0:
        return False
    db.execute(
        "INSERT INTO audit_log (user_id, action, target, payload) "
        "VALUES (?, 'booking_settled_offline', ?, ?)",
        (by_user, f"booking:{booking_id}",
         json.dumps({"amount": booking.get("agreed_price"),
                     "currency": booking.get("currency")})),
    )
    try:
        import mailer
        pilot = db.fetchone("SELECT id, email, full_name FROM users WHERE id=?",
                            (booking["pilot_user_id"],))
        if pilot and pilot["email"]:
            mailer.send_booking_settled_offline(pilot=dict(pilot),
                                                booking=get_booking(booking_id))
    except Exception as exc:
        log.warning("email settled_offline booking=%s : %s", booking_id, exc)
    return True


def confirm_completion(booking_id: int, by_user: int, *, version=None, auto_days=None) -> bool:
    """Le client confirme la livraison. Declenche le Transfer Stripe au pilote."""
    booking = get_booking(booking_id)
    if not booking or booking["client_user_id"] != by_user:
        return False
    if booking["status"] not in ("funded", "in_progress"):
        return False
    action = "complete"
    # Clic du client, tâche quotidienne ou décision administrative.
    condition, args = "", ()
    if auto_days is not None:
        condition, args = " AND " + _REVIEW_DUE, (f"-{int(auto_days)} days",)
    elif version is not None:
        condition, args = " AND delivered_at IS NOT NULL AND delivery_file_id=?", (version,)
    cur = db.execute(
        "UPDATE bookings SET payment_action='complete', payment_action_started_at=datetime('now') "
        "WHERE id=? AND status IN ('funded','in_progress') AND payment_action IS NULL "
        "AND stripe_transfer_id IS NULL" + condition, (booking_id, *args))
    if not cur.rowcount:
        return False

    # Regle en direct : il n'y a aucun fonds a transferer, la mission se
    # termine simplement. Sans cette branche, l'absence de compte Connect
    # bloquerait la reservation a jamais (et le cron d'auto-liberation
    # tournerait dans le vide).
    if booking.get("settled_offline"):
        with db.transaction():
            cur = db.execute(
                "UPDATE bookings SET status='completed', completed_at=datetime('now'), "
                "payment_action=NULL, payment_action_started_at=NULL "
                "WHERE id=? AND status IN ('funded', 'in_progress') AND payment_action=?",
                (booking_id, action), commit=False,
            )
            if cur.rowcount == 0:
                raise ValueError("reservation modifiee pendant la cloture")
            update_mission_status(booking["mission_id"], "done", commit=False)
        return True

    # Ne jamais rediriger un paiement déjà encaissé vers un autre compte.
    pilot_acc = booking.get("stripe_pilot_account") or get_pilot_stripe_account(booking["pilot_user_id"])
    if not pilot_acc or not booking.get("stripe_payment_intent_id"):
        _clear_payment_action(booking_id, action)
        return False

    pilot_amount = pilot_net(booking)
    import payments
    transfer_id = payments.release_to_pilot(
        booking_id=booking["id"],
        pilot_amount=pilot_amount,
        currency=booking["currency"],
        pilot_account_id=pilot_acc,
        source_payment_intent=booking.get("stripe_payment_intent_id"),
        commission=booking["platform_fee"], record_commission=record_commission,
    )
    # MONEY-SAFE : si le Transfer Stripe echoue (transfer_id None), on NE
    # marque PAS le booking 'completed'. Il reste 'funded'/'in_progress' et
    # sera rejoue (auto-release J+7 via stale_funded_bookings, ou nouvelle
    # validation). Sinon les fonds quitteraient l'escrow sans jamais atteindre
    # le pilote -> perte seche, pilote jamais paye.
    if not transfer_id:
        log.error(
            "release_to_pilot a echoue pour booking=%s : laisse '%s' pour rejeu",
            booking_id, booking["status"],
        )
        _clear_payment_action(booking_id, action)
        return False

    with db.transaction():
        cur = db.execute(
            "UPDATE bookings SET status='completed', completed_at=datetime('now'), "
            "released_at=datetime('now'), stripe_transfer_id=?, "
            "payment_action=NULL, payment_action_started_at=NULL "
            "WHERE id=? AND status IN ('funded', 'in_progress') AND payment_action=?",
            (transfer_id, booking_id, action), commit=False,
        )
        if cur.rowcount == 0:
            raise ValueError("reservation modifiee pendant le versement")
        update_mission_status(booking["mission_id"], "done", commit=False)

    # Email "vous avez ete paye" au pilote
    try:
        import mailer
        pilot = db.fetchone("SELECT id, email, full_name FROM users WHERE id=?",
                            (booking["pilot_user_id"],))
        client = db.fetchone("SELECT id, full_name FROM users WHERE id=?",
                             (booking["client_user_id"],))
        if pilot and client:
            mailer.send(
                to=pilot["email"],
                subject="Paiement libéré — votre mission est terminée",
                template="payout_done",
                context={"pilot": dict(pilot), "client": dict(client),
                         "booking": booking,
                         "amount_pilot": pilot_amount,
                         "amount_total": booking_total(booking),
                         "fee": booking["platform_fee"]},
            )
    except Exception as exc:
        log.warning("email hook failed: %s", exc)
    return True


def open_dispute(booking_id: int, by_user: int, reason: str = "") -> bool:
    booking = get_booking(booking_id)
    if not booking or by_user not in (booking["client_user_id"], booking["pilot_user_id"]):
        return False
    if booking["status"] not in ("funded", "in_progress"):
        return False
    cur = db.execute(
        "UPDATE bookings SET status='disputed', dispute_reason=? "
        "WHERE id=? AND status IN ('funded','in_progress') AND payment_action IS NULL",
        ((reason or "")[:1000], booking_id),
    )
    if cur.rowcount == 0:
        return False
    db.execute(
        "INSERT INTO audit_log (user_id, action, target, payload) "
        "VALUES (?, 'dispute_open', ?, ?)",
        (by_user, f"booking:{booking_id}",
         json.dumps({"reason": (reason or "")[:200]})),
    )
    return True


def resolve_dispute_for_pilot(booking_id: int, admin_user: int) -> bool:
    """Litige tranche en faveur du pilote : la reservation repasse en
    `funded` puis suit exactement le chemin de la validation client
    (confirm_completion : Transfer d'abord, cloture ensuite). Si le virement
    echoue, elle reste `funded` (plus en litige) et sera rejouee par
    l'auto-liberation."""
    booking = get_booking(booking_id)
    if not booking or booking["status"] != "disputed":
        return False
    cur = db.execute(
        "UPDATE bookings SET status='funded' WHERE id=? AND status='disputed' AND payment_action IS NULL",
        (booking_id,),
    )
    if cur.rowcount == 0:
        return False
    db.execute(
        "INSERT INTO audit_log (user_id, action, target, payload) VALUES (?, 'dispute_resolved_pilot', ?, ?)",
        (admin_user, f"booking:{booking_id}", json.dumps({"reason": booking.get("dispute_reason") or ""})),
    )
    return confirm_completion(booking_id, booking["client_user_id"])


def refund_booking(booking_id: int, amount: Optional[float] = None,
                   admin_user: Optional[int] = None) -> bool:
    """Remboursement integral admin, serialise et fail-closed.

    Les remboursements partiels sont refuses tant qu'un ledger de montants
    rembourses n'est pas disponible : marquer alors tout le booking `refunded`
    produirait un etat financier faux.
    """
    if amount is not None:
        return False
    booking = get_booking(booking_id)
    if not booking or booking["status"] not in ("funded", "disputed", "in_progress"):
        return False
    if not booking.get("stripe_payment_intent_id"):
        return False
    action = "refund"
    if not _claim_payment_action(booking_id, action, ("funded", "disputed", "in_progress")):
        return False
    import payments
    ok = payments.refund_payment(
        booking["stripe_payment_intent_id"],
        amount=amount,
        currency=booking["currency"],
        reason=f"booking:{booking_id}:admin:{admin_user}",
    )
    if ok:
        with db.transaction():
            cur = db.execute(
                "UPDATE bookings SET status='refunded', refunded_at=datetime('now'), "
                "payment_action=NULL, payment_action_started_at=NULL "
                "WHERE id=? AND status IN ('funded', 'disputed', 'in_progress') "
                "AND payment_action=?",
                (booking_id, action), commit=False,
            )
            if cur.rowcount == 0:
                raise ValueError("reservation modifiee pendant le remboursement")
            update_mission_status(booking["mission_id"], "cancelled", commit=False)
    else:
        _clear_payment_action(booking_id, action)
    return ok


def mark_booking_disputed_by_stripe(payment_intent_id: str, reason: str = "") -> bool:
    """Contestation carte (chargeback) recue par webhook : la reservation
    passe en litige, ce qui gele l'auto-liberation et la validation. Une
    reservation deja terminee (pilote paye) est seulement tracee dans le
    journal d'audit : c'est a l'equipe de recuperer les fonds (reversal)."""
    booking = db.fetchone(
        "SELECT id, status, client_user_id FROM bookings WHERE stripe_payment_intent_id=? LIMIT 1",
        (payment_intent_id,),
    )
    if not booking:
        return False
    if booking["status"] in ("funded", "in_progress"):
        db.execute(
            "UPDATE bookings SET status='disputed', dispute_reason=? "
            "WHERE id=? AND status IN ('funded','in_progress')",
            (("Contestation bancaire (Stripe) : " + (reason or ""))[:1000], booking["id"]),
        )
    db.execute(
        "INSERT INTO audit_log (user_id, action, target, payload) "
        "VALUES (?, 'stripe_dispute', ?, ?)",
        (booking["client_user_id"], f"booking:{booking['id']}",
         json.dumps({"payment_intent": payment_intent_id, "status_before": booking["status"],
                     "reason": (reason or "")[:200]})),
    )
    return True


def escrow_reserve() -> dict:
    """Argent encaisse qui ne nous appartient pas (encore), par devise :
    reservations payees non cloturees (prix convenu entier, le pilote peut
    encore etre paye ou le client rembourse) et soutiens de collecte payes
    mais pas encore vires. A soustraire du solde Stripe avant tout retrait
    de la plateforme vers sa banque."""
    out: dict = {}
    for r in db.fetchall(
        "SELECT UPPER(currency) AS cur, "
        "       COALESCE(SUM(agreed_price + COALESCE(tax_amount, 0)), 0) AS total "
        "FROM bookings WHERE status IN ('funded','in_progress','disputed') "
        "AND COALESCE(settled_offline, 0) = 0 GROUP BY UPPER(currency)"
    ):
        out[r["cur"]] = out.get(r["cur"], 0.0) + float(r["total"] or 0)
    for r in db.fetchall(
        "SELECT UPPER(currency) AS cur, COALESCE(SUM(amount - platform_fee), 0) AS total "
        "FROM campaign_contributions WHERE status='paid' GROUP BY UPPER(currency)"
    ):
        out[r["cur"]] = out.get(r["cur"], 0.0) + float(r["total"] or 0)
    return {k: round(v, 2) for k, v in out.items() if v}


def tax_summary(months: int = 12) -> list:
    """Releve des taxes pour la declaration de L'Aube Etoilee (admin), par mois
    et par devise, du plus recent au plus ancien :
    - "fee" : part de taxes comprise dans les commissions gardees, c'est-a-
      dire des reservations soldees (mois du versement au pilote) et des
      soutiens de collecte (mois du paiement ; part calculee d'apres le lieu
      actuel du pilote) ;
    - "pilot" : taxes des pilotes inscrits, encaissees puis reversees en
      entier, pour memoire (ce sont eux qui les remettent) ;
    - "collected" : taxes percues sur les missions par la plateforme, a
      remettre par L'Aube Etoilee : TVP par province (« PST-SK », « RST-MB »)
      et TPS/TVH/TVQ dont elle est reputee fournisseur (mois du versement, ou
      de l'annulation pour la part comprise dans un dedommagement).
    [{month, currency, commissions, fee: {...}, pilot: {...}, collected: {...}}]"""
    import taxes
    out: dict = {}

    def slot(month, cur):
        return out.setdefault((month or "", cur or ""), {
            "month": month or "", "currency": cur or "", "commissions": 0.0, "fee": {}, "pilot": {},
            "collected": {}})

    def add(bucket, lines):
        for l in lines:
            bucket[l["code"]] = round(bucket.get(l["code"], 0.0) + float(l["amount"]), 2)

    for r in db.fetchall(
        "SELECT substr(released_at, 1, 7) AS month, UPPER(currency) AS cur, platform_fee, "
        "       taxes, fee_taxes FROM bookings "
        "WHERE status='completed' AND released_at IS NOT NULL AND COALESCE(settled_offline, 0)=0"
    ):
        s = slot(r["month"], r["cur"])
        s["commissions"] = round(s["commissions"] + float(r["platform_fee"] or 0), 2)
        add(s["fee"], taxes.loads(r["fee_taxes"]))
        lines = taxes.loads(r["taxes"])
        add(s["pilot"], [l for l in lines if l.get("by") != "platform"])
        add(s["collected"], [dict(l, code=_collected_code(l))
                             for l in lines if l.get("by") == "platform"])
    for r in db.fetchall(
        "SELECT substr(cancelled_at, 1, 7) AS month, UPPER(currency) AS cur, cancellation_fee, taxes "
        "FROM bookings WHERE status='cancelled' AND COALESCE(cancellation_fee, 0) > 0 "
        "AND cancelled_at IS NOT NULL AND taxes LIKE '%platform%'"
    ):
        add(slot(r["month"], r["cur"])["collected"],
            taxes.deemed_tax_in(r["cancellation_fee"], r["taxes"]))
    for r in db.fetchall(
        "SELECT substr(c.paid_at, 1, 7) AS month, UPPER(c.currency) AS cur, c.platform_fee, "
        "       u.country, u.city, u.lat, u.lng "
        "FROM campaign_contributions c JOIN pilot_campaigns pc ON pc.id=c.campaign_id "
        "JOIN users u ON u.id=pc.pilot_user_id "
        "WHERE c.status IN ('paid', 'transferred') AND c.paid_at IS NOT NULL"
    ):
        s = slot(r["month"], r["cur"])
        s["commissions"] = round(s["commissions"] + float(r["platform_fee"] or 0), 2)
        add(s["fee"], taxes.commission_taxes(r["platform_fee"], dict(r))["lines"])
    rows = sorted(out.values(), key=lambda x: (x["month"], x["currency"]), reverse=True)
    keep = sorted({r["month"] for r in rows}, reverse=True)[:months]
    return [r for r in rows if r["month"] in keep]


def _collected_code(line: dict) -> str:
    """Code d'une ligne percue par la plateforme pour le releve : TVP avec sa
    province (RST = Manitoba ; PST : 6 % Sask., 7 % C.-B.), TPS/TVH/TVQ
    telles quelles."""
    if line.get("code") == "RST":
        return "RST-MB"
    if line.get("code") == "PST":
        return "PST-SK" if float(line.get("rate") or 0) == 6.0 else "PST-BC"
    return line.get("code") or ""


def pst_exposure() -> list:
    """Ventes payees ou la TVP reviendrait a la plateforme (Sask., Manitoba,
    types taxables) alors que L'Aube Etoilee n'y est pas inscrite : rien n'a
    ete percu. Pour l'alerte de l'admin, par province et devise.
    [{province, currency, count, amount}]"""
    import taxes
    out: dict = {}
    for r in db.fetchall(
        "SELECT b.agreed_price, UPPER(b.currency) AS cur, m.country, m.region, m.city, "
        "       m.address, m.lat, m.lng, m.mission_type "
        "FROM bookings b JOIN missions m ON m.id=b.mission_id "
        "WHERE b.paid_at IS NOT NULL AND b.status NOT IN ('cancelled', 'refunded') "
        "AND COALESCE(b.settled_offline, 0)=0"
    ):
        prov = taxes.mission_province(dict(r))
        if not taxes.mission_pst_due(prov, r["mission_type"]) or taxes.platform_pst_number(prov):
            continue
        slot = out.setdefault((prov, r["cur"]), {"province": prov, "currency": r["cur"],
                                                 "count": 0, "amount": 0.0})
        slot["count"] += 1
        slot["amount"] = round(slot["amount"] + float(r["agreed_price"] or 0), 2)
    return sorted(out.values(), key=lambda x: (x["province"], x["currency"]))


# Taux prudents pour convertir un sequestre d'une autre devise dans la devise
# du solde avant un retrait : on retient plus que necessaire, jamais moins.
_RESERVE_RATES_TO_CAD = {"CAD": 1.0, "EUR": 1.7, "USD": 1.5, "GBP": 2.0, "CHF": 1.8}


def record_commission(transfer_id: str, currency: str, cents: int):
    """Un seul crédit par transfert confirmé, jamais sur une annulation."""
    db.execute("INSERT OR IGNORE INTO stripe_commissions(reference,currency,cents) VALUES (?,?,?)",
               (transfer_id, currency, cents))


def _commission_balance(currency):
    row = db.fetchone("SELECT COALESCE(SUM(cents),0) AS cents FROM stripe_commissions WHERE currency=?",
                      (currency,))
    return max(0, row["cents"])


def pay_commission(amount, currency, *, user_id=None):
    """Réserver la commission avant l'appel réseau, y compris entre cron et admin."""
    import payments
    import uuid
    cents = round(amount * 100)
    ref = "commission-" + uuid.uuid4().hex
    with db.transaction() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if cents <= 0 or cents > _commission_balance(currency):
            return None
        conn.execute("INSERT INTO stripe_commissions(reference,currency,cents) VALUES (?,?,?)",
                     (ref, currency, -cents))
    po = payments.create_platform_payout(amount, currency, note="Commission AubePilot",
                                         idempotency_key=ref)
    if not po:
        # En cas de délai réseau, ne pas débiter une seconde fois le même crédit.
        log.error("Retrait à rapprocher dans Stripe : %s", ref)
        return None
    with db.transaction() as conn:
        conn.execute("UPDATE stripe_commissions SET payout_id=? WHERE reference=?", (po, ref))
        conn.execute("INSERT INTO audit_log (user_id, action, target, payload) "
                     "VALUES (?, 'stripe_payout', ?, ?)",
                     (user_id, po, json.dumps({"amount": amount, "currency": currency,
                                               "auto": user_id is None})))
    return po


def withdrawable(balance: dict, reserve: dict, buffer: float = 0.0) -> dict:
    """Plafonner le retrait aux commissions nettes et au solde disponible
    après réservation et marge. Les séquestres d'autres devises
    sont convertis avec une marge. Jamais negatif."""
    out = {}
    for cur, b in (balance or {}).items():
        held = float(buffer or 0)
        for rcur, amount in (reserve or {}).items():
            if rcur == cur:
                held += amount
            elif cur == "CAD":
                held += amount * _RESERVE_RATES_TO_CAD.get(rcur, 2.0)
            else:
                held += amount * 2.0
        free = round(max(0.0, float(b.get("available") or 0) - held), 2)
        out[cur] = min(free, _commission_balance(cur) / 100)
    return out


def payout_buffer() -> float:
    """Marge laissee chez Stripe avant tout retrait, automatique ou manuel :
    AUTO_PAYOUT_BUFFER, ou plus si les frais Connect a venir (factures le 1er
    du mois suivant, par pilote paye depuis le debut du mois dernier) la
    depassent."""
    import config
    row = db.fetchone(
        "SELECT COUNT(DISTINCT pilot_user_id) AS n FROM bookings "
        "WHERE stripe_transfer_id IS NOT NULL "
        "AND released_at >= datetime('now','start of month','-1 month')")
    return max(config.AUTO_PAYOUT_BUFFER, config.CONNECT_MONTHLY_COST * int(row["n"] or 0))


def auto_platform_payout() -> list:
    """Cron de nuit : vire les commissions nettes, dans la limite du solde
    disponible hors réservations et marge de sécurité (AUTO_PAYOUT_BUFFER)
    des que ca atteint AUTO_PAYOUT_MIN. Chaque retrait est trace dans
    audit_log. Ne fait rien si le calendrier Stripe n'est pas manuel : dans ce
    cas Stripe vire deja tout de lui-meme (et le sequestre avec, a corriger
    dans le dashboard). Retourne [(montant, devise, payout_id)]."""
    from config import AUTO_PAYOUT_ENABLED, AUTO_PAYOUT_MIN
    import payments
    if not AUTO_PAYOUT_ENABLED or not payments.is_available() or payments.is_fake():
        return []
    d = payments.diagnostics()
    sched = d.get("payout_schedule") or {}
    if d.get("account_mismatch") or not sched.get("manual"):
        log.warning("retrait automatique ignore : calendrier de versement Stripe « %s », "
                    "pas manuel (le sequestre part a la banque)", sched.get("interval"))
        return []
    done = []
    for cur, amount in withdrawable(d.get("balance") or {}, escrow_reserve(), payout_buffer()).items():
        if amount < AUTO_PAYOUT_MIN:
            continue
        po = pay_commission(amount, cur)
        if po:
            done.append((amount, cur, po))
    return done


def mark_booking_fully_refunded(payment_intent_id: str) -> bool:
    """Reconcile un remboursement integral recu par webhook Stripe.

    Ignore les remboursements declenches par une action locale encore en cours
    (elle finalisera son propre etat) et garde booking + mission atomiques.
    """
    booking = db.fetchone(
        "SELECT id, mission_id FROM bookings "
        "WHERE stripe_payment_intent_id=? "
        "AND status IN ('funded','in_progress','disputed') "
        "AND payment_action IS NULL LIMIT 1",
        (payment_intent_id,),
    )
    if not booking:
        return False
    with db.transaction():
        cur = db.execute(
            "UPDATE bookings SET status='refunded', refunded_at=datetime('now') "
            "WHERE id=? AND status IN ('funded','in_progress','disputed') "
            "AND payment_action IS NULL",
            (booking["id"],), commit=False,
        )
        if cur.rowcount == 0:
            return False
        update_mission_status(booking["mission_id"], "cancelled", commit=False)
    return True


def request_revision(booking_id: int, client_id: int, version: int, note: str) -> bool:
    """Retirer cette version de la file de paiement avant de notifier le pilote."""
    note = (note or "").strip()[:1500]
    if not note:
        return False
    cur = db.execute(
        "UPDATE bookings SET delivered_at=NULL, revision_note=? "
        "WHERE id=? AND client_user_id=? AND status IN ('funded','in_progress') "
        "AND delivery_file_id=? AND delivered_at IS NOT NULL AND payment_action IS NULL",
        (note, booking_id, client_id, version))
    if not cur.rowcount:
        return False
    b = get_booking(booking_id)
    send_message(mission_id=b["mission_id"], sender_user_id=client_id,
                 recipient_user_id=b["pilot_user_id"], body=note)
    return True


# Même condition pour le balayage et la prise du verrou : une correction
# ou un litige intervenu entre les deux doit empêcher le virement.
_REVIEW_DUE = """
    delivered_at IS NOT NULL AND paid_at IS NOT NULL
    AND EXISTS (SELECT 1 FROM booking_deliverables d
                WHERE d.booking_id=bookings.id AND d.id=bookings.delivery_file_id
                AND d.uploaded_by_user_id=bookings.pilot_user_id AND d.size_bytes>0)
    AND EXISTS (SELECT 1 FROM missions m WHERE m.id=bookings.mission_id
                AND max(datetime(bookings.delivered_at), datetime(bookings.paid_at),
                        coalesce(datetime(m.end_date),datetime(m.start_date),datetime(bookings.paid_at)))
                    <= datetime('now', ?))
"""


def stale_funded_bookings(days: int) -> list:
    """Aucune libération automatique sur la seule date de paiement."""
    return [r["id"] for r in db.fetchall(
        "SELECT id FROM bookings WHERE status IN ('funded','in_progress') "
        "AND payment_action IS NULL AND " + _REVIEW_DUE, (f"-{int(days)} days",))]


# ---------------------------------------------------------------------------
# Boite de reception /contact (back-office)
# ---------------------------------------------------------------------------

CONTACT_STATUSES = ("new", "replied", "archived")


def create_contact_message(*, name: str, email: str, topic: str, body: str,
                           user_id: Optional[int] = None, ip: str = "") -> int:
    """Enregistre un message du formulaire public. Toujours appele AVANT
    l'envoi de courriel : si le SMTP tombe, rien n'est perdu."""
    cur = db.execute(
        "INSERT INTO contact_messages (name, email, topic, body, user_id, ip) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (name.strip()[:120], email.strip()[:200], topic.strip()[:80],
         body.strip()[:5000], user_id, (ip or "")[:64]),
    )
    return int(cur.lastrowid or 0)


FEEDBACK_PREFIX = "Avis : "   # sujet des retours envoyés depuis l'espace (/espace/avis)


def list_user_feedback(user_id: int, limit: int = 50) -> list:
    """Retours (idées, problèmes) qu'un usager a envoyés depuis son espace,
    avec la réponse de l'équipe s'il y en a une."""
    rows = db.fetchall(
        "SELECT id, topic, body, status, reply_body, replied_at, created_at "
        "FROM contact_messages WHERE user_id=? AND topic LIKE ? "
        "ORDER BY id DESC LIMIT ?", (user_id, FEEDBACK_PREFIX + "%", limit))
    return [dict(r) for r in rows]


def mark_contact_notified(msg_id: int) -> None:
    db.execute("UPDATE contact_messages SET notified_at=datetime('now') WHERE id=?",
               (msg_id,))


def get_contact_message(msg_id: int) -> Optional[dict]:
    row = db.fetchone(
        "SELECT c.*, u.username AS user_username, a.full_name AS replied_by_name "
        "FROM contact_messages c "
        "LEFT JOIN users u ON u.id = c.user_id "
        "LEFT JOIN users a ON a.id = c.replied_by "
        "WHERE c.id=?", (msg_id,),
    )
    return dict(row) if row else None


def list_contact_messages(status: str = "new", limit: int = 200) -> list:
    """`status` = new | replied | archived | all."""
    q = ("SELECT c.*, u.username AS user_username, a.full_name AS replied_by_name "
         "FROM contact_messages c "
         "LEFT JOIN users u ON u.id = c.user_id "
         "LEFT JOIN users a ON a.id = c.replied_by ")
    args: list = []
    if status and status != "all":
        q += "WHERE c.status=? "
        args.append(status)
    q += "ORDER BY c.created_at DESC, c.id DESC LIMIT ?"
    args.append(limit)
    return [dict(r) for r in db.fetchall(q, args)]


def count_contact_messages(status: str = "new") -> int:
    row = db.fetchone("SELECT COUNT(*) AS n FROM contact_messages WHERE status=?",
                      (status,))
    return int(row["n"]) if row else 0


def set_contact_status(msg_id: int, status: str) -> bool:
    if status not in CONTACT_STATUSES:
        raise ValueError(f"statut contact invalide: {status}")
    cur = db.execute("UPDATE contact_messages SET status=? WHERE id=?", (status, msg_id))
    return cur.rowcount > 0


def reply_contact_message(msg_id: int, admin_user_id: int, reply_body: str) -> dict:
    """Repond a un message : enregistre la reponse, tente l'envoi du courriel
    (synchrone, pour savoir s'il est parti) et passe le message en 'replied'.
    Retourne {"ok", "sent", "reason"} — `sent=False` si le SMTP a echoue :
    la reponse est conservee, l'admin peut l'envoyer a la main (mailto)."""
    msg = get_contact_message(msg_id)
    if not msg:
        return {"ok": False, "sent": False, "reason": "message introuvable"}
    reply_body = (reply_body or "").strip()
    if len(reply_body) < 2:
        return {"ok": False, "sent": False, "reason": "reponse vide"}
    sent = False
    try:
        import mailer
        sent = bool(mailer.send_contact_reply(
            to=msg["email"], name=msg["name"], topic=msg["topic"],
            original_body=msg["body"], reply_body=reply_body,
            original_date=str(msg.get("created_at") or "")[:16],
        ))
    except Exception as exc:
        log.warning("reponse contact #%s : envoi echoue : %s", msg_id, exc)
        sent = False
    db.execute(
        "UPDATE contact_messages SET status='replied', replied_at=datetime('now'), "
        "replied_by=?, reply_body=?, reply_sent=? WHERE id=?",
        (admin_user_id, reply_body[:5000], 1 if sent else 0, msg_id),
    )
    db.execute(
        "INSERT INTO audit_log (user_id, action, target, payload) "
        "VALUES (?, 'contact_reply', ?, ?)",
        (admin_user_id, f"contact:{msg_id}", json.dumps({"sent": sent})),
    )
    return {"ok": True, "sent": sent, "reason": None}


# ---------------------------------------------------------------------------
# Parametres du compte (/espace/parametres)
# ---------------------------------------------------------------------------

NOTIFY_KEYS = ("notify_bids", "notify_messages", "notify_alerts", "notify_news")
ACTIVE_BOOKING_STATUSES = ("pending_payment", "funded", "in_progress", "disputed")


def update_account(user_id: int, *, full_name: Optional[str] = None, phone: Optional[str] = None,
                   country: Optional[str] = None, city: Optional[str] = None,
                   lat: Optional[float] = None, lng: Optional[float] = None,
                   lang: Optional[str] = None, accent: Optional[str] = None) -> dict:
    """Identite + base + langue. Le nom est toujours modifiable par la
    personne (decision du 2026-09-19) ; s'il change alors que des brevets ont
    ete verifies sous l'ancien nom, ces brevets repassent « a verifier » et
    le badge profil tombe, jusqu'a une nouvelle revue par l'admin.
    Retourne {"name_locked": False, "name_changed": bool, "certs_reset": int}."""
    locked = False
    before = db.fetchone("SELECT full_name FROM users WHERE id=?", (user_id,))
    old_name = (before["full_name"] if before else "") or ""
    fields = {
        "phone": (phone or "").strip()[:40] or None,
        "country": (country or "").strip()[:80] or None,
        "city": (city or "").strip()[:120] or None,
        "lat": lat, "lng": lng,
        # Toutes les langues du site, pas seulement fr/en (sinon un pilote qui
        # choisit l'ourdou retombait sur « aucune »).
        "lang": lang if lang in i18n.SUPPORTED else None,
        "accent": accent if accent in i18n.ACCENTS and accent != i18n.DEFAULT_ACCENT else None,
    }
    new_name = (full_name or "").strip()[:120] if full_name is not None else None
    name_changed = bool(new_name and len(new_name) >= 2 and new_name != old_name)
    if name_changed:
        fields["full_name"] = new_name
    sets = ", ".join(f"{k}=?" for k in fields)
    db.execute(f"UPDATE users SET {sets} WHERE id=?", (*fields.values(), user_id))
    certs_reset = 0
    if name_changed:
        certs_reset = reset_verified_certifications(user_id, old_name, new_name)
    return {"name_locked": locked, "name_changed": name_changed, "certs_reset": certs_reset}


def reset_verified_certifications(user_id: int, old_name: str, new_name: str) -> int:
    """Le nom affiche ne correspond plus au nom sous lequel les justificatifs
    ont ete verifies : les brevets verifies repassent en attente, le badge
    profil est recalcule, l'admin est prevenu (best effort)."""
    rows = db.fetchall(
        "SELECT id FROM pilot_certifications WHERE pilot_user_id=? AND review_status='verified'", (user_id,))
    if not rows:
        return 0
    note = f"Nom change de « {old_name} » en « {new_name} » : a revoir."
    for r in rows:
        db.execute(
            "UPDATE pilot_certifications SET is_verified=0, review_status='pending', review_note=?, "
            "reviewed_at=NULL, reviewed_by=NULL WHERE id=?", (note, r["id"]))
    refresh_user_verified(user_id)
    db.execute(
        "INSERT INTO audit_log (user_id, action, target, payload) VALUES (?, 'name_change_self', ?, ?)",
        (user_id, f"user:{user_id}", json.dumps({"old": old_name, "new": new_name, "certs_reset": len(rows)})))
    try:
        import mailer
        from config import CONTACT_EMAIL
        mailer.send(to=CONTACT_EMAIL, subject=f"[AubePilot] Brevets a revoir : {new_name} (ex-{old_name})",
                    template="contact_message",
                    context={"name": new_name, "email": CONTACT_EMAIL, "topic": "Changement de nom",
                             "body": f"Le pilote #{user_id} a change son nom de « {old_name} » en « {new_name} ». "
                                     f"{len(rows)} brevet(s) verifie(s) repassent a verifier dans /admin/brevets.",
                             "user": None, "ip": ""})
    except Exception:
        pass
    return len(rows)


def update_notification_prefs(user_id: int, prefs: dict) -> None:
    sets = ", ".join(f"{k}=?" for k in NOTIFY_KEYS)
    db.execute(f"UPDATE users SET {sets} WHERE id=?",
               (*[1 if prefs.get(k) else 0 for k in NOTIFY_KEYS], user_id))


def wants_notification(user_id: Optional[int], key: str) -> bool:
    """Prefs courriel : par defaut True (anciens comptes / cle inconnue)."""
    if not user_id or key not in NOTIFY_KEYS:
        return True
    row = db.fetchone(f"SELECT {key} AS v, deleted_at FROM users WHERE id=?", (user_id,))
    if not row or row["deleted_at"]:
        return False
    return bool(row["v"]) if row["v"] is not None else True


def list_sessions(user_id: int, current_sid: Optional[str] = None) -> list:
    rows = db.fetchall(
        "SELECT sid, created_at, expires_at, user_agent, ip FROM sessions "
        "WHERE user_id=? AND expires_at > datetime('now') ORDER BY created_at DESC",
        (user_id,),
    )
    out = []
    for r in rows:
        d = dict(r)
        d["is_current"] = bool(current_sid) and d["sid"] == current_sid
        d.pop("sid")
        out.append(d)
    return out


def export_user_data(user_id: int) -> dict:
    """Portabilite (Loi 25 / RGPD) : tout ce que la plateforme detient sur le
    compte, en JSON. Les justificatifs (fichiers) ne sont pas inclus, seules
    leurs metadonnees ; les mots de passe ne sont jamais exportes."""
    def rows(sql, args=()):
        return [dict(r) for r in db.fetchall(sql, args)]
    user = db.fetchone("SELECT * FROM users WHERE id=?", (user_id,))
    if not user:
        return {}
    u = dict(user)
    return {
        "exported_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).isoformat(timespec="seconds"),
        "account": {k: u.get(k) for k in (
            "id", "username", "email", "full_name", "phone", "country", "city", "lat", "lng",
            "role", "bio", "is_verified", "lang", "notify_bids", "notify_messages",
            "notify_alerts", "notify_news", "created_at", "last_seen_at")},
        "pilot_profile": (dict(r) if (r := db.fetchone(
            "SELECT * FROM pilot_profiles WHERE user_id=?", (user_id,))) else None),
        "specialties": [r["mission_type"] for r in rows(
            "SELECT mission_type FROM pilot_specialties WHERE pilot_user_id=?", (user_id,))],
        "territories": rows("SELECT country, region FROM pilot_territories WHERE pilot_user_id=?", (user_id,)),
        "certifications": rows(
            "SELECT id, authority, title, reference, issued_at, expires_at, is_verified, "
            "review_status, review_note, created_at FROM pilot_certifications WHERE pilot_user_id=?",
            (user_id,)),
        "drones": rows("SELECT * FROM pilot_drones WHERE pilot_user_id=?", (user_id,)),
        "hangar": rows("SELECT * FROM hangars WHERE user_id=?", (user_id,)),
        "shared_projects": rows("SELECT id, title, summary, category, readme, licence, is_public, created_at, updated_at "
                                "FROM projects WHERE owner_id=?", (user_id,)),
        "shared_project_files": rows("SELECT p.id AS project_id, v.name AS version, f.name, f.size FROM project_files f "
                                     "JOIN project_versions v ON v.id=f.version_id JOIN projects p ON p.id=v.project_id "
                                     "WHERE p.owner_id=?", (user_id,)),
        "project_comments": rows("SELECT project_id, body, created_at FROM project_comments WHERE user_id=?", (user_id,)),
        "hangar_projects": rows("SELECT * FROM hangar_items WHERE user_id=?", (user_id,)),
        "website_preview": rows("SELECT * FROM site_previews WHERE pilot_user_id=?", (user_id,)),
        "packages": rows("SELECT * FROM pilot_packages WHERE pilot_user_id=?", (user_id,)),
        "portfolio": rows("SELECT id, title, description, kind, original_filename, size_bytes, "
                          "created_at, album_id FROM pilot_portfolio_items WHERE pilot_user_id=?", (user_id,)),
        "portfolio_albums": rows("SELECT * FROM portfolio_albums WHERE pilot_user_id=?", (user_id,)),
        "missions_published": rows("SELECT * FROM missions WHERE client_user_id=?", (user_id,)),
        "bids": rows("SELECT * FROM bids WHERE pilot_user_id=?", (user_id,)),
        "bookings": rows("SELECT * FROM bookings WHERE client_user_id=? OR pilot_user_id=?",
                         (user_id, user_id)),
        "reviews_written": rows("SELECT * FROM reviews WHERE author_user_id=?", (user_id,)),
        "reviews_received": rows("SELECT * FROM reviews WHERE target_user_id=?", (user_id,)),
        "messages": rows("SELECT id, mission_id, sender_user_id, recipient_user_id, body, "
                         "read_at, created_at FROM messages WHERE sender_user_id=? OR recipient_user_id=?",
                         (user_id, user_id)),
        "direct_messages": rows("SELECT id, client_user_id, pilot_user_id, sender_user_id, body, read_at, "
                                "created_at FROM direct_messages WHERE client_user_id=? OR pilot_user_id=?",
                                (user_id, user_id)),
        "contact_messages": rows("SELECT id, topic, body, status, created_at FROM contact_messages "
                                 "WHERE user_id=?", (user_id,)),
        "job_posts": rows("SELECT id, title_fr AS title, org, country, region, city, employment_type, salary, "
                          "body, apply_url, apply_email, status, published_at, closes_at FROM opportunities "
                          "WHERE source='aubepilot' AND posted_by=?", (user_id,)),
        "job_applications": rows("SELECT a.opp_id, o.title_fr AS title, o.org, a.message, a.created_at FROM job_applications a "
                                 "JOIN opportunities o ON o.id=a.opp_id WHERE a.user_id=?", (user_id,)),
        "sessions": rows("SELECT created_at, expires_at, user_agent, ip FROM sessions WHERE user_id=?",
                         (user_id,)),
    }


def account_deletion_blockers(user_id: int) -> list:
    """Raisons empechant la suppression immediate (argent ou mission en cours)."""
    out = []
    n = db.fetchone(
        "SELECT COUNT(*) AS n FROM bookings WHERE (client_user_id=? OR pilot_user_id=?) "
        "AND status IN ('pending_payment','funded','in_progress','disputed')",
        (user_id, user_id))["n"]
    if n:
        out.append(f"{n} réservation(s) en cours (paiement, mission ou litige non soldé)")
    m = db.fetchone(
        "SELECT COUNT(*) AS n FROM missions WHERE client_user_id=? AND status IN ('assigned','in_progress')",
        (user_id,))["n"]
    if m:
        out.append(f"{m} mission(s) attribuée(s) non terminée(s)")
    return out


def delete_account(user_id: int) -> dict:
    """Suppression (Loi 25 / RGPD) par ANONYMISATION : les missions, devis,
    reservations et avis restent pour l'autre partie et la comptabilite, mais
    plus aucune donnee personnelle ; connexion impossible ; retire de toutes
    les listes. Refuse s'il reste de l'argent ou une mission en cours."""
    blockers = account_deletion_blockers(user_id)
    if blockers:
        return {"ok": False, "blockers": blockers}
    user = db.fetchone("SELECT username, avatar_path, cover_path, org_logo_path FROM users WHERE id=?", (user_id,))
    if not user:
        return {"ok": False, "blockers": ["compte introuvable"]}
    with db.transaction():
        db.execute("UPDATE missions SET status='cancelled', updated_at=datetime('now') "
                   "WHERE client_user_id=? AND status='open'", (user_id,), commit=False)
        # Offres d'emploi déposées par le compte : effacées avec lui (politique de
        # confidentialité) ; une offre retirée par l'équipe après un signalement
        # reste pour la modération.
        db.execute("DELETE FROM opportunities WHERE source='aubepilot' AND posted_by=? AND status != 'hidden'",
                   (user_id,), commit=False)
        db.execute("UPDATE bids SET status='withdrawn' WHERE pilot_user_id=? AND status='pending'",
                   (user_id,), commit=False)
        for table in ("pilot_certifications", "pilot_drones", "pilot_specialties",
                      "pilot_territories", "pilot_packages", "pilot_portfolio_items", "portfolio_albums",
                      "site_previews"):
            db.execute(f"DELETE FROM {table} WHERE pilot_user_id=?", (user_id,), commit=False)
        for table in ("hangar_items", "hangars", "job_applications"):
            db.execute(f"DELETE FROM {table} WHERE user_id=?", (user_id,), commit=False)
        db.execute("DELETE FROM job_invitations WHERE pilot_id=?", (user_id,), commit=False)
        db.execute("UPDATE pilot_profiles SET headline=NULL, business_name=NULL, insurance_company=NULL, "
                   "insurance_policy=NULL, insurance_document_path=NULL, portfolio_url=NULL, "
                   "languages=NULL, is_available=0 WHERE user_id=?", (user_id,), commit=False)
        db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,), commit=False)
        db.execute(
            "UPDATE users SET full_name='Compte supprimé', email=?, phone=NULL, bio=NULL, "
            "avatar_path=NULL, cover_path=NULL, org_logo_path=NULL, lat=NULL, lng=NULL, city=NULL, is_verified=0, is_admin=0, "
            "notify_bids=0, notify_messages=0, notify_alerts=0, notify_news=0, "
            "deleted_at=datetime('now') WHERE id=?",
            (f"deleted-{user_id}@invalid.local", user_id), commit=False,
        )
        db.execute("INSERT INTO audit_log (user_id, action, target, payload) "
                   "VALUES (?, 'account_deleted', ?, '{}')", (user_id, f"user:{user_id}"),
                   commit=False)
    autotranslate.prune()   # titres de ses realisations traduits
    import projects
    projects.delete_for_user(user_id)
    try:
        import auth
        auth.remove_local_password(user["username"])
    except Exception as exc:
        log.warning("suppression mdp local de %s : %s", user["username"], exc)
    for rel in (user["avatar_path"], user["cover_path"], user["org_logo_path"]):
        if not rel:
            continue
        try:
            from config import DATA_DIR
            os.remove(os.path.join(DATA_DIR, rel))
        except OSError:
            pass
    # Les fichiers televerses par la personne partent avec elle : brevets,
    # justificatifs d'identite, attestation RC, photos de drones, portfolio.
    # (Les livrables `booking_<id>/` appartiennent a la reservation et restent
    # pour l'autre partie.) Sans ce nettoyage, la politique de confidentialite
    # promettait un effacement que le disque ne faisait pas.
    _remove_user_uploads(user_id)
    return {"ok": True, "blockers": []}


def _remove_user_uploads(user_id: int) -> int:
    """Efface du disque tous les fichiers nommes d'apres l'utilisateur
    (`u<id>_*`, `avatar_u<id>_*`, `cover_u<id>_*`, `orglogo_u<id>_*`, `site_u<id>_*`, dossiers `portfolio_u<id>/`,
    `feed_u<id>/` et `msg_u<id>/`).
    Retourne le nombre de fichiers retires ; ne leve jamais (la suppression du
    compte est deja engagee en base)."""
    import shutil
    from config import UPLOAD_DIR
    removed = 0
    prefixes = (f"u{user_id}_", f"avatar_u{user_id}_", f"cover_u{user_id}_", f"orglogo_u{user_id}_",
                f"site_u{user_id}_", f"projet_u{user_id}_")   # site_ : apercu du site web (site_preview.py)
    try:
        for name in os.listdir(UPLOAD_DIR):
            full = os.path.join(UPLOAD_DIR, name)
            if name in (f"portfolio_u{user_id}", f"feed_u{user_id}", f"msg_u{user_id}") and os.path.isdir(full):
                removed += sum(len(f) for _, _, f in os.walk(full))
                shutil.rmtree(full, ignore_errors=True)
            elif name.startswith(prefixes) and os.path.isfile(full):
                try:
                    os.remove(full)
                    removed += 1
                except OSError as exc:
                    log.warning("suppression fichier %s : %s", name, exc)
    except OSError as exc:
        log.warning("nettoyage des televersements de u%s : %s", user_id, exc)
    # Les copies reduites (thumbs.py) partent avec les originaux.
    try:
        removed += thumbs.remove_matching(prefixes, folder=f"portfolio_u{user_id}")
        for folder in (f"feed_u{user_id}", f"msg_u{user_id}"):
            removed += thumbs.remove_matching((), folder=folder)
    except OSError as exc:
        log.warning("nettoyage des miniatures de u%s : %s", user_id, exc)
    return removed


def purge_technical_data(session_grace_days: int = 1, contact_ip_days: int = 90) -> dict:
    """Hygiene nocturne des donnees techniques promises « 90 jours au plus »
    par la politique de confidentialite :
    - sessions expirees (elles portent IP + navigateur) : supprimees ;
    - adresse IP des messages du formulaire de contact : effacee apres
      `contact_ip_days`, le message lui-meme reste (suivi du support).
    """
    sessions = db.execute(
        "DELETE FROM sessions WHERE expires_at < datetime('now', ?)",
        (f"-{int(session_grace_days)} days",),
    )
    contacts = db.execute(
        "UPDATE contact_messages SET ip=NULL WHERE ip IS NOT NULL "
        "AND created_at < datetime('now', ?)",
        (f"-{int(contact_ip_days)} days",),
    )
    return {"sessions": _rowcount(sessions), "contact_ips": _rowcount(contacts)}


def _rowcount(cur) -> int:
    try:
        return int(getattr(cur, "rowcount", 0) or 0)
    except (TypeError, ValueError):
        return 0


# ---------------------------------------------------------------------------
# Opportunites (appels d'offres publics, cf. opportunities.py)
# ---------------------------------------------------------------------------

def _opportunity_filters(*, kind: str = "", country: str = "", region: str = "", city: str = "",
                         specialty: str = "", text: str = "", include_hidden: bool = False) -> tuple:
    q: list = []
    args: list = []
    if not include_hidden:
        q.append("AND status='published' AND (closes_at IS NULL OR closes_at >= date('now'))")
    if kind:
        q.append("AND kind=?"); args.append(kind)
    if country:
        q.append("AND country=?"); args.append(country)
    if region:
        q.append("AND region=?"); args.append(region)
    if city:
        q.append("AND city=?"); args.append(city)
    if specialty:
        q.append("AND (',' || specialties || ',') LIKE ?"); args.append(f"%,{specialty},%")
    if text:
        like = f"%{text.strip().lower()}%"
        q.append("AND (lower(title_fr) LIKE ? OR lower(title_en) LIKE ? OR lower(org) LIKE ? OR lower(summary_fr) LIKE ?)")
        args.extend([like, like, like, like])
    return q, args


def count_filtered_opportunities(**filters) -> int:
    """Nombre de fiches qui répondent aux filtres de la page (pour la pagination)."""
    q, args = _opportunity_filters(**filters)
    return db.fetchone("SELECT COUNT(*) AS n FROM opportunities WHERE 1=1 " + " ".join(q), args)["n"]


def list_opportunities(*, kind: str = "", country: str = "", region: str = "", city: str = "",
                       specialty: str = "", text: str = "", limit: int = 200, offset: int = 0,
                       include_hidden: bool = False, first_country: str = "") -> list:
    """Fiches ouvertes : appels d'offres (kind=tender) les clôtures les plus
    proches d'abord (celles sans date à la fin), emplois (kind=job) les plus
    récents d'abord. `first_country` (pays du visiteur) passe avant les autres.
    L'admin voit aussi les fiches masquées et closes."""
    where, args = _opportunity_filters(kind=kind, country=country, region=region, city=city,
                                       specialty=specialty, text=text, include_hidden=include_hidden)
    if kind == "job":
        # Les offres déposées sur AubePilot par les employeurs d'abord (vérifiées, avec logo).
        # Pour un même jour, les pays puis les employeurs alternent : une source qui
        # publie cinquante postes d'un coup ne remplit plus les premières pages.
        q = ["SELECT * FROM (SELECT o.*, ROW_NUMBER() OVER (PARTITION BY published_at, country ORDER BY nth, id DESC) AS turn "
             "FROM (SELECT opportunities.*, ROW_NUMBER() OVER (PARTITION BY published_at, country, org ORDER BY id DESC) AS nth "
             "FROM opportunities WHERE 1=1", *where, ") o)",
             "ORDER BY status='published' DESC, source='aubepilot' DESC, country=? DESC, published_at DESC, turn, id DESC LIMIT ?"]
    else:
        q = ["SELECT * FROM opportunities WHERE 1=1", *where,
             "ORDER BY status='published' DESC, country=? DESC, closes_at IS NULL, closes_at, id DESC LIMIT ?"]
    args += [first_country, limit]
    if offset:
        q.append("OFFSET ?"); args.append(offset)
    return [dict(r) for r in db.fetchall(" ".join(q), args)]


_SALARY_TAIL = re.compile(r"\s*\(([\d,]+)(?:–([\d,]+))?\)$")   # posé par opportunities.parse_adzuna
# Contrats tels que les sources les écrivent (anglais, allemand, suédois) -> job.type.*
_CONTRACTS = (("full_time", ("full time", "full-time", "vollzeit")), ("part_time", ("part time", "part-time", "teilzeit")),
              ("permanent", ("permanent", "unbefristet", "tillsvidare")),
              ("contract", ("contract", "fixed_term", "temporary", "befristet")),
              ("internship", ("intern",)), ("seasonal", ("seasonal",)), ("freelance", ("freelance",)))


def _job_facts(o: dict) -> None:
    """Sort du résumé le salaire, et de l'intitulé du contrat ses types connus."""
    import fx
    import geoip
    o["currency"] = fx.currency_for(geoip.iso_for_name(o.get("country") or ""))
    if o.get("source") == "aubepilot":
        o["contracts"] = [o["employment_type"]] if o.get("employment_type") else []
        return
    tail = _SALARY_TAIL.search(o["summary"] or "")
    if tail:
        low, high = (int((n or "0").replace(",", "")) for n in tail.groups())
        o["summary"] = o["summary"][:tail.start()]
        o["salary_low"], o["salary_high"] = low, high
    pay = re.match(r"^(?:Salaire :|Salary:) (.+)$", o["summary"] or "")   # Guichet-Emplois : le résumé n'est que le salaire
    if pay:
        o["salary"], o["summary"] = pay.group(1), ""
    kind = (o.get("notice_type") or "").lower()
    found = [code for code, words in _CONTRACTS if any(w in kind for w in words)]
    if "unbefristet" in kind and "contract" in found:
        found.remove("contract")
    o["contracts"] = found


def localize_opportunities(items: list, lang: str) -> list:
    """Ajoute title / summary / url dans la langue de la page. TED fournit le
    titre et le lien dans les langues de l'Union (colonne i18n) ; sinon le
    français a sa version et les autres langues lisent l'anglais."""
    import json as _json
    import opportunities_monde
    fr = (lang == "fr")
    world = {code: src["name"] for code, src in opportunities_monde.SOURCES.items()}
    # Offres déposées par les employeurs : fiche servie par AubePilot, logo du compte.
    logos = {}
    if any(o.get("source") == "aubepilot" for o in items):
        import job_posts
        logos = job_posts.logos_for(o.get("posted_by") for o in items if o.get("source") == "aubepilot")
    for o in items:
        extra = {}
        if o.get("i18n"):
            try:
                extra = _json.loads(o["i18n"])
            except ValueError:
                extra = {}
        titles, urls = extra.get("titles") or {}, extra.get("urls") or {}
        o["title"] = titles.get(lang) or (o["title_fr"] if fr else o["title_en"])
        o["summary"] = o["summary_fr"] if fr else o["summary_en"]
        o["url"] = urls.get(lang) or (o["url_fr"] if fr else (o["url_en"] or o["url_fr"]))
        o["country_label"] = i18n.country_name(o.get("country") or "", lang)
        if o.get("kind") == "job":
            _job_facts(o)
        o["source_label"] = {"canadabuys": "CanadaBuys", "seao": "SEAO", "ted": "TED", "boamp": "BOAMP",
                             "contractsfinder": "Contracts Finder", "austender": "AusTender", "gets": "GETS",
                             "secop": "SECOP II", "samgov": "SAM.gov",
                             "jobbank": "Guichet-Emplois" if fr else "Job Bank", "adzuna": "Adzuna", "usajobs": "USAJOBS",
                             "arbeitsagentur": "Bundesagentur für Arbeit", "jobtech": "Arbetsförmedlingen",
                             "employers": "page carrières de l'employeur" if fr else "employer careers page",
                             **world}.get(o.get("source"), o.get("source"))
        o["source_url"] = {"jobbank": "https://www.guichetemplois.gc.ca/" if fr else "https://www.jobbank.gc.ca/",
                           "adzuna": "https://www.adzuna.com/"}.get(o.get("source"), "")   # attribution demandée par ces sources
        if o.get("source") == "aubepilot":
            o["internal"] = True
            o["url"] = i18n.url_prefix(lang) + f"/emplois/{o['id']}"
            o["source_label"] = "AubePilot"
            o["logo_url"] = logos.get(o.get("posted_by"), "")
    return items


_OPEN = "status='published' AND (closes_at IS NULL OR closes_at >= date('now'))"


def opportunity_countries(kind: str = "") -> list:
    """Pays présents parmi les fiches ouvertes, avec leur nombre."""
    q, args = f"SELECT country, COUNT(*) AS n FROM opportunities WHERE {_OPEN}", []
    if kind:
        q += " AND kind=?"; args.append(kind)
    return [dict(r) for r in db.fetchall(q + " GROUP BY country ORDER BY n DESC, country", args)]


def opportunity_regions(country: str = "", kind: str = "") -> list:
    """Régions présentes parmi les fiches ouvertes, avec leur nombre."""
    q, args = f"SELECT region, COUNT(*) AS n FROM opportunities WHERE {_OPEN}", []
    if kind:
        q += " AND kind=?"; args.append(kind)
    if country:
        q += " AND country=?"; args.append(country)
    q += " GROUP BY region ORDER BY region=country, region"
    return [dict(r) for r in db.fetchall(q, args)]


def opportunity_cities(country: str = "", region: str = "", kind: str = "") -> list:
    """Villes présentes parmi les fiches ouvertes, avec leur pays et leur
    nombre : celles d'un pays (et de sa province si elle est choisie), ou de
    tous les pays, par pays puis par ordre alphabétique."""
    q, args = f"SELECT country, city, COUNT(*) AS n FROM opportunities WHERE {_OPEN} AND city<>''", []
    if country:
        q += " AND country=?"; args.append(country)
    if kind:
        q += " AND kind=?"; args.append(kind)
    if region:
        q += " AND region=?"; args.append(region)
    q += " GROUP BY country, city ORDER BY country, city COLLATE NOCASE"
    return [dict(r) for r in db.fetchall(q, args)]


def count_opportunities(kind: str = "") -> int:
    q, args = f"SELECT COUNT(*) AS n FROM opportunities WHERE {_OPEN}", []
    if kind:
        q += " AND kind=?"; args.append(kind)
    return db.fetchone(q, args)["n"]


def opportunities_for_user(user: dict, lang: str = "fr", limit: int = 5) -> list:
    """Bloc du tableau de bord : les fiches du pays du pilote ; à défaut de
    fiches dans son pays, rien (pas de bruit d'un autre continent)."""
    country = (user or {}).get("country") or ""
    if not country:
        return []
    return localize_opportunities(list_opportunities(country=country, limit=limit), lang)


def set_opportunity_status(opp_id: int, status: str) -> None:
    if status not in ("published", "hidden"):
        return
    db.execute("UPDATE opportunities SET status=? WHERE id=?", (status, opp_id))


def pilots_for_opportunity_digest(country: str) -> list:
    """Pilotes du pays qui acceptent les alertes (même réglage que les
    alertes de mission), pour le courriel hebdomadaire."""
    return [dict(r) for r in db.fetchall(
        "SELECT u.id, u.email, u.full_name, u.lang FROM users u JOIN pilot_profiles p ON p.user_id=u.id "
        "WHERE u.role IN ('pilot','both') AND u.deleted_at IS NULL AND COALESCE(u.notify_alerts,1)=1 "
        "AND u.country=? AND u.email LIKE '%@%' ORDER BY u.id", (country,))]
