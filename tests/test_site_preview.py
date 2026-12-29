"""Aperçu du site web d'un membre sur sa fiche (site_preview.py, 2026-12-29).
La capture par Chrome est remplacée : aucun navigateur, aucun appel réseau."""
import io
import os
import re

import pytest
from PIL import Image

import config
import db
import services
import site_capture
import site_preview


def _webp():
    out = io.BytesIO()
    Image.effect_noise((192, 120), 80).convert("RGB").save(out, "WEBP")
    return out.getvalue()


def _member(app, make_user, name, kind="company", url="https://www.exemple-drone.com/", embed=True):
    u = make_user(name, role="pilot", country="Canada")
    with app.app_context():
        services.upsert_pilot_profile(u["id"], kind=kind, business_name="Exemple Drone", portfolio_url=url)
        assert site_preview.sync(u["id"]) == url
        code = site_preview.store(u["id"], url, {
            "final_url": url, "title": "Exemple Drone <b>", "description": "Relevés et inspections.",
            "can_embed": embed, "image": _webp()}, None)
        assert code == "ok"
    return u


def _row(app, uid):
    with app.app_context():
        r = db.fetchone("SELECT * FROM site_previews WHERE pilot_user_id=?", (uid,))
        return dict(r) if r else None


def _frame_src(resp):
    return re.search(r"frame-src([^;]*)", resp.headers["Content-Security-Policy"]).group(1)


# ---- Règles pures --------------------------------------------------------

@pytest.mark.parametrize("headers,attendu", [
    ({}, True),
    ({"X-Frame-Options": "SAMEORIGIN"}, False),
    ({"x-frame-options": "DENY"}, False),
    ({"Content-Security-Policy": "default-src 'self'; frame-ancestors 'self'"}, False),
    ({"Content-Security-Policy": "frame-ancestors 'none'"}, False),
    ({"Content-Security-Policy": "frame-ancestors *"}, True),
    ({"Content-Security-Policy": "frame-ancestors *", "X-Frame-Options": "DENY"}, True),   # la CSP l'emporte
    ({"Content-Security-Policy": "frame-ancestors *\nframe-ancestors 'self'"}, False),     # deux politiques
    ({"Content-Security-Policy": "script-src 'self'"}, True),
])
def test_le_site_accepte_ou_refuse_le_cadre(headers, attendu):
    assert site_capture.can_embed("https://exemple.com/", 200, headers) is attendu


def test_un_site_peut_n_accepter_que_nous():
    nous = "https://pilot.aubeetoilee.com"
    csp = {"Content-Security-Policy": "frame-ancestors 'self' https://pilot.aubeetoilee.com"}
    assert site_capture.can_embed("https://www.aubeetoilee.com/", 200, csp, nous)
    assert not site_capture.can_embed("https://www.aubeetoilee.com/", 200, csp, "https://autre.com")
    # Notre propre site ne s'ouvre jamais dans sa fiche ; ni une page en http ou en erreur.
    assert not site_capture.can_embed("https://pilot.aubeetoilee.com/", 200, {}, nous)
    assert not site_capture.can_embed("http://exemple.com/", 200, {})
    assert not site_capture.can_embed("https://exemple.com/", 404, {})


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "10.0.0.5", "192.168.1.1", "169.254.169.254", "::1", ""])
def test_jamais_une_adresse_interne(host):
    assert site_capture.public_host(host) is False


def test_adresse_interne_refusee_avant_de_lancer_chrome(monkeypatch):
    monkeypatch.setattr(site_capture, "_Chrome", lambda *_: pytest.fail("Chrome lancé"))
    with pytest.raises(site_preview.PreviewError, match="address"):
        site_capture.capture("http://127.0.0.1:5034/", "/pas/un/chrome")


def test_quel_site_montrer():
    f = site_preview.site_url
    assert f({"portfolio_url": "https://a.com", "links": []}) == "https://a.com"
    assert f({"portfolio_url": "www.a.com", "links": []}) == "https://www.a.com"
    assert f({"portfolio_url": "https://www.instagram.com/x/",
              "links": [{"kind": "google", "url": "https://g.page/x"}, {"kind": "website", "url": "https://b.com"}]}) == "https://b.com"
    for mauvais in ("https://facebook.com/x", "javascript:alert(1)", "htpps:/a.com", "", None):
        assert f({"portfolio_url": mauvais, "links": []}) is None


def test_le_cadre_n_autorise_que_ce_site():
    assert site_preview.frame_sources("https://www.a.com/x") == ["https://a.com", "https://*.a.com"]
    assert site_preview.frame_sources("http://a.com") == []
    assert site_preview.frame_sources("https://a.com;script-src *") == []


def test_page_vide_refusee():
    out = io.BytesIO()
    Image.new("RGB", (300, 200), "white").save(out, "WEBP")
    with pytest.raises(site_preview.PreviewError, match="blank"):
        site_preview.check_image(out.getvalue())
    with pytest.raises(site_preview.PreviewError, match="image"):
        site_preview.check_image(b"<html>pas une image</html>")


# ---- Fiche ---------------------------------------------------------------

def test_fiche_d_entreprise_montre_l_image_et_ouvre_le_site(app, client, make_user):
    u = _member(app, make_user, "site_ent")
    r = client.get(f"/pilotes/{u['id']}")
    h = r.get_data(as_text=True)
    assert 'id="site"' in h and 'href="#site"' in h
    assert "Exemple Drone &lt;b&gt;" in h and "Relevés et inspections." in h
    assert "Parcourir le site ici" in h and 'id="site-dialog"' in h and "js/site-preview.js" in h
    assert "<iframe" not in h                      # rien du site avant le clic
    assert "https://exemple-drone.com https://*.exemple-drone.com" in _frame_src(r)
    name = _row(app, u["id"])["image_name"]
    assert re.fullmatch(rf"site_u{u['id']}_[0-9a-f]{{16}}\.webp", name)
    assert client.get(f"/media/{name}").status_code == 200
    assert client.get(f"/media/w640/{name}.webp").status_code == 200


def test_site_qui_refuse_le_cadre(app, client, make_user):
    u = _member(app, make_user, "site_refus", embed=False)
    r = client.get(f"/pilotes/{u['id']}")
    h = r.get_data(as_text=True)
    assert 'id="site"' in h and "Visiter le site" in h
    assert "Parcourir le site ici" not in h and 'id="site-dialog"' not in h
    assert "exemple-drone" not in _frame_src(r)


def test_pilote_individuel_reste_cache(app, client, auth_client, make_user):
    """Le site d'un pilote individuel suit la règle du lien : après une mission payée."""
    u = _member(app, make_user, "site_pro", kind="pro")
    r = client.get(f"/pilotes/{u['id']}")
    h = r.get_data(as_text=True)
    assert 'id="site"' not in h and "exemple-drone" not in h and _row(app, u["id"])["image_name"] not in h
    assert "exemple-drone" not in _frame_src(r)
    mien = auth_client(u["id"]).get(f"/pilotes/{u['id']}").get_data(as_text=True)
    assert 'id="site"' in mien and "Refaire l'aperçu" in mien.replace("&#39;", "'")
    assert "Lien révélé après paiement" in mien


def test_apercu_en_attente_visible_du_membre_seulement(app, client, auth_client, make_user):
    u = make_user("site_attente", role="pilot", country="Canada")
    with app.app_context():
        services.upsert_pilot_profile(u["id"], kind="company", portfolio_url="https://attente.example.org")
        site_preview.sync(u["id"])
    assert 'id="site"' not in client.get(f"/pilotes/{u['id']}").get_data(as_text=True)
    c = auth_client(u["id"])
    assert "se prépare" in c.get(f"/pilotes/{u['id']}").get_data(as_text=True)
    with app.app_context():
        assert site_preview.store(u["id"], "https://attente.example.org", None, "unreachable") == "unreachable"
    h = c.get(f"/pilotes/{u['id']}").get_data(as_text=True)
    assert "pas pu être faite" in h


# ---- Vie de l'aperçu -----------------------------------------------------

def test_changer_ou_retirer_le_site(app, make_user):
    u = _member(app, make_user, "site_change")
    old = os.path.join(config.UPLOAD_DIR, _row(app, u["id"])["image_name"])
    assert os.path.isfile(old)
    with app.app_context():
        assert site_preview.sync(u["id"]) is None                      # rien n'a changé
        services.upsert_pilot_profile(u["id"], portfolio_url="https://nouveau.example.org")
        assert site_preview.sync(u["id"]) == "https://nouveau.example.org"
        assert not os.path.exists(old)
        # Une capture de l'ancienne adresse qui finit en retard est jetée.
        avant = set(os.listdir(config.UPLOAD_DIR))
        assert site_preview.store(u["id"], "https://www.exemple-drone.com/", {
            "final_url": "x", "title": None, "description": None, "can_embed": 0, "image": _webp()}, None) == "stale"
        assert set(os.listdir(config.UPLOAD_DIR)) == avant
        services.upsert_pilot_profile(u["id"], portfolio_url="")
        db.execute("UPDATE pilot_profiles SET portfolio_url=NULL WHERE user_id=?", (u["id"],))
        assert site_preview.sync(u["id"]) is None
    assert _row(app, u["id"]) is None


def test_un_echec_garde_l_ancienne_image(app, client, make_user):
    u = _member(app, make_user, "site_panne")
    with app.app_context():
        site_preview.sync(u["id"], force=True)
        site_preview.store(u["id"], "https://www.exemple-drone.com/", None, "timeout")
    row = _row(app, u["id"])
    assert row["status"] == "error" and row["image_name"]
    assert row["image_name"] in client.get(f"/pilotes/{u['id']}").get_data(as_text=True)


def test_script_de_rattrapage(app, make_user, monkeypatch, capsys):
    """Une adresse changée sans passer par le formulaire : l'image de l'ancien site part."""
    import sys
    from scripts import apercus_sites
    u = _member(app, make_user, "site_script")
    old = os.path.join(config.UPLOAD_DIR, _row(app, u["id"])["image_name"])
    with app.app_context():
        services.upsert_pilot_profile(u["id"], portfolio_url="https://autre.example.org")
        assert (u["id"], "https://autre.example.org") in apercus_sites.a_faire(30)
    monkeypatch.setattr(config, "SITE_PREVIEW_CHROME", "/un/chrome")

    def en_panne(*_):
        raise site_preview.PreviewError("unreachable")
    monkeypatch.setattr(site_capture, "capture", en_panne)
    monkeypatch.setattr(sys, "argv", ["apercus_sites.py", "--membre", str(u["id"])])
    assert apercus_sites.main() == 0
    assert "unreachable" in capsys.readouterr().out
    row = _row(app, u["id"])
    assert row["url"] == "https://autre.example.org" and row["image_name"] is None and not os.path.exists(old)


def test_reception_des_images_du_mac(app, client, make_user):
    """La production n'a pas de Chrome : le Mac envoie les captures, le serveur vérifie."""
    import base64
    import json
    from scripts import apercus_sites
    ids = [make_user(f"site_recu{i}", role="pilot", country="Canada")["id"] for i in range(4)]
    url = "https://recu.example.org"
    with app.app_context():
        for i in ids:
            services.upsert_pilot_profile(i, kind="company", portfolio_url=url)
        assert {(i, url) for i in ids} <= set(apercus_sites.a_faire(30))
        bon = {"final_url": url + "/", "title": "Reçu", "description": None, "can_embed": True,
               "image": base64.b64encode(_webp()).decode()}
        faux = {**bon, "image": base64.b64encode(b"<script>").decode()}
        n = apercus_sites.recevoir([json.dumps(x) for x in (
            {"id": ids[0], "url": url, "result": bon},
            {"id": ids[1], "url": url, "result": faux},                      # pas une image
            {"id": ids[2], "url": "https://ancien.example.org", "result": bon},   # adresse changée entre-temps
            {"id": ids[3], "url": url, "error": "unreachable"})])
        assert n == 1
        reste = {i for i, _ in apercus_sites.a_faire(30)} & set(ids)
        assert reste == {ids[2]}        # reçu : fini ; échecs : pas avant un jour
    assert [_row(app, i)["status"] for i in ids] == ["ok", "error", "pending", "error"]
    assert _row(app, ids[1])["error"] == "image" and _row(app, ids[1])["image_name"] is None
    assert "Reçu" in client.get(f"/pilotes/{ids[0]}").get_data(as_text=True)


def test_bouton_refaire(app, client, auth_client, make_user):
    u = _member(app, make_user, "site_refaire")
    assert client.post("/espace/pilote/apercu-site").status_code in (302, 400, 403)
    assert _row(app, u["id"])["status"] == "ok"
    r = auth_client(u["id"]).post("/espace/pilote/apercu-site")
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/pilotes/{u['id']}#site")
    assert _row(app, u["id"])["status"] == "pending"


def test_compte_supprime_efface_l_apercu(app, make_user):
    u = _member(app, make_user, "site_suppr")
    name = _row(app, u["id"])["image_name"]
    with app.app_context():
        assert services.export_user_data(u["id"])["website_preview"][0]["image_name"] == name
        assert services.delete_account(u["id"])["ok"]
    assert _row(app, u["id"]) is None
    assert not os.path.exists(os.path.join(config.UPLOAD_DIR, name))


def test_politique_dit_que_le_site_s_ouvre_au_clic(client):
    import html as H
    h = H.unescape(client.get("/confidentialite").get_data(as_text=True))
    assert "Parcourir le site ici" in h and "Version 1.19" in h
