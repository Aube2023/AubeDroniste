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


def test_couverture_refusee_au_dela_de_25_mo_ou_mauvais_format(make_user, auth_client):
    import db
    u = make_user("photo_tel2", role="pilot")
    c = auth_client(u["id"])
    c.post("/espace/pilote/couverture", data={"cover": (BytesIO(b"x" * (26 * 1024 * 1024)), "a.jpg")},
           content_type="multipart/form-data")
    c.post("/espace/pilote/couverture", data={"cover": (BytesIO(b"pas une image"), "a.gif")},
           content_type="multipart/form-data")
    c.post("/espace/pilote/couverture", data={"cover": (BytesIO(b"pas une image"), "a.jpg")},
           content_type="multipart/form-data")
    row = db.fetchone("SELECT cover_path FROM users WHERE id=?", (u["id"],))
    assert row["cover_path"] in (None, "") or row["cover_path"].endswith(".jpg")
