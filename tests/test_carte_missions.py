"""De l'inscription ou du repère sur la carte jusqu'au devis, hors réseau."""
from html import unescape

import pytest


@pytest.fixture
def mission_form(monkeypatch):
    import mailer
    import app
    monkeypatch.setattr(app, "_ping_index", lambda *args: None)
    monkeypatch.setattr(mailer, "send_mission_alerts", lambda *args: None)
    monkeypatch.setattr(mailer, "send_mission_request", lambda *args: None)
    return dict(title="Relevé du parc", description="Photographier les sentiers du parc.",
                country="Canada", city="Sherbrooke", region="Québec", mission_type="photo",
                address="Adresse privée de test", is_urgent="1", currency="CAD")


def test_mission_ville_carte_et_devis(auth_client, client_user, pilot_user, mission_form, monkeypatch):
    import geocode
    import services
    calls = []
    def lookup(q, country, lang):
        calls.append((q, country))
        return dict(lat=45.40445, lng=-71.89995, country="Canada")
    monkeypatch.setattr(geocode, "lookup", lookup)
    c = auth_client(client_user["id"])
    r = c.post("/missions/nouvelle", data=mission_form)
    assert r.status_code == 302
    assert calls == [("Sherbrooke, Québec", "Canada")]
    mid = int(r.location.split("/")[-1])
    assert services.get_mission(mid)["lat"] == 45.40445
    query = dict(city="Sherbrooke", lat=45.4, lng=-71.9, near_only=1, radius_km=25, only_urgent=1)
    def ids(**overrides):
        return {m["id"]: m for m in c.get("/api/map", query_string={**query, **overrides}).json["missions"]}
    point = ids()[mid]
    assert point["lat"] == 45.40 and point["lng"] == -71.90
    assert "address" not in point and "client_user_id" not in point
    assert mid not in ids(city="Paris") and mid not in ids(lat=49)
    assert mid not in ids(mission_type="video")
    assert f'data-mission-map="{mid}"' in c.get("/missions", query_string=query).text
    pilot = auth_client(pilot_user["id"])
    assert pilot.post(f"/missions/{mid}/enchere", data=dict(
        price="500", currency="CAD", description="Photos de tous les sentiers et livraison numérique."
    )).status_code == 302
    assert services.get_mission(mid)["bids"][0]["pilot_user_id"] == pilot_user["id"]


def test_point_choisi_prioritaire_et_urgence(auth_client, client_user, mission_form, monkeypatch):
    import geocode
    import services
    monkeypatch.setattr(geocode, "lookup", lambda *args: pytest.fail("Point déjà fourni"))
    c = auth_client(client_user["id"])
    mission_form.update(lat="0", lng="0", is_urgent="")
    r = c.post("/missions/nouvelle", data=mission_form)
    mid = int(r.location.split("/")[-1])
    assert services.get_mission(mid)["lat"] == 0
    assert mid not in [m["id"] for m in c.get("/api/map?only_urgent=1").json["missions"]]
    assert mid in [m["id"] for m in c.get("/api/map?near=0.00000,0.00000&near_only=1").json["missions"]]


def test_demande_privee_apres_erreur(auth_client, client_user, pilot_user, mission_form):
    import services
    c = auth_client(client_user["id"])
    pid = pilot_user["id"]
    mission_form.update(lat="45.40", lng="-71.90", targeted_pilot_id=pid,
                        requires_insurance="1", budget_min=600, budget_max=400)
    html = c.post("/missions/nouvelle", data=mission_form).text
    assert f'name="targeted_pilot_id" value="{pid}"' in html
    assert 'name="visibility" value="private" checked' in html
    assert 'name="is_urgent" value="1" checked' in html
    assert 'name="requires_insurance" value="1" checked' in html
    mission_form["budget_max"] = 800
    r = c.post("/missions/nouvelle", data=mission_form)
    mid = int(r.location.split("/")[-1])
    assert services.get_mission(mid)["is_private"]
    assert mid not in [m["id"] for m in c.get("/api/map").json["missions"]]


def test_inscription_pilote_preserve_campagne(client, pilot_user, auth_client):
    assert 'role=pilot&amp;src=accueil' in client.get("/?src=video-fr").text
    html = client.get("/inscription?role=pilot&src=carte&country=Canada&city=Sherbrooke").text
    assert 'value="pilot" checked' in html and 'value="Sherbrooke"' in html
    with client.session_transaction() as session:
        assert session["signup_src"] == "video-fr"
    assert "role=pilot&src=invitation" in unescape(auth_client(pilot_user["id"]).get("/espace").text)
