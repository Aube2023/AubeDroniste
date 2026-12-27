"""Le Hangar (hangar.py) : fermé par défaut, cloisonné, rien de privé au public."""
import json
import re

import pytest

import config
import db
import hangar
import services


@pytest.fixture()
def pilote(make_user):
    return make_user("hangar", role="pilot", full_name="Ana Vol")


def _data(html):
    return json.loads(re.search(r'id="hangar-data">(.*?)</script>', html, re.S).group(1))


def _projet(**kw):
    return {"kind": "drone", "title": "Aile 2 m", "status": "idea", "url": "", "note": "", **kw}


def test_ferme_sans_interrupteur(auth_client, pilote, monkeypatch):
    monkeypatch.setattr(config, "HANGAR_ENABLED", False)
    hangar.set_public(pilote["id"], True)
    c = auth_client(pilote["id"])
    assert c.get("/espace/hangar").status_code == 404
    assert c.get(f"/pilotes/{pilote['id']}/hangar").status_code == 404
    assert c.post("/espace/hangar/projet", data=_projet()).status_code == 404
    assert "/espace/hangar" not in c.get("/espace").get_data(as_text=True)


def test_reserve_aux_comptes_pilotes(auth_client, client_user):
    c = auth_client(client_user["id"])
    assert c.get("/espace/hangar").status_code == 302
    assert c.post("/espace/hangar/projet", data=_projet()).status_code == 403


def test_decor_enregistre_et_valeurs_inconnues_ignorees(auth_client, pilote):
    c = auth_client(pilote["id"])
    r = c.post("/espace/hangar/decor", headers={"X-Requested-With": "fetch"},
               data={"name": "Base Nord", "style": "verriere", "wall": "vert", "floor": "bois", "light": "nuit"})
    assert r.status_code == 204
    c.post("/espace/hangar/decor", data={"style": "../x", "wall": "rose"})
    data = _data(c.get("/espace/hangar").get_data(as_text=True))
    assert data["sign"] == "Base Nord"
    assert data["decor"] == {"style": "verriere", "wall": "vert", "floor": "bois", "light": "nuit"}


def test_projet_ajout_modification_suppression(auth_client, pilote):
    c = auth_client(pilote["id"])
    r = c.post("/espace/hangar/projet", data=_projet(url="exemple.com/aile"))
    item = hangar.list_items(pilote["id"])[0]
    assert r.headers["Location"].endswith(f"#projet-{item['id']}") and item["url"] == "https://exemple.com/aile"
    c.post(f"/espace/hangar/projet/{item['id']}", data=_projet(title="Aile 3 m", status="done"))
    assert hangar.list_items(pilote["id"])[0]["title"] == "Aile 3 m"
    c.post(f"/espace/hangar/projet/{item['id']}/supprimer")
    assert hangar.list_items(pilote["id"]) == []


def test_projet_refuse_sans_nom_ou_avec_un_lien_dangereux(auth_client, pilote):
    c = auth_client(pilote["id"])
    c.post("/espace/hangar/projet", data=_projet(title="  "))
    c.post("/espace/hangar/projet", data=_projet(url="javascript:alert(1)"))
    assert hangar.list_items(pilote["id"]) == []


def test_projet_d_un_autre_intouchable(auth_client, make_user, pilote):
    ident = hangar.add_item(pilote["id"], hangar.validate_item(_projet())[0])
    c = auth_client(make_user("voisin", role="pilot")["id"])
    assert c.post(f"/espace/hangar/projet/{ident}", data=_projet(title="Volé")).status_code == 404
    assert c.post(f"/espace/hangar/projet/{ident}/supprimer").status_code == 404
    assert hangar.list_items(pilote["id"])[0]["title"] == "Aile 2 m"


def test_nombre_de_projets_borne(pilote):
    champs = hangar.validate_item(_projet())[0]
    idents = [hangar.add_item(pilote["id"], champs) for _ in range(hangar.MAX_ITEMS + 1)]
    assert idents[-1] is None and len(hangar.list_items(pilote["id"])) == hangar.MAX_ITEMS


def test_public_seulement_si_ouvert_et_sans_rien_de_prive(client, auth_client, pilote):
    uid = pilote["id"]
    services.add_drone(uid, category="rtk", brand="DJI", model="M350", serial_number="SN-SECRET", notes="cache-drone")
    hangar.add_item(uid, hangar.validate_item(_projet(title="Projet montré", note="NOTE-PRIVEE", is_public="1"))[0])
    hangar.add_item(uid, hangar.validate_item(_projet(title="Projet caché"))[0])
    assert client.get(f"/pilotes/{uid}/hangar").status_code == 404
    hangar.set_public(uid, True)
    html = client.get(f"/pilotes/{uid}/hangar").get_data(as_text=True)
    assert "DJI M350" in html and "Projet montré" in html
    for prive in ("SN-SECRET", "cache-drone", "NOTE-PRIVEE", "Projet caché", "/espace/hangar/"):
        assert prive not in html
    assert _data(html)["score"] is None


def test_titre_hostile_echappe(client, pilote):
    hangar.add_item(pilote["id"], hangar.validate_item(_projet(title="</script><img src=x>", is_public="1"))[0])
    hangar.set_public(pilote["id"], True)
    html = client.get(f"/pilotes/{pilote['id']}/hangar").get_data(as_text=True)
    assert "<img src=x>" not in html
    assert _data(html)["items"][0]["title"] == "</script><img src=x>"


def test_efface_avec_le_compte(pilote):
    hangar.set_public(pilote["id"], True)
    hangar.add_item(pilote["id"], hangar.validate_item(_projet())[0])
    assert services.delete_account(pilote["id"])["ok"]
    assert not db.fetchall("SELECT 1 FROM hangars WHERE user_id=?", (pilote["id"],))
    assert not hangar.list_items(pilote["id"])


def test_poste_site_web(client, auth_client, pilote):
    uid = pilote["id"]
    hangar.set_public(uid, True)
    assert 'id="site"' not in client.get(f"/pilotes/{uid}/hangar").get_data(as_text=True)   # rien à montrer
    hangar.add_item(uid, hangar.validate_item(_projet(kind="site", title="Mon site", url="site.aubeetoilee.com/s/ana",
                                                      status="done", is_public="1"))[0])
    html = client.get(f"/pilotes/{uid}/hangar").get_data(as_text=True)
    assert 'id="site"' in html and 'href="https://site.aubeetoilee.com/s/ana"' in html
    prive = auth_client(uid).get("/espace/hangar").get_data(as_text=True)
    # AubeApp arrive : pas de lien ; AubeSite seulement une fois le compte vérifié (2026-12-27).
    assert f'href="{config.AUBESITE_URL}"' not in prive and f'href="{config.AUBEAPP_URL}"' not in prive
    assert "Ranger une application" not in prive and "Ranger un site" in prive


def test_cadeaux_seulement_si_verifie(client, auth_client, pilote):
    uid, c = pilote["id"], auth_client(pilote["id"])
    page = lambda: c.get("/espace/hangar").get_data(as_text=True)
    html = page()
    assert "Faire vérifier mon compte" in html and "Créer mon application gratuite" not in html
    assert _data(html)["gratuits"]["site"] == "après vérification" and _data(html)["gratuits"]["apps"] == "Bientôt disponible"
    assert f'href="{config.AUBESITE_URL}"' not in html      # l'accès à AubeSite vient avec la vérification
    cert = db.execute("INSERT INTO pilot_certifications (pilot_user_id, authority, title, document_path, review_status) "
                      "VALUES (?, 'TC_AVANCE', 'Avancé', 'x.pdf', 'pending')", (uid,)).lastrowid
    html = page()
    assert "En cours de vérification" in html and "Faire vérifier mon compte" not in html
    services.review_certification(cert, None, "verified")
    html = page()
    assert "Créer mon site" in html and "Pro offert" in html and "Créer mon application" not in html
    assert html.count(f'href="{config.AUBESITE_URL}"') == 2             # poste Site web et liste « Offert »
    assert "même adresse courriel" in html                   # le forfait Pro se donne par l'adresse
    assert "Faire vérifier mon compte" not in html and _data(html)["gratuits"]["apps"] == "Bientôt disponible"
    hangar.set_public(uid, True)
    assert "vérif" not in _data(client.get(f"/pilotes/{uid}/hangar").get_data(as_text=True))["gratuits"]["apps"]


def test_outils_du_pilote(client, auth_client, pilote):
    html = auth_client(pilote["id"]).get("/espace/hangar").get_data(as_text=True)
    assert [n for _, n, _ in config.HANGAR_TOOLS] == _data(html)["tools"] and "AubeFusion" in _data(html)["tools"]
    # Pas encore ouverts : ni lien ni bouton, « Bientôt disponible » (décision du 2026-12-27).
    assert not any(f'href="{url}"' in html for _, _, url in config.HANGAR_TOOLS)
    assert html.count("Bientôt disponible") >= len(config.HANGAR_TOOLS) and _data(html)["words"]["soon"] == "Bientôt disponible"
    assert f'href="{config.AUBECREW_URL}"' not in html
    hangar.set_public(pilote["id"], True)
    assert "AubeFusion" not in client.get(f"/pilotes/{pilote['id']}/hangar").get_data(as_text=True)


def test_chaque_choix_a_son_texte():
    import i18n
    cles = ([f"kind_{k}" for k in hangar.KINDS] + [f"status_{k}" for k in hangar.STATUSES]
            + [f"style_{k}" for k in hangar.STYLES] + [f"wall_{k}" for k in hangar.WALLS]
            + [f"floor_{k}" for k in hangar.FLOORS] + [f"light_{k}" for k in hangar.LIGHTS]
            + [f"tool_{k}" for k, _, _ in config.HANGAR_TOOLS])
    assert [c for c in cles if f"hgr.{c}" not in i18n._T] == []


def test_page_publique_dans_chaque_langue(client, pilote):
    hangar.set_public(pilote["id"], True)
    html = client.get(f"/en/pilotes/{pilote['id']}/hangar").get_data(as_text=True)
    assert "&#39;s hangar" in html and "Send a message" in html


def test_entrees_visibles_pour_les_pilotes_seulement(auth_client, make_user, client_user, pilote):
    for uid in (pilote["id"], make_user("deux", role="both")["id"]):
        c = auth_client(uid)
        espace, profil = (c.get(u).get_data(as_text=True) for u in ("/espace", "/espace/pilote"))
        assert "hangar-card" in espace and "/espace/hangar" in espace
        assert 'data-tab="hangar"' in profil and 'id="t-hangar"' in profil
    c = auth_client(client_user["id"])
    for u in ("/espace", "/espace/pilote"):
        assert "hangar" not in c.get(u, follow_redirects=True).get_data(as_text=True).lower()


def test_ecoles_et_entreprises_ont_leur_hangar(auth_client, make_user):
    for kind in ("company", "school"):
        uid = make_user(f"org{kind}", role="pilot")["id"]
        db.execute("UPDATE pilot_profiles SET kind=? WHERE user_id=?", (kind, uid))
        assert auth_client(uid).get("/espace/hangar").status_code == 200


def test_bouton_sur_la_fiche_seulement_si_ouvert(client, pilote, monkeypatch):
    fiche, lien = f"/pilotes/{pilote['id']}", f"/pilotes/{pilote['id']}/hangar"
    assert lien not in client.get(fiche).get_data(as_text=True)
    hangar.set_public(pilote["id"], True)
    assert lien in client.get(fiche).get_data(as_text=True)
    monkeypatch.setattr(config, "HANGAR_ENABLED", False)
    assert lien not in client.get(fiche).get_data(as_text=True)


def test_offert_avec_aubepilot(client, auth_client, pilote):
    uid = pilote["id"]
    hangar.set_public(uid, True)
    public = client.get(f"/pilotes/{uid}/hangar").get_data(as_text=True)
    assert "AubePilot offre ce hangar" in public and 'href="/inscription' in public and 'id="offert"' not in public
    html = auth_client(uid).get("/espace/hangar").get_data(as_text=True)
    assert "Offert avec votre compte" in html and _data(html)["words"]["offert"] == "Offert avec AubePilot"
    # Ce qui est offert est chiffré ; ce qui n'est pas prêt est dit « Bientôt disponible ».
    assert "AubeSite Pro" in html and "19 $ par mois" in html and "Bientôt disponible" in html


def test_membre_pour_l_application_gratuite(client, make_user, client_user, pilote, monkeypatch):
    def demander(qui, cle="cle-partagee"):
        mail = db.fetchone("SELECT email FROM users WHERE id=?", (qui["id"],))["email"]
        return client.post("/internal/membre", json={"courriel": mail.upper()}, headers={"X-Aube-Internal-Key": cle})
    monkeypatch.setattr(config, "AUBE_INTERNAL_API_KEY", "")
    assert demander(pilote, "").status_code == 404                 # sans clé réglée, la porte n'existe pas
    monkeypatch.setattr(config, "AUBE_INTERNAL_API_KEY", "cle-partagee")
    assert demander(pilote, "autre").status_code == 403
    assert demander(pilote).json == {"membre": False}              # inscrit, mais pas encore vérifié
    for qui in (pilote, client_user):
        db.execute("UPDATE users SET is_verified=1 WHERE id=?", (qui["id"],))
    assert demander(pilote).json == {"membre": True} and demander(client_user).json == {"membre": False}
    assert client.post("/internal/membre", json={}, headers={"X-Aube-Internal-Key": "cle-partagee"}).json == {"membre": False}
    monkeypatch.setattr(config, "HANGAR_ENABLED", False)
    assert demander(pilote).status_code == 404
