"""Forfaits à niveaux et page de service (2026-12-28, forfaits.py).

Un forfait est un service : niveau de base (« Basique ») + Standard et Premium
facultatifs, délai de livraison et retouches ; page publique
/pilotes/<id>/services/<forfait> ; réservation d'un niveau précis ; « dès »
sur la carte de l'annuaire.
"""
from html import unescape

# IMPORTANT : aucun import de `db`/`services`/`app` au niveau module (conftest).


def _service(make_user, auth_client, **extra):
    import db
    u = make_user("svcpilot", role="pilot", country="Canada", city="Québec")
    c = auth_client(u["id"])
    data = {
        "title": "Inspection de toiture", "mission_type": "toiture",
        "description": "Survol complet de la toiture, photos des points sensibles.",
        "price": "250", "currency": "CAD", "duration_hours": "1",
        "deliverables": "20 photos HD\nRapport PDF",
        "delivery_days": "2", "revisions": "1",
        "std_price": "450", "std_description": "Ajoute une vidéo de 1 min et la thermographie.",
        "std_delivery_days": "3", "std_revisions": "2",
        "pre_price": "", "pre_description": "",
    }
    data.update(extra)
    r = c.post("/espace/pilote/forfaits", data=data)
    assert r.status_code == 302
    pkg = dict(db.fetchone("SELECT * FROM pilot_packages WHERE pilot_user_id=?", (u["id"],)))
    return u, c, pkg


def test_creation_avec_niveaux(make_user, auth_client, app_ctx):
    import forfaits
    _u, _c, pkg = _service(make_user, auth_client)
    assert pkg["delivery_days"] == 2 and pkg["revisions"] == 1
    assert pkg["std_price"] == 450 and pkg["std_delivery_days"] == 3 and pkg["std_revisions"] == 2
    assert pkg["pre_price"] is None and pkg["pre_description"] is None   # niveau vide = absent
    assert [t["key"] for t in forfaits.tiers(pkg)] == ["basic", "standard"]
    assert forfaits.from_price(pkg) == 250


def test_page_du_service(make_user, auth_client, client, app_ctx):
    u, _c, pkg = _service(make_user, auth_client)
    client.delete_cookie("aubepilot_sid", domain="localhost.localdomain")
    r = client.get(f"/pilotes/{u['id']}/services/{pkg['id']}")
    assert r.status_code == 200
    html = unescape(r.get_data(as_text=True))
    assert "Inspection de toiture" in html
    assert 'role="tab"' in html and "Basique" in html and "Standard" in html and "Premium" not in html
    assert "Comparer les forfaits" in html
    assert "Livraison en 2 j" in html and "Livraison en 3 j" in html
    assert "Retouches : 2" in html
    assert "Se connecter pour réserver" in html
    assert '"@type": "Service"' in html or '"@type":"Service"' in html
    # Mauvais pilote ou forfait masqué : 404.
    assert client.get(f"/pilotes/{u['id'] + 9999}/services/{pkg['id']}").status_code == 404


def test_forfait_masque_ou_d_un_autre_pilote(make_user, auth_client, client, app_ctx):
    import db
    u, _c, pkg = _service(make_user, auth_client)
    other = make_user("svcother", role="pilot")
    assert client.get(f"/pilotes/{other['id']}/services/{pkg['id']}").status_code == 404
    db.execute("UPDATE pilot_packages SET is_active=0 WHERE id=?", (pkg["id"],))
    assert client.get(f"/pilotes/{u['id']}/services/{pkg['id']}").status_code == 404


def test_fiche_pilote_montre_la_carte_du_service(make_user, auth_client, client, app_ctx):
    u, _c, pkg = _service(make_user, auth_client)
    html = unescape(client.get(f"/pilotes/{u['id']}").get_data(as_text=True))
    assert f"/pilotes/{u['id']}/services/{pkg['id']}" in html
    assert 'class="svc-card"' in html and "dès" in html


def test_reserver_un_niveau_reprend_son_prix(make_user, auth_client, app_ctx):
    u, _c, pkg = _service(make_user, auth_client)
    buyer = make_user("svcbuyer", role="client")
    c = auth_client(buyer["id"])
    html = unescape(c.get(f"/missions/nouvelle?package={pkg['id']}&pilot={u['id']}&tier=standard").get_data(as_text=True))
    assert "Inspection de toiture · Standard" in html
    assert 'value="450"' in html
    assert "Ajoute une vidéo de 1 min et la thermographie." in html
    # Niveau inconnu : le niveau de base.
    html = unescape(c.get(f"/missions/nouvelle?package={pkg['id']}&pilot={u['id']}&tier=zzz").get_data(as_text=True))
    assert 'value="250"' in html and "· Standard" not in html


def test_modifier_retire_un_niveau(make_user, auth_client, app_ctx):
    import db
    u, c, pkg = _service(make_user, auth_client)
    r = c.post(f"/espace/pilote/forfaits/{pkg['id']}/modifier", data={
        "title": pkg["title"], "description": pkg["description"], "price": "250", "currency": "CAD",
        "delivery_days": "4", "revisions": "0",
        "std_price": "", "std_description": "",
        "pre_price": "900", "pre_description": "Tout le Standard, plus un modèle 3D.",
        "pre_delivery_days": "7", "pre_revisions": "3",
    })
    assert r.status_code == 302
    row = dict(db.fetchone("SELECT * FROM pilot_packages WHERE id=?", (pkg["id"],)))
    assert row["std_price"] is None and row["std_description"] is None
    assert row["pre_price"] == 900 and row["pre_delivery_days"] == 7
    assert row["delivery_days"] == 4 and row["revisions"] == 0


def test_carte_annuaire_prix_des(make_user, auth_client, app_ctx):
    import services
    u, _c, _pkg = _service(make_user, auth_client)
    found = [p for p in services.search_pilots(only_available=False, text=u["username"], limit=500)
             if p["id"] == u["id"]]
    assert found and found[0]["pkg_from"] == 250 and found[0]["pkg_currency"] == "CAD"


def test_parse_form_bornes():
    import forfaits
    out = forfaits.parse_form({"delivery_days": "999", "revisions": "-1",
                               "std_price": "abc", "std_description": "x"})
    assert out["delivery_days"] is None and out["revisions"] is None
    assert out["std_price"] == 0 and out["std_description"] == "x"
    assert out["pre_price"] is None
