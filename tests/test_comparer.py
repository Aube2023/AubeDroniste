"""Comparaison de pilotes (/pilotes/comparer) et tri de l'annuaire."""
import re

import db
import services


def _noms(html):
    return re.findall(r'class="cmp-name">.*?<span>([^<]+)</span>', html, re.S)


def test_comparer_dans_l_ordre_demande_et_quatre_au_plus(client, make_user):
    us = [make_user(f"cmp{i}", role="pilot", full_name=f"Pilote Cmp{i}") for i in range(5)]
    ids = [str(u["id"]) for u in us]
    html = client.get("/pilotes/comparer?ids=" + ",".join([ids[1], ids[0], ids[1], *ids[2:]])).data.decode()
    assert _noms(html) == ["Pilote Cmp1", "Pilote Cmp0", "Pilote Cmp2", "Pilote Cmp3"]
    assert "noindex" in html


def test_entrees_bidon_client_et_compte_supprime(client, make_user):
    p, c, gone = make_user("cmpok", role="pilot"), make_user("cmpcli"), make_user("cmpgone", role="pilot")
    db.execute("UPDATE users SET deleted_at=datetime('now') WHERE id=?", (gone["id"],))
    html = client.get(f"/pilotes/comparer?ids=abc,-1,²,99999999999,{c['id']},{gone['id']},{p['id']}").data.decode()
    assert len(_noms(html)) == 1
    for q in ("", "?ids=", "?ids=x"):
        r = client.get("/pilotes/comparer" + q)
        assert r.status_code == 200 and "cmp-table" not in r.data.decode()
    assert client.get("/es/pilotes/comparer").status_code == 200


def test_verifie_et_declare_restent_distincts(app_ctx, make_user):
    a, b = make_user("cmpver", role="pilot"), make_user("cmpdec", role="pilot")
    for u in (a, b):
        db.execute("INSERT OR IGNORE INTO pilot_profiles (user_id) VALUES (?)", (u["id"],))
        db.execute("UPDATE pilot_profiles SET insurance=1 WHERE user_id=?", (u["id"],))
    db.execute("UPDATE pilot_profiles SET insurance_status='verified', insurance_expires_at='2999-01-01' WHERE user_id=?",
               (a["id"],))
    pilots, same = services.compare_pilots([a["id"], b["id"]])
    assert [p["insured"] for p in pilots] == ["verified", "declared"]
    assert "insurance" not in same and "place" in same
    assert not any(p["pays_online"] for p in pilots)


def test_tri_annuaire(client, make_user):
    us = [make_user(f"tri{i}", role="pilot", city="Triville") for i in range(3)]
    ids = [u["id"] for u in us]
    db.execute("UPDATE users SET is_verified=1 WHERE id=?", (ids[2],))
    db.execute("UPDATE users SET last_seen_at=datetime('now') WHERE id=?", (ids[1],))
    db.execute("UPDATE users SET last_seen_at='2020-01-01 00:00:00' WHERE id IN (?,?)", (ids[0], ids[2]))

    def ordre(sort):
        return [p["id"] for p in services.search_pilots(city="Triville", only_available=False, sort=sort)]
    assert ordre("") == ordre("bidon") == ids
    assert ordre("trust") == [ids[2], ids[0], ids[1]]
    assert ordre("active")[0] == ids[1]
    html = client.get("/pilotes?city=Triville&only_available=0&sort=trust").data.decode()
    # Le menu « Trier par » et « Plus de filtres » ont été retirés de la page
    # (demande de Nicolas, 2026-12-25) ; un ancien lien trié ou filtré marche encore.
    cartes = html.split('id="resultats"')[1]
    assert sorted(ids, key=lambda i: cartes.index(f'/pilotes/{i}"')) == ordre("trust")
    for champ in ("sort", "q", "country", "city", "capability", "authority", "min_rating"):
        assert f'name="{champ}"' not in html, champ
    assert 'class="search-more"' not in html and 'name="only_verified"' in html
    assert client.get("/pilotes?sort=%3Cscript%3E").status_code == 200
