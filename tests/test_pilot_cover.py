"""Image de couverture : bandeau paysage en haut de la fiche publique, à côté
de la photo de profil. Téléversée depuis l'espace pilote, servie par /media,
remplacée puis retirée du disque, prioritaire pour l'aperçu partagé."""
import os
from io import BytesIO

from config import UPLOAD_DIR

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82")


def _upload(c, name="vue.png", data=PNG):
    return c.post("/espace/pilote/couverture", data={"cover": (BytesIO(data), name)},
                  content_type="multipart/form-data", follow_redirects=True)


def test_couverture_televersee_affichee_remplacee_retiree(make_user, auth_client, app_ctx, client):
    import db
    u = make_user("cover_pilote", role="pilot")
    c = auth_client(u["id"])

    # Sans couverture : paysage tout fait par défaut (presets.py), formulaire présent.
    import presets
    html = client.get(f"/pilotes/{u['id']}").data.decode()
    assert "/static/img/" + presets.default_cover(u["id"]) in html
    edit = c.get("/espace/pilote").data.decode()
    assert 'action="/espace/pilote/couverture"' in edit and 'action="/espace/pilote/couverture/modele"' in edit

    r = _upload(c)
    assert r.status_code == 200 and "Image de couverture mise à jour." in r.data.decode()
    row = db.fetchone("SELECT cover_path, avatar_path FROM users WHERE id=?", (u["id"],))
    assert row["cover_path"].startswith(f"uploads/cover_u{u['id']}_") and row["cover_path"].endswith(".png")
    assert row["avatar_path"] is None                      # la photo de profil n'est pas touchée
    first = row["cover_path"]
    assert os.path.exists(os.path.join(UPLOAD_DIR, first[8:]))

    # Fiche publique : bandeau + photo qui chevauche ; /media sert le fichier.
    html = client.get(f"/pilotes/{u['id']}").data.decode()
    assert 'class="flightbook-hero has-cover"' in html
    assert '<div class="flightbook-cover">' in html and "/media/" + first[8:] in html
    assert client.get("/media/" + first[8:]).status_code == 200
    # og:image = la couverture (paysage) avant tout.
    assert 'property="og:image" content="' in html and first[8:] in html.split('property="og:image"')[1][:200]

    # Remplacement : l'ancienne RESTE (« Mes photos », règle de Nicolas 2026-12-12).
    import time as _t
    _t.sleep(1.05)                                   # nom horodaté à la seconde
    r = _upload(c, name="autre.jpg")
    assert r.status_code == 200
    second = db.fetchone("SELECT cover_path FROM users WHERE id=?", (u["id"],))["cover_path"]
    assert second != first and second.endswith(".png")   # format selon le contenu
    assert os.path.exists(os.path.join(UPLOAD_DIR, first[8:]))
    assert os.path.exists(os.path.join(UPLOAD_DIR, second[8:]))
    edit = c.get("/espace/pilote").data.decode()
    assert "Mes photos" in edit and first in edit and second in edit

    # Remettre l'ancienne en un clic.
    c.post("/espace/pilote/photos/cover/remettre", data={"photo": first})
    assert db.fetchone("SELECT cover_path FROM users WHERE id=?", (u["id"],))["cover_path"] == first

    # Retrait : la fiche n'affiche plus de photo, mais le fichier est gardé.
    r = c.post("/espace/pilote/couverture/supprimer", follow_redirects=True)
    assert "Image de couverture retirée." in r.data.decode()
    assert db.fetchone("SELECT cover_path FROM users WHERE id=?", (u["id"],))["cover_path"] is None
    assert os.path.exists(os.path.join(UPLOAD_DIR, first[8:]))

    # Suppression pour de bon : seulement par le bouton dédié.
    r = c.post("/espace/pilote/photos/cover/supprimer", data={"photo": second}, follow_redirects=True)
    assert "Photo supprimée." in r.data.decode()
    assert not os.path.exists(os.path.join(UPLOAD_DIR, second[8:]))
    assert "/static/img/preset/couvertures/" in client.get(f"/pilotes/{u['id']}").data.decode()


def test_couverture_refuse_pdf_et_fichier_manquant(make_user, auth_client, app_ctx):
    import db
    u = make_user("cover_refus", role="pilot")
    c = auth_client(u["id"])
    r = _upload(c, name="doc.pdf", data=b"%PDF-1.4")
    assert "le format .pdf n&#39;est pas accepté" in r.data.decode()
    r = c.post("/espace/pilote/couverture", data={}, content_type="multipart/form-data", follow_redirects=True)
    assert "Aucun fichier sélectionné." in r.data.decode()
    assert db.fetchone("SELECT cover_path FROM users WHERE id=?", (u["id"],))["cover_path"] is None


def test_couverture_exige_connexion(client):
    r = client.post("/espace/pilote/couverture", data={"cover": (BytesIO(PNG), "x.png")},
                    content_type="multipart/form-data")
    assert r.status_code in (302, 401, 403)


def test_media_sert_la_couverture_mais_pas_un_faux_prefixe(client):
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    with open(os.path.join(UPLOAD_DIR, "cover_u1_123.png"), "wb") as f:
        f.write(PNG)
    assert client.get("/media/cover_u1_123.png").status_code == 200
    # `cover_` sans identifiant d'utilisateur reste hors liste blanche.
    with open(os.path.join(UPLOAD_DIR, "cover_secret.png"), "wb") as f:
        f.write(PNG)
    assert client.get("/media/cover_secret.png").status_code == 404


def test_suppression_du_compte_efface_la_couverture(make_user, auth_client, app_ctx):
    import db
    import services
    u = make_user("cover_purge", role="pilot")
    _upload(auth_client(u["id"]))
    rel = db.fetchone("SELECT cover_path FROM users WHERE id=?", (u["id"],))["cover_path"]
    path = os.path.join(UPLOAD_DIR, rel[8:])
    assert os.path.exists(path)
    assert services.delete_account(u["id"])["ok"]
    assert db.fetchone("SELECT cover_path FROM users WHERE id=?", (u["id"],))["cover_path"] is None
    assert not os.path.exists(path)


def test_couverture_sur_les_cartes_et_la_carte(make_user, auth_client, app_ctx, client):
    import db
    import services
    u = make_user("cover_cartes", role="pilot", country="Canada", city="Montréal", lat=45.5, lng=-73.6)
    db.execute("UPDATE pilot_profiles SET is_available=1 WHERE user_id=?", (u["id"],))
    # Sans couverture : la carte de l'annuaire montre le paysage par défaut.
    import presets
    html = client.get("/pilotes?page=9999").data.decode()
    card = html.split(f'data-pilot-id="{u["id"]}"')[1].split("</a>")[0]
    assert '<div class="cover"><img src="/static/img/' + presets.default_cover(u["id"]) in card
    _upload(auth_client(u["id"]))
    rel = db.fetchone("SELECT cover_path FROM users WHERE id=?", (u["id"],))["cover_path"]
    html = client.get("/pilotes?page=9999").data.decode()
    head, card = html.split(f'data-pilot-id="{u["id"]}"')
    assert "has-cover" in head[-160:]                 # classe sur la balise <a> de cette carte
    card = card.split("</a>")[0]
    assert '<div class="cover"><img src="/media/w640/' + rel[8:] + '.webp"' in card
    # Pilotes vedettes de l'accueil (la base de test est partagee : on
    # verifie la donnee, pas les 8 premiers affiches) et charge utile de la carte.
    feat = [p for p in services.featured_pilots(1000) if p["id"] == u["id"]]
    assert feat and feat[0]["cover_path"] == rel
    markers = services.map_markers(country="Canada")
    mine = [p for p in markers["pilots"] if p["id"] == u["id"]]
    assert mine and mine[0]["cover"] == "/media/w640/" + rel[8:] + ".webp"


def test_images_toutes_faites(make_user, auth_client, app_ctx, client):
    """Couverture et avatar tout faits : enregistrés, affichés, jamais effacés
    du disque ; bâtiments pour une entreprise, refus d'un nom inconnu."""
    import db
    import presets
    import services
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "img")
    for n in presets.COVERS:
        assert os.path.exists(os.path.join(root, presets.cover_path(n)))
    for n in presets.AVATARS + presets.ORG_AVATARS:
        assert os.path.exists(os.path.join(root, presets.avatar_path(n)))

    u = make_user("preset_pilote", role="pilot")
    c = auth_client(u["id"])
    _upload(c)
    uploaded = db.fetchone("SELECT cover_path FROM users WHERE id=?", (u["id"],))["cover_path"]
    r = c.post("/espace/pilote/couverture/modele", data={"preset": "lac"}, follow_redirects=True)
    assert "Image enregistrée." in r.data.decode()
    assert db.fetchone("SELECT cover_path FROM users WHERE id=?", (u["id"],))["cover_path"] == presets.cover_path("lac")
    assert os.path.exists(os.path.join(UPLOAD_DIR, uploaded[8:]))   # l'ancienne photo reste
    c.post("/espace/pilote/couverture/modele", data={"preset": "../../etc"})
    assert db.fetchone("SELECT cover_path FROM users WHERE id=?", (u["id"],))["cover_path"] == presets.cover_path("lac")

    c.post("/espace/pilote/avatar/modele", data={"preset": "drone"})
    assert db.fetchone("SELECT avatar_path FROM users WHERE id=?", (u["id"],))["avatar_path"] == presets.avatar_path("drone")
    # Photo choisie ici : marquée pour ne pas être remplacée par celle d'AubeMail ;
    # le téléversement est visible tout de suite (zone de dépôt, pas caché).
    edit = c.get("/espace/pilote").data.decode()
    assert 'name="avatar"' in edit and "<details" not in edit.split('name="avatar"')[0][-600:]
    assert "aubemail/api/avatar" not in edit       # plus de photo AubeMail appliquée d'office
    html = client.get(f"/pilotes/{u['id']}").data.decode()
    assert "/static/img/preset/couvertures/lac.svg" in html and "/static/img/preset/avatars/drone.svg" in html
    # Pas de og:image en SVG (les réseaux ne l'affichent pas).
    assert "preset/" not in html.split('property="og:image"')[1][:200]
    # Retirer un modèle ne touche pas au fichier partagé.
    c.post("/espace/pilote/couverture/supprimer")
    assert os.path.exists(os.path.join(root, presets.cover_path("lac")))

    # Entreprise : bâtiments seulement.
    o = make_user("preset_org", role="pilot")
    services.upsert_pilot_profile(o["id"], kind="company")
    co = auth_client(o["id"])
    co.post("/espace/pilote/avatar/modele", data={"preset": "drone"})
    assert db.fetchone("SELECT avatar_path FROM users WHERE id=?", (o["id"],))["avatar_path"] is None
    co.post("/espace/pilote/avatar/modele", data={"preset": "immeuble"})
    assert db.fetchone("SELECT avatar_path FROM users WHERE id=?", (o["id"],))["avatar_path"] == presets.avatar_path("immeuble")
    edit = co.get("/espace/pilote").data.decode()
    assert "preset/avatars/usine.svg" in edit and "preset/avatars/drone.svg" not in edit


def test_photo_aubemail_seulement_sur_demande(make_user, auth_client, app_ctx, monkeypatch):
    """Le bouton copie la photo AubeMail en photo locale ; sans photo AubeMail,
    message clair et rien ne change."""
    import aubemail_client
    import db
    u = make_user("aubemail_photo", role="pilot")
    c = auth_client(u["id"])
    monkeypatch.setattr(aubemail_client, "fetch_avatar", lambda name, mx: None)
    r = c.post("/espace/pilote/avatar/aubemail", follow_redirects=True)
    assert "Aucune photo trouvée" in r.data.decode()
    assert db.fetchone("SELECT avatar_path FROM users WHERE id=?", (u["id"],))["avatar_path"] is None
    monkeypatch.setattr(aubemail_client, "fetch_avatar", lambda name, mx: (PNG, "png"))
    c.post("/espace/pilote/avatar/aubemail")
    rel = db.fetchone("SELECT avatar_path FROM users WHERE id=?", (u["id"],))["avatar_path"]
    assert rel.startswith(f"uploads/avatar_u{u['id']}_") and os.path.exists(os.path.join(UPLOAD_DIR, rel[8:]))


def test_fetch_avatar_refuse_un_autre_hote(monkeypatch):
    import aubemail_client

    class R:
        ok = True
        def json(self):
            return {"avatar_url": "http://169.254.169.254/latest/meta-data"}
    calls = []
    monkeypatch.setattr(aubemail_client.requests, "get", lambda url, **kw: calls.append(url) or R())
    assert aubemail_client.fetch_avatar("x", 1000) is None and len(calls) == 1


def test_mes_photos_cloisonnees(make_user, auth_client, app_ctx):
    """On ne remet ni ne supprime la photo de quelqu'un d'autre, ni un chemin fabriqué."""
    import db
    a = make_user("photos_a", role="pilot")
    b = make_user("photos_b", role="pilot")
    _upload(auth_client(a["id"]))
    rel_a = db.fetchone("SELECT cover_path FROM users WHERE id=?", (a["id"],))["cover_path"]
    cb = auth_client(b["id"])
    for bad in (rel_a, "uploads/../aubepilot.db", "../x"):
        cb.post("/espace/pilote/photos/cover/remettre", data={"photo": bad})
        cb.post("/espace/pilote/photos/cover/supprimer", data={"photo": bad})
    assert db.fetchone("SELECT cover_path FROM users WHERE id=?", (b["id"],))["cover_path"] is None
    assert os.path.exists(os.path.join(UPLOAD_DIR, rel_a[8:]))
    assert cb.post("/espace/pilote/photos/autre/remettre", data={"photo": "x"}).status_code == 404
