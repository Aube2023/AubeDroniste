"""Parcours de remise, corrections et paiement différé sans appel Stripe réel."""


def test_livraison_correction_et_versement_unique(funded_booking, pilot_user, client_user,
                                                  auth_client, monkeypatch):
    import db
    import services
    import payments
    bid = funded_booking
    pid, cid = pilot_user["id"], client_user["id"]
    url = f"/reservations/{bid}"
    calls = []
    monkeypatch.setattr(payments, "release_to_pilot", lambda **kw: calls.append(kw) or "tr_remise")
    from io import BytesIO

    def upload(content=b"photos"):
        response = auth_client(pid).post(url + "/livrables", data={"file": [
            (BytesIO(b"plan"), "plan.pdf"), (BytesIO(content), "photos.zip")]})
        assert response.status_code == 302
        return services.get_booking(bid)["delivery_file_id"]

    assert auth_client(cid).post(url + "/livrables", data={
        "file": (BytesIO(b"x"), "x.pdf")}).status_code == 403
    auth_client(cid).post(url + "/valider")
    assert not calls and "/valider" not in auth_client(cid).get(url).text
    assert not upload(b"")
    assert not services.list_deliverables(bid)
    v1 = upload()
    assert v1 and len(services.list_deliverables(bid)) == 2
    assert services.get_booking(bid)["delivered_at"]
    assert db.fetchone("SELECT COUNT(*) AS n FROM messages WHERE recipient_user_id=? "
                       "AND body LIKE 'Vos fichiers sont prêts%'", (cid,))["n"] == 1
    assert "Livrer au client" not in auth_client(pid).get(url).text
    assert auth_client(pid).post(url + "/livrer").status_code in (404, 405)
    assert not services.delete_deliverable(v1, pid)
    assert "Demander une correction" in auth_client(cid).get(url).text
    db.execute("UPDATE bookings SET delivered_at=datetime('now','-9 days'), "
               "paid_at=datetime('now','-10 days') WHERE id=?", (bid,))
    assert bid in services.stale_funded_bookings(7)
    auth_client(cid).post(url + "/correction", data=dict(version=v1, note="Corriger la photo 2"))
    assert not services.confirm_completion(bid, cid, auto_days=7)
    assert upload(b"") == v1
    assert not services.get_booking(bid)["delivered_at"]
    assert bid not in services.stale_funded_bookings(7)
    assert "Corriger la photo 2" in auth_client(pid).get(url).text
    v2 = upload()
    assert v2 > v1
    assert not services.get_booking(bid)["revision_note"]
    assert not services.request_revision(bid, cid, v1, "Ancienne version")
    assert bid not in services.stale_funded_bookings(7)
    auth_client(cid).post(url + "/valider", data=dict(version=v1))
    assert not calls
    for _ in range(2):
        auth_client(cid).post(url + "/valider", data=dict(version=v2))
    assert len(calls) == 1 and calls[0]["pilot_amount"] == 800
    assert calls[0]["pilot_account_id"] == f"acct_fake_{pid}"
    assert services.get_booking(bid)["status"] == "completed"


def test_nouveau_depot_et_litige(funded_booking, pilot_user, client_user, auth_client):
    from io import BytesIO
    import db
    import services
    bid = funded_booking
    url = f"/reservations/{bid}/livrables"
    pilot = auth_client(pilot_user["id"])
    pilot.post(url, data={"file": (BytesIO(b"1"), "a.pdf")})
    v1 = services.get_booking(bid)["delivery_file_id"]
    db.execute("UPDATE bookings SET delivered_at=datetime('now','-9 days'), "
               "paid_at=datetime('now','-10 days') WHERE id=?", (bid,))
    assert bid in services.stale_funded_bookings(7)
    pilot.post(url, data={"file": (BytesIO(b"2"), "b.pdf")})
    assert services.get_booking(bid)["delivery_file_id"] > v1
    assert bid not in services.stale_funded_bookings(7)
    assert services.open_dispute(bid, client_user["id"], "Fichier illisible")
    pilot.post(url, data={"file": (BytesIO(b"3"), "c.pdf")})
    assert len(services.list_deliverables(bid)) == 2
    db.execute("UPDATE bookings SET delivered_at=datetime('now','-9 days') WHERE id=?", (bid,))
    assert not services.confirm_completion(bid, client_user["id"], auto_days=7)


def test_guide_livraison(client, monkeypatch):
    import config
    monkeypatch.setattr(config, "AUTO_RELEASE_DAYS", 9)
    html = client.get("/cgu").text
    assert "aucune déclaration à faire" in html
    assert "Demande de correction et nouvelle livraison" in html
    assert "Sans réponse du Client" in html
    assert "complet de 9 jours" in html


def test_compte_conserve_si_lien_expire(auth_client, make_user, monkeypatch):
    import config
    import payments
    import services
    monkeypatch.setattr(config, "STRIPE_CONNECT_ENABLED", True)
    user = make_user("stripe_reprise", role="pilot", country="Canada")
    c = auth_client(user["id"])
    def failed(account_id):
        raise RuntimeError("link unavailable")
    monkeypatch.setattr(payments, "fresh_onboarding_link", failed)
    c.get("/espace/pilote/stripe")
    acct = services.get_pilot_stripe_account(user["id"])
    assert acct
    monkeypatch.setattr(payments, "fresh_onboarding_link", lambda a: f"https://connect.stripe.com/{a}")
    r = c.get("/espace/pilote/stripe")
    assert r.location == f"https://connect.stripe.com/{acct}"


def test_versement_automatique_apres_livraison(funded_booking, pilot_user, client_user, monkeypatch):
    import db
    import payments
    import services
    pid = pilot_user["id"]
    bid = funded_booking
    services.add_deliverable(booking_id=bid, uploaded_by_user_id=pid, label="Livraison",
                             original_filename="p.zip", stored_filename="p.zip", mime_type=None, size_bytes=3)
    assert services.get_booking(bid)["delivered_at"]
    db.execute("UPDATE bookings SET delivered_at=datetime('now','-9 days'), paid_at=datetime('now','-10 days'), "
               "stripe_pilot_account='acct_initial' WHERE id=?", (bid,))
    calls = []
    monkeypatch.setattr(payments, "release_to_pilot", lambda **kw: calls.append(kw) or "tr_unique")
    assert services.confirm_completion(bid, client_user["id"], auto_days=7)
    assert not services.confirm_completion(bid, client_user["id"], auto_days=7)
    assert len(calls) == 1 and calls[0]["pilot_account_id"] == "acct_initial"


def test_commission_limitee_apres_frais_et_taxes(app_ctx, monkeypatch):
    from types import SimpleNamespace
    import payments
    import services

    # 100 + 6 de taxe plateforme, 80 au pilote. 20 de commission moins 3,50 de frais.
    charge = dict(charge="ch_ok", currency="cad", exchange_rate=None,
                  net=10250, fee=350, amount_refunded=0)
    calls = []
    def transfer(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(id="tr_test_net")
    monkeypatch.setattr(payments, "STRIPE_FAKE_MODE", False)
    monkeypatch.setattr(payments, "_stripe", lambda: SimpleNamespace(Transfer=SimpleNamespace(create=transfer)))
    monkeypatch.setattr(payments, "charge_for_transfer", lambda pi: charge)
    before = services._commission_balance("CAD")
    for _ in range(2):
        assert payments.release_to_pilot(
            booking_id=23, pilot_amount=80, currency="CAD", pilot_account_id="acct_p",
            source_payment_intent="pi_23", commission=20,
            record_commission=services.record_commission) == "tr_test_net"
    assert calls[0]["amount"] == 8000 and calls[0]["source_transaction"] == "ch_ok"
    assert calls[0]["idempotency_key"] == calls[1]["idempotency_key"]
    assert services._commission_balance("CAD") == before + 1650
    assert services.withdrawable({"CAD": {"available": 99999}}, {})["CAD"] == before / 100 + 16.50


def test_checkout_verifie_calendrier_et_reutilise_session(monkeypatch):
    from types import SimpleNamespace
    import pytest
    import payments

    settings = {"payouts": {"schedule": {"interval": "daily"}}}
    account = {"id": "acct_platform", "charges_enabled": True, "settings": settings}
    sessions = SimpleNamespace(retrieve=lambda sid: SimpleNamespace(status="open", id=sid, url="url"))
    sdk = SimpleNamespace(Account=SimpleNamespace(retrieve=lambda: account),
                          checkout=SimpleNamespace(Session=sessions))
    monkeypatch.setattr(payments, "STRIPE_ACCOUNT_ID", "acct_platform")
    monkeypatch.setattr(payments, "_require_stripe_or_fake", lambda: sdk)
    monkeypatch.setattr(payments, "webhook_secret", lambda: "whsec_test")
    data = dict(booking_id=23, amount=100, currency="CAD", mission_title="Test",
                client_email="n@example.org", previous_session="cs_23")
    with pytest.raises(payments.PaymentUnavailableError):
        payments.create_checkout_session(**data)
    settings["payouts"]["schedule"]["interval"] = "manual"
    assert payments.create_checkout_session(**data) == ("cs_23", "url")
