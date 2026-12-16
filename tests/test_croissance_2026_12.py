"""Six ameliorations du 2026-12-07 : plafond des videos du fil, liens
d'inscription suivis (?src=), bios et forfaits traduits automatiquement,
pays preselectionne (?pays=), page « Pays couverts » (/pays), adresse postale.
Aucun appel reseau : le moteur de traduction est simule."""
import io
from html import unescape

import pytest

# IMPORTANT : pas d'import db/services/config/app au niveau module (cf conftest).


# ---------------------------------------------------------------------------
# 1. Plafond des videos du fil
# ---------------------------------------------------------------------------

@pytest.fixture()
def feed_env(tmp_path, monkeypatch):
    import app as appmod
    monkeypatch.setattr(appmod, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(appmod.videos, "prepare", lambda rel: None)
    monkeypatch.setattr(appmod, "MAX_FEED_VIDEOS", 3)
    return appmod


def _video(name="clip.mp4"):
    return (io.BytesIO(b"\x00\x00\x00\x18ftypmp42fake"), name)


def test_fil_plafond_videos_refus_traduit_et_place_liberee(auth_client, make_user, feed_env):
    import feed
    p = make_user("fvcap", role="pilot", country="Canada", city="Montréal")
    c = auth_client(p["id"])
    for i in range(3):
        r = c.post("/fil", data={"body": f"vol {i}", "media": _video(f"v{i}.mp4")},
                   content_type="multipart/form-data")
        assert r.status_code == 302
    assert feed.count_active_videos(p["id"]) == 3
    html = unescape(c.get("/fil").data.decode())
    assert "Vidéos dans le fil : 3 sur 3" in html

    # La 4e est refusee entiere, avec un message clair ; rien n'est publie.
    r = c.post("/fil", data={"body": "de trop", "media": _video("v4.mp4")},
               content_type="multipart/form-data", follow_redirects=True)
    assert "Vous avez déjà 3 vidéos dans le fil" in unescape(r.data.decode())
    assert len(feed.list_posts(None, author_id=p["id"])) == 3
    # Une photo passe toujours.
    r = c.post("/fil", data={"body": "", "media": (io.BytesIO(b"\x89PNG\r\n\x1a\nx"), "a.png")},
               content_type="multipart/form-data")
    assert r.status_code == 302 and len(feed.list_posts(None, author_id=p["id"])) == 4

    # Supprimer une publication video libere la place.
    vid = next(x for x in feed.list_posts(None, author_id=p["id"]) if x["media_kind"] == "video")
    assert c.post(f"/fil/{vid['id']}/supprimer").status_code == 302
    assert feed.count_active_videos(p["id"]) == 2
    r = c.post("/fil", data={"body": "nouvelle", "media": _video("v5.mp4")},
               content_type="multipart/form-data")
    assert r.status_code == 302 and feed.count_active_videos(p["id"]) == 3


def test_fil_plafond_refus_en_espagnol(auth_client, make_user, feed_env, monkeypatch):
    import feed
    monkeypatch.setattr(feed_env, "MAX_FEED_VIDEOS", 1)
    p = make_user("fvcapes", role="pilot", country="Canada", city="Montréal")
    c = auth_client(p["id"])
    c.set_cookie("aube_lang", "es", domain="localhost.localdomain")
    # Deux videos d'un coup alors que le plafond est 1 : refus.
    r = c.post("/es/fil", data={"body": "x", "media": [_video("a.mp4"), _video("b.mp4")]},
               content_type="multipart/form-data", follow_redirects=True)
    assert "Ya tiene 1 videos en el muro" in unescape(r.data.decode())
    assert feed.list_posts(None, author_id=p["id"]) == []


def test_partage_depuis_le_portfolio_ne_compte_pas(make_user, app_ctx):
    import feed
    p = make_user("fvshare", role="pilot")
    feed.create_post(p["id"], "partage", medias=[(f"portfolio_u{p['id']}/1_x.mp4", "video", "video/mp4")])
    feed.create_post(p["id"], "propre", medias=[(f"feed_u{p['id']}/1_y.mp4", "video", "video/mp4")])
    assert feed.count_active_videos(p["id"]) == 1


# ---------------------------------------------------------------------------
# 2. Liens d'inscription suivis
# ---------------------------------------------------------------------------

def _register(client, username, role="pilot"):
    return client.post("/inscription", data={
        "accept_terms": "1", "username": username, "password": "demo1234",
        "confirm": "demo1234", "full_name": "Source Test", "role": role,
        "country": "Brésil", "city": "Recife",
    })


def test_nettoyage_du_code_source():
    from app import clean_signup_source
    assert clean_signup_source("LinkedIn-IN") == "linkedin-in"
    assert clean_signup_source("<script>alert(1)</script>") == "scriptalert1script"
    assert clean_signup_source("a b_c.d/é") == "abcd"
    assert clean_signup_source("x" * 80) == "x" * 40
    assert clean_signup_source("") == "" and clean_signup_source(None) == ""


def test_source_gardee_en_session_jusqu_au_compte(client, app_ctx):
    import db
    assert client.get("/es/inscription?src=Courriel-MX_2026").status_code == 200
    assert _register(client, "srcpilot1").status_code == 302
    row = db.fetchone("SELECT signup_source, role FROM users WHERE username='srcpilot1'")
    assert row["signup_source"] == "courriel-mx2026" and row["role"] == "pilot"


def test_source_posee_par_l_accueil_et_absente_sinon(client, app_ctx):
    import db
    client.get("/?src=linkedin")
    _register(client, "srcclient1", role="client")
    assert db.fetchone("SELECT signup_source FROM users WHERE username='srcclient1'")["signup_source"] == "linkedin"
    # Consommee par l'inscription : le compte suivant (meme navigateur) n'en a pas.
    client.post("/deconnexion")
    client.delete_cookie("aubepilot_sid", domain="localhost.localdomain")
    _register(client, "srcdirect1", role="client")
    assert db.fetchone("SELECT signup_source FROM users WHERE username='srcdirect1'")["signup_source"] is None


def test_source_posee_par_la_page_emplois(client, app_ctx):
    # Les publications renvoient vers /emplois?src=x : l'inscription qui suit garde la source.
    import db
    assert client.get("/en/emplois?src=x").status_code == 200
    _register(client, "srcjobs1")
    assert db.fetchone("SELECT signup_source FROM users WHERE username='srcjobs1'")["signup_source"] == "x"
    client.post("/deconnexion")
    client.delete_cookie("aubepilot_sid", domain="localhost.localdomain")
    # le visiteur déjà en anglais est redirigé vers /en/opportunites : le ?src= suit
    assert client.get("/opportunites?src=linkedin", follow_redirects=True).status_code == 200
    _register(client, "srcopp1")
    assert db.fetchone("SELECT signup_source FROM users WHERE username='srcopp1'")["signup_source"] == "linkedin"


def test_admin_inscriptions_par_source(auth_client, make_user, client, app_ctx):
    import db
    client.get("/inscription?src=campagne-admin")
    _register(client, "srcadm1")
    admin = make_user("srcadmin", role="client")
    db.execute("UPDATE users SET is_admin=1 WHERE id=?", (admin["id"],))
    client.delete_cookie("aubepilot_sid", domain="localhost.localdomain")
    c = auth_client(admin["id"])
    html = unescape(c.get("/admin/visites").data.decode())
    assert "Inscriptions par source" in html and "campagne-admin" in html
    import services
    row = next(s for s in services.signups_by_source(30) if s["source"] == "campagne-admin")
    assert row["accounts"] >= 1 and row["pilots"] >= 1


def test_politique_mentionne_le_code_de_campagne(client):
    html = unescape(client.get("/confidentialite").data.decode())
    assert "Version 1.14" in html and "16 décembre 2026" in html
    assert "code de campagne" in html


# ---------------------------------------------------------------------------
# 3. Bio et forfaits traduits automatiquement
# ---------------------------------------------------------------------------

@pytest.fixture()
def autotr(monkeypatch):
    import autotranslate as a
    a._queue.clear(); a._pending.clear(); a._paused_until = 0.0
    monkeypatch.setattr(a, "ENABLED", True)
    monkeypatch.setattr(a, "MIN_INTERVAL_S", 0)
    monkeypatch.setattr(a, "_start", lambda: None)
    yield a
    a._queue.clear(); a._pending.clear(); a._paused_until = 0.0


def test_bio_et_forfait_traduits_avec_mention(make_user, app_ctx, client, autotr, monkeypatch):
    import db
    import services
    import translate_provider
    calls = []

    def fake(text, src, dst):          # le moteur, jamais le reseau
        calls.append((text, src, dst))
        return {"Je survole les toitures-bio.": "I fly over rooftops-bio.",
                "Inspection toiture-pkg": "Roof inspection-pkg",
                "Photos et rapport-pkg.": "Photos and report-pkg."}.get(text, "")
    monkeypatch.setitem(translate_provider.PROVIDERS, "mymemory", fake)

    u = make_user("bio_tr", role="pilot", country="Canada", city="Montréal")
    db.execute("UPDATE users SET bio=? WHERE id=?", ("Je survole les toitures-bio.", u["id"]))
    services.create_pilot_package(u["id"], title="Inspection toiture-pkg",
                                  description="Photos et rapport-pkg.", price=300, currency="CAD")

    html = unescape(client.get(f"/en/pilotes/{u['id']}").data.decode())
    assert "Je survole les toitures-bio." in html and "I fly over" not in html
    assert calls == []                                   # rien pendant la page
    assert ("fr", "Je survole les toitures-bio.", "en") in autotr._pending

    autotr._drain()
    html = unescape(client.get(f"/en/pilotes/{u['id']}").data.decode())
    assert 'lang="en" dir="auto"' in html and "I fly over rooftops-bio." in html
    assert "Roof inspection-pkg" in html and "Photos and report-pkg." in html
    assert "Automatically translated · see the original" in html
    assert "Je survole les toitures-bio." in html          # l'original reste a deplier

    # En francais (langue du pilote) : original, pas de mention.
    html = unescape(client.get(f"/pilotes/{u['id']}").data.decode())
    assert "I fly over" not in html and "Traduit automatiquement" not in html

    # Bio changee : l'ancienne traduction est oubliee au menage.
    db.execute("UPDATE users SET bio=? WHERE id=?", ("Autre texte-bio", u["id"]))
    autotr.prune()
    assert not db.fetchone("SELECT 1 FROM text_translations WHERE src_text='Je survole les toitures-bio.'")
    assert db.fetchone("SELECT 1 FROM text_translations WHERE src_text='Inspection toiture-pkg'")


def test_texte_long_coupe_en_morceaux_et_remonte():
    import autotranslate as a
    text = ("Première phrase assez longue pour remplir. " * 20).strip() + "\n\nSecond paragraphe."
    tokens = a.split_text(text)
    pieces = [p for is_text, p in tokens if is_text]
    assert len(pieces) >= 3 and all(len(p.encode()) <= a.CHUNK_BYTES for p in pieces)
    assert "".join(p for _, p in tokens) == text            # rien de perdu
    giant = "x" * 3000
    assert all(len(p.encode()) <= a.CHUNK_BYTES for ok, p in a.split_text(giant) if ok)


def test_fournisseur_choisi_par_variable(monkeypatch):
    import autotranslate
    import translate_provider as tp
    monkeypatch.setitem(tp.PROVIDERS, "maison", lambda text, src, dst: f"[{dst}] {text}")
    monkeypatch.setattr(tp, "TRANSLATE_PROVIDER", "maison")
    assert autotranslate._fetch("toit", "fr", "en") == "[en] toit"
    monkeypatch.setattr(tp, "TRANSLATE_PROVIDER", "inconnu")
    with pytest.raises(tp.Unavailable):
        tp.translate_text("toit", "fr", "en")


# ---------------------------------------------------------------------------
# 4. Pays preselectionne
# ---------------------------------------------------------------------------

def test_inscription_pays_preselectionne(client):
    html = client.get("/es/inscription?pays=br").data.decode()
    assert '<option value="Brésil" selected>' in html
    html = client.get("/es/inscription?pays=ZZ").data.decode()
    assert " selected>" not in html.split('name="country"', 1)[1].split("</select>", 1)[0]
    html = client.get("/es/inscription?pays=%3Cx%3E").data.decode()
    assert "&lt;x&gt;" not in html.split('name="country"', 1)[1].split("</select>", 1)[0]


# ---------------------------------------------------------------------------
# 5. Pays couverts
# ---------------------------------------------------------------------------

def test_page_pays_couverts(make_user, app_ctx, client):
    import db
    a = make_user("paysa", role="pilot", country="Islande", city="Reykjavik", lat=64.15, lng=-21.94)
    make_user("paysb", role="pilot", country="Islande", city="Akureyri", lat=65.68, lng=-18.09)
    hidden = make_user("paysc", role="pilot", country="Groenland", city="Nuuk", lat=64.2, lng=-51.7)
    db.execute("UPDATE pilot_profiles SET is_available=0 WHERE user_id=?", (hidden["id"],))
    make_user("paysclient", role="client", country="Mongolie", city="Oulan-Bator")

    html = unescape(client.get("/pays").data.decode())
    assert "Pays couverts par AubePilot" in html
    assert "Islande" in html and "/pilotes/pays/islande" in html
    assert "Groenland" not in html            # pilote masque : pays absent
    assert "Mongolie" not in html             # aucun pilote
    assert a["full_name"] not in html and "paysa" not in html   # jamais de nom
    assert "tiles.openfreemap.org" in html and "vendor/maplibre-gl-5.24.1/maplibre-gl.js" in html

    html = unescape(client.get("/en/pays").data.decode())
    assert "Countries covered by AubePilot" in html and "Iceland" in html
    assert client.get("/sw/pays").status_code == 200


def test_prefixe_fr_renvoie_a_la_racine(client):
    r = client.get("/fr/pays")
    assert r.status_code == 301 and r.headers["Location"].endswith("/pays")
    r = client.get("/fr/inscription?src=x&pays=BR")
    assert r.status_code == 301 and r.headers["Location"].endswith("/inscription?src=x&pays=BR")
    assert client.get("/fr/").headers["Location"].endswith("/")
    loc = client.get("/fr//evil.example/x").headers["Location"]
    assert "//evil.example" not in loc and loc.endswith("/evil.example/x")


def test_pays_au_sitemap_et_au_pied_de_page(client):
    assert "/pays</loc>" in client.get("/sitemap-fr.xml").data.decode()
    assert "/en/pays</loc>" in client.get("/sitemap-en.xml").data.decode()
    html = unescape(client.get("/").data.decode())
    assert 'href="/pays"' in html and "Pays couverts" in html


# ---------------------------------------------------------------------------
# 6. Adresse postale
# ---------------------------------------------------------------------------

ADDRESS = "8877 rue Lajeunesse, Montréal (Québec) H2M 1R8, Canada"


def test_adresse_postale_partout(client):
    assert ADDRESS in unescape(client.get("/mentions-legales").data.decode())
    assert ADDRESS in unescape(client.get("/cgu").data.decode())
    assert ADDRESS in unescape(client.get("/confidentialite").data.decode())
    footer = unescape(client.get("/").data.decode()).split('<footer', 1)[1]
    assert "Adresse postale : L'Aube Étoilée inc., " + ADDRESS in footer
    footer = unescape(client.get("/en/").data.decode()).split('<footer', 1)[1]
    assert "Mailing address: L'Aube Étoilée inc., " + ADDRESS in footer


# ---------------------------------------------------------------------------
# Drapeau du pays sur les fiches
# ---------------------------------------------------------------------------

def test_drapeau_pays():
    import geoip
    assert geoip.flag_for_name("Sénégal") == "🇸🇳"
    assert geoip.flag_for_name("france") == "🇫🇷"
    assert geoip.flag_for_name("Atlantide") == ""
    assert geoip.flag_for_name("") == ""


def test_drapeau_sur_fiche_pilote(make_user, app_ctx, client):
    u = make_user("drapeau", role="pilot", country="Sénégal", city="Dakar", lat=14.7, lng=-17.4)
    html = client.get(f"/pilotes/{u['id']}").data.decode()
    assert "🇸🇳" in html
