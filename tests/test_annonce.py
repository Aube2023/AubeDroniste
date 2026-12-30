"""Annonce de la plateforme : publication d'un admin montrée partout (bandeau sur
chaque page + en tête du Fil), demande de Nicolas du 2026-12-27."""
import html as H

import pytest

import db
import feed

TEXTE = "Du nouveau pour vous sur AubePilot\n\nLes pilotes vérifiés ont maintenant deux sites web offerts."


def _admin(make_user):
    uid = make_user("chef", role="pilot", full_name="Nicolas Breidi")["id"]
    db.execute("UPDATE users SET is_admin=1 WHERE id=?", (uid,))
    return uid


def _vider():
    db.execute("UPDATE feed_posts SET announced_at=NULL")


@pytest.fixture(autouse=True)
def _menage(app_ctx):
    """La base de test est partagée : on retire les publications créées ici
    (d'autres essais attendent un Fil vide)."""
    avant = db.fetchone("SELECT COALESCE(MAX(id), 0) m FROM feed_posts")["m"]
    yield
    db.execute("DELETE FROM feed_posts WHERE id > ?", (avant,))


def test_admin_publie_une_annonce_vue_partout(auth_client, make_user):
    _vider()
    c = auth_client(_admin(make_user))
    page = H.unescape(c.get("/fil").get_data(as_text=True))
    assert 'name="annonce"' in page
    r = c.post("/fil", data={"body": TEXTE, "annonce": "1"})
    assert r.status_code == 302
    ann = feed.current_announcement()
    assert ann and ann["title"] == "Du nouveau pour vous sur AubePilot"
    # Bandeau sur les autres pages, pour un visiteur non connecté aussi.
    c.cookie_jar.clear() if hasattr(c, "cookie_jar") else None
    for url in ("/", "/pilotes", "/missions"):
        h = H.unescape(c.get(url).get_data(as_text=True))
        assert 'class="annonce-bar"' in h and "Du nouveau pour vous sur AubePilot" in h, url
        assert f'/fil/{ann["id"]}' in h and "ap_annonce_fermee" in h
    # En tête du Fil, une seule fois, et pas de bandeau en double.
    fil = H.unescape(c.get("/fil").get_data(as_text=True))
    assert 'class="annonce-pin"' in fil and 'class="annonce-bar"' not in fil
    assert fil.count(f'id="post-{ann["id"]}"') == 1


def test_un_pilote_ordinaire_ne_fait_pas_d_annonce(auth_client, make_user):
    _vider()
    c = auth_client(make_user("simple", role="pilot")["id"])
    assert 'name="annonce"' not in c.get("/fil").get_data(as_text=True)
    c.post("/fil", data={"body": "Mon nouveau drone", "annonce": "1"})
    assert feed.current_announcement() is None
    pid = db.fetchone("SELECT MAX(id) m FROM feed_posts")["m"]
    assert c.post(f"/fil/{pid}/annonce", data={"on": "1"}).status_code == 403


def test_retirer_et_expiration(auth_client, make_user):
    _vider()
    c = auth_client(_admin(make_user))
    c.post("/fil", data={"body": TEXTE, "annonce": "1"})
    pid = feed.current_announcement()["id"]
    c.post(f"/fil/{pid}/annonce", data={"on": "0"})
    assert feed.current_announcement() is None
    c.post(f"/fil/{pid}/annonce", data={"on": "1"})
    assert feed.current_announcement()["id"] == pid
    db.execute("UPDATE feed_posts SET announced_at=datetime('now', '-31 days') WHERE id=?", (pid,))
    assert feed.current_announcement() is None
    assert 'class="annonce-bar"' not in c.get("/").get_data(as_text=True)


def test_titre_coupe_proprement():
    long = "Mot " * 60
    t = feed.announcement_title("\n\n" + long)
    assert len(t) <= feed.ANNOUNCE_TITLE_MAX + 1 and t.endswith("…")


def test_politique_nomme_l_annonce_fermee(client):
    h = H.unescape(client.get("/confidentialite").get_data(as_text=True))
    assert "dernière annonce de la plateforme" in h and "Version 1.20" in h


def test_langue_de_l_annonce_reconnue():
    assert feed.guess_lang(TEXTE) == "fr"
    en = "New for pilots on AubePilot\n\nWe have improved the site and opened up several things for you: your 3D hangar is in My space."
    assert feed.guess_lang(en) == "en"
    assert feed.guess_lang("AubePilot 2026") == "fr"   # trop court : langue du site par défaut


def test_annonce_lue_le_bandeau_disparait(auth_client, make_user):
    """Lue = page de l'annonce ouverte ou clic sur « Lire » : son numéro est
    retenu comme pour une annonce fermée (plus de bandeau sur cet appareil)."""
    _vider()
    c = auth_client(_admin(make_user))
    c.post("/fil", data={"body": TEXTE, "annonce": "1"})
    ann = feed.current_announcement()
    page = H.unescape(c.get(f"/fil/{ann['id']}").get_data(as_text=True))
    assert f"localStorage.setItem('ap_annonce_fermee', '{ann['id']}')" in page
    # Sur les autres pages, le clic sur le titre ou « Lire » retient aussi l'annonce.
    h = H.unescape(c.get("/pilotes").get_data(as_text=True))
    assert "querySelectorAll('.annonce-text, .annonce-read')" in h
    # Une publication ordinaire ne touche pas au bandeau.
    c.post("/fil", data={"body": "Une publication ordinaire du jour"})
    autre = db.fetchone("SELECT MAX(id) m FROM feed_posts")["m"]
    assert autre != ann["id"]
    assert "ap_annonce_fermee" not in c.get(f"/fil/{autre}").get_data(as_text=True)
