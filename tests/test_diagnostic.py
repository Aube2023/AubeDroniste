"""Diagnostic des envois (2026-12-21) : un envoi refuse dit pourquoi (nom,
poids, motif, quoi faire), laisse une trace pour l'admin, et les photos du
portfolio sont reduites au lieu d'etre gardees telles quelles."""
import os
from io import BytesIO

from config import UPLOAD_DIR


def _grande_photo():
    from PIL import Image
    buf = BytesIO()
    Image.effect_noise((5000, 3500), 90).convert("RGB").save(buf, "JPEG", quality=95)
    return buf.getvalue()


def test_refus_precis_et_trace(make_user, auth_client):
    import db
    u = make_user("diag_refus", role="pilot")
    c = auth_client(u["id"])
    r = c.post("/espace/pilote/avatar", data={"avatar": (BytesIO(b"\x00" * 2048), "photo.jpg")},
               content_type="multipart/form-data", follow_redirects=True)
    html = r.data.decode()
    assert "photo.jpg (2 Ko) n&#39;a pas été enregistré" in html
    assert "ne s&#39;ouvre pas comme une image" in html
    row = db.fetchone("SELECT * FROM upload_errors WHERE user_id=?", (u["id"],))
    assert row["place"] == "avatar" and row["reason"] == "unreadable" and row["size_bytes"] == 2048
    # Rappel dans l'espace : les derniers envois refuses avec leur motif.
    html = c.get("/espace/pilote").data.decode()
    assert "Vos derniers envois refusés" in html


def test_format_refuse_portfolio(make_user, auth_client):
    u = make_user("diag_fmt", role="pilot")
    c = auth_client(u["id"])
    r = c.post("/espace/pilote/portfolio", data={"file": (BytesIO(b"x" * 10), "plan.tiff")},
               content_type="multipart/form-data", follow_redirects=True)
    html = r.data.decode()
    assert "plan.tiff" in html and "le format .tiff n&#39;est pas accepté" in html and "HEIC" in html


def test_photo_portfolio_reduite(make_user, auth_client):
    import db
    from PIL import Image
    data = _grande_photo()
    u = make_user("diag_reduit", role="pilot")
    c = auth_client(u["id"])
    c.post("/espace/pilote/portfolio", data={"file": (BytesIO(data), "DJI_0001.JPG")},
           content_type="multipart/form-data", follow_redirects=True)
    it = db.fetchone("SELECT * FROM pilot_portfolio_items WHERE pilot_user_id=?", (u["id"],))
    assert it and it["stored_filename"].endswith(".jpg") and it["size_bytes"] < len(data)
    with Image.open(os.path.join(UPLOAD_DIR, it["stored_filename"])) as im:
        assert max(im.size) == 3000


def test_echec_signale_par_le_navigateur(make_user, auth_client, client):
    import db
    u = make_user("diag_nav", role="pilot")
    c = auth_client(u["id"])
    with c.session_transaction() as s:
        tok = s.get("csrf_token") or s.setdefault("csrf_token", "t" * 32)
    r = c.post("/api/diagnostic/envoi", json={"place": "portfolio", "files": [
        {"name": "vue.jpg", "size": 9000000, "reason": "network", "pct": 37}]},
        headers={"X-CSRF-Token": tok})
    assert r.status_code == 204
    row = db.fetchone("SELECT * FROM upload_errors WHERE user_id=?", (u["id"],))
    assert row["side"] == "browser" and row["reason"] == "network" and '"pct": 37' in row["detail"]


def test_page_admin(make_user, auth_client):
    import diagnostic
    p = make_user("diag_p", role="pilot")
    diagnostic.record(p["id"], "cover", filename="toit.heic", ext="heic", size=30 * 1048576,
                      reason="size", detail='{"mb": 50}')
    a = make_user("diag_admin", role="client")
    import db
    db.execute("UPDATE users SET is_admin=1 WHERE id=?", (a["id"],))
    html = auth_client(a["id"]).get("/admin/diagnostic").data.decode()
    assert "toit.heic (30.0 Mo)" in html and "50 Mo" in html and "sans couverture" in html
    assert auth_client(p["id"]).get("/admin/diagnostic").status_code in (302, 403, 404)


def test_plantage_note_et_regroupe(make_user, client, app_ctx, monkeypatch):
    import app as appmod
    import db

    def boom():
        raise ValueError("essai de plantage")
    ep = appmod.app.url_map.bind("localhost").match("/nouveautes")[0]
    monkeypatch.setitem(appmod.app.view_functions, ep, boom)
    monkeypatch.setitem(appmod.app.config, "PROPAGATE_EXCEPTIONS", False)
    for _ in range(3):
        r = client.get("/nouveautes?x=1")
        assert r.status_code == 500 and "L&#39;équipe a reçu le diagnostic" in r.data.decode()
    rows = db.fetchall("SELECT * FROM app_errors WHERE exc_type='ValueError'")
    assert len(rows) == 1 and rows[0]["count"] == 3 and rows[0]["path"] == "/nouveautes?x=1"
    assert "essai de plantage" in rows[0]["trace"]


def test_alerte_un_seul_courriel_groupe(make_user, app_ctx, monkeypatch):
    import diagnostic
    import mailer
    import importlib.util, os
    spec = importlib.util.spec_from_file_location(
        "alerte", os.path.join(os.path.dirname(__file__), "..", "scripts", "alerte_diagnostic.py"))
    alerte = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(alerte)
    sent = []
    monkeypatch.setattr(mailer, "send", lambda **kw: sent.append(kw) or True)
    diagnostic.mark_alerted(diagnostic.pending_alerts())     # repartir de zero
    assert alerte.main() == 0 and not sent                   # rien de nouveau : aucun courriel
    u = make_user("diag_alerte", role="pilot")
    diagnostic.record(u["id"], "portfolio", filename="vue.jpg", ext="jpg", size=9 * 1048576,
                      reason="network", detail='{"pct": 40}', side="browser")
    try:
        raise KeyError("cle")
    except KeyError as exc:
        diagnostic.record_crash(exc, method="GET", path="/missions/9")
    assert alerte.main() == 0 and len(sent) == 1
    m = sent[0]
    assert "1 plantage(s)" in m["subject"] and "1 envoi(s) raté(s)" in m["subject"]
    assert "coupée" in m["context"]["uploads"][0]["message"]
    html = mailer._build_message(to="x@y.z", subject=m["subject"], template="diagnostic",
                                 context=dict(m["context"]), cfg=mailer._smtp_config(), reply_to="")
    assert "/missions/9" in str(html) and "vue.jpg" in str(html)
    assert alerte.main() == 0 and len(sent) == 1             # deja signale : pas de second courriel
