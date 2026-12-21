"""Reseau mondial (2026-12-20) : pilotes, entreprises et ecoles comptes a part
par pays, sur /pays et dans le grand bandeau de l'accueil. Jamais de nom."""
from html import unescape


def _peuple(make_user):
    import db
    a = make_user("rm_pilote", role="pilot", country="Kiribati", city="Reykjavik", lat=64.15, lng=-21.94)
    b = make_user("rm_ecole", role="pilot", country="Kiribati", city="Akureyri", lat=65.68, lng=-18.09)
    c = make_user("rm_boite", role="pilot", country="Samoa", city="Santiago", lat=-33.45, lng=-70.66)
    d = make_user("rm_boutique", role="pilot", country="Samoa", city="Santiago", lat=-33.45, lng=-70.66)
    db.execute("UPDATE pilot_profiles SET kind='school' WHERE user_id=?", (b["id"],))
    db.execute("UPDATE pilot_profiles SET kind='company' WHERE user_id=?", (c["id"],))
    db.execute("UPDATE pilot_profiles SET kind='shop' WHERE user_id=?", (d["id"],))
    return a


def test_comptes_par_famille(make_user, app_ctx):
    import services
    avant = services.network_totals()
    _peuple(make_user)
    rows = {r["name"]: r for r in services.covered_countries()}
    assert (rows["Kiribati"]["pilots"], rows["Kiribati"]["companies"], rows["Kiribati"]["schools"]) == (1, 0, 1)
    assert (rows["Samoa"]["pilots"], rows["Samoa"]["companies"], rows["Samoa"]["schools"]) == (0, 2, 0)
    tot = services.network_totals()
    assert {k: tot[k] - avant[k] for k in tot} == {"countries": 2, "pilots": 1, "companies": 2, "schools": 1, "total": 4}


def test_page_reseau_mondial(make_user, app_ctx, client):
    a = _peuple(make_user)
    html = unescape(client.get("/pays").data.decode())
    assert "Le réseau mondial du drone" in html and 'class="net-filters"' in html
    assert "Entreprises" in html and "Écoles" in html
    assert a["full_name"] not in html and "rm_pilote" not in html
    html = unescape(client.get("/en/pays").data.decode())
    assert "The worldwide drone network" in html and "Schools" in html


def test_bandeau_accueil(make_user, app_ctx, client):
    _peuple(make_user)
    html = unescape(client.get("/").data.decode())
    assert 'id="reseau-mondial"' in html and "Voir le réseau mondial" in html
    assert "/pilotes/pays/samoa" in html
    html = unescape(client.get("/ja/").data.decode())
    assert "ドローンの世界ネットワーク" in html

