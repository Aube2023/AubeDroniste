#!/usr/bin/env python3
"""audit_rendu_langues.py : ce qu'un visiteur VOIT encore en français ou en anglais
quand il choisit une autre langue.

audit_langues.py contrôle les tables de textes ; celui-ci rend les vraies pages
(base de test jetable, rien en production) dans une langue qui n'utilise pas
l'alphabet latin (bulgare par défaut) et relève chaque texte resté en lettres
latines : c'est un texte qui n'est passé par aucune traduction.

Mode d'emploi (depuis la racine du projet) :
    .venv/bin/python tools/audit_rendu_langues.py            pages publiques + espace pilote, en bulgare
    .venv/bin/python tools/audit_rendu_langues.py ja         même contrôle en japonais
    .venv/bin/python tools/audit_rendu_langues.py bg --tout  toutes les lignes, sans regrouper

Lire le résultat : un texte listé une fois avec les pages où il apparaît. Les noms
propres (AubePilot, Stripe, noms de pays d'une offre d'emploi) sont ignorés.
"""
import html
import os
import re
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
os.chdir(RACINE)
os.environ["AUBEPILOT_DATA"] = tempfile.mkdtemp(prefix="aubepilot-audit-")
os.environ.setdefault("AUBE_ALLOW_LOCAL_ACCOUNTS", "1")
os.environ.setdefault("AUBEPILOT_AUTO_TRANSLATE", "0")

LANGUE = next((a for a in sys.argv[1:] if not a.startswith("--")), "bg")
TOUT = "--tout" in sys.argv

EN_TETES = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml", "Accept-Language": "fr-CA,fr;q=0.9",
    "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document", "Sec-Fetch-Site": "cross-site",
}
IGNORER = re.compile(
    r"aubepilot|aube ?[ée]toil[ée]e|aubemail|aubecaptcha|stripe|linkedin|facebook|instagram|maplibre|openstreetmap|"
    r"openfreemap|google|android|iphone|app store|youtube|whatsapp|mymemory|adzuna|usajobs|json|pdf|png|qr|"
    r"https?://|@|©|\bdji\b|\bfaa\b|\beasa\b|part 107|\bsora\b|\bsts\b", re.I)
LATIN = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]")
LETTRE = re.compile(r"[^\W\d_]", re.UNICODE)


def textes(page):
    page = re.sub(r"(?is)<(script|style|svg|noscript|template)\b.*?</\1>", " ", page)
    page = re.sub(r"(?is)<select[^>]*name=\"(lang|country|pays)\"[^>]*>.*?</select>", " ", page)
    page = re.sub(r"(?is)<[^>]*class=\"[^\"]*(lang-menu|lang-list|lang-switch)[^\"]*\"[^>]*>.*?</(ul|div|nav|details)>", " ", page)
    morceaux = re.findall(r">([^<>]+)<", page)
    morceaux += re.findall(r"(?:placeholder|title|aria-label|alt|content)=\"([^\"]{4,})\"", page)
    for m in morceaux:
        m = " ".join(html.unescape(m).split())
        if len(m) >= 4:
            yield m


def suspect(txt):
    lettres = LETTRE.findall(txt)
    if len(lettres) < 6:
        return False
    latines = [c for c in lettres if LATIN.match(c)]
    if len(latines) / len(lettres) < 0.7:
        return False
    sans = IGNORER.sub(" ", txt)
    return len([w for w in re.findall(r"[A-Za-zÀ-ÿ]{3,}", sans)]) >= 2


def main():
    import auth
    import db
    import services
    from app import app, bootstrap_db
    auth._DEV_HASH_FILE = os.path.join(os.environ["AUBEPILOT_DATA"], ".dev_passwords")
    bootstrap_db()
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=False, SERVER_NAME="localhost.localdomain")
    with app.app_context():
        pid = auth.create_user(username="auditpilote", password="demo1234", full_name="Audit Pilote",
                               role="pilot", country="France", city="Paris", lat=48.85, lng=2.35,
                               send_welcome_email=False)
        cid = auth.create_user(username="auditclient", password="demo1234", full_name="Audit Client",
                               role="client", country="France", city="Paris", lat=48.85, lng=2.35,
                               send_welcome_email=False)
        mid = services.create_mission(cid, title="Inspection", description="Toiture", mission_type="inspection",
                                      country="France", city="Paris", budget_min=200, budget_max=400, currency="EUR")
        jetons = {"pilote": auth.create_session(pid, "audit", "127.0.0.1"),
                  "client": auth.create_session(cid, "audit", "127.0.0.1")}
    publiques, privees = [], []
    for regle in app.url_map.iter_rules():
        if "GET" not in regle.methods or regle.arguments or regle.rule.startswith(("/static", "/api", "/admin", "/stripe", "/_")):
            continue
        if re.search(r"\.(xml|txt|json|js|png|ico|webmanifest)$|/deconnexion|/logout|/sitemap|/robots|/export|\.well-known|/dl/|/go/", regle.rule):
            continue
        publiques.append(regle.rule)
    publiques = sorted(set(publiques))
    fiches = [f"/pilotes/{pid}", f"/missions/{mid}"]
    vus = {}

    def relever(client, chemins, qui):
        for chemin in chemins:
            try:
                rep = client.get(f"/{LANGUE}{chemin}", headers=EN_TETES, follow_redirects=True)
            except Exception as exc:  # une page qui plante est un constat en soi
                vus.setdefault(f"PLANTAGE {type(exc).__name__}: {str(exc)[:80]}", set()).add(f"{qui}:{chemin}")
                continue
            if rep.status_code != 200 or "text/html" not in rep.headers.get("Content-Type", ""):
                continue
            for txt in textes(rep.get_data(as_text=True)):
                if suspect(txt):
                    vus.setdefault(txt[:160], set()).add(f"{qui}:{chemin}")

    with app.test_client() as c:
        relever(c, publiques + fiches, "public")
    for qui, jeton in jetons.items():
        with app.test_client() as c:
            c.set_cookie("aubepilot_sid", jeton, domain="localhost.localdomain")
            relever(c, publiques + fiches, qui)
    lignes = sorted(vus.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    print(f"langue {LANGUE} : {len(publiques) + len(fiches)} pages rendues en visiteur, pilote et client ; {len(lignes)} textes restés en lettres latines")
    for txt, pages in lignes[: (None if TOUT else 400)]:
        ou = sorted(pages)
        print(f"[{len(ou):>3}] {txt}   <- {', '.join(ou[:3])}{' ...' if len(ou) > 3 else ''}")


if __name__ == "__main__":
    main()
