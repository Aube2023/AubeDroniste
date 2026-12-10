"""Rappels d'échéance des brevets et des attestations d'assurance des pilotes.

Chaque jour (minuterie aubepilot-rappels.timer, 13:00 UTC), envoie un courriel
30 jours puis 7 jours avant l'échéance d'un brevet ou de l'attestation RC pro.
Un rappel n'est envoyé qu'une fois par document, par date et par palier
(table expiry_reminders) ; un jour de rattrapage si la minuterie a sauté.

    /srv/aubepilot/.venv/bin/python scripts/remind_expiries.py          # envoie
    /srv/aubepilot/.venv/bin/python scripts/remind_expiries.py --dry    # liste seulement
"""
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from app import app  # noqa: E402
import mailer        # noqa: E402
import reference     # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("remind_expiries")


def main(dry: bool = False) -> int:
    with app.test_request_context("/"):
        due = reference.expiry_reminders_due()
        sent = 0
        for item in due:
            label = f"{item['kind']} #{item['ref_id']} user={item['user']['id']} J-{item['step']} ({item['expires_at']})"
            if dry:
                log.info("[dry] %s", label)
                continue
            ok = mailer.send_expiry_reminder(
                pilot=item["user"], kind=item["kind"], title=item["title"],
                expires_at=item["expires_at"], step=item["step"], async_=False)
            if ok:
                reference.mark_reminder_sent(item)
                sent += 1
                log.info("envoyé %s", label)
            else:
                log.warning("échec %s (réessayé demain)", label)
        log.info("%d rappel(s) dû(s), %d envoyé(s)", len(due), sent)
    return 0


if __name__ == "__main__":
    sys.exit(main(dry="--dry" in sys.argv))
