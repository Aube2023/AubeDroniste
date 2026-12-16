"""Missions ouvertes lisibles dans chaque langue, devis en français seulement
quand le client ou le chantier est au Québec, et message au client sans devis
(2026-12-16, première mission du Chili)."""
from tests.test_autotranslate import autotr  # noqa: F401


def _client_cl(make_user, db, suffix):
    u = make_user(f"client_cl_{suffix}", role="client", country="Chili", city="Calama")
    db.execute("UPDATE users SET lang='es', country='Chili', city='Calama' WHERE id=?", (u["id"],))
    return u


def _mission(services, uid, **f):
    base = dict(title="Levantamiento fotovoltaico", description="Solo vuelo con camara termica.",
                mission_type="autre", country="Chili", city="Calama", currency="USD",
                start_date="2027-02-08T08:30", requires_capabilities=["thermique", "rtk"],
                requires_certifications=["DGAC_CL"])
    return services.create_mission(uid, **{**base, **f})


def _fake(calls):
    def fetch(text, src, lang):
        calls.append((text, src, lang))
        return f"[{lang}] {text}"
    return fetch


def test_mission_traduite_et_libelles_lisibles(make_user, app_ctx, client, autotr, monkeypatch):
    import db, services
    calls = []
    monkeypatch.setattr(autotr, "_fetch", _fake(calls))
    mid = _mission(services, _client_cl(make_user, db, "tr")["id"])
    assert "Levantamiento" in client.get(f"/de/missions/{mid}").data.decode()
    autotr._drain()
    html = client.get(f"/de/missions/{mid}").data.decode()
    assert "[de] Levantamiento fotovoltaico" in html and "[de] Solo vuelo" in html
    assert 'class="autotr-note' in html                       # original consultable
    assert "2027-02-08 08:30" in html and "2027-02-08T08:30</" not in html
    assert "thermique,rtk" not in html and "<li>DGAC_CL</li>" not in html
    assert all(src == "es" for _, src, _ in calls)
    assert "[de] Levantamiento" in client.get("/de/missions").data.decode()
    assert "[es]" not in client.get(f"/es/missions/{mid}").data.decode()


def test_demande_privee_jamais_traduite(make_user, app_ctx, pilot_user, autotr, monkeypatch):
    import db, services
    u = _client_cl(make_user, db, "prive")
    mid = _mission(services, u["id"], title="Secreto", is_private=True, targeted_pilot_id=pilot_user["id"])
    db.execute("UPDATE missions SET is_private=1, targeted_pilot_id=? WHERE id=?", (pilot_user["id"], mid))
    m = autotr.localize_missions([services.get_mission(mid)], "de")[0]
    autotr.warm_mission(services.get_mission(mid))
    assert m["title_tr"]["text"] == "Secreto" and not autotr._queue


def test_publication_demande_toutes_les_langues(make_user, app_ctx, autotr):
    import db, i18n, services
    mid = _mission(services, _client_cl(make_user, db, "warm")["id"], title="Titulo warm", description="Texto warm.")
    autotr.warm_mission(services.get_mission(mid))
    assert {l for _, t, l in autotr._queue if t == "Titulo warm"} == set(i18n.SUPPORTED) - {"es"}


def test_francais_seulement_si_client_ou_chantier_au_quebec(make_user, app_ctx, auth_client, pilot_user):
    import db, services
    db.execute("UPDATE users SET country='Canada', city='Montréal' WHERE id=?", (pilot_user["id"],))
    cl = _client_cl(make_user, db, "loi")
    c = auth_client(pilot_user["id"])
    assert "français obligatoire" not in c.get(f"/missions/{_mission(services, cl['id'])}").data.decode()
    qc = _mission(services, cl["id"], country="Canada", city="Montréal")
    assert "français obligatoire" in c.get(f"/missions/{qc}").data.decode()


def test_pilote_hors_stripe_ecrit_au_client(make_user, app_ctx, auth_client, pilot_user):
    import db, services
    cl = _client_cl(make_user, db, "msg")
    mid = _mission(services, cl["id"])
    db.execute("UPDATE users SET country='Chili' WHERE id=?", (pilot_user["id"],))
    assert not services.can_message(mid, cl["id"], pilot_user["id"])   # le client n'ouvre pas le fil
    p = auth_client(pilot_user["id"])
    assert 'id="ecrire"' in p.get(f"/missions/{mid}").data.decode()
    p.post(f"/missions/{mid}/messages", data={"peer_id": cl["id"], "body": "Hola, vuelo con Matrice 4T."})
    assert services.unread_count(cl["id"]) == 1
    c = auth_client(cl["id"])
    assert "Matrice 4T" in c.get(f"/messages/{mid}/{pilot_user['id']}").data.decode()
    c.post(f"/missions/{mid}/messages", data={"peer_id": pilot_user["id"], "body": "Gracias, cuando?"})
    assert services.unread_count(pilot_user["id"]) == 1
    tiers = make_user("tiers_msg_cl", role="client")
    assert not services.can_message(mid, tiers["id"], cl["id"])


def test_coordonnees_permises_si_stripe_ne_peut_pas_payer_le_pilote(make_user, app_ctx, auth_client, pilot_user):
    import db, services
    cl, pid = _client_cl(make_user, db, "coord"), pilot_user["id"]
    mid = _mission(services, cl["id"])
    url, msg = f"/missions/{mid}/messages", "Mi correo: piloto@ejemplo.cl, +56 9 1234 5678"
    n = lambda: db.fetchone("SELECT COUNT(*) AS n FROM messages WHERE mission_id=?", (mid,))["n"]

    def pays(country, payouts=0):
        db.execute("UPDATE users SET country=? WHERE id=?", (country, pid))
        db.execute("UPDATE pilot_profiles SET stripe_payouts_enabled=? WHERE user_id=?", (payouts, pid))

    for country, payouts in (("Canada", 0), ("", 0), ("Nulle part", 0), ("Chili", 1)):
        pays(country, payouts)
        auth_client(pid).post(url, data={"peer_id": cl["id"], "body": msg})
        assert n() == 0, country
    pays("Chili")
    auth_client(pid).post(url, data={"peer_id": cl["id"], "body": msg})
    assert n() == 1
    # Dans l'autre sens aussi, et le cadenas disparait
    c = auth_client(cl["id"])
    html = c.get(f"/messages/{mid}/{pid}").data.decode()
    assert "piloto@ejemplo.cl" in html and 'class="thread-lock' not in html
    c.post(url, data={"peer_id": pid, "body": "Gracias: cliente@ejemplo.cl"})
    assert n() == 2
    # Premier contact depuis la fiche du pilote : meme regle
    direct = f"/messages/contact/{cl['id']}/{pid}"
    c.post(direct, data={"body": "Escribame a cliente@ejemplo.cl"})
    assert len(services.contact_thread(cl["id"], pid, cl["id"])) == 1


def test_cgu_disent_ce_que_fait_la_messagerie(client):
    html = client.get("/cgu").data.decode()
    assert 'id="pays-sans-versement"' in html and "Version 2.2" in html
