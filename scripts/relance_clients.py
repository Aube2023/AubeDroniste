"""Relance des clients qui laissent des pilotes sans reponse.

Chaque jour (minuterie aubepilot-relances.timer, 14:00 UTC), pour chaque
mission ouverte dont au moins un pilote attend le client depuis plus de 48 h
(devis en attente ou message sans reponse), un courriel rappelle au client
qu'il a des reponses a lire. Au plus 2 relances par mission, 4 jours d'ecart,
rien sur une mission de plus de 60 jours (mission_suivi.reminders_due).
La preference « Nouveau message dans une mission » du client la coupe.

    /srv/aubepilot/.venv/bin/python scripts/relance_clients.py          # envoie
    /srv/aubepilot/.venv/bin/python scripts/relance_clients.py --dry    # liste seulement
"""
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from app import app      # noqa: E402
import mailer            # noqa: E402
import mission_suivi     # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("relance_clients")


def main(dry: bool = False) -> int:
    with app.test_request_context("/"):
        due = mission_suivi.reminders_due()
        sent = 0
        for item in due:
            m, client, n = item["mission"], item["client"], item["waiting"]
            label = f"mission #{m['id']} client={client['id']} pilotes en attente={n}"
            if dry:
                log.info("[dry] %s", label)
                continue
            ok = mailer.send_notice(
                client, subject_key="suivi.mail_remind_subject", title_key="suivi.mail_remind_title",
                body_key="suivi.mail_remind_body", button_key="suivi.see_mission",
                link=f"/missions/{m['id']}", async_=False, title=m["title"], n=n)
            if ok:
                mission_suivi.mark_reminded(m["id"], n)
                sent += 1
                log.info("envoyé %s", label)
            else:
                log.info("pas envoyé %s (préférence coupée ou échec)", label)
                # Préférence coupée : on compte la relance pour ne pas retenter chaque jour.
                if not mailer._wants(client, "notify_messages"):
                    mission_suivi.mark_reminded(m["id"], n)
        log.info("%d relance(s) due(s), %d envoyée(s)", len(due), sent)
    return 0


if __name__ == "__main__":
    sys.exit(main(dry="--dry" in sys.argv))
