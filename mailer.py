"""Mailer AubePilot — SMTP en prod, dump local en dev.

Configuration via variables d'environnement :
  SMTP_HOST       (vide = mode dev, dump dans data/mail/*.eml)
  SMTP_PORT       587
  SMTP_USER       (optionnel selon serveur)
  SMTP_PASSWORD   (optionnel)
  SMTP_TLS        "1" (defaut) | "0"
  SMTP_FROM       no-reply@aubeetoilee.com
  SMTP_FROM_NAME  "AubePilot"

Les emails transactionnels sont **bilingues** (FR puis EN dans le meme
message) afin que le destinataire voie sa langue quel que soit son
parametrage cote serveur.

Ne casse jamais le flux metier en cas d'echec : on log et on retourne
False, l'inscription / la mission / l'enchere se poursuit normalement.
"""
import logging
import os
import re
import smtplib
import threading
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from typing import Optional

from flask import current_app, render_template
from jinja2 import TemplateNotFound

import i18n
from config import MAIL_DUMP_DIR, SITE_URL

log = logging.getLogger("aubepilot.mailer")


def _smtp_config() -> dict:
    return {
        "host":      os.environ.get("SMTP_HOST", "").strip(),
        "port":      int(os.environ.get("SMTP_PORT", "587")),
        "user":      os.environ.get("SMTP_USER", "").strip(),
        "password":  os.environ.get("SMTP_PASSWORD", ""),
        "from_email":os.environ.get("SMTP_FROM", "no-reply@aubeetoilee.com"),
        "from_name": os.environ.get("SMTP_FROM_NAME", "AubePilot"),
        "tls":       os.environ.get("SMTP_TLS", "1") == "1",
    }


def _strip_html(html: str) -> str:
    """Fallback texte si .txt est absent : strip naif des tags."""
    text = re.sub(r"<style.*?</style>", "", html, flags=re.S | re.I)
    text = re.sub(r"<script.*?</script>", "", text, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</p>", "\n\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _build_message(*, to: str, subject: str, template: str,
                   context: dict, cfg: dict,
                   reply_to: str = "") -> EmailMessage:
    ctx = dict(context)
    ctx.setdefault("site_url", SITE_URL)
    ctx.setdefault("year", datetime.now().year)
    # double rendu : on rend explicitement chaque langue pour le contenu bilingue
    ctx.setdefault("lang_blocks", [
        {"lang": "fr", "T": lambda k, **kw: i18n.t(k, lang="fr", **kw)},
        {"lang": "en", "T": lambda k, **kw: i18n.t(k, lang="en", **kw)},
    ])

    html_body = render_template(f"emails/{template}.html", **ctx)
    try:
        text_body = render_template(f"emails/{template}.txt", **ctx)
    except TemplateNotFound:
        text_body = _strip_html(html_body)

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((cfg["from_name"], cfg["from_email"]))
    msg["To"] = to
    if reply_to and "@" in reply_to:
        msg["Reply-To"] = reply_to
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain="aubeetoilee.com")
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")
    return msg


def _dump_local(msg: EmailMessage, to: str) -> bool:
    try:
        os.makedirs(MAIL_DUMP_DIR, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        safe_to = re.sub(r"[^a-zA-Z0-9._-]", "_", to)[:60]
        path = os.path.join(MAIL_DUMP_DIR, f"{ts}-{safe_to}.eml")
        with open(path, "wb") as f:
            f.write(bytes(msg))
        log.info("[dev] email dumped: %s", path)
        return True
    except OSError as exc:
        log.error("[dev] dump failed: %s", exc)
        return False


def _send_via_smtp(msg: EmailMessage, cfg: dict) -> bool:
    try:
        with smtplib.SMTP(cfg["host"], cfg["port"], timeout=20) as s:
            s.ehlo()
            if cfg["tls"]:
                s.starttls(); s.ehlo()
            if cfg["user"]:
                s.login(cfg["user"], cfg["password"])
            s.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError) as exc:
        log.error("SMTP failed (%s:%s) -> %s", cfg["host"], cfg["port"], exc)
        return False


def send(*, to: str, subject: str, template: str, context: dict,
         async_: bool = True, reply_to: str = "") -> bool:
    """Envoie un email (HTML + texte). Retourne True si l'envoi (ou le dump)
    a reussi, False sinon. Ne leve jamais.

    En mode async (defaut), l'envoi part dans un thread daemon : la requete
    HTTP n'attend pas le SMTP.
    """
    if not to or "@" not in to:
        log.warning("send: destinataire invalide '%s'", to)
        return False

    cfg = _smtp_config()
    try:
        msg = _build_message(
            to=to, subject=subject, template=template,
            context=context, cfg=cfg, reply_to=reply_to,
        )
    except Exception as exc:  # rendu template defectueux
        log.error("template '%s' invalide: %s", template, exc)
        return False

    def _do() -> bool:
        if not cfg["host"]:
            return _dump_local(msg, to)
        return _send_via_smtp(msg, cfg)

    if async_:
        # On capture le contexte d'app avant de quitter le request handler
        # (render_template a deja eu lieu, plus besoin du contexte ici).
        threading.Thread(target=_do, daemon=True).start()
        return True
    # Synchrone : l'appelant veut savoir si le courriel est reellement parti
    # (formulaire contact, reponse admin) — un SMTP en panne renvoie False.
    return _do()


# ---------------------------------------------------------------------------
# Helpers metier — appeles depuis auth.py et services.py
# ---------------------------------------------------------------------------

def send_welcome(user: dict) -> bool:
    return send(
        to=_addr(user),
        subject=i18n.t("email.welcome.subject"),
        template="welcome",
        context={"user": user},
    )


def _wants(user: dict, key: str) -> bool:
    """Prefs courriel du compte (parametres) ; True par defaut."""
    try:
        import services
        return services.wants_notification((user or {}).get("id"), key)
    except Exception:
        return True


def _addr(user: dict) -> str:
    """Adresse des avis d'un compte : son adresse de notification confirmee
    (Parametres, mission_suivi.py), sinon celle du compte."""
    try:
        import mission_suivi
        return mission_suivi.notify_address(user)
    except Exception:
        return (user or {}).get("email") or ""


def send_notice(user: dict, *, subject_key: str, title_key: str, body_key: str,
                link: str, button_key: str = "messages.open", quote: str = "",
                pref: str = "notify_messages", async_: bool = True, to: str = "", **kw) -> bool:
    """Avis court d'une mission (fermeture, pilote choisi, question, reponse,
    relance) : titre, paragraphe, citation facultative et bouton, dans la
    langue du destinataire, sinon en francais et en anglais. `pref` = la
    preference courriel qui le coupe (None : toujours envoye)."""
    if pref and not _wants(user, pref):
        return False
    lang = _recipient_lang(user) if (user or {}).get("id") else None
    langs = [lang] if lang else ["fr", "en"]
    blocks = [{"lang": l, "dir": i18n.lang_dir(l),
               "title": i18n.t(title_key, lang=l, **kw),
               "body": i18n.t(body_key, lang=l, **kw),
               "button": i18n.t(button_key, lang=l)} for l in langs]
    subject = " / ".join(dict.fromkeys(i18n.t(subject_key, lang=l, **kw) for l in langs))
    return send(
        to=to or _addr(user), subject=subject, template="avis",
        context={"blocks": blocks, "link": link, "quote": quote},
        async_=async_,
    )


def send_new_bid(client: dict, mission: dict, bid: dict, pilot: dict) -> bool:
    if not _wants(client, "notify_bids"):
        return False
    return send(
        to=_addr(client),
        subject=i18n.t("email.new_bid.subject", title=mission["title"]),
        template="new_bid",
        context={"client": client, "mission": mission, "bid": bid, "pilot": pilot},
    )


def send_bid_accepted(pilot: dict, mission: dict, booking: dict, client: dict) -> bool:
    return send(
        to=_addr(pilot),
        subject=i18n.t("email.bid_accepted.subject", title=mission["title"]),
        template="bid_accepted",
        context={"pilot": pilot, "mission": mission, "booking": booking, "client": client},
    )


# Pays ou une seule langue du site s'impose, pour les comptes qui n'ont pas
# choisi la leur (Parametres). Pays a plusieurs langues (Canada, Suisse,
# Belgique, Inde...) : absents, l'avis reste en francais et en anglais.
_COUNTRY_LANG = {
    **dict.fromkeys(("Argentine", "Bolivie", "Chili", "Colombie", "Costa Rica", "Cuba",
                     "Équateur", "Espagne", "Guatemala", "Honduras", "Mexique", "Nicaragua",
                     "Panama", "Paraguay", "Pérou", "République dominicaine", "Salvador",
                     "Uruguay", "Venezuela"), "es"),
    **dict.fromkeys(("Brésil", "Portugal", "Angola", "Mozambique"), "pt"),
    **dict.fromkeys(("États-Unis", "Royaume-Uni", "Irlande", "Australie", "Nouvelle-Zélande"), "en"),
    "France": "fr", "Allemagne": "de", "Autriche": "de", "Italie": "it", "Pays-Bas": "nl",
    "Pologne": "pl", "Roumanie": "ro", "Grèce": "el", "Suède": "sv", "Danemark": "da",
    "Hongrie": "hu", "Turquie": "tr", "Viêt Nam": "vi", "Vietnam": "vi", "Japon": "ja",
    "Corée du Sud": "ko", "Indonésie": "id", "Thaïlande": "th", "Somalie": "so",
}


def _recipient_lang(user: dict):
    """Langue du destinataire : celle de son compte, sinon celle de son pays,
    sinon None (avis bilingue francais et anglais)."""
    try:
        import db
        row = db.fetchone("SELECT lang, country FROM users WHERE id=?", ((user or {}).get("id"),))
    except Exception:
        return None
    if not row:
        return None
    lang = row["lang"] or _COUNTRY_LANG.get((row["country"] or "").strip())
    return lang if lang in i18n.SUPPORTED else None


def _lang_context(lang) -> dict:
    if not lang:
        return {"lx": None}
    return {"lx": lang, "lx_dir": i18n.lang_dir(lang),
            "TX": lambda k, **kw: i18n.t(k, lang=lang, **kw)}


def send_new_message(recipient: dict, sender: dict, mission: dict, body: str) -> bool:
    if not _wants(recipient, "notify_messages"):
        return False
    lang = _recipient_lang(recipient)
    return send(
        to=_addr(recipient),
        subject=i18n.t("email.new_message.subject", lang=lang, title=mission["title"]),
        template="new_message",
        context={"recipient": recipient, "sender": sender,
                 "mission": mission, "body": body, **_lang_context(lang)},
    )


def send_new_contact_message(recipient: dict, sender: dict, body: str,
                             thread_path: str) -> bool:
    """Premier contact depuis la fiche d'un pilote (avant toute mission) :
    meme preference courriel que les messages de mission."""
    if not _wants(recipient, "notify_messages"):
        return False
    lang = _recipient_lang(recipient)
    return send(
        to=_addr(recipient),
        subject=i18n.t("contact.email_subject", lang=lang, name=sender["full_name"]),
        template="new_contact_message",
        context={"recipient": recipient, "sender": sender, "body": body,
                 "thread_path": thread_path, **_lang_context(lang)},
    )


def send_feed_comment(recipient: dict, sender: dict, post_id: int, body: str) -> bool:
    """Quelqu'un a commente une publication du fil : meme preference courriel
    que la messagerie."""
    if not _wants(recipient, "notify_messages"):
        return False
    return send(
        to=_addr(recipient),
        subject=f"{sender.get('full_name') or sender.get('username')} a commenté votre publication · commented on your post",
        template="feed_comment",
        context={"recipient": recipient, "sender": sender, "post_id": post_id, "body": body[:600]},
    )


def send_bid_rejected(pilot: dict, mission: dict, bid: dict,
                      client: dict, reason: str = "") -> bool:
    """Notifie le pilote que son devis a ete refuse par le client.
    Le pilote peut alors reviser et resoumettre une nouvelle version."""
    return send(
        to=_addr(pilot),
        subject=f"Devis refuse / Bid declined, {mission['title']}",
        template="bid_rejected",
        context={"pilot": pilot, "mission": mission, "bid": bid,
                 "client": client, "reason": reason or ""},
    )


def send_bid_revised(client: dict, mission: dict, bid: dict, pilot: dict) -> bool:
    """Notifie le client que le pilote a soumis une version revisee
    de son devis (revision_no > 1)."""
    if not _wants(client, "notify_bids"):
        return False
    return send(
        to=_addr(client),
        subject=f"Devis revise / Revised bid, {mission['title']}",
        template="bid_revised",
        context={"client": client, "mission": mission, "bid": bid,
                 "pilot": pilot},
    )


def send_pilot_stripe_required(pilot: dict, mission: dict, booking: dict,
                               client: dict) -> bool:
    """Relance le pilote dont le compte Stripe n'est pas finalise apres
    qu'un client a tente de payer la mission."""
    return send(
        to=_addr(pilot),
        subject=f"Action requise / Action required, {mission['title']}",
        template="pilot_stripe_required",
        context={"pilot": pilot, "mission": mission, "booking": booking,
                 "client": client},
    )


def send_mission_alerts(pilots: list, mission: dict, cap: int = 200) -> int:
    """Previent les pilotes disponibles qu'une mission vient d'etre publiee
    dans leur rayon. Tout part dans **un seul** thread de fond (contexte
    d'app pousse a la main) : la requete HTTP n'attend ni le rendu ni le
    SMTP, et on evite d'ouvrir un thread par destinataire.

    `mission` ne doit contenir que des infos publiques (titre, ville,
    budget) : l'identite du client reste anonyme avant tout paiement."""
    pilots = [p for p in (pilots or []) if p.get("email")][:cap]
    if not pilots:
        return 0
    app = current_app._get_current_object()

    def _run():
        with app.app_context():
            for p in pilots:
                try:
                    send(
                        to=_addr(p),
                        subject=f"Nouvelle mission / New mission, {mission['title']}",
                        template="mission_alert",
                        context={"pilot": p, "mission": mission,
                                 "distance_km": p.get("distance_km")},
                        async_=False,
                    )
                except Exception as exc:  # un envoi rate ne bloque pas les autres
                    log.warning("alerte mission -> %s echouee: %s",
                                p.get("email"), exc)

    threading.Thread(target=_run, daemon=True).start()
    return len(pilots)


def send_mission_request(pilot: dict, mission: dict, package: Optional[dict] = None,
                         async_: bool = True) -> bool:
    """Previent le pilote qu'un client l'a designe depuis sa fiche (bouton
    « Contacter ce pilote » ou « Réserver » un forfait). Envoye meme si le
    pilote a coupe les alertes de rayon : c'est une demande nominative, pas
    une diffusion. `mission` : infos publiques seulement (client anonyme)."""
    if not pilot or not pilot.get("email"):
        return False
    return send(
        to=_addr(pilot),
        subject=f"Demande directe / Direct request, {mission['title']}",
        template="mission_request",
        context={"pilot": pilot, "mission": mission, "package": package},
        async_=async_,
    )


def send_opportunity_digest(pilots: list, items: list, cap: int = 500) -> int:
    """Courriel hebdomadaire : les nouveaux appels d'offres publics et emplois du pays du
    pilote (opportunites.py). Synchrone (appele par un script planifie).
    Meme reglage d'abonnement que les alertes de mission (notify_alerts)."""
    pilots = [p for p in (pilots or []) if p.get("email")][:cap]
    if not pilots or not items:
        return 0
    sent = 0
    for p in pilots:
        try:
            if send(to=_addr(p),
                    subject=f"Opportunités drone de la semaine / This week's drone tenders and jobs ({len(items)})",
                    template="opportunities_digest",
                    context={"pilot": p, "items": items, "count": len(items)},
                    async_=False):
                sent += 1
        except Exception as exc:
            log.warning("digest opportunites -> %s echoue: %s", p.get("email"), exc)
    return sent


# ---------------------------------------------------------------------------
# Formulaire de contact public (/contact)
# ---------------------------------------------------------------------------

def send_contact_message(*, to: str, name: str, email: str, topic: str,
                         body: str, user: Optional[dict] = None,
                         ip: str = "", async_: bool = True) -> bool:
    """Transmet un message du formulaire /contact a l'equipe. Reply-To =
    l'expediteur pour repondre d'un clic depuis la boite. En synchrone
    (`async_=False`), le retour dit si le courriel est reellement parti."""
    return send(
        to=to,
        subject=f"[Contact] {topic} — {name}",
        template="contact_message",
        context={"name": name, "email": email, "topic": topic, "body": body,
                 "user": user, "ip": ip},
        reply_to=email, async_=async_,
    )


def send_contact_reply(*, to: str, name: str, topic: str, original_body: str,
                       reply_body: str, original_date: str = "") -> bool:
    """Reponse de l'equipe (back-office) a un message /contact. Synchrone :
    l'admin doit savoir si le courriel est parti. Reply-To = boite contact."""
    from config import CONTACT_EMAIL
    return send(
        to=to,
        subject=f"Re: {topic} — AubePilot",
        template="contact_reply",
        context={"name": name, "topic": topic, "original_body": original_body,
                 "reply_body": reply_body, "original_date": original_date,
                 "contact_email": CONTACT_EMAIL},
        reply_to=CONTACT_EMAIL, async_=False,
    )


def send_contact_ack(*, to: str, name: str, topic: str, body: str,
                     reply_hours: int = 24) -> bool:
    """Accuse de reception bilingue a l'expediteur (copie de son message)."""
    return send(
        to=to,
        subject="Message bien reçu / Message received — AubePilot",
        template="contact_ack",
        context={"name": name, "topic": topic, "body": body,
                 "reply_hours": reply_hours},
    )


def send_booking_cancelled_by_pilot(*, client: dict, pilot: dict, booking: dict,
                                    refund_amount: float, reason: str = "") -> bool:
    """Le pilote s'est desiste : previent le client (remboursement integral si
    paye, mission remise en ligne pour choisir un autre devis)."""
    return send(
        to=_addr(client),
        subject=f"Pilote désisté / Pilot withdrew, {booking.get('mission_title') or 'AubePilot'}",
        template="booking_cancelled_by_pilot",
        context={"client": client, "pilot": pilot, "booking": booking,
                 "refund_amount": refund_amount, "reason": reason},
    )


def send_payment_reminder(*, client: dict, pilot: dict, booking: dict, expire_days: int) -> bool:
    """Le client a accepte un devis mais n'a pas paye : une seule relance."""
    return send(
        to=_addr(client),
        subject=f"Votre réservation attend le paiement / Your booking is awaiting payment, {booking.get('mission_title') or 'AubePilot'}",
        template="payment_reminder",
        context={"client": client, "pilot": pilot, "booking": booking, "expire_days": expire_days},
    )


def send_booking_expired(*, client: dict, pilot: dict, booking: dict, days: int) -> bool:
    """Reservation jamais payee, close automatiquement : on previent les deux."""
    ok = True
    for who, other, role in ((client, pilot, "client"), (pilot, client, "pilot")):
        if who.get("email"):
            ok = send(
                to=_addr(who),
                subject=f"Réservation expirée / Booking expired, {booking.get('mission_title') or 'AubePilot'}",
                template="booking_expired",
                context={"who": who, "other": other, "role": role, "booking": booking, "days": days},
            ) and ok
    return ok


def send_booking_settled_offline(*, pilot: dict, booking: dict) -> bool:
    """Le client declare avoir regle en direct : le pilote doit le savoir."""
    return send(
        to=_addr(pilot),
        subject="Règlement confirmé en direct / Direct payment confirmed — AubePilot",
        template="booking_settled_offline",
        context={"pilot": pilot, "booking": booking},
    )


def send_insurance_reviewed(*, pilot: dict, decision: str, note: str = "",
                            company: str = "", is_valid: bool = False) -> bool:
    """Resultat de la revue de l'attestation RC pro (verifiee / refusee)."""
    ok = decision == "verified"
    return send(
        to=_addr(pilot),
        subject=("Assurance vérifiée / Insurance verified — AubePilot" if ok
                 else "Attestation refusée / Certificate declined — AubePilot"),
        template="insurance_reviewed",
        context={"pilot": pilot, "decision": decision, "note": note,
                 "company": company, "is_valid": is_valid},
    )


def send_certification_reviewed(*, pilot: dict, cert: dict, decision: str,
                                note: str = "", profile_verified: bool = False) -> bool:
    """Resultat de la revue d'un justificatif de brevet (verifie / refuse)."""
    ok = decision == "verified"
    return send(
        to=_addr(pilot),
        subject=(f"Brevet vérifié / Licence verified — {cert.get('title') or ''}" if ok
                 else f"Justificatif refusé / Document declined — {cert.get('title') or ''}"),
        template="certification_reviewed",
        context={"pilot": pilot, "cert": cert, "decision": decision,
                 "note": note, "profile_verified": profile_verified},
    )


def send_expiry_reminder(*, pilot: dict, kind: str, title: str, expires_at: str,
                         step: int, async_: bool = True) -> bool:
    """Rappel 30 j / 7 j avant l'echeance d'un brevet ou de l'attestation RC pro
    (scripts/remind_expiries.py). async_=False depuis le script : sinon le
    processus se termine avant que le fil d'envoi ait parle au serveur SMTP."""
    what_fr = "votre brevet" if kind == "cert" else "votre assurance RC pro"
    what_en = "your licence" if kind == "cert" else "your liability insurance"
    return send(
        to=_addr(pilot),
        subject=(f"Échéance dans {step} jours : {what_fr} / "
                 f"{what_en.capitalize()} expires in {step} days — AubePilot"),
        template="expiry_reminder",
        context={"pilot": pilot, "kind": kind, "title": title, "expires_at": expires_at,
                 "step": step, "what_fr": what_fr, "what_en": what_en},
        async_=async_,
    )
