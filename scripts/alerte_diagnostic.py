"""Alerte de diagnostic : un courriel a l'equipe quand quelque chose rate.

Toutes les 15 minutes (minuterie aubepilot-alertes.timer), regroupe dans UN
courriel a CONTACT_EMAIL ce qui n'a pas encore ete signale :
- les envois de fichiers rates (photo de profil, couverture, portfolio,
  messages, Fil), avec le compte, le fichier, le poids et le motif exact ;
- les plantages du site (erreur 500), regroupes par endroit du code, avec
  l'adresse, le nombre de fois et la trace.
Rien de nouveau : aucun courriel. Tout reste visible sur /admin/diagnostic.

    /srv/aubepilot/.venv/bin/python scripts/alerte_diagnostic.py          # envoie
    /srv/aubepilot/.venv/bin/python scripts/alerte_diagnostic.py --dry    # affiche seulement
"""
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from app import app      # noqa: E402
import diagnostic        # noqa: E402
import mailer            # noqa: E402
from config import CONTACT_EMAIL  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("alerte_diagnostic")


def main(dry: bool = False) -> int:
    with app.test_request_context("/"):
        pending = diagnostic.pending_alerts()
        ups, crashes = pending["uploads"], pending["crashes"]
        if not ups and not crashes:
            log.info("rien de nouveau")
            return 0
        for r in ups:
            r["message"] = diagnostic.message(r, "fr")
        parts = []
        if crashes:
            parts.append(f"{sum(c['count'] for c in crashes)} plantage(s)")
        if ups:
            parts.append(f"{len(ups)} envoi(s) raté(s)")
        subject = "[AubePilot] Diagnostic : " + ", ".join(parts)
        if dry:
            log.info("[dry] %s", subject)
            for c in crashes:
                log.info("[dry] plantage %s x%s %s", c["signature"], c["count"], c["path"])
            for r in ups:
                log.info("[dry] envoi %s : %s", r["place"], r["message"])
            return 0
        ok = mailer.send(to=CONTACT_EMAIL, subject=subject, template="diagnostic",
                         context={"uploads": ups, "crashes": crashes, "subject": subject}, async_=False)
        if ok:
            diagnostic.mark_alerted(pending)
            log.info("courriel envoye : %s", subject)
            return 0
        log.warning("courriel non parti, on reessaiera au prochain passage")
        return 1


if __name__ == "__main__":
    sys.exit(main(dry="--dry" in sys.argv))
