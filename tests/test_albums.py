"""Albums de réalisations (albums.py, 2026-12-29) : photos d'un même chantier
regroupées, dans la galerie, sur la fiche et sur leur page."""
import html as H
import io
import re

# IMPORTANT : pas d'import db/services/config/app au niveau module (cf conftest).


def _pieces(services, uid, n, prefix, kind="image"):
    ext = "mp4" if kind == "video" else "jpg"
    return [services.add_portfolio_item(
        pilot_user_id=uid, title=f"{prefix}-{i}", description="", kind=kind, original_filename=f"x.{ext}",
        stored_filename=f"portfolio_u{uid}/{prefix}_{i}.{ext}", mime_type=None, size_bytes=10) for i in range(n)]


def _page(client, url):
    r = client.get(url)
    return r.status_code, H.unescape(r.get_data(as_text=True))


def _main(html):
    return html[html.index("<main"):html.index("</main>")] if "<main" in html else html


def test_creer_un_album_puis_galerie_fiche_et_page(make_user, app_ctx, auth_client, client):
    import services
    u = make_user("alb_cree", role="pilot", full_name="Lea Album", city="Laval")
    ids = _pieces(services, u["id"], 4, "toit")
    c = auth_client(u["id"])
    code, h = _page(c, "/espace/pilote/albums/nouveau")
    assert code == 200 and h.count('name="items"') == 4 and "Créer un album" in h
    r = c.post("/espace/pilote/albums/nouveau", data={
        "title": "  Toiture   de l'église ", "description": "Relevé en deux vols.", "items": ids[:3]})
    assert r.status_code == 302
    url = r.headers["Location"]
    assert re.fullmatch(rf"/pilotes/{u['id']}/albums/\d+", url)

    pub = client.application.test_client()
    code, h = _page(pub, url)
    assert code == 200 and "Toiture de l'église" in h and "Relevé en deux vols." in h
    assert all(f"toit-{i}" in h for i in range(3)) and "toit-3" not in h
    assert 'class="media-frame"' in h and "ImageGallery" in h and "Modifier l'album" not in h
    # Galerie : une carte à la place des trois photos ; la quatrième reste seule.
    _, g = _page(pub, "/realisations")
    assert f'href="{url}"' in g and "Album · 3" in g and "toit-3" in g and ">toit-1<" not in g
    _, a = _page(pub, "/realisations?type=album")
    assert f'href="{url}"' in a and "toit-3" not in a
    _, p = _page(pub, "/realisations?type=image")
    assert ">toit-1<" in p and "album-card" not in p
    # Fiche : l'album d'abord, la photo seule ensuite, pas les photos de l'album.
    _, f = _page(pub, f"/pilotes/{u['id']}")
    assert f.index("album-card") < f.index("toit-3") and ">toit-1<" not in f
    assert url in pub.get("/sitemap-fr.xml").get_data(as_text=True)
    assert "More albums by" not in _page(pub, "/en" + url)[1]      # un seul album : pas de bloc « autres »
    assert "Album · 3" in _page(pub, "/en/realisations")[1]


def test_nom_et_deux_photos_obligatoires(make_user, app_ctx, auth_client):
    import db
    import services
    u = make_user("alb_vide", role="pilot")
    ids = _pieces(services, u["id"], 2, "vide")
    c = auth_client(u["id"])
    for data in ({"title": "", "items": ids}, {"title": "Seul", "items": ids[:1]}, {"title": "Rien"}):
        r = c.post("/espace/pilote/albums/nouveau", data=data)
        assert r.status_code == 200 and "au moins deux photos" in H.unescape(r.get_data(as_text=True))
    # Ce qui était saisi et coché reste à l'écran.
    h = c.post("/espace/pilote/albums/nouveau", data={"title": "Seul", "items": ids[:1]}).get_data(as_text=True)
    assert 'value="Seul"' in h and h.count(" checked") == 1
    assert db.fetchone("SELECT COUNT(*) n FROM portfolio_albums WHERE pilot_user_id=?", (u["id"],))["n"] == 0


def test_jamais_les_photos_ni_l_album_d_un_autre(make_user, app_ctx, auth_client):
    import albums
    import services
    a, b = make_user("alb_a", role="pilot"), make_user("alb_b", role="pilot")
    ia, ib = _pieces(services, a["id"], 2, "moi"), _pieces(services, b["id"], 2, "lui")
    album = albums.save(a["id"], "À moi", "", ia)
    assert albums.save(b["id"], "Volé", "", ia) is None                      # aucune pièce à lui
    assert albums.save(b["id"], "Pris", "", ib, album_id=album) is None      # pas son album
    c = auth_client(b["id"])
    assert c.get(f"/espace/pilote/albums/{album}/modifier").status_code == 404
    assert c.post(f"/espace/pilote/albums/{album}/supprimer").status_code == 404
    assert c.get(f"/pilotes/{b['id']}/albums/{album}").status_code == 404
    assert {it["album_id"] for it in services.list_portfolio_items(a["id"])} == {album}


def test_modifier_deplacer_et_supprimer(make_user, app_ctx, auth_client, client):
    import albums
    import services
    u = make_user("alb_modif", role="pilot")
    ids = _pieces(services, u["id"], 5, "mod")
    un, deux = albums.save(u["id"], "Un", "", ids[:3]), albums.save(u["id"], "Deux", "", ids[3:])
    c = auth_client(u["id"])
    h = _page(c, f"/espace/pilote/albums/{un}/modifier")[1]
    assert h.count(" checked") == 3 and 'class="pick-in"' in h               # rangées dans « Deux »
    c.post(f"/espace/pilote/albums/{un}/modifier", data={"title": "Un bis", "items": ids[1:4]})
    dans = {it["id"]: it["album_id"] for it in services.list_portfolio_items(u["id"])}
    assert dans == {ids[0]: None, ids[1]: un, ids[2]: un, ids[3]: un, ids[4]: deux}
    # « Deux » n'a plus qu'une photo : elle s'affiche seule, l'album n'est plus public.
    pub = client.application.test_client()
    assert pub.get(f"/pilotes/{u['id']}/albums/{deux}").status_code == 404
    assert c.get(f"/pilotes/{u['id']}/albums/{deux}").status_code == 200
    f = _page(pub, f"/pilotes/{u['id']}")[1]
    assert "mod-4" in f and f"/albums/{deux}" not in f
    assert c.post(f"/espace/pilote/albums/{un}/supprimer").status_code == 302
    items = services.list_portfolio_items(u["id"])
    assert len(items) == 5 and un not in {it["album_id"] for it in items}    # aucune photo perdue


def test_album_a_l_envoi_des_photos(make_user, app_ctx, auth_client):
    from PIL import Image

    import albums
    import services
    u = make_user("alb_envoi", role="pilot")
    c = auth_client(u["id"])

    def photo(nom):
        b = io.BytesIO()
        Image.effect_noise((60, 40), 60).convert("RGB").save(b, "JPEG")
        b.seek(0)
        return b, nom
    for noms in (["a.jpg", "b.jpg"], ["c.jpg"]):       # le second envoi complète, sans tenir compte des majuscules
        c.post("/espace/pilote/portfolio", data={"album": "Chantier" if len(noms) == 2 else "CHANTIER ",
                                                 "file": [photo(n) for n in noms]}, content_type="multipart/form-data")
    items = services.list_portfolio_items(u["id"])
    mine = albums.for_pilot(u["id"], items)
    assert [(a["title"], a["count"]) for a in mine] == [("Chantier", 3)]
    # Un envoi entièrement refusé ne laisse pas d'album vide.
    c.post("/espace/pilote/portfolio", data={"album": "Fantôme", "file": [(io.BytesIO(b"x"), "virus.exe")]},
           content_type="multipart/form-data")
    assert len(albums.for_pilot(u["id"], items)) == 1
    h = _page(c, "/espace/pilote/portfolio")[1]
    assert 'list="mes-albums"' in h and 'value="Chantier"' in h and "Mes albums" in h


def test_bouton_dans_la_galerie_pour_les_pilotes_seulement(make_user, app_ctx, auth_client, client):
    u = make_user("alb_bouton", role="pilot")
    assert "/espace/pilote/albums/nouveau" not in client.application.test_client().get("/realisations").get_data(as_text=True)
    assert "/espace/pilote/albums/nouveau" in auth_client(u["id"]).get("/realisations").get_data(as_text=True)


def test_compte_supprime_et_export(make_user, app_ctx, client):
    import albums
    import db
    import services
    u = make_user("alb_parti", role="pilot")
    ids = _pieces(services, u["id"], 2, "parti")
    album = albums.save(u["id"], "Parti", "", ids)
    assert services.export_user_data(u["id"])["portfolio_albums"][0]["title"] == "Parti"
    assert services.delete_account(u["id"])["ok"]
    assert db.fetchone("SELECT 1 FROM portfolio_albums WHERE id=?", (album,)) is None
    assert client.get(f"/pilotes/{u['id']}/albums/{album}").status_code == 404


def test_titres_d_albums_gardes_par_le_menage_des_traductions(make_user, app_ctx):
    import albums
    import autotranslate
    import db
    import services
    u = make_user("alb_trad", role="pilot")
    ids = _pieces(services, u["id"], 2, "trad")
    album = albums.save(u["id"], "Barrage hydroélectrique vu du ciel", "", ids)
    db.execute("INSERT INTO text_translations (src_lang, src_text, lang, text) VALUES ('fr', ?, 'en', 'Dam from above')",
               ("Barrage hydroélectrique vu du ciel",))
    autotranslate.prune()
    q = "SELECT 1 FROM text_translations WHERE src_text='Barrage hydroélectrique vu du ciel'"
    assert db.fetchone(q)
    albums.delete(album, u["id"])
    assert db.fetchone(q) is None
