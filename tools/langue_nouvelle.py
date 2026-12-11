#!/usr/bin/env python3
"""langue_nouvelle.py : contrôler puis assembler une NOUVELLE langue d'AubePilot.

Une langue = translations/<code>.json avec quatre sections :
    ui        tous les textes d'interface (toutes les clés de i18n._T)
    seo       titres et descriptions des pages (38 clés)
    countries nom de chaque pays, la clé étant le nom français
    months    les 12 mois

Mode d'emploi (depuis la racine du projet) :
    .venv/bin/python tools/langue_nouvelle.py verifier <code> --dossier <travail>
        lit <travail>/out/<code>/{ui_*.json, seo.json, pays.json, mois.json} et les compare
        aux sources <travail>/src/ : clés manquantes ou en trop, {variables} et balises
        différentes du français, textes vides ou restés en français, titres trop longs.
    .venv/bin/python tools/langue_nouvelle.py assembler <code> --dossier <travail>
        mêmes contrôles ; s'ils passent, écrit translations/<code>.json.
Les sources se fabriquent depuis i18n._T (voir la session du 2026-12-11, dossier src/ :
ui_NN.json = {clé: {fr, en}}, seo.json = {clé: {fr, en}}, pays.json = {nom français: {iso, en}}).
Reste à faire à la main après l'assemblage : ajouter le code à SUPPORTED, EXTRA_LANGS,
LANGUAGE_META et LOCALES dans i18n.py, puis lancer les essais.
"""
import glob
import json
import os
import re
import sys

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VAR = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)[^{}]*\}")
BALISE = re.compile(r"</?([a-zA-Z][a-zA-Z0-9]*)\b[^>]*>")
LETTRE = re.compile(r"[^\W\d_]", re.UNICODE)


def variables(t):
    return sorted(VAR.findall(t or ""))


def balises(t):
    return sorted(m.group(0).split()[0].strip("<>/").lower() for m in BALISE.finditer(t or ""))


def lire(chemin):
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def controler(code, dossier):
    src, out = os.path.join(dossier, "src"), os.path.join(dossier, "out", code)
    defauts, ui = [], {}
    source_ui = {}
    for f in sorted(glob.glob(os.path.join(src, "ui_*.json"))):
        source_ui.update(lire(f))
        cible = os.path.join(out, os.path.basename(f))
        if not os.path.exists(cible):
            defauts.append(f"fichier manquant : {os.path.basename(f)}")
            continue
        try:
            ui.update(lire(cible))
        except ValueError as exc:
            defauts.append(f"{os.path.basename(f)} : JSON invalide ({exc})")
    for cle, s in source_ui.items():
        t = ui.get(cle)
        if not isinstance(t, str) or not t.strip():
            defauts.append(f"ui manquante ou vide : {cle}")
            continue
        # Deux textes (« à Paris » / « in {place} ») n'ont pas les mêmes variables en
        # français et dans les autres langues : l'anglais fait alors foi.
        if "{in_place}" in t:
            defauts.append(f"ui {cle} : {{in_place}} est réservé au français (il insère « à Montréal ») ; emploie {{place}} comme l'anglais")
        if variables(t) not in (variables(s["fr"]), variables(s.get("en") or s["fr"])):
            defauts.append(f"ui variables : {cle} attendu {variables(s['fr'])} ou {variables(s.get('en') or '')} trouvé {variables(t)}")
        if balises(t) not in (balises(s["fr"]), balises(s.get("en") or s["fr"])):
            defauts.append(f"ui balises : {cle} attendu {balises(s['fr'])} trouvé {balises(t)}")
        if t.strip() == s["fr"].strip() and len(LETTRE.findall(VAR.sub('', s["fr"]))) >= 14 and " " in s["fr"].strip():
            defauts.append(f"ui restée en français : {cle}")
    for cle in ui:
        if cle not in source_ui:
            defauts.append(f"ui en trop : {cle}")
    seo, pays, mois = {}, {}, []
    try:
        seo = lire(os.path.join(out, "seo.json"))
        pays = lire(os.path.join(out, "pays.json"))
        mois = lire(os.path.join(out, "mois.json"))
    except (OSError, ValueError) as exc:
        defauts.append(f"seo/pays/mois : {exc}")
    for cle, s in lire(os.path.join(src, "seo.json")).items():
        t = seo.get(cle)
        if not isinstance(t, str) or not t.strip():
            defauts.append(f"seo manquant : {cle}")
            continue
        # Les titres « ..._place » ont {in_place} en français (« à Montréal ») et
        # {place} partout ailleurs : hors du français, c'est l'anglais qui fait foi.
        if variables(t) != variables(s.get("en") or s["fr"]):
            defauts.append(f"seo variables : {cle} attendu {variables(s.get('en') or s['fr'])} trouvé {variables(t)}")
        if cle == "home.title" and len(t) > 60:
            defauts.append(f"seo home.title trop long ({len(t)} > 60) : {t}")
        if cle == "home.description" and len(t) > 160:
            defauts.append(f"seo home.description trop longue ({len(t)} > 160)")
    for nom in lire(os.path.join(src, "pays.json")):
        if not isinstance(pays.get(nom), str) or not pays[nom].strip():
            defauts.append(f"pays manquant : {nom}")
    for nom in pays:
        if nom not in lire(os.path.join(src, "pays.json")):
            defauts.append(f"pays en trop : {nom}")
    if not (isinstance(mois, list) and len(mois) == 12 and all(isinstance(m, str) and m.strip() for m in mois)):
        defauts.append("mois : il faut une liste de 12 noms")
    return defauts, {"months": mois, "ui": {k: ui[k] for k in source_ui if k in ui}, "seo": seo, "countries": pays}


def main():
    if len(sys.argv) < 5 or sys.argv[1] not in ("verifier", "assembler") or sys.argv[3] != "--dossier":
        print(__doc__)
        sys.exit(1)
    action, code, dossier = sys.argv[1], sys.argv[2], sys.argv[4]
    defauts, contenu = controler(code, dossier)
    print(f"{code} : {len(contenu['ui'])} textes, {len(contenu['seo'])} seo, {len(contenu['countries'])} pays, {len(contenu['months'])} mois ; {len(defauts)} défaut(s)")
    for d in defauts[:80]:
        print("  -", d)
    if len(defauts) > 80:
        print(f"  ... et {len(defauts) - 80} autres")
    if action == "assembler":
        if defauts:
            sys.exit(2)
        cible = os.path.join(RACINE, "translations", f"{code}.json")
        with open(cible, "w", encoding="utf-8") as f:
            json.dump(contenu, f, ensure_ascii=False, indent=1)
            f.write("\n")
        print("écrit :", cible)
    sys.exit(1 if defauts else 0)


if __name__ == "__main__":
    main()
