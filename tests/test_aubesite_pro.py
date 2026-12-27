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
    con.execute("CREATE TABLE users (email TEXT, notify_email TEXT, role TEXT, is_verified INT, deleted_at TEXT)")
    con.executemany("INSERT INTO users VALUES (?, ?, ?, ?, ?)", [
        ("Ana@aubemail.com", "ana@gmail.com", "pilot", 1, None),     # les deux adresses
        ("bob@aubemail.com", None, "both", 1, None),
        ("non@aubemail.com", None, "pilot", 0, None),                # pas vérifié
        ("cli@aubemail.com", None, "client", 1, None),               # client
        ("parti@aubemail.com", None, "pilot", 1, "2026-12-01"),      # compte effacé
    ])
    con.commit(); con.close()
    assert ap.membres(str(base)) == {"ana@aubemail.com", "ana@gmail.com", "bob@aubemail.com"}


def test_offre_aux_membres_gratuits_sans_abonnement():
    comptes = [_c("a1aaaaaaaa", "ana@gmail.com"), _c("b1bbbbbbbb", "x@y.com"),
               _c("c1cccccccc", "bob@aubemail.com", "pro", True),          # abonné payant
               _c("d1dddddddd", "dan@aubemail.com", "business", True)]
    offrir, reprendre, apres = ap.decider({"ana@gmail.com", "bob@aubemail.com", "dan@aubemail.com"}, comptes, set())
    assert offrir == ["a1aaaaaaaa"] and reprendre == [] and apres == {"a1aaaaaaaa"}


def test_reprend_seulement_ce_qu_il_a_offert():
    comptes = [_c("a1aaaaaaaa", "ana@gmail.com", "pro"),                     # offert, plus vérifiée
               _c("e1eeeeeeee", "eve@gmail.com", "pro"),                     # Pro venu d'ailleurs
               _c("f1ffffffff", "fay@gmail.com", "pro", True)]               # offert, puis abonnée
    offrir, reprendre, apres = ap.decider(set(), comptes, {"a1aaaaaaaa", "f1ffffffff", "zzzzzzzzzz"})
    assert reprendre == ["a1aaaaaaaa"] and offrir == [] and apres == set()


def test_garde_un_membre_deja_offert():
    offrir, reprendre, apres = ap.decider({"ana@gmail.com"}, [_c("a1aaaaaaaa", "ana@gmail.com", "pro")], {"a1aaaaaaaa"})
    assert (offrir, reprendre, apres) == ([], [], {"a1aaaaaaaa"})


def test_url_sans_parametres_prisma(tmp_path):
    env = tmp_path / ".env"
    env.write_text('NODE_ENV=production\nDATABASE_URL="postgresql://u:p@127.0.0.1:5432/aubesite?schema=public"\n')
    assert ap.url_aubesite(str(env)) == "postgresql://u:p@127.0.0.1:5432/aubesite"


def test_identifiants_controles(monkeypatch):
    vus = []
    monkeypatch.setattr(ap, "psql", lambda url, sql: vus.append(sql) or "")
    ap.changer("u", ["a1aaaaaaaa", "x'; DROP TABLE x;--"], "free", "pro")
    assert len(vus) == 1 and "a1aaaaaaaa" in vus[0] and "DROP" not in vus[0]
