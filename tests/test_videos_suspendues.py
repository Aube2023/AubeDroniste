"""Ajout de videos publiques coupe (2026-12-16) : portfolio et fil refusent
toute video, les photos passent, le message est clair."""
import io
from html import unescape

import app as appmod
import feed
import services


def _f(name):
    if name.endswith(".jpg"):
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (40, 30)).save(buf, "JPEG")
        return (io.BytesIO(buf.getvalue()), name)
    return (io.BytesIO(b"\x00" * 64), name)


def test_videos_refusees_photos_acceptees(make_user, auth_client, app_ctx, monkeypatch):
    monkeypatch.setattr(appmod, "PUBLIC_VIDEOS_ENABLED", False)
    u = make_user("sansvideo", role="pilot")
    c = auth_client(u["id"])
    for name in ("a.mp4", "b.MOV", "c.webm", "d.m4v"):
        r = c.post("/espace/pilote/portfolio", data={"file": _f(name)},
                   content_type="multipart/form-data", follow_redirects=True)
        assert "vidéos est suspendu" in unescape(r.data.decode())
    assert services.count_portfolio_items(u["id"], "video") == 0
    c.post("/espace/pilote/portfolio", data={"file": _f("photo.jpg")}, content_type="multipart/form-data")
    assert services.count_portfolio_items(u["id"], "image") == 1

    c.post("/fil", data={"body": "avec video", "media": [_f("p.jpg"), _f("v.mp4")]},
           content_type="multipart/form-data")
    assert not feed.list_posts(None, author_id=u["id"])   # refusee entiere
    html = unescape(c.get("/fil").data.decode())
    assert "vidéos est suspendu" in html and "video/mp4" not in html
    assert "video/mp4" not in c.get("/espace/pilote/portfolio").data.decode()
