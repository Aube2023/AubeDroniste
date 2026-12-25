"""TVA et taxe de vente des pilotes hors du Canada (taxes.py, 4., 2026-12-24)."""
from html import unescape

import pytest

import taxes

DESC = "Inspection de toiture par drone, photos 4K et rapport PDF"
FR = {"country": "France", "vat_number": "FR12345678901", "vat_rate": 20.0, "vat_country": "FR"}


@pytest.mark.parametrize("raw,code,out", [
    ("fr 12 345678901", "FR", "FR12345678901"), ("12345678901", "IT", "IT12345678901"),
    ("EL123456789", "GR", "EL123456789"), ("CHE-123.456.789 TVA", "CH", "CHE123456789"),
    ("123456789 MVA", "NO", "NO123456789"), ("GB 123 4567 89", "GB", "GB123456789"),
    ("TX-12-3456789", "US", "TX123456789"), ("", "FR", "")])
def test_numeros(raw, code, out):
    assert taxes.normalize_vat(raw, code) == out


@pytest.mark.parametrize("raw,code", [("DE123456789", "FR"), ("123", "IT"), ("ABCDE", "US"), ("<b>1</b>", "US")])
def test_numeros_refuses(raw, code):
    with pytest.raises(ValueError):
        taxes.normalize_vat(raw, code)


def test_taux():
    assert taxes.normalize_vat_rate("", "FR") == 20.0
    assert taxes.normalize_vat_rate("8,1 %", "CH") == 8.1
    for raw, code in (("", "US"), ("0", "FR"), ("31", "FR"), ("-5", "FR"), ("nan", "FR"), ("1e1", "FR")):
        with pytest.raises(ValueError):
            taxes.normalize_vat_rate(raw, code)


def test_tous_les_pays_payables_sont_prevus():
    import payments
    sans = payments._STRIPE_CONNECT_COUNTRIES - set(taxes.VAT_RATES)
    assert sans == {"CA", "US", "GI"}
    assert set(taxes.VAT_RATES) == set(taxes._VAT_FORMATS)


def test_quand_la_tva_est_proposee():
    toit = {"country": "France", "mission_type": "toiture"}
    photo = {"country": "France", "mission_type": "photo"}
    t = lambda m, c=None, **k: taxes.mission_taxes(100, FR, m, {"country": c} if c else None, **k)["total"]
    assert t(toit) == 20 and t(toit, "Belgique") == 20          # immeuble : la ou il se trouve
    assert t(photo, "France") == 20 and t(photo) == 20
    assert t(photo, "Belgique") == 0                             # client ailleurs : au pilote de dire
    assert t(photo, "Belgique", own_vat=True) == 20 and t(photo, "France", own_vat=False) == 0
    assert t(dict(toit, country="Espagne")) == 0
    # sans numero, ou numero d'un autre pays que l'actuel : rien, meme demande
    assert taxes.mission_taxes(100, {"country": "France"}, toit, own_vat=True)["total"] == 0
    assert taxes.mission_taxes(100, dict(FR, country="Italie"), dict(toit, country="Italie"), own_vat=True)["total"] == 0


def test_mission_au_canada_garde_ses_regles():
    r = taxes.mission_taxes(100, FR, {"country": "Canada", "region": "Québec", "mission_type": "toiture"}, own_vat=True)
    assert [(l["code"], l.get("by")) for l in r["lines"]] == [("GST", "platform"), ("QST", "platform")]
    ca = {"country": "Canada", "gst_number": "123456782 RT0001"}
    assert taxes.mission_taxes(100, ca, {"country": "France"}, own_vat=True)["lines"] == []


def test_du_profil_au_versement(auth_client, make_user, monkeypatch):
    import config, services
    monkeypatch.setattr(config, "STRIPE_CONNECT_ENABLED", True)
    p = make_user("vat_p", role="pilot", country="France", city="Lyon")
    c = make_user("vat_c", role="client", country="France", city="Lyon")
    services.set_pilot_stripe_account(p["id"], f"acct_fake_{p['id']}", True, True)
    mid = services.create_mission(c["id"], title="Toiture", description="Inspection d'une toiture",
                                  mission_type="inspection", country="France", region="", city="Lyon", currency="EUR")
    ac = auth_client(p["id"])
    page = unescape(ac.get(f"/missions/{mid}").data.decode())
    assert 'name="own_vat"' not in page and "numéro de TVA" in page
    assert 'name="vat_number"' in ac.get("/espace/pilote").data.decode()
    r = ac.post("/espace/pilote/taxes", data={"vat_number": "FR12", "vat_rate": ""}, follow_redirects=True)
    assert "Numéro de taxe invalide" in unescape(r.data.decode())
    ac.post("/espace/pilote/taxes", data={"vat_number": "FR 12 345 678 901", "vat_rate": ""})
    assert services.pilot_tax_party(p["id"])["vat_rate"] == 20
    page = unescape(ac.get(f"/missions/{mid}").data.decode())
    assert "Ajouter TVA 20 %" in page and '<option value="add" selected>' in page
    form = {"price": "300", "currency": "EUR", "description": DESC}
    ac.post(f"/missions/{mid}/enchere", data=dict(form, own_vat="none"))
    assert services.list_bids(mid)[0]["tax_amount"] == 0
    assert '<option value="none" selected>' in ac.get(f"/missions/{mid}").data.decode()   # choix garde
    ac.post(f"/missions/{mid}/enchere", data=dict(form, own_vat="add"))
    bid = services.list_bids(mid)[0]
    assert bid["tax_amount"] == 60
    bk = services.get_booking(services.accept_bid(mid, bid["id"], c["id"]))
    assert services.booking_total(bk) == 360 and services.booking_amount_cents(bk) == 36000
    assert services.pilot_net(bk) == 300                      # 300 - 60 de commission + 60 de TVA
    assert not taxes.loads(bk["fee_taxes"])                    # commission detaxee
    html = unescape(auth_client(c["id"]).get(f"/reservations/{bk['id']}").data.decode())
    assert "TVA 20 %" in html and "FR12345678901" in html and "360.00" in html


def test_devis_depuis_la_conversation(make_user):
    import services
    p = make_user("vat_conv_p", role="pilot", country="Italie", city="Rome")
    c = make_user("vat_conv_c", role="client", country="Italie", city="Rome")
    services.set_pilot_stripe_account(p["id"], f"acct_fake_{p['id']}", True, True)
    services.set_pilot_vat(p["id"], "IT12345678901", 22, "IT")
    services.send_contact_message(client_id=c["id"], pilot_id=p["id"], sender_id=c["id"],
                                  body="Bonjour, une photo de villa ?")
    mission = {"title": "Villa", "description": "Photos d'une villa", "mission_type": "photo", "country": "Italie",
               "region": "", "city": "Rome", "currency": "EUR"}
    mid = services.propose_quote_from_contact(c["id"], p["id"], mission=mission,
                                              bid={"price": 100, "currency": "EUR", "description": DESC})
    assert services.list_bids(mid)[0]["tax_amount"] == 22
