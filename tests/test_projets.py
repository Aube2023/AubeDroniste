"""Projets de drones partagés (projects.py, 2026-12-29) : versions, copie,
étoiles, questions, brouillons privés, types de fichiers refusés, ménage du
disque, suppression de compte, présentation sans HTML."""
import io
import itertools
import os
import struct
import zipfile

import pytest

import projects


def _stl(n=2):
    return b"\0" * 80 + struct.pack("<I", n) + (struct.pack("<12f", 0, 0, 1, 0, 0, 0, 10, 0, 0, 0, 10, 0) + b"\0\0") * n


def _zip(names):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for n in names:
            z.writestr(n, "x")
    return out.getvalue()


def _photo():
    from PIL import Image
    im, out = Image.new("RGB", (64, 48), (66, 87, 178)), io.BytesIO()
    exif = im.getexif()
    exif[0x8825] = {1: "N", 2: (45.0, 24.0, 0.0)}
    im.save(out, "JPEG", exif=exif)
    return out.getvalue()


def _form(files=(), **extra):
    return {"title": "Bras de rechange", "summary": "Bras imprimé en PETG", "category": "part", "licence": "cc-by-4.0",
            "readme": "# Montage\n\nQuatre vis M3.", "is_public": "1", "version": "1.0",
            "files": [(io.BytesIO(d), n) for n, d in files], **extra}


_numero = itertools.count(1)


@pytest.fixture
def deux(make_user):
    n = next(_numero)
    return make_user(f"projet_a{n}", role="pilot")["id"], make_user(f"projet_b{n}", role="pilot")["id"]


@pytest.fixture
def client(_app):
    return _app.test_client()


@pytest.fixture
def auth_client(_app):
    """Un navigateur par personne, à part de `client`, qui reste sans compte."""
    import auth

    def _login(user_id):
        c = _app.test_client()
        with _app.app_context():
            token = auth.create_session(user_id, "essai", "127.0.0.1")
        c.set_cookie("aubepilot_sid", token, domain="localhost.localdomain")
        return c
    return _login


@pytest.fixture
def publie(auth_client, deux, _app):
    c = auth_client(deux[0])
    r = c.post("/projets/nouveau", data=_form([("bras.stl", _stl()), ("reglages.param", b"ATC_RAT_RLL_P,0.135\nWPNAV_SPEED,500\n")]))
    assert r.status_code == 302, r.get_data(as_text=True)[:400]
    return int(r.headers["Location"].rstrip("/").rsplit("/", 1)[1])


def _files(_app, pid):
    with _app.app_context():
        return {f["name"]: f for f in projects.latest(pid)["files"]}


def test_publier_montrer_telecharger(publie, client, _app):
    html = client.get(f"/projets/{publie}").get_data(as_text=True)
    assert "Bras de rechange" in html and "<h3>Montage</h3>" in html and "bras.stl" in html and "projets.js" in html
    assert "Bras de rechange" in client.get("/projets").get_data(as_text=True)
    assert "Bras de rechange" in client.get("/projets?q=petg&cat=part").get_data(as_text=True)
    assert "Bras de rechange" not in client.get("/projets?cat=vtol").get_data(as_text=True)
    f = _files(_app, publie)["bras.stl"]
    r = client.get(f"/projets/{publie}/fichier/{f['id']}")
    assert r.data == _stl() and r.headers["Content-Disposition"].startswith("attachment") and r.headers["X-Content-Type-Options"] == "nosniff"
    # ?vue=1 n'affiche jamais autre chose qu'une image refaite par nous
    assert client.get(f"/projets/{publie}/fichier/{f['id']}?vue=1").headers["Content-Disposition"].startswith("attachment")
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/projets/{publie}/version/1.zip").data))
    assert sorted(z.namelist()) == ["bras.stl", "reglages.param"]
    assert f"/projets/{publie}<" in client.get("/sitemap-fr.xml").get_data(as_text=True)


def test_nouvelle_version_et_changements(publie, auth_client, deux, client, _app):
    old = _files(_app, publie)
    c = auth_client(deux[0])
    r = c.post(f"/projets/{publie}/version", data={"version": "1.1", "notes": "Vitesse réduite", "remove": [str(old["bras.stl"]["id"])],
                                                  "files": [(io.BytesIO(b"ATC_RAT_RLL_P,0.135\nWPNAV_SPEED,350\n"), "reglages.param"), (io.BytesIO(_stl(3)), "bras-v2.stl")]})
    assert r.status_code == 302
    with _app.app_context():
        new, first = projects.versions(publie)
    assert (new["name"], first["name"]) == ("1.1", "1.0")
    assert [f["name"] for f in new["added"]] == ["bras-v2.stl"] and [f["name"] for f in new["removed"]] == ["bras.stl"]
    assert [f["name"] for f in new["changed"]] == ["reglages.param"] and len(first["files"]) == 2
    f = new["changed"][0]
    html = client.get(f"/projets/{publie}/voir/{f['id']}?avant={f['before']}").get_data(as_text=True)
    assert "WPNAV_SPEED,350" in html and "WPNAV_SPEED,500" in html and 'class="add"' in html and 'class="del"' in html
    # rien de changé : pas de version vide
    c.post(f"/projets/{publie}/version", data={"version": "1.2"})
    with _app.app_context():
        assert len(projects.versions(publie)) == 2


def test_etoile_copie_et_question(publie, auth_client, deux, _app):
    c = auth_client(deux[1])
    c.post(f"/projets/{publie}/etoile")
    with _app.app_context():
        assert projects.get(publie)["stars"] == 1
    c.post(f"/projets/{publie}/etoile")
    with _app.app_context():
        assert projects.get(publie)["stars"] == 0
    copy = int(c.post(f"/projets/{publie}/copier").headers["Location"].split("/")[-2])
    with _app.app_context():
        p = projects.get(copy)
        assert (p["owner_id"], p["is_public"], p["copied_from"]) == (deux[1], 0, publie)
        assert projects.latest(copy)["files"][0]["sha256"] == projects.latest(publie)["files"][0]["sha256"]
    c.post(f"/projets/{publie}/questions", data={"body": "Quel remplissage à l'impression ?"})
    assert "Quel remplissage" in c.get(f"/projets/{publie}").get_data(as_text=True)


def test_licence_reservee_ne_se_copie_pas(auth_client, deux, _app):
    r = auth_client(deux[0]).post("/projets/nouveau", data=_form([("a.txt", b"a")], licence="reserved"))
    pid = r.headers["Location"].rsplit("/", 1)[1]
    c = auth_client(deux[1])
    assert c.post(f"/projets/{pid}/copier").status_code == 403
    assert "/copier" not in c.get(f"/projets/{pid}").get_data(as_text=True)


def test_brouillon_et_gestes_reserves(auth_client, deux, client, publie, _app):
    r = auth_client(deux[0]).post("/projets/nouveau", data=_form([("secret.txt", b"brouillon")], is_public=""))
    pid = int(r.headers["Location"].rsplit("/", 1)[1])
    fid = _files(_app, pid)["secret.txt"]["id"]
    other = auth_client(deux[1])
    for path in (f"/projets/{pid}", f"/projets/{pid}/fichier/{fid}", f"/projets/{pid}/voir/{fid}", f"/projets/{pid}/version/1.zip"):
        assert client.get(path).status_code == 404 and other.get(path).status_code == 404, path
    assert client.get(f"/projets/{publie}/fichier/{fid}").status_code == 404      # par l'adresse d'un projet public
    for path in (f"/projets/{publie}/modifier", f"/projets/{publie}/version", f"/projets/{publie}/supprimer"):
        assert other.post(path, data=_form()).status_code == 404, path
    assert other.post(f"/projets/{pid}/etoile").status_code == 404 and other.post(f"/projets/{pid}/copier").status_code == 404
    assert client.post("/projets/nouveau", data=_form()).status_code == 302        # connexion demandée


@pytest.mark.parametrize("name,data", [
    ("vol.exe", b"MZ" + b"0" * 50), ("bras.stl", b"MZ" + b"0" * 90), ("page.html", b"<script>1</script>"), ("logo.svg", b"<svg/>"),
    ("notes.txt", b"a\0b"), ("plan.pdf", b"pas un pdf"), ("lot.zip", _zip(["ok.txt", "outils/run.exe"])), ("faux.zip", b"PK"), ("photo.jpg", b"rien"),
    ("sans-extension", b"x"), ("vide.txt", b"")])
def test_fichiers_refuses(name, data):
    with pytest.raises(projects.Refused):
        projects._checked(name, data)


def test_photo_refaite_sans_gps():
    from PIL import Image
    with Image.open(io.BytesIO(_photo())) as im:
        assert im.getexif().get_ifd(0x8825)
    with Image.open(io.BytesIO(projects._checked("photo.jpg", _photo()))) as im:
        assert not im.getexif().get_ifd(0x8825)


def test_noms_et_limites(monkeypatch):
    class F:
        def __init__(self, name, data):
            self.filename, self.stream = name, io.BytesIO(data)
    assert [n for n, _ in projects.read_uploads([F("../../etc/passwd.txt", b"x"), F("C:\\a\\b.txt", b"y"), F("", b"")], 100)] == ["passwd.txt", "b.txt"]
    with pytest.raises(projects.Refused) as e:
        projects.read_uploads([F("a.txt", b"xxxx")], 3)
    assert e.value.key == "proj.err_quota"
    monkeypatch.setattr(projects, "MAX_FILES", 1)
    with pytest.raises(projects.Refused) as e:
        projects.read_uploads([F("a.txt", b"x"), F("b.txt", b"x")], 100)
    assert e.value.key == "proj.err_count"
    with pytest.raises(ValueError):
        projects.blob_path("../../etc/passwd")


def test_menage_du_disque_et_compte_supprime(auth_client, deux, _app):
    r = auth_client(deux[0]).post("/projets/nouveau", data=_form([("reglages.param", b"SEUL_ICI,1\n")]))
    publie, c = int(r.headers["Location"].rsplit("/", 1)[1]), auth_client(deux[1])
    copy = int(c.post(f"/projets/{publie}/copier").headers["Location"].split("/")[-2])
    path = projects.blob_path(_files(_app, publie)["reglages.param"]["sha256"])
    c.post(f"/projets/{publie}/questions", data={"body": "Bonjour"})
    with _app.app_context():
        projects.delete_for_user(deux[0])
        assert projects.get(publie) is None and projects.get(copy)["copied_from"] is None
        assert os.path.exists(path)                    # la copie s'en sert encore
        projects.delete_for_user(deux[1])
    assert not os.path.exists(path)


def test_retrait_par_l_equipe(publie, client, auth_client, deux, _app):
    assert auth_client(deux[1]).post(f"/admin/projets/{publie}/statut", data={"status": "hidden"}).status_code in (302, 403, 404)
    with _app.app_context():
        assert projects.get(publie)["status"] == "ok"
        projects.set_hidden(publie, True)
    assert client.get(f"/projets/{publie}").status_code == 404
    assert f'"/projets/{publie}"' not in client.get("/projets?tri=recent").get_data(as_text=True)
    assert auth_client(deux[0]).post(f"/projets/{publie}/modifier", data=_form()).status_code == 404


def test_signalement(publie, auth_client, deux, _app):
    import db
    auth_client(deux[1]).post("/signaler", data={"target_type": "project", "target_id": publie, "reason": "spam"})
    with _app.app_context():
        assert db.fetchone("SELECT target_user_id FROM reports WHERE target_type='project' AND target_id=?", (publie,))["target_user_id"] == deux[0]


def test_presentation_sans_html():
    html = projects.readme_html("# T\n\n<script>x</script>\n\n[a](javascript:alert(1)) [b](https://exemple.com) ![i](https://exemple.com/i.png)")
    assert "<script" not in html and "<img" not in html and 'href="javascript' not in html
    assert 'rel="nofollow ugc noopener"' in html and "<h3>T</h3>" in html


def test_references(monkeypatch, tmp_path, client):
    f = tmp_path / "ref.json"
    monkeypatch.setattr(projects, "REFS_FILE", str(f))
    assert client.get("/projets").status_code == 200           # sans liste, la page marche
    f.write_text('{"date":"2026-12-29","items":[{"name":"ardupilot","owner":"ArduPilot","url":"https://github.com/ArduPilot/ardupilot",'
                 '"category":"software","stars":16699,"licence":"GPL-3.0","description":"d"}]}')
    assert "16\u202f699" in client.get("/projets").get_data(as_text=True)
