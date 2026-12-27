"""Types de profil (pro / récréatif / école) : inscription, profil, onglets de
l'annuaire, carte, API, fiche publique. Imports dans les tests (conftest)."""
import re
import pytest


def test_create_user_with_kind_and_fallback(app_ctx, make_user):
    import auth
    import db
    import services
    u = make_user("kind_school", role="pilot")
    # make_user ne passe pas kind -> defaut pro
    assert services.get_pilot_profile(u["id"])["kind"] == "pro"
    uid = auth.create_user(username="kind_ecole_x", password="demo1234", full_name="École Test",
                           role="pilot", country="Canada", kind="school", send_welcome_email=False)
    assert db.fetchone("SELECT kind FROM pilot_profiles WHERE user_id=?", (uid,))["kind"] == "school"
    uid2 = auth.create_user(username="kind_bad_x", password="demo1234", full_name="Bad",
                            role="pilot", country="Canada", kind="boutique", send_welcome_email=False)
    assert db.fetchone("SELECT kind FROM pilot_profiles WHERE user_id=?", (uid2,))["kind"] == "pro"


def test_register_route_records_kind(client):
    import services
    r = client.post("/inscription", data={"accept_terms": "1", 
        "username": "kind_reg_rec", "password": "demo1234", "confirm": "demo1234",
        "full_name": "Rec Pilote", "role": "pilot", "kind": "recreational", "country": "France"})
    assert r.status_code in (302, 303)
    with client.application.app_context():
        import db
        uid = db.fetchone("SELECT id FROM users WHERE username='kind_reg_rec'")["id"]
        assert services.get_pilot_profile(uid)["kind"] == "recreational"
    # ecole : le nom d'ecole est initialise avec le nom saisi
    client.get("/deconnexion")
    client.post("/inscription", data={"accept_terms": "1", 
        "username": "kind_reg_school", "password": "demo1234", "confirm": "demo1234",
        "full_name": "Académie Drone Lyon", "role": "pilot", "kind": "school", "country": "France"})
    with client.application.app_context():
        import db
        uid = db.fetchone("SELECT id FROM users WHERE username='kind_reg_school'")["id"]
        prof = services.get_pilot_profile(uid)
        assert prof["kind"] == "school" and prof["business_name"] == "Académie Drone Lyon"
        assert services.public_name(prof) == "Académie Drone Lyon"   # en clair, pas masque


def test_search_filter_and_counts(app_ctx, make_user):
    import services
    pro = make_user("kind_s_pro", role="pilot", country="Belgique")
    rec = make_user("kind_s_rec", role="pilot", country="Belgique")
    sch = make_user("kind_s_sch", role="pilot", country="Belgique")
    services.upsert_pilot_profile(rec["id"], kind="recreational")
    services.upsert_pilot_profile(sch["id"], kind="school", business_name="Drone School BE",
                                  school_programs="A1/A3\nA2")
    ids = lambda kind: {p["id"] for p in services.search_pilots(country="Belgique", kind=kind, limit=500)}
    assert ids("") == {pro["id"], rec["id"], sch["id"]}
    assert ids("pro") == {pro["id"]}
    assert ids("recreational") == {rec["id"]}
    assert ids("school") == {sch["id"]}
    assert ids("boutique") == {pro["id"], rec["id"], sch["id"]}      # inconnu = tous
    counts = services.count_pilots_by_kind()
    assert counts["school"] >= 1 and counts["recreational"] >= 1 and counts["all"] >= counts["pro"]
    school = [p for p in services.search_pilots(country="Belgique", kind="school", limit=500)][0]
    assert school["business_name"] == "Drone School BE" and school["school_programs"].startswith("A1")


def test_directory_tabs_badges_and_school_name(client, make_user):
    import services
    with client.application.app_context():
        sch = make_user("kind_dir_sch", role="pilot", country="Suisse", full_name="Jean Secret")
        services.upsert_pilot_profile(sch["id"], kind="school", business_name="Swiss Drone Academy",
                                      school_programs="A1/A3\nSTS-01")
        rec = make_user("kind_dir_rec", role="pilot", country="Suisse")
        services.upsert_pilot_profile(rec["id"], kind="recreational")
    html = client.get("/pilotes?country=Suisse").data.decode()
    tabs = html.split('class="dir-tabs"')[1].split("</nav>")[0]
    # Le nombre est celui de la recherche, par catégorie ; une catégorie vide est absente.
    assert re.findall(r'>([^<>]+) <span class="n">(\d+)<', tabs) == [
        ("Tous", "2"), ("Pilotes récréatifs", "1"), ("Écoles", "1")]
    assert "Swiss Drone Academy" in html and "Jean Secret" not in html     # ecole en clair, personne jamais
    assert 'kind-badge kind-school' in html and 'kind-badge kind-recreational' in html
    assert "A1/A3 · STS-01" in html
    html = client.get("/pilotes?country=Suisse&kind=school").data.decode()
    assert "Swiss Drone Academy" in html and 'kind-badge kind-recreational' not in html
    assert 'name="kind" value="school"' in html          # le filtre survit au formulaire
    html = client.get("/pilotes?country=Suisse&kind=pro").data.decode()
    assert "Swiss Drone Academy" not in html
    assert 'value="thermographie"' in html               # la spécialité se choisit dans la barre


def test_api_and_map_expose_kind(client, make_user):
    import services
    with client.application.app_context():
        sch = make_user("kind_api_sch", role="pilot", country="Autriche", lat=48.2, lng=16.4)
        services.upsert_pilot_profile(sch["id"], kind="school", business_name="Wien Drone Schule")
    j = client.get("/api/pilotes?country=Autriche&kind=school").get_json()
    assert j["count"] >= 1 and all(p["kind"] == "school" for p in j["pilots"])
    m = client.get("/api/map?country=Autriche&kind=school").get_json()
    assert m["pilots"] and all(p["kind"] == "school" for p in m["pilots"])
    assert any(p["name"] == "Wien Drone Schule" for p in m["pilots"])
    assert client.get("/api/map?country=Autriche&kind=pro").get_json()["pilots"] == []


def test_pilot_edit_sets_kind_and_programs(client, auth_client, make_user):
    import services
    u = make_user("kind_edit", role="pilot", country="France")
    c = auth_client(u["id"])
    html = c.get("/espace/pilote").data.decode()
    assert 'name="kind"' in html and 'name="school_programs"' in html
    r = c.post("/espace/pilote", data={"kind": "school", "business_name": "École du Ciel",
                                       "school_programs": "A2 (EASA)\nSTS-01", "country": "France",
                                       "currency": "EUR", "travel_radius_km": "50"})
    assert r.status_code in (200, 302, 303)
    with client.application.app_context():
        prof = services.get_pilot_profile(u["id"])
        assert prof["kind"] == "school" and "STS-01" in prof["school_programs"]
    # vue par un visiteur anonyme (le CTA « Contacter » est masque sur sa propre fiche)
    with client.application.test_client() as anon:
        page = anon.get(f"/pilotes/{u['id']}").data.decode()
    assert "École du Ciel" in page and "Formations proposées" in page and "Contacter cette école" in page


def test_become_pilot_with_kind(client, auth_client, make_user):
    import services
    u = make_user("kind_become", role="client")
    c = auth_client(u["id"])
    assert 'name="kind"' in c.get("/espace/pilote").data.decode()
    c.post("/espace/pilote", data={"become_pilot": "1", "kind": "recreational"})
    with client.application.app_context():
        prof = services.get_pilot_profile(u["id"])
        assert prof["role"] == "both" and prof["kind"] == "recreational"


def test_home_has_school_card_and_shop_legend(client):
    html = client.get("/").data.decode()
    # la carte « École de formation » mene a la page dediee /ecoles
    assert 'href="/ecoles"' in html
    # Les boutiques sont desormais une VRAIE categorie (vente / reparation) :
    # elles figurent dans la legende de la carte. Ce test verifiait auparavant
    # l'inverse, quand la categorie n'existait pas encore (pas de promesse non
    # tenue) — elle existe maintenant, on verifie donc sa presence.
    assert "Boutiques" in html


def test_schools_page_and_full_school_signup(client):
    import services
    # inscription complete d'un organisme : site + formations des l'inscription
    r = client.post("/inscription", data={"accept_terms": "1", 
        "username": "kind_org_x", "password": "demo1234", "confirm": "demo1234",
        "full_name": "Centre RPAS Beauce", "role": "pilot", "kind": "school",
        "country": "Canada", "city": "Saint-Georges",
        "website": "https://rpas-beauce.ca",
        "school_programs": "Opérations de base (TC)\nOpérations avancées (TC)"})
    assert r.status_code in (302, 303)
    with client.application.app_context():
        import db
        uid = db.fetchone("SELECT id FROM users WHERE username='kind_org_x'")["id"]
        prof = services.get_pilot_profile(uid)
        assert prof["business_name"] == "Centre RPAS Beauce"
        assert prof["portfolio_url"] == "https://rpas-beauce.ca"
        assert "avancées" in prof["school_programs"]
    client.get("/deconnexion")
    html = client.get("/ecoles").data.decode()
    assert "Votre école," in html and "Inscrire mon école" in html
    assert "Centre RPAS Beauce" in html and "Opérations de base (TC)" in html
    assert "role=pilot&amp;kind=school" in html or "role=pilot&kind=school" in html
    # champs ecole presents sur le formulaire d'inscription
    reg = client.get("/inscription?role=pilot&kind=school").data.decode()
    assert 'name="website"' in reg and 'name="school_programs"' in reg and 'id="school-extra"' in reg
    # sitemap + pied de page
    assert "/ecoles</loc>" in client.get("/sitemap-fr.xml").data.decode()
    assert 'href="/ecoles"' in client.get("/missions").data.decode()


def test_map_markers_expose_photo_and_number(client, make_user):
    import db
    with client.application.app_context():
        u = make_user("map_photo", role="pilot", country="Islande", lat=64.1, lng=-21.9)
        db.execute("UPDATE users SET avatar_path=? WHERE id=?", ("uploads/avatar_%d.jpg" % u["id"], u["id"]))
        db.execute("INSERT OR IGNORE INTO pilot_profiles (user_id) VALUES (?)", (u["id"],))
        v = make_user("map_nophoto", role="pilot", country="Islande", lat=64.2, lng=-21.8)
        db.execute("INSERT OR IGNORE INTO pilot_profiles (user_id) VALUES (?)", (v["id"],))
    m = client.get("/api/map?country=Islande").get_json()
    by_id = {p["id"]: p for p in m["pilots"]}
    assert by_id[u["id"]]["avatar"] == "/media/w160/avatar_%d.jpg.webp" % u["id"]
    assert by_id[v["id"]]["avatar"] is None
    assert by_id[u["id"]]["no"] and by_id[v["id"]]["no"] == by_id[u["id"]]["no"] + 1
    assert "city" in by_id[u["id"]] and "rate" in by_id[u["id"]]


def test_photo_de_profil_cliquable_en_grand(client, make_user):
    """La photo de la fiche s'ouvre dans la visionneuse (attribut data-zoom)."""
    import db, services
    u = make_user("zoom_pilot", role="pilot", country="Canada")
    with client.application.app_context():
        services.upsert_pilot_profile(u["id"], is_available=1)
        db.execute("UPDATE users SET avatar_path=? WHERE id=?", ("uploads/avatar_u%d.jpg" % u["id"], u["id"]))
    html = client.get(f"/pilotes/{u['id']}").get_data(as_text=True)
    assert 'class="avatar big avatar-zoom"' in html and "data-zoom" in html
    assert "makeViewer" in client.get("/static/js/app.js").get_data(as_text=True)


def test_pilot_edit_specialites_presentes_et_jamais_effacees_par_un_envoi_partiel(client, auth_client, make_user):
    """Le bloc des spécialités avait disparu du formulaire le 2026-09-10 :
    chaque enregistrement effaçait les spécialités du pilote (trois pilotes
    en prod à zéro le 2026-09-21). Le bloc est de retour, et un envoi sans le
    formulaire complet (marqueur profile_form) ne touche plus aux listes."""
    import services
    u = make_user("spec_keep", role="pilot", country="Canada")
    with client.application.app_context():
        services.set_pilot_specialties(u["id"], ["inspection", "mapping"])
    c = auth_client(u["id"])
    html = c.get("/espace/pilote").data.decode()
    assert 'name="specialties" value="inspection" checked' in html and 'name="specialties" value="mapping" checked' in html
    assert 'id="specialites"' in html and 'name="profile_form"' in html
    base = {"kind": "pro", "country": "Canada", "currency": "CAD", "travel_radius_km": "50"}
    # envoi partiel (sans marqueur) : les spécialités restent
    c.post("/espace/pilote", data=base)
    with client.application.app_context():
        assert sorted(services.get_pilot_profile(u["id"])["specialties"]) == ["inspection", "mapping"]
    # formulaire complet : ce qui est coché fait foi
    c.post("/espace/pilote", data={**base, "profile_form": "1", "specialties": ["photo", "video"]})
    with client.application.app_context():
        assert sorted(services.get_pilot_profile(u["id"])["specialties"]) == ["photo", "video"]
