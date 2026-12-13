#!/usr/bin/env python3
"""Ramène les vidéos PUBLIQUES déjà en ligne à la règle de videos.compact :
le début seulement (videos.MAX_SECONDS, 60 s par défaut) et 1080p au plus.

Mode d'emploi (sur le serveur, en tant que l'utilisateur du service) :
    cd /srv/aubepilot && sudo -u aube env $(grep -v '^#' /etc/aubepilot.env | xargs) \\
        .venv/bin/python tools/videos_compacter.py            # liste seulement
    ... tools/videos_compacter.py --appliquer                 # coupe et recompresse
Ne touche qu'au portfolio (portfolio_u*/) et au fil (feed_u*/) : jamais aux
livrables payants (booking_*/) ni aux messages. Met à jour la taille notée
dans pilot_portfolio_items.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
import videos  # noqa: E402


def main(apply: bool) -> None:
    root = config.UPLOAD_DIR
    total_before = total_after = 0
    for folder in sorted(os.listdir(root)):
        if not (folder.startswith("portfolio_u") or folder.startswith("feed_u")):
            continue
        for name in sorted(os.listdir(os.path.join(root, folder))):
            rel = f"{folder}/{name}"
            if not videos.is_video(rel) or ".compact." in name:
                continue
            path = os.path.join(root, rel)
            dur = videos.duration(rel) or 0
            before = os.path.getsize(path)
            line = f"{rel} : {dur:.0f} s, {before >> 20} Mo"
            if apply:
                changed = videos.compact(rel)
                after = os.path.getsize(path)
                if changed:
                    videos.ensure_poster(rel)
                    if folder.startswith("portfolio_u"):
                        import db
                        db.execute("UPDATE pilot_portfolio_items SET size_bytes=? WHERE stored_filename=?",
                                   (after, rel))
                line += f" -> {videos.duration(rel) or 0:.0f} s, {after >> 20} Mo" if changed else " (inchangée)"
                total_after += after
            total_before += before
            print(line, flush=True)
    print(f"Total : {total_before >> 20} Mo" + (f" -> {total_after >> 20} Mo" if apply else " (rien changé, --appliquer pour agir)"))


if __name__ == "__main__":
    main("--appliquer" in sys.argv)
