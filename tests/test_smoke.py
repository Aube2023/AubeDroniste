"""Smoke tests : l'app demarre, les routes publiques repondent, la DB
se cree, le mailer dump bien dans data/mail en mode dev.
"""
import os

import pytest


@pytest.fixture(scope="module")
def client():
    from app import app, bootstrap_db, db
    if not os.path.exists(db.DB_PATH):
        bootstrap_db()
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


def test_index(client):
    r = client.get("/")
    assert r.status_code == 200
    assert b"AubePilot" in r.data


def test_lang_switch(client):
    r = client.get("/lang/en", follow_redirects=False)
    assert r.status_code in (302, 303)
    cookie = r.headers.get("Set-Cookie", "")
    assert "aube_lang=en" in cookie
    # Le client est partage par le module : sans retour au francais, le cookie
    # ferait rediriger les URL nues des tests suivants vers /en/... (voulu).
    client.get("/lang/fr")


def test_lang_invalid_404(client):
    r = client.get("/lang/zz")
    assert r.status_code == 404


def test_pilots_search(client):
    r = client.get("/pilotes")
    assert r.status_code == 200


def test_missions_search(client):
    r = client.get("/missions")
    assert r.status_code == 200


def test_login_get(client):
    r = client.get("/connexion")
    assert r.status_code == 200


def test_register_get(client):
    r = client.get("/inscription")
    assert r.status_code == 200


def test_api_stats(client):
    r = client.get("/api/stats")
    assert r.status_code == 200
    data = r.get_json()
    assert "pilots" in data
    assert "open_missions" in data


def test_api_country_breakdown(client):
    r = client.get("/api/country-breakdown")
    assert r.status_code == 200
    assert isinstance(r.get_json(), list)


def test_api_near_requires_coords(client):
    r = client.get("/api/near")
    assert r.status_code == 400


def test_api_near_ok(client):
    r = client.get("/api/near?lat=48.85&lng=2.34&radius_km=200")
    assert r.status_code == 200
    data = r.get_json()
    assert "pilots" in data and "missions" in data


def test_api_map_shape(client):
    r = client.get("/api/map")
    assert r.status_code == 200
    data = r.get_json()
    assert "pilots" in data and "missions" in data
    assert isinstance(data["pilots"], list)
    assert isinstance(data["missions"], list)


def test_api_map_coords_are_fuzzed(client):
    # Les coords pilote renvoyees sont arrondies a 3 decimales (~100 m) :
    # bonne localisation sur la carte (2026-09-20) sans publier la valeur GPS
    # brute. On verifie l'invariant sur tout marqueur pilote geolocalise.
    r = client.get("/api/map")
    for p in r.get_json()["pilots"]:
        if p.get("lat") is not None:
            assert round(p["lat"], 3) == p["lat"]
            assert round(p["lng"], 3) == p["lng"]


def test_csp_allows_maplibre(client):
    csp = client.get("/").headers.get("Content-Security-Policy", "")
    # Depuis 2026-12-11 la carte ne contacte plus aucun CDN (visible en Chine) :
    # MapLibre est servi par nous, tuiles et satellite relayes sous /tuiles/ et
    # /satellite/ (meme origine, donc 'self').
    assert "unpkg.com" not in csp
    assert "tiles.openfreemap.org" not in csp and "arcgisonline" not in csp
    assert "'unsafe-inline'" not in csp.split("script-src", 1)[1].split(";", 1)[0]
    assert "cartocdn" not in csp
    assert "worker-src 'self' blob:" in csp


def test_dashboard_requires_auth(client):
    r = client.get("/espace", follow_redirects=False)
    assert r.status_code in (302, 303)


def test_404(client):
    r = client.get("/this-route-does-not-exist")
    assert r.status_code == 404


def test_security_headers(client):
    r = client.get("/")
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert "Content-Security-Policy" in r.headers
    assert "Referrer-Policy" in r.headers
    csp = r.headers.get("Content-Security-Policy", "")
    assert "frame-ancestors 'none'" in csp


def test_csrf_required_outside_testing(client):
    """En mode non-testing, un POST sans token doit echouer."""
    from app import app
    app.config["TESTING"] = False
    try:
        r = client.post("/inscription", data={"accept_terms": "1", "username": "x"})
        assert r.status_code == 403
    finally:
        app.config["TESTING"] = True


def test_register_creates_user_and_dumps_email(client):
    """Inscription valide = welcome email dumpé sur disque (pas de SMTP en test)."""
    from config import MAIL_DUMP_DIR
    pre_count = len(os.listdir(MAIL_DUMP_DIR)) if os.path.isdir(MAIL_DUMP_DIR) else 0

    r = client.post("/inscription", data={"accept_terms": "1", 
        "username": "testuser_smoke", "password": "demo1234",
        "confirm": "demo1234", "full_name": "Test User",
        "role": "client", "country": "France", "city": "Paris",
    }, follow_redirects=False)
    # Soit redirige (succès), soit re-rend la page (échec validation) — l'important
    # est que l'app ne plante pas.
    assert r.status_code in (200, 302, 303)
    # Si succès, on doit avoir un .eml dans le dump
    import time; time.sleep(0.4)  # async send
    if r.status_code in (302, 303):
        post_count = len(os.listdir(MAIL_DUMP_DIR))
        assert post_count > pre_count, "welcome email non dumpé"


def test_run_migrations_is_safe_under_concurrency(client):
    """gunicorn lance N workers qui migrent en meme temps : aucun ne doit
    mourir (course « duplicate column name », prod 502 du 2026-08-29)."""
    import threading
    import db
    errors = []

    def _run():
        try:
            db.run_migrations()
        except Exception as exc:  # pragma: no cover - on veut le message
            errors.append(repr(exc))

    threads = [threading.Thread(target=_run) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert errors == []
    # et l'ALTER est bien idempotent sur une colonne deja presente
    with db.standalone() as c:
        assert db._column_exists(c, "pilot_certifications", "review_status")


def test_home_and_directory_embed_interactive_map(client):
    home = client.get("/").data.decode()
    # Gris clair (positron) de jour, sombre en theme nuit : le noir permanent
    # a ete essaye et retire le 2026-09-20 (« on voit pas grand-chose »).
    assert 'id="aube-map"' in home and "tiles.openfreemap.org/styles/positron" in home
    assert "cartocdn" not in home
    directory = client.get("/pilotes").data.decode()
    assert 'id="aube-map"' in directory and 'window.AubeMap' in directory
    assert 'data-pilot-id=' in directory or "Aucun pilote" in directory


def test_application_mobile_sans_barre_web(client):
    """La WebView de l'app Flutter (agent AubePilotMobile/…) a sa propre barre
    d'onglets : le site ne lui sert pas la sienne (sinon deux menus en bas)."""
    normal = client.get("/").data.decode()
    assert 'class="mobile-tabs"' in normal and 'class="in-app"' not in normal
    app = client.get("/", headers={"User-Agent": "AubePilotMobile/1.4 (Android)"}).data.decode()
    assert 'class="mobile-tabs"' not in app and '<html lang="fr" dir="ltr" data-lang-prefix="" class="in-app"' in app
    # L'application lit ses onglets dans la page (memes chemins, meme langue) ;
    # un visiteur du site ne recoit pas ce bloc.
    import json
    import re
    def onglets(html):
        return json.loads(re.search(r'id="app-cfg">(.*?)</script>', html, re.S).group(1))["tabs"]
    assert 'id="app-cfg"' not in normal
    assert [o["path"] for o in onglets(app)] == ["/", "/missions", "/pilotes", "/messages", "/espace"]
    client.get("/lang/fr")


def test_selecteur_de_fond_de_carte(client):
    # Cinq fonds OpenFreeMap au choix du visiteur, gris par defaut de jour ;
    # le changement de style garde nos couches (transformStyle).
    home = client.get("/").data.decode()
    for s in ("styles/positron", "styles/dark", "styles/fiord", "styles/liberty", "styles/bright"):
        assert "tiles.openfreemap.org/" + s in home
    assert "aube_map_style" in home and "transformStyle" in home and "aube-style-ctrl" in home
    assert '"styles": {"gris": "Gris", "noir": "Noir"' in home.replace("&#34;", '"') or '"gris": "Gris"' in home


def test_carte_sans_cdn_externe(client):
    """La carte ne charge rien depuis un CDN : MapLibre est chez nous (meme
    empreinte SRI que la version 5.24.1 du paquet npm) et les tuiles passent par
    /tuiles/ (relais nginx ; en local, redirection vers OpenFreeMap)."""
    import hashlib, base64, os
    home = client.get("/").data.decode()
    assert "unpkg.com" not in home
    assert "/static/vendor/maplibre-gl-5.24.1/maplibre-gl.js" in home
    assert "transformRequest" in home and "'/tuiles/'" in home and "'/satellite/'" in home and "'/relief/'" in home
    racine = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static", "vendor", "maplibre-gl-5.24.1")
    js = open(os.path.join(racine, "maplibre-gl.js"), "rb").read()
    sri = "sha384-" + base64.b64encode(hashlib.sha384(js).digest()).decode()
    assert sri == "sha384-nXMl9YiLoSG5KBPTFgvxVuIqQQcqIvo0bFrvoEaGJC6r7IibIzF1S36Zbf/sKBtL"
    assert sri in home
    r = client.get("/tuiles/styles/positron")
    assert r.status_code == 302 and r.headers["Location"] == "https://tiles.openfreemap.org/styles/positron"
    r = client.get("/relief/terrarium/8/75/91.png")
    assert r.status_code == 302 and r.headers["Location"] == "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/8/75/91.png"
    r = client.get("/satellite/ArcGIS/rest/services/World_Imagery/MapServer/tile/1/0/0")
    assert r.status_code == 302 and r.headers["Location"].startswith("https://server.arcgisonline.com/ArcGIS/")
