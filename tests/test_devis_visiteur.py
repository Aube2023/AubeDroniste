"""Demande de devis depuis une fiche publique, avant authentification."""
import re
from html import unescape
from urllib.parse import parse_qs, urlsplit

import pytest


def _link(html, link_id):
    match = re.search(r'<a [^>]*href="([^"]+)"[^>]*id="' + link_id + '"', html)
    assert match
    return unescape(match[1])


def test_devis_apres_connexion(client, pilot_user, client_user):
    pid = pilot_user["id"]
    route = f"/missions/nouvelle?pilot={pid}"
    login = client.get(route + "&src=annuaire").location
    assert parse_qs(urlsplit(login).query) == {"next": [route]}
    response = client.post(login, data=dict(username=client_user["username"],
                                            password=client_user["_password"]))
    assert response.location == route
    form = client.get(response.location).text
    assert f'name="targeted_pilot_id" value="{pid}"' in form
    assert 'name="visibility" value="private" checked' in form


@pytest.mark.parametrize("codes", [False, True])
def test_forfait_apres_inscription(client, pilot_user, monkeypatch, codes):
    import aubemail_client
    import config
    import mailer
    import services

    pid = pilot_user["id"]
    pkg = services.create_pilot_package(pid, title="Photos du parc", description="Série de photos",
                                        mission_type="photo", price=205.75, currency="CAD")
    route = f"/missions/nouvelle?package={pkg}&pilot={pid}"
    login = client.get("/en/connexion", query_string={"next": route})
    signup = _link(login.text, "signup-link")
    assert urlsplit(signup).path == "/en/inscription"
    assert parse_qs(urlsplit(signup).query) == {
        "mission": ["1"], "pilot": [str(pid)], "package": [str(pkg)]}
    back = _link(client.get(signup).text, "login-link")
    assert parse_qs(urlsplit(back).query)["next"] == [route]

    monkeypatch.setattr(config, "ALLOW_LOCAL_ACCOUNTS", not codes)
    monkeypatch.setattr(aubemail_client, "provision_account",
                        lambda **kw: dict(ok=True, recovery_codes=["CODE-TEST"]))
    sent = []
    monkeypatch.setattr(mailer, "send", lambda **kw: sent.append(kw) or True)
    response = client.post(signup, data=dict(
        username=f"visiteur_{pid}", password="demo1234", confirm="demo1234",
        accept_terms="1", full_name="Camille Test", country="Canada", lat=45, lng=-71))
    dest = response.location
    if codes:
        recovery = client.get(dest)
        assert "CODE-TEST" in recovery.text
        dest = _link(recovery.text, "codes-continue")
    assert dest == route
    html = client.get(dest).text
    assert f'name="targeted_pilot_id" value="{pid}"' in html
    assert f'name="from_package_id" value="{pkg}"' in html
    assert 'name="visibility" value="private" checked' in html
    assert '205.75 CAD' in html
    for field in ("budget_min", "budget_max"):
        assert re.search(fr'name="{field}"[^>]*value="205.75"', html)

    response = client.post(dest, data=dict(
        targeted_pilot_id=pid, from_package_id=pkg, visibility="private",
        title="Photos du parc", description="Série de photos", mission_type="photo",
        country="Canada", lat=45, lng=-71, budget_min="205.75", budget_max="205.75", currency="CAD"))
    mission = services.get_mission(int(response.location.split("/")[-1]))
    assert mission["is_private"] and mission["targeted_pilot_id"] == pid
    assert mission["from_package_id"] == pkg
    assert "<strong>205.75</strong> CAD" in client.get(response.location).text
    assert [msg["to"] for msg in sent if msg["template"] == "mission_request"] == [pilot_user["email"]]


@pytest.mark.parametrize("query, fields, status", [
    ("", {"visibility": "private"}, 400),
    ("?pilot=123", {}, 400),
    ("", {"targeted_pilot_id": "invalide"}, 404),
    ("", {"from_package_id": "0"}, 404),
])
def test_cible_perdue_ne_publie_rien(auth_client, client_user, query, fields, status):
    import services

    c = auth_client(client_user["id"])
    data = dict(title="Relevé privé", description="Photographies", mission_type="photo",
                country="Canada", lat=45, lng=-71, **fields)
    assert c.post("/missions/nouvelle" + query, data=data).status_code == status
    assert not services.list_missions_by_client(client_user["id"])


def test_budget_dans_les_courriels(app_ctx, pilot_user):
    from flask import render_template

    mission = dict(id=123, title="Reportage", mission_type="photo", country="Canada",
                   budget_min=125.50, budget_max=240.75, currency="CAD")
    for template in ("mission_alert", "mission_request"):
        for suffix in ("html", "txt"):
            body = render_template(f"emails/{template}.{suffix}", pilot=pilot_user,
                                   mission=mission, distance_km=12, package=None)
            assert "125.50–240.75 CAD" in body
