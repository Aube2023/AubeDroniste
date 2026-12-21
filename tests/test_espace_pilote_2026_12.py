"""Ameliorations de l'espace pilote du 2026-12-06 : montants exacts, videos
(apercu, version allegee), portfolio (envoi multiple, ordre, a la une, partage
au fil), fil (carrousel, abonnements, notifications), contrats (relance et
expiration des reservations non payees, livrables verrouilles, ZIP, apercus),
pieces jointes de la messagerie, onglets du profil, tarif « des »."""
import io
import os
import shutil
import subprocess
import zipfile
from io import BytesIO

import pytest

# IMPORTANT : pas d'import db/services/config/app au niveau module (cf conftest).


@pytest.fixture(autouse=True)
def _fil_vide_apres(_app):
    """La base de test est partagee : on ne laisse aucune publication derriere
    nous (tests/test_feed.py verifie le fil vide)."""
    yield
    import db
    with _app.app_context():
        for t in ("feed_media", "feed_notifications", "feed_follows", "feed_comments", "feed_likes", "feed_posts"):
            try:
                db.execute(f"DELETE FROM {t}")
            except Exception:
                pass


def _real_image(name):
    """Contenu d'une vraie petite image (le portfolio decode et reduit les photos)."""
    from PIL import Image
    buf = BytesIO()
    Image.new("RGB", (40, 30), (20, 120, 200)).save(buf, "PNG" if name.lower().endswith(".png") else "JPEG")
    return buf.getvalue()


def _post_files(c, url, field, names, extra=None, follow=True):
    data = dict(extra or {})
    data[field] = [(BytesIO(_real_image(n) if n.lower().endswith((".jpg", ".png")) else b"\x00" * 64), n)
                   for n in names]
    return c.post(url, data=data, content_type="multipart/form-data", follow_redirects=follow)


# ---------------------------------------------------------------------------
# Montants
# ---------------------------------------------------------------------------

def test_montants_avec_centimes(app_ctx):
    import app as appmod
    import services
    money = appmod.app.jinja_env.filters["money"]
    assert (money(1.6), money(0.4), money(2100), money(None)) == ("1.60", "0.40", "2100", "0")
    lines = services._money_lines([{"currency": "CAD", "gross": 2, "net": 1.6}])
    assert lines[0]["net"].startswith("1.60") and lines[0]["gross"].startswith("2 ")


def test_reservation_affiche_la_part_exacte(app_ctx, funded_booking, pilot_user, auth_client):
    import db
    db.execute("UPDATE bookings SET agreed_price=2, platform_fee=0.4 WHERE id=?", (funded_booking,))
    html = auth_client(pilot_user["id"]).get(f"/reservations/{funded_booking}").get_data(as_text=True)
    assert ">1.60<" in html and ">0.40<" in html


# ---------------------------------------------------------------------------
# Portfolio
# ---------------------------------------------------------------------------

def test_portfolio_envoi_multiple_ordre_et_une(make_user, auth_client, app_ctx):
    import services
    u = make_user("pf_multi", role="pilot")
    c = auth_client(u["id"])
    r = _post_files(c, "/espace/pilote/portfolio", "file", ["a.jpg", "b.jpg", "c.jpg"])
    assert "3 réalisation(s)" in r.get_data(as_text=True)
    items = services.list_portfolio_items(u["id"])
    assert [i["title"] for i in items] == ["c", "b", "a"]          # le plus recent d'abord
    a = items[-1]
    c.post(f"/espace/pilote/portfolio/{a['id']}/deplacer", data={"sens": "une"})
    assert services.list_portfolio_items(u["id"])[0]["id"] == a["id"]
    # une nouvelle piece se place juste apres celle a la une
    _post_files(c, "/espace/pilote/portfolio", "file", ["d.jpg"], extra={"title": "d"})
    order = [i["title"] for i in services.list_portfolio_items(u["id"])]
    assert order[0] == "a" and order[1] == "d"
    # descendre la piece a la une la retire de la une
    c.post(f"/espace/pilote/portfolio/{a['id']}/deplacer", data={"sens": "bas"})
    items = services.list_portfolio_items(u["id"])
    assert items[1]["id"] == a["id"] and all(i["sort_order"] > -1000000 for i in items)
    # un autre pilote ne peut pas deplacer mes pieces
    other = make_user("pf_multi_o", role="pilot")
    auth_client(other["id"]).post(f"/espace/pilote/portfolio/{a['id']}/deplacer", data={"sens": "une"})
    c = auth_client(u["id"])
    assert services.list_portfolio_items(u["id"])[0]["id"] != a["id"]


def test_partage_au_fil_garde_le_fichier_du_portfolio(make_user, auth_client, app_ctx):
    import config
    import feed
    import services
    u = make_user("pf_share", role="pilot")
    c = auth_client(u["id"])
    _post_files(c, "/espace/pilote/portfolio", "file", ["vue.jpg"], extra={"title": "Vue du fleuve"})
    it = services.list_portfolio_items(u["id"])[0]
    r = c.post(f"/espace/pilote/portfolio/{it['id']}/partager", follow_redirects=True)
    assert "Vue du fleuve" in r.get_data(as_text=True)
    post = feed.list_posts(author_id=u["id"])[0]
    assert post["media"][0]["path"] == it["stored_filename"]
    c.post(f"/fil/{post['id']}/supprimer")
    assert os.path.isfile(os.path.join(config.UPLOAD_DIR, it["stored_filename"]))


# ---------------------------------------------------------------------------
# Videos : apercu et version allegee
# ---------------------------------------------------------------------------

def _tiny_video(path):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10",
                    "-t", "2", "-pix_fmt", "yuv420p", path], check=True, timeout=60)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")
def test_apercu_video_et_lecture(make_user, client, app_ctx):
    import config
    import services
    u = make_user("vid_p", role="pilot")
    folder = os.path.join(config.UPLOAD_DIR, f"portfolio_u{u['id']}")
    os.makedirs(folder, exist_ok=True)
    rel = f"portfolio_u{u['id']}/clip.mp4"
    _tiny_video(os.path.join(config.UPLOAD_DIR, rel))
    services.add_portfolio_item(pilot_user_id=u["id"], title="Clip", description="", kind="video",
                                original_filename="clip.mp4", stored_filename=rel,
                                mime_type="video/mp4", size_bytes=1000)
    r = client.get(f"/media/poster/{rel}")
    assert r.status_code == 200 and r.mimetype == "image/jpeg" and r.data[:2] == b"\xff\xd8"
    # petite video : pas de version allegee, on renvoie a l'original
    r = client.get(f"/media/light/{rel}")
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/media/{rel}")
    html = client.get(f"/pilotes/{u['id']}").get_data(as_text=True)
    assert f'poster="/media/poster/{rel}"' in html and f'src="/media/light/{rel}"' in html
    # jamais pour un fichier prive
    assert client.get("/media/poster/booking_1/x.mp4").status_code == 404


# ---------------------------------------------------------------------------
# Fil : carrousel, abonnements, notifications
# ---------------------------------------------------------------------------

def test_fil_carrousel_abonnements_notifications(make_user, auth_client, app_ctx):
    import feed
    a = make_user("fil_a", role="pilot")
    b = make_user("fil_b", role="pilot")
    # auth_client partage un seul client : on se reconnecte avant chaque usage
    _post_files(auth_client(a["id"]), "/fil", "media", ["1.jpg", "2.jpg", "3.jpg"], extra={"body": "Trois vues"})
    post = feed.list_posts(author_id=a["id"])[0]
    assert len(post["media"]) == 3
    cb = auth_client(b["id"])
    html = cb.get("/fil").get_data(as_text=True)
    assert html.count('class="car-slide"') >= 3 and "data-carousel" in html
    assert "Trois vues" not in cb.get("/fil?abonnements=1").get_data(as_text=True)
    r = cb.post(f"/fil/suivre/{a['id']}", headers={"X-Requested-With": "fetch"})
    assert r.get_json() == {"following": True, "followers": 1}
    assert "Trois vues" in cb.get("/fil?abonnements=1").get_data(as_text=True)
    cb.post(f"/fil/{post['id']}/aimer")
    cb.post(f"/fil/{post['id']}/commenter", data={"body": "Superbe"})
    assert feed.unread_count(a["id"]) == 3          # abonne, j'aime, commentaire
    html = cb.get(f"/pilotes/{a['id']}").get_data(as_text=True)
    assert 'id="publications"' in html and "Trois vues" in html
    ca = auth_client(a["id"])
    page = ca.get("/fil/notifications").get_data(as_text=True)
    assert "vous suit maintenant" in page and "a aimé" in page and "Superbe" in page
    assert feed.unread_count(a["id"]) == 0
    assert ca.post(f"/fil/suivre/{a['id']}").status_code == 400


def test_fil_envoi_refuse_n_enregistre_rien(make_user, auth_client, app_ctx):
    import config
    import feed
    a = make_user("fil_bad", role="pilot")
    c = auth_client(a["id"])
    _post_files(c, "/fil", "media", ["ok.jpg", "virus.exe"], extra={"body": "x"})
    assert feed.list_posts(author_id=a["id"]) == []
    folder = os.path.join(config.UPLOAD_DIR, f"feed_u{a['id']}")
    assert not os.path.isdir(folder) or os.listdir(folder) == []


# ---------------------------------------------------------------------------
# Contrats
# ---------------------------------------------------------------------------

def test_livrables_verrouilles_zip_et_apercu(app_ctx, funded_booking, pilot_user, client_user,
                                              auth_client, make_user):
    import db
    import services
    cp = auth_client(pilot_user["id"])
    _post_files(cp, f"/reservations/{funded_booking}/livrables", "file", ["a.jpg", "a.jpg", "plan.pdf"])
    dels = services.list_deliverables(funded_booking)
    assert len(dels) == 3
    z = auth_client(client_user["id"]).get(f"/reservations/{funded_booking}/livrables.zip")
    assert z.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(z.data)).namelist()
    assert sorted(names) == ["a (2).jpg", "a.jpg", "plan.pdf"]
    stranger = auth_client(make_user("zip_x", role="client")["id"])
    assert stranger.get(f"/reservations/{funded_booking}/livrables.zip").status_code == 403
    assert stranger.get(f"/reservations/{funded_booking}/livrables/{dels[0]['id']}/apercu").status_code == 403
    # mission soldee : plus de suppression
    cp = auth_client(pilot_user["id"])
    db.execute("UPDATE bookings SET status='completed' WHERE id=?", (funded_booking,))
    cp.post(f"/reservations/{funded_booking}/livrables/{dels[0]['id']}/supprimer")
    assert len(services.list_deliverables(funded_booking)) == 3
    html = cp.get(f"/reservations/{funded_booking}").get_data(as_text=True)
    assert "verrouillés" in html and "Tout télécharger" in html


def test_relance_puis_expiration_des_reservations_non_payees(app_ctx, open_mission, pending_bid, client_user,
                                                             monkeypatch):
    import db
    import services
    assert services.unpaid_bookings_to_expire() == []        # paiement en ligne ferme : rien a clore
    monkeypatch.setattr(services, "_online_payment_open", lambda: True)
    bid = services.accept_bid(open_mission, pending_bid, client_user["id"])
    assert services.remind_unpaid_booking(bid) is True
    assert services.remind_unpaid_booking(bid) is False            # une seule relance
    assert bid not in services.unpaid_bookings_to_expire()
    db.execute("UPDATE bookings SET created_at=datetime('now', '-15 days') WHERE id=?", (bid,))
    assert bid in services.unpaid_bookings_to_expire()
    assert services.expire_unpaid_booking(bid) is True
    b = services.get_booking(bid)
    assert (b["status"], b["cancelled_by"]) == ("cancelled", "expired")
    assert services.get_mission(open_mission)["status"] == "cancelled"


def test_texte_du_desistement_avant_paiement(app_ctx, open_mission, pending_bid, client_user,
                                              pilot_user, auth_client, monkeypatch):
    import services
    monkeypatch.setattr(services, "_online_payment_open", lambda: True)
    bid = services.accept_bid(open_mission, pending_bid, client_user["id"])
    html = auth_client(pilot_user["id"]).get(f"/reservations/{bid}").get_data(as_text=True)
    assert "il n'y a rien à rembourser" in html and "remboursé intégralement</strong>" not in html
    assert "sera close le" in html


def test_fil_de_reservation_nomme_les_auteurs_et_pieces_jointes(app_ctx, funded_booking, pilot_user,
                                                               client_user, auth_client, make_user):
    import services
    b = services.get_booking(funded_booking)
    cc = auth_client(client_user["id"])
    _post_files(cc, f"/missions/{b['mission_id']}/messages", "attachment", ["plan.pdf"],
                extra={"peer_id": pilot_user["id"], "body": "Voici le plan"}, follow=False)
    html = auth_client(pilot_user["id"]).get(f"/reservations/{funded_booking}").get_data(as_text=True)
    assert client_user["full_name"] in html and "📎 plan.pdf" in html
    m = [x for x in services.thread(b["mission_id"], pilot_user["id"], client_user["id"]) if x["attachment_path"]][0]
    assert auth_client(pilot_user["id"]).get(f"/messages/piece/m/{m['id']}").status_code == 200
    assert auth_client(make_user("att_x")["id"]).get(f"/messages/piece/m/{m['id']}").status_code == 403


def test_piece_jointe_avant_paiement_limitee(app_ctx, open_mission, pending_bid, client_user, pilot_user, auth_client):
    import services
    cc = auth_client(client_user["id"])
    _post_files(cc, f"/missions/{open_mission}/messages", "attachment", ["archive.zip"],
                extra={"peer_id": pilot_user["id"]}, follow=False)
    assert not [m for m in services.thread(open_mission, client_user["id"], pilot_user["id"]) if m["attachment_path"]]


# ---------------------------------------------------------------------------
# Profil
# ---------------------------------------------------------------------------

def test_profil_en_onglets_et_tarif_des(make_user, auth_client, client, app_ctx):
    import services
    u = make_user("tabs_p", role="pilot")
    services.upsert_pilot_profile(u["id"], is_available=1)
    html = auth_client(u["id"]).get("/espace/pilote").get_data(as_text=True)
    for tab in ("t-profil", "t-medias", "t-paiement", "t-brevets", "t-flotte"):
        assert f'id="{tab}"' in html
    assert html.index("<h1") < html.index("visibility-block") < html.index('class="ptabs"')
    page = client.get(f"/pilotes/{u['id']}").get_data(as_text=True)
    assert "—<span" not in page and "Sur devis" in page
    services.create_pilot_package(u["id"], title="Photos maison", description="Dix photos", price=350.5,
                                  currency="CAD")
    page = client.get(f"/pilotes/{u['id']}").get_data(as_text=True)
    assert "dès" in page and "350.50" in page and 'id="forfaits"' in page
    assert 'href="#forfaits"' in page and '>350.50 <span class="cur">CAD' in page


def test_profil_conserve_latitude_et_rayon_a_zero(make_user, auth_client):
    import services
    u = make_user("profil_zero", role="pilot", lat=0, lng=15)
    services.upsert_pilot_profile(u["id"], travel_radius_km=0)
    assert "location" not in services.pilot_visibility(u["id"])["missing_blocking"]
    page = auth_client(u["id"]).get("/espace/pilote").get_data(as_text=True)
    assert 'name="lat" value="0.0"' in page
    assert 'name="travel_radius_km" type="number" min="0" value="0"' in page
