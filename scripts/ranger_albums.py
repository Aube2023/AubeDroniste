"""Range le portfolio de tous les pilotes en albums (albums.arrange).

Sans danger et rejouable : les albums faits par les pilotes ne changent pas,
aucune photo n'est supprimée. L'envoi de photos le fait déjà tout seul ; ce
script sert aux photos d'avant le 2026-12-29 et après une restauration.

    AUBEPILOT_DATA=/var/lib/aubepilot .venv/bin/python scripts/ranger_albums.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app  # noqa: E402
import albums  # noqa: E402

with app.app_context():
    done = albums.arrange_all()
print(f"{sum(done.values())} album(s) automatique(s), {len(done)} pilote(s)")
