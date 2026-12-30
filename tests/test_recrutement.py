"""Recrutement gratuit, prix dans la monnaie du visiteur, liste des offres
(2026-12-29) : candidature, invitations, statuts, cloisonnement ; taux de
change ; résumés d'Adzuna sans chevrons ; « UAV » des chantiers néerlandais."""
import json
import re
from datetime import date, timedelta

import pytest

import fx
import job_posts
import opportunities as opp

RATES = {"date": date.today().isoformat(), "rates": {"EUR": 1.0, "CAD": 1.5323, "USD": 1.0662, "XOF": 655.957, "JPY": 173.9}}


@pytest.fixture
def taux(tmp_path, monkeypatch):
    def pose(data):
        f = tmp_path / "fx.json"
        f.write_text(json.dumps(data))
        monkeypatch.setattr(fx, "RATES_FILE", str(f))
        monkeypatch.setattr(fx, "_cache", {"mtime": None, "rates": {}})
    pose(RATES)
    return pose


@pytest.fixture(autouse=True)
def _nettoyage(_app):
    yield
    import db
    with _app.app_context():
        db.execute("DELETE FROM opportunities WHERE source IN ('aubepilot','essai')")


def _offre(app, poster_id, **extra):
    fields, errors = job_posts.validate({
        "title": "Pilote de drone, inspection", "org": "Aerium Essai", "country": "Canada", "region": "QC",
        "city": "Granby", "employment_type": "full_time", "salary": "", "closes_at": "", "apply_url": "",
        "apply_email": "", "description": "Inspection de lignes électriques au Québec, brevet avancé exigé. " * 3, **extra})
    assert errors == []
    with app.app_context():
        return job_posts.create(poster_id, fields, publish=True)


# --- monnaie -----------------------------------------------------------------

def test_conversion_arrondie_et_prudente(taux):
    assert fx.local_text(16, "EUR", "CAD") == "25\u00a0CAD"
    assert fx.local_text(16, "EUR", "XOF") == "10\u202f500\u00a0XOF"
    assert fx.local_text(16, "EUR", "EUR") == "" and fx.local_text(16, "EUR", "ZZZ") == ""
    assert fx.local_text(None, "EUR", "CAD") == "" and fx.local_text(0, "EUR", "CAD") == ""
    taux(dict(RATES, date=(date.today() - timedelta(days=fx.MAX_AGE_DAYS + 1)).isoformat()))
    assert fx.local_text(16, "EUR", "CAD") == ""      # taux trop vieux : prix d'origine
    assert fx.currency_for("SN") == "XOF" and fx.currency_for("ca") == "CAD" and fx.currency_for("") == ""


def test_lecture_des_deux_sources():
    ecb = fx.parse_ecb(b"<Cube time='2026-12-29'><Cube currency='USD' rate='1.0662'/><Cube currency='CAD' rate='1.5323'/></Cube>")
    assert ecb == {"date": "2026-12-29", "rates": {"EUR": 1.0, "USD": 1.0662, "CAD": 1.5323}}
    world = fx.parse_world(b'{"date":"2026-12-29","eur":{"usd":1.0666,"cad":1.5320,"mad":10.95,"btc":0.00001}}')
    assert "BTC" not in world["rates"]
    got = fx.merge(ecb, world)["rates"]
    assert got["USD"] == 1.0662 and got["MAD"] == 10.95           # la BCE fait foi, l'autre complète
    fou = dict(world, rates={"USD": 9.0, "CAD": 1.53, "MAD": 1.0})
    assert "MAD" not in fx.merge(ecb, fou)["rates"]               # elle contredit la BCE : écartée
    assert fx.merge({}, {}) == {"date": "", "rates": {}}


def test_prix_de_la_carte_selon_le_pays(app, client, taux, monkeypatch):
    import app as application
    import geoip
    monkeypatch.setattr(geoip, "country_code", lambda ip: "CA")
    monkeypatch.setattr(application.bots, "is_bot", lambda h: False)
    with app.test_request_context("/"):
        assert "≈ 25\u00a0CAD/h" in application.price(16, "EUR", "/h") and 'title="16 EUR/h"' in application.price(16, "EUR", "/h")
    with app.test_request_context("/"):
        assert application.price(16, "CAD") == "16 CAD" and application.price_local(16, "CAD") == ""
    with app.test_request_context("/"):
        assert application.salary(50000, 75000, "EUR").startswith("50\u202f000 – 75\u202f000 EUR")
    monkeypatch.setattr(application.bots, "is_bot", lambda h: True)
    with app.test_request_context("/"):
        assert application.price(16, "EUR") == "16 EUR"           # un moteur de recherche lit le vrai prix


# --- textes repris d'Adzuna -----------------------------------------------------

@pytest.mark.parametrize("sale, propre", [
    ("pSyngenta AG zoekt een analist. /ppJe combineert data-analyse. /p", "Syngenta AG zoekt een analist. Je combineert data-analyse."),
    ("h3Instructeur UAS /h3h3Iets voor jou? /h3 pJe geeft les. /p", "Instructeur UAS. Iets voor jou? Je geeft les."),
    ("pAs bProduct Manager, Drone cells, /b you will lead", "As Product Manager, Drone cells, you will lead"),
])
def test_balises_sans_chevrons(sale, propre):
    assert opp.unbreak_markup(sale) == propre


@pytest.mark.parametrize("texte", [
    "Pilote de drone h/f, permis B exigé.", "Bring 5 years of PX4 and/or ArduPilot work.", "PX4 developer, 50/50 split, p. 4",
    "bLOS and BVLOS operations", "Travail 3/4 temps", "", "plan de vol et photogrammétrie",
])
def test_textes_sains_intacts(texte):
    assert opp.unbreak_markup(texte) == texte


def test_uav_des_chantiers_neerlandais():
    for t in ("Directievoerder UAV", "Toezichthouder uav", "Senior Contractmanager GWW | RAW & UAV-infra",
              "Contract Manager (UAV-GC) Doordewind I & II"):
        assert not opp.job_matches(t), t
    for t in ("Militair UAS Instructeur: Drone Training & BVLOS", "UAV Hardware engineer - Drones", "UAV Test Pilot",
              "Contract drone pilot (UAV)", "Senior UAV Design Engineer"):
        assert opp.job_matches(t), t


# --- liste ------------------------------------------------------------------------

def test_liste_pays_du_visiteur_salaire_et_contrat(app, client, taux, monkeypatch):
    import app as application
    import db
    import geoip
    jour = date.today().isoformat()
    with app.app_context():
        for i, (pays, org) in enumerate([("Pays-Bas", "Gros")] * 6 + [("Pays-Bas", "Petit"), ("France", "Vol"), ("Canada", "Nord")]):
            db.execute("INSERT INTO opportunities (source, source_ref, kind, title_fr, title_en, summary_fr, summary_en, org, country, region, "
                       "url_fr, notice_type, published_at, first_seen_at, last_seen_at) VALUES ('essai',?,'job',?,?,?,?,?,?,?,?,?,?,?,?)",
                       (f"r{i}", f"Essai{i}", f"Essai{i}", "Vols. (50,000–75,000)", "Vols. (50,000–75,000)", org, pays, pays,
                        "https://exemple.com", "permanent, full time", jour, jour, jour))
        import services
        rang = [(o["country"], o["org"]) for o in services.list_opportunities(kind="job", text="Essai", first_country="Canada")]
        assert rang[0] == ("Canada", "Nord")                       # le pays du visiteur
        assert {r[0] for r in rang[1:3]} == {"Pays-Bas", "France"}  # puis les pays alternent
        assert ("Pays-Bas", "Petit") in rang[1:5]                  # et les employeurs aussi
        assert len(rang) == 9
    monkeypatch.setattr(geoip, "country_code", lambda ip: "CA")
    monkeypatch.setattr(application.bots, "is_bot", lambda h: False)
    page = client.get("/emplois?q=Essai").get_data(as_text=True)
    assert page.index("Nord") < page.index("Petit")
    assert "50\u202f000 – 75\u202f000 EUR" in page and "≈ 76\u202f600 – 115\u202f000\u00a0CAD" in page and "(50,000" not in page
    assert "Permanent" in page and "data-rel" in page


# --- recrutement --------------------------------------------------------------------

def test_postuler_puis_suivre_la_candidature(app, auth_client, make_user):
    import db
    patron = make_user("recrue1", role="client")
    pilote = make_user("recrue2", role="pilot")
    autre = make_user("recrue3", role="client")
    oid = _offre(app, patron["id"])

    c = auth_client(autre["id"])                                       # pas de fiche de pilote : on l'invite à la créer
    r = c.post(f"/emplois/{oid}/postuler", data={"message": "x"})
    assert r.status_code == 302 and "/espace/pilote" in r.headers["Location"]
    assert c.get(f"/espace/offres/{oid}/candidatures").status_code == 404

    c = auth_client(pilote["id"])
    assert "job-apply" in c.get(f"/emplois/{oid}").get_data(as_text=True)
    for _ in range(2):                                           # deux fois : une seule candidature
        c.post(f"/emplois/{oid}/postuler", data={"message": "Mon courriel : pilote@exemple.com"})
    with app.app_context():
        rows = db.fetchall("SELECT * FROM job_applications WHERE opp_id=?", (oid,))
        assert len(rows) == 1 and rows[0]["status"] == "new"
        fil = db.fetchall("SELECT * FROM direct_messages WHERE client_user_id=? AND pilot_user_id=?", (patron["id"], pilote["id"]))
        assert len(fil) == 1 and f"/emplois/{oid}" in fil[0]["body"] and "pilote@exemple.com" in fil[0]["body"]
    assert f"/emplois/{oid}/retirer" in c.get("/espace/offres").get_data(as_text=True)

    c = auth_client(patron["id"])
    page = c.get(f"/espace/offres/{oid}/candidatures").get_data(as_text=True)
    assert "pilote@exemple.com" in page and f"/pilotes/{pilote['id']}" in page
    c.post(f"/espace/offres/{oid}/candidatures/{rows[0]['id']}", data={"status": "shortlisted"})
    c.post(f"/espace/offres/{oid}/candidatures/{rows[0]['id']}", data={"status": "n'importe quoi"})
    with app.app_context():
        assert job_posts.application_of(oid, pilote["id"])["status"] == "shortlisted"
        assert job_posts.recruiting_pair(patron["id"], pilote["id"]) and not job_posts.recruiting_pair(patron["id"], autre["id"])
    # répondre avec ses coordonnées est permis : une embauche ne passe pas par une réservation
    c.post(f"/messages/contact/{patron['id']}/{pilote['id']}", data={"body": "Appelez-moi au 514 555 0123"})
    with app.app_context():
        assert db.fetchone("SELECT COUNT(*) AS n FROM direct_messages WHERE body LIKE '%514 555 0123%' AND client_user_id=?", (patron["id"],))["n"] == 1

    c = auth_client(pilote["id"])
    c.post(f"/emplois/{oid}/retirer")
    with app.app_context():
        assert job_posts.application_of(oid, pilote["id"]) is None


def test_inviter_un_pilote_une_seule_fois(app, auth_client, make_user, monkeypatch):
    import db
    patron = make_user("recrue4", role="client")
    pilote = make_user("recrue5", role="pilot")
    second = make_user("recrue6", role="pilot")
    oid = _offre(app, patron["id"])
    assert auth_client(pilote["id"]).post(f"/espace/offres/{oid}/inviter/{second['id']}").status_code == 404   # pas son offre
    c = auth_client(patron["id"])
    for _ in range(2):
        c.post(f"/espace/offres/{oid}/inviter/{pilote['id']}")
    with app.app_context():
        fil = db.fetchall("SELECT body FROM direct_messages WHERE client_user_id=? AND pilot_user_id=?", (patron["id"], pilote["id"]))
        assert len(fil) == 1 and f"/emplois/{oid}" in fil[0]["body"]
        monkeypatch.setattr(job_posts, "MAX_INVITES", 1)
        assert job_posts.invite(job_posts.get(oid), second["id"]) == "job.invite_limit"
        db.execute("UPDATE opportunities SET status='closed' WHERE id=?", (oid,))
        assert job_posts.invite(job_posts.get(oid), second["id"]) == "job.invite_none"
        assert job_posts.apply(job_posts.get(oid), {"id": second["id"]}, "") is None      # offre fermée


def test_offre_sans_lien_ni_courriel_acceptee():
    _f, errors = job_posts.validate({"title": "Pilote de drone", "org": "Essai", "country": "Canada", "description": "x" * 200})
    assert errors == []
    _f, errors = job_posts.validate({"title": "Pilote de drone", "org": "Essai", "country": "Canada", "description": "x" * 200,
                                     "apply_email": "pas un courriel"})
    assert errors == ["job.err_apply"]
