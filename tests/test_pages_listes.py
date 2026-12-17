"""Numéros de page sous les listes."""
import re

import app as appmod


def _cards(html):
    return re.findall(r'href="(?:/es)?/pilotes/(\d+)', html.split('id="resultats"')[1].split('class="pager"')[0])


def test_annuaire_montre_tous_les_pilotes_page_par_page(client, make_user):
    ids = {str(make_user(f"pagineur{i}", role="pilot", city="Pagineville")["id"]) for i in range(55)}
    seen, sizes = set(), []
    for n in range(1, 6):
        html = client.get(f"/es/pilotes?city=Pagineville&only_available=0&page={n}").data.decode()
        got = set(_cards(html)) & ids
        assert not (got & seen)
        seen |= got
        sizes.append(len(got))
    assert seen == ids and sizes == [12, 12, 12, 12, 7]     # 55 : au-delà de l'ancienne limite de 50
    assert 'aria-current="page">5<' in html and "page=4#resultats" in html
    assert "city=Pagineville" in html.split('class="pager"')[1]
    tabs = html.split('class="dir-tabs"')[1].split("</nav>")[0]
    assert "page=" not in tabs                              # changer d'onglet repart à la page 1


def test_page_hors_bornes_ou_bidon(client):
    for path in ("/pilotes", "/missions", "/realisations", "/emplois", "/opportunites"):
        for page in ("0", "-3", "99999", "abc", "1.5", ""):
            assert client.get(f"{path}?page={page}").status_code == 200, (path, page)
        assert client.get(f"{path}?page=2&_external=1&_anchor=x&_scheme=ftp").status_code == 200


def test_numeros_affiches():
    def nums(page, total):
        with appmod.app.test_request_context(f"/emplois?page={page}"):
            return appmod._pages(total, 20)["numbers"]
    assert nums(1, 15) == [1]
    assert nums(1, 924) == [1, 2, None, 47]
    assert nums(20, 924) == [1, None, 19, 20, 21, None, 47]
    assert nums(47, 924) == [1, None, 46, 47]
    assert nums(3, 100) == [1, 2, 3, 4, 5]
    assert nums(4, 120) == [1, 2, 3, 4, 5, 6]
