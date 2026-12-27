"""Forfait Pro d'AubeSite offert aux comptes vérifiés d'AubePilot (scripts/aubesite_pro.py)."""
import importlib.util
import os
import sqlite3

_spec = importlib.util.spec_from_file_location(
    "aubesite_pro", os.path.join(os.path.dirname(os.path.dirname(__file__)), "scripts", "aubesite_pro.py"))
ap = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ap)


def _c(i, email, plan="free", abonne=False):
    return {"id": i, "email": email, "plan": plan, "abonne": abonne}


def test_membres_seulement_pilotes_verifies(tmp_path):
    base = tmp_path / "p.db"
    con = sqlite3.connect(base)
    con.execute("CREATE TABLE users (id INT, email TEXT, notify_email TEXT, role TEXT, is_verified INT, deleted_at TEXT)")
    con.executemany("INSERT INTO users VALUES (?, ?, ?, ?, ?, ?)", [
        (1, "Ana@aubemail.com", "ana@gmail.com", "pilot", 1, None),   # les deux adresses, AubeMail d'abord
        (2, "bob@aubemail.com", "BOB@aubemail.com", "both", 1, None),
        (3, "non@aubemail.com", None, "pilot", 0, None),              # pas vérifié : rien
        (4, "cli@aubemail.com", None, "client", 1, None),             # client : rien
        (5, "parti@aubemail.com", None, "pilot", 1, "2026-12-01"),    # compte effacé : rien
    ])
    con.commit(); con.close()
    assert ap.membres(str(base)) == {1: ["ana@aubemail.com", "ana@gmail.com"], 2: ["bob@aubemail.com"]}


ANA = {1: ["ana@aubemail.com", "ana@gmail.com"]}


def test_offre_le_pro_aux_verifies_gratuits_sans_abonnement():
    comptes = [_c("a1aaaaaaaa", "ana@gmail.com"), _c("b1bbbbbbbb", "x@y.com"),
               _c("c1cccccccc", "bob@aubemail.com", "pro", True),          # abonné payant : pas touché
               _c("d1dddddddd", "dan@aubemail.com", "business", True)]
    offrir, reprendre, apres = ap.decider({**ANA, 2: ["bob@aubemail.com"], 3: ["dan@aubemail.com"]}, comptes, set())
    assert offrir == ["a1aaaaaaaa"] and reprendre == [] and apres == {"a1aaaaaaaa"}


def test_un_seul_compte_pro_par_pilote():
    # Deux comptes AubeSite pour Ana : le Pro va au compte AubeMail seulement (2 sites, pas 4).
    deux = [_c("a1aaaaaaaa", "ana@gmail.com"), _c("a2aaaaaaaa", "ana@aubemail.com")]
    assert ap.decider(ANA, deux, set()) == (["a2aaaaaaaa"], [], {"a2aaaaaaaa"})
    # Le cadeau déjà donné reste où il est ; l'autre compte ne reçoit rien.
    deux = [_c("a1aaaaaaaa", "ana@gmail.com", "pro"), _c("a2aaaaaaaa", "ana@aubemail.com")]
    assert ap.decider(ANA, deux, {"a1aaaaaaaa"}) == ([], [], {"a1aaaaaaaa"})
    # Deux comptes offerts (état ancien) : un seul garde le Pro.
    deux = [_c("a1aaaaaaaa", "ana@gmail.com", "pro"), _c("a2aaaaaaaa", "ana@aubemail.com", "pro")]
    assert ap.decider(ANA, deux, {"a1aaaaaaaa", "a2aaaaaaaa"}) == ([], ["a1aaaaaaaa"], {"a2aaaaaaaa"})


def test_pas_de_cadeau_en_plus_d_un_forfait_paye():
    deux = [_c("a1aaaaaaaa", "ana@gmail.com", "business", True), _c("a2aaaaaaaa", "ana@aubemail.com")]
    assert ap.decider(ANA, deux, set()) == ([], [], set())
    # Offert puis abonné ailleurs : le compte offert revient au Gratuit, le payant n'est pas touché.
    deux = [_c("a1aaaaaaaa", "ana@gmail.com", "pro", True), _c("a2aaaaaaaa", "ana@aubemail.com", "pro")]
    assert ap.decider(ANA, deux, {"a2aaaaaaaa"}) == ([], ["a2aaaaaaaa"], set())


def test_reprend_seulement_ce_qu_il_a_offert():
    comptes = [_c("a1aaaaaaaa", "ana@gmail.com", "pro"),                     # offert, plus vérifiée
               _c("e1eeeeeeee", "eve@gmail.com", "pro"),                     # Pro venu d'ailleurs
               _c("f1ffffffff", "fay@gmail.com", "pro", True)]               # offert, puis abonnée
    offrir, reprendre, apres = ap.decider({}, comptes, {"a1aaaaaaaa", "f1ffffffff", "zzzzzzzzzz"})
    assert reprendre == ["a1aaaaaaaa"] and offrir == [] and apres == set()


def test_forfait_offert_est_le_pro_normal(monkeypatch):
    vus = []
    monkeypatch.setattr(ap, "psql", lambda url, sql: vus.append(sql) or "")
    ap.changer("u", ["a1aaaaaaaa"], "free", "pro")
    assert "SET plan='pro'" in vus[0] and "business" not in vus[0] and "\"stripeSubscriptionId\" IS NULL" in vus[0]


def test_url_sans_parametres_prisma(tmp_path):
    env = tmp_path / ".env"
    env.write_text('NODE_ENV=production\nDATABASE_URL="postgresql://u:p@127.0.0.1:5432/aubesite?schema=public"\n')
    assert ap.url_aubesite(str(env)) == "postgresql://u:p@127.0.0.1:5432/aubesite"


def test_identifiants_controles(monkeypatch):
    vus = []
    monkeypatch.setattr(ap, "psql", lambda url, sql: vus.append(sql) or "")
    ap.changer("u", ["a1aaaaaaaa", "x'; DROP TABLE x;--"], "free", "pro")
    assert len(vus) == 1 and "a1aaaaaaaa" in vus[0] and "DROP" not in vus[0]
