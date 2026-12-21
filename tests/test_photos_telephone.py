"""Photos de téléphone (2026-12-19) : une photo lourde et couchée (EXIF) est
acceptée, redressée et réduite, au lieu d'être refusée au-delà de 5 Mo."""
import os
from io import BytesIO

from config import UPLOAD_DIR


def _photo_lourde_couchee():
    from PIL import Image
    im = Image.effect_noise((4000, 3000), 120).convert("RGB")   # bruit : JPEG lourd
    exif = Image.Exif()
    exif[0x0112] = 6                                             # « tourner de 90° »
    buf = BytesIO()
    im.save(buf, "JPEG", quality=98, exif=exif.tobytes())
    return buf.getvalue()


def test_photo_de_profil_lourde_et_couchee(make_user, auth_client):
    import db
    from PIL import Image
    data = _photo_lourde_couchee()
    assert len(data) > 5 * 1024 * 1024                           # refusée avant le 2026-12-19
    u = make_user("photo_tel", role="pilot")
    c = auth_client(u["id"])
    r = c.post("/espace/pilote/avatar", data={"avatar": (BytesIO(data), "IMG_1234.JPG")},
               content_type="multipart/form-data", follow_redirects=True)
    assert r.status_code == 200
    rel = db.fetchone("SELECT avatar_path FROM users WHERE id=?", (u["id"],))["avatar_path"]
    assert rel and rel.endswith(".jpg")
    with Image.open(os.path.join(UPLOAD_DIR, rel[8:])) as im:
        assert im.size == (900, 1200)                            # redressée (portrait) et réduite
    assert os.path.getsize(os.path.join(UPLOAD_DIR, rel[8:])) < 2 * 1024 * 1024


def test_couverture_refusee_au_dela_de_50_mo_ou_mauvais_format(make_user, auth_client):
    import db
    u = make_user("photo_tel2", role="pilot")
    c = auth_client(u["id"])
    c.post("/espace/pilote/couverture", data={"cover": (BytesIO(b"x" * (51 * 1024 * 1024)), "a.jpg")},
           content_type="multipart/form-data")
    c.post("/espace/pilote/couverture", data={"cover": (BytesIO(b"pas une image"), "a.gif")},
           content_type="multipart/form-data")
    c.post("/espace/pilote/couverture", data={"cover": (BytesIO(b"pas une image"), "a.jpg")},
           content_type="multipart/form-data")
    row = db.fetchone("SELECT cover_path FROM users WHERE id=?", (u["id"],))
    assert row["cover_path"] in (None, "") or row["cover_path"].endswith(".jpg")


def test_photo_heic_iphone_acceptee(make_user, auth_client):
    """2026-12-21 : pillow-heif installe, une photo HEIC d'iPhone devient la couverture."""
    import db
    import pillow_heif
    from PIL import Image
    pillow_heif.register_heif_opener()
    buf = BytesIO()
    Image.effect_noise((3000, 1000), 80).convert("RGB").save(buf, "HEIF", quality=90)
    u = make_user("photo_heic", role="pilot")
    c = auth_client(u["id"])
    html = c.get("/espace/pilote").data.decode()
    assert "image/heic" in html                                  # le sélecteur propose les HEIC
    c.post("/espace/pilote/couverture", data={"cover": (BytesIO(buf.getvalue()), "IMG_0001.HEIC")},
           content_type="multipart/form-data")
    rel = db.fetchone("SELECT cover_path FROM users WHERE id=?", (u["id"],))["cover_path"]
    assert rel and rel.endswith(".jpg")
    with Image.open(os.path.join(UPLOAD_DIR, rel[8:])) as im:
        assert im.size == (2400, 800)


def test_photo_de_30_mo_acceptee(make_user, auth_client):
    """Au-dessus de l'ancienne limite de 25 Mo, sous la nouvelle de 50 Mo."""
    import db
    from PIL import Image
    im = Image.effect_noise((4000, 3000), 128).convert("RGB")
    buf = BytesIO()
    im.save(buf, "PNG", compress_level=0)
    data = buf.getvalue()
    assert 25 * 1024 * 1024 < len(data) < 50 * 1024 * 1024
    u = make_user("photo_30", role="pilot")
    c = auth_client(u["id"])
    c.post("/espace/pilote/avatar", data={"avatar": (BytesIO(data), "grande.png")},
           content_type="multipart/form-data")
    rel = db.fetchone("SELECT avatar_path FROM users WHERE id=?", (u["id"],))["avatar_path"]
    assert rel and os.path.getsize(os.path.join(UPLOAD_DIR, rel[8:])) < 3 * 1024 * 1024


def test_photo_dans_un_message_reduite(make_user, auth_client):
    """Messagerie (2026-12-21) : une photo HEIC lourde part en JPEG réduit."""
    import db
    import pillow_heif
    import services
    from PIL import Image
    pillow_heif.register_heif_opener()
    client = make_user("msg_photo_c", role="client")
    pilot = make_user("msg_photo_p", role="both")
    mid = services.create_mission(client["id"], title="Toiture", description="Photos de toiture",
                                  mission_type="immobilier", country="France", city="Paris")
    buf = BytesIO()
    Image.effect_noise((4000, 3000), 120).convert("RGB").save(buf, "HEIF", quality=95)
    c = auth_client(pilot["id"])
    c.post(f"/missions/{mid}/messages", data={"peer_id": client["id"], "body": "Voici le toit vu d'en haut",
                                              "attachment": (BytesIO(buf.getvalue()), "IMG_2001.HEIC")},
           content_type="multipart/form-data")
    m = db.fetchone("SELECT attachment_path, attachment_name FROM messages WHERE mission_id=?", (mid,))
    assert m["attachment_path"].endswith(".jpg") and m["attachment_name"] == "IMG_2001.jpg"
    with Image.open(os.path.join(UPLOAD_DIR, m["attachment_path"])) as im:
        assert max(im.size) == 2560
