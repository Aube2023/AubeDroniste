"""Chaque lien visible dans les espaces connectes mene quelque part.

On part de l'espace d'un compte, on suit tous les liens internes (GET) comme
le fait l'application mobile, et aucun ne doit rendre 404, 405 ou 500."""
import html
import re
from urllib.parse import urljoin, urlparse

import pytest

APP = {"User-Agent": "AubePilotMobile/1.7.0 (Android)"}
MAX_PAGES = 150


def _parcours(client, depart):
    vus, provenance, file, motifs = {}, {}, list(depart), {}
    while file and len(vus) < MAX_PAGES:
        page = file.pop(0)
        rep = client.get(page, headers=APP)
        vus[page] = rep.status_code
        if rep.mimetype != "text/html":
            continue
        # Les gabarits JavaScript contiennent des morceaux de liens : ignores.
        corps = re.sub(r"<script\b.*?</script>", "", rep.data.decode(), flags=re.S)
        for lien in re.findall(r'<a\b[^>]*?href="([^"]*)"', corps):
            url = urlparse(urljoin("http://localhost" + page, html.unescape(lien)))
            if url.netloc != "localhost" or url.path.startswith(("/lang/", "/static/")):
                continue
            if "deconnexion" in url.path or "stripe" in url.path:
                continue
            cle = url.path + ("?" + url.query if url.query else "")
            motif = re.sub(r"\d+", "N", url.path) + "?" + "&".join(
                sorted(p.split("=")[0] for p in url.query.split("&")))
            if cle in vus or cle in file or motifs.get(motif, 0) >= 1:
                continue
            motifs[motif] = motifs.get(motif, 0) + 1
            provenance[cle] = page
            file.append(cle)
    return {p: (c, provenance.get(p)) for p, c in vus.items() if c in (404, 405) or c >= 500}, len(vus)


@pytest.mark.parametrize("role", ["client_user", "pilot_user", "admin"])
def test_aucun_lien_mort_connecte(role, request, auth_client, funded_booking):
    qui = request.getfixturevalue("client_user" if role == "admin" else role)
    if role == "admin":
        import db
        db.execute("UPDATE users SET is_admin=1 WHERE id=?", (qui["id"],))
    client = auth_client(qui["id"])
    morts, n = _parcours(client, ["/espace", "/messages", "/"])
    if role == "admin":
        db.execute("UPDATE users SET is_admin=0 WHERE id=?", (qui["id"],))
    assert n > 30, "le parcours n'a presque rien visite"
    assert not morts, morts
