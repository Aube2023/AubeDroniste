"""La reference du pilote : badge SVG, QR code, CV PDF, page de l'espace,
rappels d'echeance (reference.py, scripts/remind_expiries.py)."""
from datetime import date, timedelta


def _verified_pilot(make_user, name="ref_p", **kw):
    import services
    p = make_user(name, role="pilot", full_name=kw.pop("full_name", "Łukasz Żółć"), **kw)
    cid = services.add_certification(p["id"], authority="EASA", title="A2", reference="POL-123",
                                     expires_at=(date.today() + timedelta(days=400)).isoformat(),
                                     document_path="")
    services.review_certification(cid, None, "verified", "test")
    return p, cid


def test_badge_verifie(client, make_user):
    p, _ = _verified_pilot(make_user)
    r = client.get(f"/pilotes/{p['id']}/badge.svg?l=fr")
    assert r.status_code == 200 and r.mimetype == "image/svg+xml"
    svg = r.get_data(as_text=True)
    assert "Łukasz Żółć" in svg and "PILOTE VÉRIFIÉ" in svg and "Brevet vérifié" in svg
    assert "Assurance vérifiée" not in svg
    assert "public" in r.headers["Cache-Control"]
    # Langue du badge : ?l= ; inconnue -> langue du pilote, sinon anglais
    assert "VERIFIED PILOT" in client.get(f"/pilotes/{p['id']}/badge.svg?l=en").get_data(as_text=True)


def test_badge_non_verifie_et_echappement(client, make_user):
    p = make_user("ref_q", role="pilot", full_name='Jo <b>"X"</b>')
    svg = client.get(f"/pilotes/{p['id']}/badge.svg?l=en").get_data(as_text=True)
    assert "AUBEPILOT PILOT" in svg and "<b>" not in svg and "&lt;b&gt;" in svg
    assert "pilot.aubeetoilee.com" in svg


def test_badge_client_404(client, make_user):
    c = make_user("ref_c", role="client")
    assert client.get(f"/pilotes/{c['id']}/badge.svg").status_code == 404
    assert client.get(f"/pilotes/{c['id']}/cv.pdf").status_code == 404
    assert client.get("/pilotes/999999/qr.png").status_code == 404


def test_qr_svg_png(client, make_user):
    p = make_user("ref_qr", role="pilot")
    r = client.get(f"/pilotes/{p['id']}/qr.svg")
    assert r.status_code == 200 and r.get_data(as_text=True).startswith("<svg")
    r = client.get(f"/pilotes/{p['id']}/qr.png?dl=1")
    assert r.status_code == 200 and r.data[:8] == b"\x89PNG\r\n\x1a\n"
    assert "attachment" in r.headers["Content-Disposition"]
    assert client.get(f"/pilotes/{p['id']}/qr.gif").status_code == 404


def test_qr_matrice_decode_lurl():
    import reference
    m = reference._qr_matrix("https://pilot.aubeetoilee.com/pilotes/7?src=qr")
    assert len(m) >= 21 and len(m) == len(m[0])
    # motifs de reperage dans trois coins
    for r, c in ((0, 0), (0, len(m) - 7), (len(m) - 7, 0)):
        assert all(m[r][c + i] for i in range(7))


def test_cv_pdf(client, make_user):
    p, _ = _verified_pilot(make_user, "ref_cv")
    r = client.get(f"/pilotes/{p['id']}/cv.pdf?l=pl")
    assert r.status_code == 200 and r.mimetype == "application/pdf"
    assert r.data[:5] == b"%PDF-" and len(r.data) > 2000
    # Langue sans police adaptee -> anglais, mais le PDF sort quand meme
    assert client.get(f"/pilotes/{p['id']}/cv.pdf?l=ar").data[:5] == b"%PDF-"


def test_cv_contenu(app_ctx, make_user):
    import reference
    import services
    p, _ = _verified_pilot(make_user, "ref_cv2", full_name="Ana Pérez")
    profile = services.get_pilot_profile(p["id"])
    assert profile
    pdf = reference.cv_pdf(profile, services.insurance_state(profile), lang="fr",
                           base_url="https://pilot.aubeetoilee.com",
                           portfolio_titles=["Inspection de toiture"])
    import shutil
    import subprocess
    import pytest
    if not shutil.which("pdftotext"):
        pytest.skip("pdftotext (poppler) absent")
    text = subprocess.run(["pdftotext", "-", "-"], input=pdf, capture_output=True).stdout.decode()
    assert "Ana Pérez" in text and "A2" in text and "POL-123" in text
    assert "Inspection de toiture" in text and f"/pilotes/{p['id']}" in text


def test_page_espace(auth_client, make_user):
    p, _ = _verified_pilot(make_user, "ref_page")
    c = auth_client(p["id"])
    html = c.get("/espace/badge-cv").get_data(as_text=True)
    assert f"/pilotes/{p['id']}/badge.svg" in html and "src=badge" in html
    assert f"/pilotes/{p['id']}/cv.pdf" in html and "noindex" in html
    assert "/espace/badge-cv" in c.get("/espace").get_data(as_text=True)


def test_page_espace_client_renvoye(auth_client, make_user):
    u = make_user("ref_cli", role="client")
    r = auth_client(u["id"]).get("/espace/badge-cv")
    assert r.status_code == 302


def test_reminder_step():
    import reference
    today = date(2026, 12, 10)
    assert reference.reminder_step("2027-01-09", today) == 30
    assert reference.reminder_step("2027-01-08", today) == 30   # rattrapage
    assert reference.reminder_step("2026-12-17", today) == 7
    assert reference.reminder_step("2026-12-20", today) is None
    assert reference.reminder_step("", today) is None


def test_rappels_une_seule_fois(app_ctx, make_user):
    import db
    import reference
    import services
    today = date.today()
    p = make_user("ref_rem", role="pilot")
    cid = services.add_certification(p["id"], authority="TC", title="Avancé", reference="X",
                                     expires_at=(today + timedelta(days=30)).isoformat(),
                                     document_path="")
    db.execute("UPDATE pilot_profiles SET insurance_status='verified', insurance_company='Acme', "
               "insurance_expires_at=? WHERE user_id=?",
               ((today + timedelta(days=7)).isoformat(), p["id"]))
    due = [d for d in reference.expiry_reminders_due(today) if d["user"]["id"] == p["id"]]
    kinds = sorted((d["kind"], d["step"]) for d in due)
    assert kinds == [("cert", 30), ("insurance", 7)]
    assert any(d["ref_id"] == cid for d in due)
    for d in due:
        reference.mark_reminder_sent(d)
    assert not [d for d in reference.expiry_reminders_due(today) if d["user"]["id"] == p["id"]]


def test_courriel_rappel_rendu(app_ctx, make_user):
    import mailer
    p = make_user("ref_mail", role="pilot")
    assert mailer.send_expiry_reminder(pilot=p, kind="insurance", title="Acme",
                                       expires_at="2027-01-09", step=30, async_=False)


def test_badge_png_pour_signature(client, make_user):
    p, _ = _verified_pilot(make_user, "ref_png")
    r = client.get(f"/pilotes/{p['id']}/badge.png?l=ar")   # ecriture non latine -> anglais
    assert r.status_code == 200 and r.data[:8] == b"\x89PNG\r\n\x1a\n"


def test_page_signature_et_linkedin(auth_client, make_user):
    import html as _html
    p, _ = _verified_pilot(make_user, "ref_li")
    page = auth_client(p["id"]).get("/espace/badge-cv").get_data(as_text=True)
    assert 'data-action="copy-rich"' in page
    assert _html.escape(f"/pilotes/{p['id']}/badge.png") in page or f"/pilotes/{p['id']}/badge.png" in page
    assert "linkedin.com/profile/add?startTask=CERTIFICATION_NAME" in page
    assert "organizationName=AubePilot" in page


def test_pas_de_linkedin_sans_verification(auth_client, make_user):
    p = make_user("ref_noli", role="pilot")
    page = auth_client(p["id"]).get("/espace/badge-cv").get_data(as_text=True)
    assert "linkedin.com/profile/add" not in page


def test_page_ne_promet_pas_les_rappels(auth_client, make_user):
    # Rappels courriel mis de cote (decision du 2026-12-10) : rien ne les annonce.
    import i18n
    p, _ = _verified_pilot(make_user, "ref_norem")
    page = auth_client(p["id"]).get("/espace/badge-cv").get_data(as_text=True)
    assert i18n.t("ref.reminders", lang="fr")[:30] not in page
