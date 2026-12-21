"""Suivi des missions (mission_suivi.py, 2026-12-21) : fermeture « J'ai trouvé
mon pilote » qui coupe les nouveaux contacts, avis aux pilotes, questions
publiques, relance du client, adresse de notification facultative, détails de
vol sur la mission."""
from datetime import datetime, timedelta

import pytest


@pytest.fixture()
def sent(monkeypatch):
    """Capture les courriels (mailer.send) au lieu de les écrire sur disque."""
    import mailer
    box = []

    def _send(*, to, subject, template, context, async_=True, reply_to=""):
        box.append({"to": to, "subject": subject, "template": template, "context": context})
        return True
    monkeypatch.setattr(mailer, "send", _send)
    return box


def _write(c, mission_id, peer_id, body):
    return c.post(f"/missions/{mission_id}/messages", data={"peer_id": peer_id, "body": body})


def test_page_affiche_client_vu_et_nombre_de_pilotes(auth_client, app_ctx, open_mission, pending_bid,
                                                     client_user, make_user):
    import db
    db.execute("UPDATE users SET last_seen_at=datetime('now', '-3 days') WHERE id=?", (client_user["id"],))
    other = make_user("suivi_p2", role="pilot")
    c = auth_client(other["id"])
    _write(c, open_mission, client_user["id"], "Bonjour, je suis disponible pour ce tournage.")
    html = c.get(f"/missions/{open_mission}").data.decode()
    assert "Client vu il y a 3 j" in html
    assert "Pilotes qui ont répondu : 2" in html


def test_fermer_trouve_coupe_les_contacts_et_previent(auth_client, app_ctx, open_mission, pending_bid,
                                                     client_user, pilot_user, make_user, sent):
    import db
    import services
    other = make_user("suivi_p3", role="pilot")
    o = auth_client(other["id"])
    _write(o, open_mission, client_user["id"], "Bonjour, je peux aussi faire cette mission.")
    c = auth_client(client_user["id"])
    r = c.post(f"/missions/{open_mission}/cloturer",
               data={"outcome": "found", "chosen_pilot_id": pilot_user["id"]})
    assert r.status_code == 302
    m = db.fetchone("SELECT status, closed_reason, chosen_pilot_id FROM missions WHERE id=?", (open_mission,))
    assert (m["status"], m["closed_reason"], m["chosen_pilot_id"]) == ("filled", "found", pilot_user["id"])
    # Le devis du pilote choisi reste en attente ; les deux pilotes sont prévenus
    by_to = {s["to"]: s for s in sent}
    assert "choisi" in by_to[pilot_user["email"]]["subject"]
    assert "pourvue" in by_to[other["email"]]["subject"]
    # Plus personne ne recontacte le client, sauf le pilote choisi
    assert not services.can_message(open_mission, other["id"], client_user["id"])
    assert services.can_message(open_mission, pilot_user["id"], client_user["id"])
    o = auth_client(other["id"])
    n = db.fetchone("SELECT COUNT(*) AS n FROM messages WHERE mission_id=?", (open_mission,))["n"]
    r = _write(o, open_mission, client_user["id"], "Encore moi, toujours disponible.")
    assert r.status_code == 302
    assert db.fetchone("SELECT COUNT(*) AS n FROM messages WHERE mission_id=?", (open_mission,))["n"] == n
    # Son ancien fil reste lisible, sans zone d'écriture
    html = o.get(f"/messages/{open_mission}/{client_user['id']}").data.decode()
    assert "je peux aussi faire" in html and 'id="composer"' not in html
    # Un nouveau pilote ne peut ni écrire ni proposer de devis
    late = make_user("suivi_late", role="pilot")
    assert not services.can_write_first(open_mission, late["id"], client_user["id"])
    with pytest.raises(ValueError):
        services.place_bid(open_mission, late["id"], price=900,
                           description="Une proposition tardive mais très complète ici")
    html = auth_client(late["id"]).get(f"/missions/{open_mission}").data.decode()
    assert "Le client a trouvé son pilote" in html


def test_annuler_puis_rouvrir(auth_client, app_ctx, open_mission, pending_bid, client_user, pilot_user, sent):
    import db
    import services
    c = auth_client(client_user["id"])
    c.post(f"/missions/{open_mission}/cloturer", data={"outcome": "cancelled"})
    assert db.fetchone("SELECT status FROM missions WHERE id=?", (open_mission,))["status"] == "cancelled"
    assert db.fetchone("SELECT status FROM bids WHERE id=?", (pending_bid,))["status"] == "rejected"
    assert "annulée" in sent[0]["subject"]
    assert not services.can_message(open_mission, pilot_user["id"], client_user["id"])
    c.post(f"/missions/{open_mission}/rouvrir")
    assert db.fetchone("SELECT status FROM missions WHERE id=?", (open_mission,))["status"] == "open"
    assert services.can_message(open_mission, pilot_user["id"], client_user["id"])


def test_seul_le_client_ferme(auth_client, app_ctx, open_mission, pilot_user):
    p = auth_client(pilot_user["id"])
    assert p.post(f"/missions/{open_mission}/cloturer", data={"outcome": "found"}).status_code == 403
    assert p.post(f"/missions/{open_mission}/rouvrir").status_code == 302


def test_choisi_doit_avoir_repondu(app_ctx, open_mission, client_user, make_user):
    import mission_suivi
    stranger = make_user("suivi_x", role="pilot")
    with pytest.raises(ValueError):
        mission_suivi.close(open_mission, client_user["id"], "found", stranger["id"])


def test_devis_accepte_previent_les_autres(auth_client, app_ctx, open_mission, pending_bid, client_user,
                                           pilot_user, make_user, sent):
    other = make_user("suivi_p4", role="pilot")
    _write(auth_client(other["id"]), open_mission, client_user["id"], "Bonjour, toujours disponible ?")
    c = auth_client(client_user["id"])
    c.post(f"/missions/{open_mission}/accepter/{pending_bid}")
    notices = [s for s in sent if s["template"] == "avis"]
    assert [s["to"] for s in notices] == [other["email"]]
    assert "pourvue" in notices[0]["subject"]


def test_questions_publiques(auth_client, app_ctx, open_mission, client_user, pilot_user, make_user, sent):
    p = auth_client(pilot_user["id"])
    r = p.post(f"/missions/{open_mission}/questions", data={"body": "Faut-il une autorisation de Transports Canada ?"})
    assert r.status_code == 302
    assert sent and sent[-1]["to"] == client_user["email"] and "question" in sent[-1]["subject"].lower()
    # Les coordonnées sont filtrées comme dans la messagerie
    p.post(f"/missions/{open_mission}/questions", data={"body": "Écrivez-moi à pilote@example.com"})
    import mission_suivi
    qs = mission_suivi.questions(open_mission)
    assert len(qs) == 1
    # Le client répond, tout le monde voit la réponse
    c = auth_client(client_user["id"])
    c.post(f"/missions/{open_mission}/questions/{qs[0]['id']}/repondre", data={"answer": "Non, zone non contrôlée."})
    assert sent[-1]["to"] == pilot_user["email"]
    visitor = make_user("suivi_v", role="client")
    html = auth_client(visitor["id"]).get(f"/missions/{open_mission}").data.decode()
    assert "Transports Canada" in html and "zone non contrôlée" in html
    # Un autre utilisateur ne peut pas répondre à la place du client
    r = auth_client(visitor["id"]).post(f"/missions/{open_mission}/questions/{qs[0]['id']}/repondre",
                                        data={"answer": "Je réponds à sa place"})
    assert r.status_code == 403
    # Mission fermée : plus de question
    mission_suivi.close(open_mission, client_user["id"], "cancelled")
    p.post(f"/missions/{open_mission}/questions", data={"body": "Encore une question tardive ?"})
    assert len(mission_suivi.questions(open_mission)) == 1


def test_relance_client(app_ctx, open_mission, pending_bid, client_user, pilot_user):
    import db
    import mission_suivi
    now = datetime.utcnow()
    # Devis tout frais : pas de relance
    assert open_mission not in [i["mission"]["id"] for i in mission_suivi.reminders_due(now)]
    # Devis vieux de 3 jours, client muet : relance
    db.execute("UPDATE bids SET updated_at=datetime('now', '-3 days') WHERE id=?", (pending_bid,))
    due = [i for i in mission_suivi.reminders_due(now) if i["mission"]["id"] == open_mission]
    assert len(due) == 1 and due[0]["waiting"] == 1 and due[0]["client"]["id"] == client_user["id"]
    mission_suivi.mark_reminded(open_mission, 1)
    # Pas deux fois en 4 jours, puis au plus 2 relances
    assert open_mission not in [i["mission"]["id"] for i in mission_suivi.reminders_due(now)]
    later = now + timedelta(days=5)
    assert open_mission in [i["mission"]["id"] for i in mission_suivi.reminders_due(later)]
    mission_suivi.mark_reminded(open_mission, 1)
    db.execute("UPDATE mission_reminders SET sent_at=datetime('now', '-10 days') WHERE mission_id=?", (open_mission,))
    assert open_mission not in [i["mission"]["id"] for i in mission_suivi.reminders_due(now + timedelta(days=20))]


def test_relance_annulee_si_client_a_repondu(app_ctx, open_mission, pending_bid, client_user, pilot_user):
    import db
    import mission_suivi
    import services
    db.execute("UPDATE bids SET updated_at=datetime('now', '-3 days') WHERE id=?", (pending_bid,))
    services.send_message(mission_id=open_mission, sender_user_id=client_user["id"],
                          recipient_user_id=pilot_user["id"], body="Merci, je regarde et je reviens vers vous.")
    assert open_mission not in [i["mission"]["id"] for i in mission_suivi.reminders_due()]


def test_adresse_de_notification(auth_client, app_ctx, client_user, sent):
    import db
    import mailer
    import mission_suivi
    c = auth_client(client_user["id"])
    c.post("/espace/parametres/adresse-avis", data={"notify_email": "autre@example.org"})
    assert sent[-1]["to"] == "autre@example.org"
    # Pas encore confirmée : les avis partent toujours à l'adresse du compte
    assert mailer._addr(client_user) == client_user["email"]
    token = db.fetchone("SELECT notify_email_token FROM users WHERE id=?", (client_user["id"],))["notify_email_token"]
    assert c.get("/adresse-avis/mauvais-jeton-de-test-123456").status_code == 302
    assert mailer._addr(client_user) == client_user["email"]
    c.get(f"/adresse-avis/{token}")
    assert mailer._addr(client_user) == "autre@example.org"
    # Lien à usage unique, et retour à l'adresse du compte
    assert mission_suivi.confirm_notify_email(token) is None
    c.post("/espace/parametres/adresse-avis", data={"clear": "1"})
    assert mailer._addr(client_user) == client_user["email"]


def test_details_de_vol(auth_client, app_ctx, client_user):
    import db
    c = auth_client(client_user["id"])
    r = c.post("/missions/nouvelle", data={
        "title": "Inspection de toiture", "description": "Toiture d'un entrepôt, photos détaillées",
        "mission_type": "inspection", "country": "Canada", "city": "Laval", "currency": "CAD",
        "drone_provider": "pilot", "travel_paid_by": "included",
        "flight_requirements": "Hauteur maximale 60 m, près d'un héliport",
    })
    assert r.status_code == 302
    m = db.fetchone("SELECT * FROM missions WHERE client_user_id=? ORDER BY id DESC LIMIT 1", (client_user["id"],))
    assert (m["drone_provider"], m["travel_paid_by"]) == ("pilot", "included")
    html = c.get(f"/missions/{m['id']}").data.decode()
    assert "Drone fourni par le pilote" in html and "Déplacement compris dans le prix" in html
    assert "près d&#39;un héliport" in html or "près d'un héliport" in html


def test_plusieurs_pilotes(auth_client, app_ctx, client_user, make_user, monkeypatch, sent):
    """Mission qui cherche 2 pilotes : elle reste ouverte après le 1er devis
    accepté, les autres devis restent en attente, puis elle se ferme au 2e."""
    import db
    import mission_suivi
    import services
    mid = services.create_mission(client_user["id"], title="Relevé de deux sites", description="Deux parcs en même temps",
                                  mission_type="immobilier", country="France", city="Paris")
    mission_suivi.set_details(mid, pilots_needed=2)
    bids = []
    for i in range(3):
        p = make_user(f"equipe{i}", role="both")
        services.set_pilot_stripe_account(p["id"], f"acct_fake_eq{p['id']}", charges_enabled=True, payouts_enabled=True)
        bids.append(services.place_bid(mid, p["id"], price=800, description="Relevé complet avec livrables et rapport"))
    services.accept_bid(mid, bids[0], client_user["id"])
    assert db.fetchone("SELECT status FROM missions WHERE id=?", (mid,))["status"] == "open"
    assert [r["status"] for r in db.fetchall("SELECT status FROM bids WHERE mission_id=? ORDER BY id", (mid,))] == \
        ["accepted", "pending", "pending"]
    html = auth_client(client_user["id"]).get(f"/missions/{mid}").data.decode()
    assert "2 pilotes recherchés · 1 retenu(s)" in html
    services.accept_bid(mid, bids[1], client_user["id"])
    assert db.fetchone("SELECT status FROM missions WHERE id=?", (mid,))["status"] == "assigned"
    assert [r["status"] for r in db.fetchall("SELECT status FROM bids WHERE mission_id=? ORDER BY id", (mid,))] == \
        ["accepted", "accepted", "rejected"]


def test_version_affichee(client):
    import content
    html = client.get("/nouveautes").data.decode()
    assert f"Version {content.VERSION}" in html and "plusieurs pilotes" in html
    assert f"Version {content.VERSION}" in client.get("/").data.decode()
