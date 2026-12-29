"""Aperçu du site web d'un membre sur sa fiche (2026-12-29).

Le lien du site n'était qu'un petit bouton. La fiche montre maintenant une image
du site dans une fenêtre de navigateur dessinée, son titre, sa description, et,
quand le site l'accepte, un bouton pour le parcourir sans quitter la fiche.

Comment l'image est faite : Chrome sans fenêtre ouvre la page d'accueil, on
prend une image de 1280 x 800, on lit le titre et la description, et on regarde
dans les en-têtes si le site accepte d'être affiché dans une autre page
(X-Frame-Options, frame-ancestors). Rien n'est demandé au site quand un visiteur
ouvre la fiche : tout vient de notre disque.

La capture elle-même est dans site_capture.py. Le serveur de production n'a pas de
Chrome : le Mac fait les images et les lui envoie (tools/apercus_prod.py, toutes
les 30 minutes) ; ici, on les vérifie et on les range.

Sécurité :
- l'adresse vient d'un membre : jamais d'adresse privée ou locale (site_capture.py) ;
- les réseaux sociaux sont écartés (ils n'affichent qu'un écran de connexion) ;
- le nom du fichier contient un code au hasard : pour un pilote individuel, le
  lien reste caché jusqu'à la première mission payée, son image aussi ;
- le site n'est chargé dans la fiche qu'au clic, dans un cadre isolé (sandbox)
  qui ne peut pas remplacer la page.

Sans Chrome sur la machine (AUBEPILOT_CHROME vide), l'aperçu reste « pending » :
rien ne s'affiche, le lien habituel reste. Rattrapage : scripts/apercus_sites.py.
"""
import io
import logging
import os
import re
import secrets
import threading
from typing import Optional
from urllib.parse import urlsplit

import config
import db
import site_capture
from site_capture import PreviewError, _host

log = logging.getLogger("aubepilot.site_preview")

TABLES = ["""CREATE TABLE IF NOT EXISTS site_previews (
    pilot_user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    url           TEXT NOT NULL,                    -- adresse donnee par le membre
    final_url     TEXT,                             -- apres redirections
    title         TEXT,
    description   TEXT,
    image_name    TEXT,                             -- site_u<id>_<hasard>.webp dans UPLOAD_DIR
    can_embed     INTEGER NOT NULL DEFAULT 0,       -- le site accepte d'etre affiche dans la fiche
    status        TEXT NOT NULL DEFAULT 'pending',  -- pending | ok | error
    error         TEXT,
    captured_at   TEXT,
    updated_at    TEXT NOT NULL DEFAULT (datetime('now'))
)"""]

# Pages qui ne montrent qu'un écran de connexion, ou qui ne sont pas « un site ».
_NO_PREVIEW = ("instagram.com", "facebook.com", "fb.com", "linkedin.com", "youtube.com", "youtu.be",
               "tiktok.com", "x.com", "twitter.com", "wa.me", "whatsapp.com", "t.me", "g.page",
               "goo.gl", "google.com", "vimeo.com", "threads.net", "pinterest.com")

def _is_under(host: str, domains) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def site_url(profile: dict) -> Optional[str]:
    """Le site à montrer : le champ du profil, sinon le lien « Site web ».
    None pour un réseau social ou une adresse inutilisable."""
    from services import _clean_url
    links = [l["url"] for l in (profile.get("links") or []) if l["kind"] == "website"]
    for raw in [profile.get("portfolio_url"), *links]:
        url = _clean_url(raw or "")
        host = _host(url or "")
        if host and "." in host and not _is_under(host, _NO_PREVIEW):
            return url
    return None


def frame_sources(url: str) -> list:
    """Ce que la politique de sécurité de la fiche autorise dans le cadre : ce
    site et ses sous-domaines (www compris), rien d'autre."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not re.fullmatch(r"[a-z0-9.\-]+", host):
        return []
    port = f":{parts.port}" if parts.port else ""
    base = host[4:] if host.startswith("www.") else host
    return [f"https://{base}{port}", f"https://*.{base}{port}"]


def check_image(webp: bytes) -> None:
    """Refuse une image illisible, d'une autre forme, ou une page restée vide."""
    from PIL import Image, ImageStat
    try:
        with Image.open(io.BytesIO(webp)) as im:
            if im.format != "WEBP" or im.width > 4000 or im.height > 4000:
                raise PreviewError("image")
            small = im.convert("RGB").resize((160, 100))
    except (OSError, ValueError) as exc:
        raise PreviewError("image") from exc
    if max(ImageStat.Stat(small).stddev) < 3:
        raise PreviewError("blank")


# ---------------------------------------------------------------------------
# Base et fichiers
# ---------------------------------------------------------------------------

def _drop_image(name: Optional[str]) -> None:
    if not name:
        return
    import thumbs
    try:
        os.remove(os.path.join(config.UPLOAD_DIR, name))
    except OSError:
        pass
    thumbs.remove_matching((name,))


def sync(user_id: int, force: bool = False, start: bool = True) -> Optional[str]:
    """À appeler après chaque enregistrement du profil : retire l'aperçu si le
    site a disparu, en demande un nouveau si l'adresse a changé (ou si `force`).
    Rend l'adresse à capturer, ou None s'il n'y a rien à faire. `start=False` :
    l'appelant fait la capture lui-même (scripts/apercus_sites.py)."""
    import services
    profile = services.get_pilot_profile(user_id)
    url = site_url(profile) if profile else None
    row = db.fetchone("SELECT * FROM site_previews WHERE pilot_user_id=?", (user_id,))
    if not url:
        if row:
            db.execute("DELETE FROM site_previews WHERE pilot_user_id=?", (user_id,))
            _drop_image(row["image_name"])
        return None
    if row and row["url"] == url and not force:
        return None
    if row and row["url"] != url:      # l'image de l'ancien site ne doit plus se voir
        db.execute("DELETE FROM site_previews WHERE pilot_user_id=?", (user_id,))
        _drop_image(row["image_name"])
        row = None
    if row:
        db.execute("UPDATE site_previews SET status='pending', error=NULL, updated_at=datetime('now') "
                   "WHERE pilot_user_id=?", (user_id,))
    else:
        db.execute("INSERT OR REPLACE INTO site_previews (pilot_user_id, url) VALUES (?, ?)", (user_id, url))
    if start:
        _start(user_id, url)
    return url


_one_at_a_time = threading.Lock()


def _start(user_id: int, url: str) -> None:
    """Capture en arrière-plan ; sans Chrome, l'aperçu attend le script."""
    if config.SITE_PREVIEW_CHROME:
        threading.Thread(target=run, args=(user_id, url), name="site-preview", daemon=True).start()


def run(user_id: int, url: str) -> str:
    """Capture `url` et range le résultat. Rend 'ok' ou le code de l'échec."""
    result, error = None, None
    with _one_at_a_time:
        try:
            result = site_capture.capture(url, config.SITE_PREVIEW_CHROME, config.SITE_URL)
        except PreviewError as exc:
            error = str(exc)
        except Exception as exc:          # jamais de fil mort en silence
            log.exception("aperçu du site de %s", user_id)
            error = type(exc).__name__
    return store(user_id, url, result, error)


def store(user_id: int, url: str, result: Optional[dict], error: Optional[str]) -> str:
    """Range une capture (ou son échec). Un échec garde l'ancienne image : un site
    en panne une heure ne vide pas la fiche."""
    name = None
    if result:
        try:
            check_image(result["image"])
        except PreviewError as exc:
            result, error = None, str(exc)
    if result:
        name = f"site_u{int(user_id)}_{secrets.token_hex(8)}.webp"
        os.makedirs(config.UPLOAD_DIR, exist_ok=True)
        with open(os.path.join(config.UPLOAD_DIR, name), "wb") as f:
            f.write(result["image"])
    old = None
    with db.standalone() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT url, image_name FROM site_previews WHERE pilot_user_id=?", (user_id,)).fetchone()
        if not row or row[0] != url:       # adresse changée ou retirée pendant la capture
            old, error = name, "stale"
        elif result:
            old = row[1]
            c.execute("UPDATE site_previews SET final_url=?, title=?, description=?, image_name=?, can_embed=?, "
                      "status='ok', error=NULL, captured_at=datetime('now'), updated_at=datetime('now') "
                      "WHERE pilot_user_id=?",
                      (result["final_url"], result["title"], result["description"], name,
                       1 if result["can_embed"] else 0, user_id))
        else:
            c.execute("UPDATE site_previews SET status='error', error=?, updated_at=datetime('now') "
                      "WHERE pilot_user_id=?", (error, user_id))
    _drop_image(old)
    if error:
        log.info("aperçu du site de %s : %s", user_id, error)
    return error or "ok"


def for_profile(profile: dict, visible: bool) -> Optional[dict]:
    """Ce que la fiche affiche, ou None. `visible` : le lien du site est-il
    montré à ce visiteur (organisation, ou pilote après une mission payée) ?"""
    if not visible:
        return None
    row = db.fetchone("SELECT * FROM site_previews WHERE pilot_user_id=?", (profile["id"],))
    if not row:
        return None
    p = dict(row)
    if p["url"] != site_url(profile):      # profil changé sans passer par sync()
        return None
    p["host"] = _host(p["final_url"] or p["url"]).removeprefix("www.")
    p["link"] = p["final_url"] or p["url"]
    p["image"] = "uploads/" + p["image_name"] if p["image_name"] else None
    p["frame_src"] = frame_sources(p["link"]) if p["can_embed"] and p["image"] else []
    return p
