"""Carte de bienvenue des nouveaux pilotes dans Mon espace (app._welcome_card)."""
import html as H

import db


def test_nouveau_pilote_voit_la_bienvenue(auth_client, make_user):
    uid = make_user("nouveau", role="pilot", full_name="Ana Vol")["id"]
    html = H.unescape(auth_client(uid).get("/espace").get_data(as_text=True))
    assert 'class="welcome-card"' in html and "Bienvenue sur AubePilot, Ana." in html
    assert "/espace/hangar" in html and "Faites vérifier votre compte" in html and "forfait Pro d'AubeSite" in html
    # Visite guidée : ses étapes et son script sont dans la page.
    assert 'id="decouverte-data"' in html and "js/decouverte.js" in html and "data-decouverte" in html


def test_client_et_ancien_compte_ne_la_voient_pas(auth_client, make_user):
    cli = make_user("cli", role="client")["id"]
    assert 'class="welcome-card"' not in auth_client(cli).get("/espace").get_data(as_text=True)
    vieux = make_user("vieux", role="pilot")["id"]
    db.execute("UPDATE users SET created_at=datetime('now', '-30 days') WHERE id=?", (vieux,))
    assert 'class="welcome-card"' not in auth_client(vieux).get("/espace").get_data(as_text=True)


def test_c_est_note_la_ferme(auth_client, make_user):
    c = auth_client(make_user("ferme", role="pilot")["id"])
    r = c.post("/espace/bienvenue/fermer")
    assert r.status_code == 302 and "ap_bienvenue=vu" in r.headers.get("Set-Cookie", "")
    c.set_cookie("ap_bienvenue", "vu", domain="localhost.localdomain")
    assert 'class="welcome-card"' not in c.get("/espace").get_data(as_text=True)


def test_paiement_annonce_selon_le_pays(auth_client, make_user):
    ici = make_user("payable", role="pilot", country="Canada")["id"]
    assert "le paiement passe par le site" in auth_client(ici).get("/espace").get_data(as_text=True)
    loin = make_user("ailleurs", role="pilot", country="Inde")["id"]
    html = auth_client(loin).get("/espace").get_data(as_text=True)
    assert "le paiement passe par le site" not in html and "directement par la messagerie" in html


def test_pilote_verifie_voit_son_site_offert(auth_client, make_user):
    uid = make_user("verifie", role="pilot")["id"]
    db.execute("UPDATE users SET is_verified=1 WHERE id=?", (uid,))
    html = H.unescape(auth_client(uid).get("/espace").get_data(as_text=True))
    assert "Créez votre site web" in html and "Faites vérifier votre compte" not in html


def test_politique_nomme_le_cookie_de_bienvenue(client):
    html = H.unescape(client.get("/confidentialite").get_data(as_text=True))
    assert "ap_bienvenue" in html and "visite guidée" in html
