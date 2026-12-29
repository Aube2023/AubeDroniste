#!/usr/bin/env python3
"""Fait (ou reçoit) l'image du site web des membres (site_preview.py).

Là où il y a Chrome (Mac de développement) :
    python scripts/apercus_sites.py                 ceux qui manquent, ou qui ont plus de 30 jours
    python scripts/apercus_sites.py --jours 7       refait aussi ceux qui ont plus de 7 jours
    python scripts/apercus_sites.py --membre 149    un seul membre, tout de suite
    python scripts/apercus_sites.py --essai         dit ce qu'il ferait, sans rien capturer

En production, sans Chrome, appelé par tools/apercus_prod.py depuis le Mac :
    ... --liste        imprime les sites à faire : [[id, adresse], ...] en JSON
    ... --recevoir     lit les captures sur l'entrée standard, une par ligne, en JSON

Un site en échec n'est réessayé qu'après un jour. Un site à la fois : compter 5 à
12 secondes par site, 60 au plus.
"""
import argparse
import base64
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
import db  # noqa: E402
import services  # noqa: E402
import site_preview  # noqa: E402
from app import app  # noqa: E402

MAX_IMAGE = 4 * 1024 * 1024


def a_faire(jours: int, membre=None) -> list:
    """[(id, adresse)] des membres dont l'image est à faire."""
    out = []
    for r in db.fetchall("SELECT u.id FROM users u JOIN pilot_profiles p ON p.user_id=u.id "
                         "WHERE u.role IN ('pilot','both') AND u.deleted_at IS NULL ORDER BY u.id"):
        if membre and r["id"] != membre:
            continue
        url = site_preview.site_url(services.get_pilot_profile(r["id"]) or {})
        if not url:
            continue
        # Rien à refaire : image assez récente, ou échec de moins d'un jour.
        settled = db.fetchone(
            "SELECT 1 FROM site_previews WHERE pilot_user_id=? AND url=? AND ("
            "(status='ok' AND captured_at > datetime('now', ?)) OR "
            "(status='error' AND updated_at > datetime('now', '-1 day')))", (r["id"], url, f"-{jours} days"))
        if membre or not settled:
            out.append((r["id"], url))
    return out


def recevoir(lignes) -> int:
    """Range les captures envoyées par le Mac. Rend le nombre d'images rangées."""
    n = 0
    for ligne in lignes:
        if not ligne.strip():
            continue
        d = json.loads(ligne)
        user_id, url, result, error = int(d["id"]), str(d["url"]), d.get("result"), d.get("error")
        if result:
            image = base64.b64decode(result["image"])
            if len(image) > MAX_IMAGE:
                result, error = None, "image"
            else:
                result = {**result, "image": image}
        # L'adresse a pu changer pendant la capture : alors on jette.
        if site_preview.sync(user_id, force=True, start=False) != url:
            code = "stale"
        else:
            code = site_preview.store(user_id, url, result, None if result else str(error or "unknown")[:80])
        n += code == "ok"
        print(f"  {user_id}  {url}  {code}", flush=True)
    return n


def main() -> int:
    p = argparse.ArgumentParser(description="Image du site web des membres")
    p.add_argument("--jours", type=int, default=30)
    p.add_argument("--membre", type=int)
    p.add_argument("--essai", action="store_true")
    p.add_argument("--liste", action="store_true")
    p.add_argument("--recevoir", action="store_true")
    a = p.parse_args()
    with app.app_context():
        if a.recevoir:
            print(f"{recevoir(sys.stdin)} image(s) rangée(s)")
            return 0
        todo = a_faire(a.jours, a.membre)
        if a.liste:
            print(json.dumps(todo))
            return 0
        if not a.essai and not config.SITE_PREVIEW_CHROME:
            print("Pas de Chrome : AUBEPILOT_CHROME=/chemin/vers/chrome")
            return 2
        print(f"{len(todo)} site(s) à faire")
        failed = 0
        for user_id, url in todo:
            if a.essai:
                print(f"  {user_id}  {url}")
                continue
            site_preview.sync(user_id, force=True, start=False)   # retire l'image d'une ancienne adresse
            code = site_preview.run(user_id, url)
            failed += code != "ok"
            print(f"  {user_id}  {url}  {code}", flush=True)
        if failed:
            print(f"{failed} échec(s) : la fiche garde l'ancienne image, ou le lien seul")
    return 0


if __name__ == "__main__":
    sys.exit(main())
