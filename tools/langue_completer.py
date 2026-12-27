#!/usr/bin/env python3
"""langue_completer.py : faire traduire de NOUVELLES clés dans toutes les langues,
puis les fusionner dans translations/_interface.json ({clé: {code: texte}}).

Sert quand des textes viennent d'être sortis du code ou des gabarits : ils existent en
français et en anglais (translations/_staging/*.json, forme {clé: {fr, en}}) et il
faut les autres langues.

Mode d'emploi (depuis la racine du projet) :
    .venv/bin/python tools/langue_completer.py source --dossier <travail>
        écrit <travail>/src2/nv_NN.json = {clé: {fr, en}} (paquets égaux de 180 clés au plus)
        à partir de translations/_staging/*.json.
        Un texte déjà traduit ailleurs sur le site (même français ET même anglais) n'est
        pas redonné à traduire : src2/_reprises.json = {clé: clé existante}. Deux
        nouvelles clés au même texte n'en font qu'une : src2/_jumeaux.json.
    .venv/bin/python tools/langue_completer.py reference <code> --dossier <travail>
        écrit <travail>/ref/<code>.json = {clé: {fr, <code>}} : tout ce que le site dit
        déjà dans cette langue, pour garder les mêmes mots (à chercher, pas à lire en entier),
        et <travail>/ref/<code>_courts.json = {français: traduction} des libellés courts
        (le vocabulaire du site, à lire en entier).
    .venv/bin/python tools/langue_completer.py verifier <code> --dossier <travail>
        contrôle <travail>/out2/<code>/nv_NN.json = {clé: "traduction"} : clés manquantes
        ou en trop, {variables} et balises différentes du français, textes vides ou
        restés en français.
    .venv/bin/python tools/langue_completer.py fusionner --dossier <travail> [code ...]
        fusionne fr, en et chaque langue sans défaut dans translations/_interface.json ;
        dit quelles langues manquent encore. Ne retire jamais une traduction existante.
    .venv/bin/python tools/langue_completer.py manquants --dossier <travail> [code ...]
        pour des textes DÉJÀ dans _interface.json mais pas encore traduits dans certaines
        langues (affichés en anglais en attendant) : regroupe les langues qui ont les mêmes
        manques et écrit pour chaque groupe <travail>/g<N>/ prêt pour verifier et fusionner
        (src2/nv_NN.json, _jumeaux.json, langues.txt), plus lexique/<code>.json : les mots du
        site déjà traduits dans cette langue (pilote, devis, mission…), court, à lire en entier.
        Sans code : toutes les langues qui ont des manques.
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
TAILLE = 180


def variables(t):
    return sorted(VAR.findall(t or ""))


def balises(t):
    return sorted(m.group(0).split()[0].strip("<>/").lower() for m in BALISE.finditer(t or ""))


def lire(chemin):
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def ecrire(chemin, contenu):
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(contenu, f, ensure_ascii=False, indent=1)
        f.write("\n")


def staging():
    cles = {}
    for f in sorted(glob.glob(os.path.join(RACINE, "translations", "_staging", "*.json"))):
        for cle, entree in lire(f).items():
            if isinstance(entree, dict) and entree.get("fr"):
                cles[cle] = {"fr": entree["fr"], "en": entree.get("en") or ""}
    return cles


def table_du_site():
    """Les textes déjà en place (i18n._T), sans ceux de _staging ni de _interface."""
    sys.path.insert(0, RACINE)
    import i18n
    return i18n


def repartir(cles):
    """(à traduire, reprises {clé: clé existante}, jumeaux {clé: clé traduite})."""
    i18n = table_du_site()
    connus = {}
    for cle, e in i18n._T.items():
        if cle in cles or not e.get("fr") or not e.get("en"):
            continue
        if all(e.get(l) for l in i18n.SUPPORTED):
            connus.setdefault((e["fr"].strip(), e["en"].strip()), cle)
    a_traduire, reprises, jumeaux, vus = {}, {}, {}, {}
    for cle, e in cles.items():
        signature = (e["fr"].strip(), e["en"].strip())
        if signature in connus:
            reprises[cle] = connus[signature]
        elif signature in vus:
            jumeaux[cle] = vus[signature]
        else:
            vus[signature] = cle
            a_traduire[cle] = e
    return a_traduire, reprises, jumeaux


def sources(dossier):
    src = {}
    for f in sorted(glob.glob(os.path.join(dossier, "src2", "nv_*.json"))):
        src.update(lire(f))
    return src


def controler(code, dossier):
    src, defauts, trad = sources(dossier), [], {}
    for f in sorted(glob.glob(os.path.join(dossier, "src2", "nv_*.json"))):
        cible = os.path.join(dossier, "out2", code, os.path.basename(f))
        if not os.path.exists(cible):
            defauts.append(f"fichier manquant : {os.path.basename(f)}")
            continue
        try:
            trad.update(lire(cible))
        except ValueError as exc:
            defauts.append(f"{os.path.basename(f)} : JSON invalide ({exc})")
    for cle, s in src.items():
        t = trad.get(cle)
        if not isinstance(t, str) or not t.strip():
            defauts.append(f"manquante ou vide : {cle}")
            continue
        if variables(t) not in (variables(s["fr"]), variables(s["en"] or s["fr"])):
            defauts.append(f"variables : {cle} attendu {variables(s['fr'])} trouvé {variables(t)}")
        if balises(t) not in (balises(s["fr"]), balises(s["en"] or s["fr"])):
            defauts.append(f"balises : {cle} attendu {balises(s['fr'])} trouvé {balises(t)}")
        # un texte identique en français et en anglais (sigle, nom propre) peut le rester
        if (t.strip() == s["fr"].strip() and s["fr"].strip() != (s["en"] or "").strip()
                and len(LETTRE.findall(VAR.sub("", s["fr"]))) >= 14 and " " in s["fr"].strip()):
            defauts.append(f"restée en français : {cle}")
        if t.count("\n") != s["fr"].count("\n"):
            defauts.append(f"sauts de ligne : {cle} attendu {s['fr'].count(chr(10))} trouvé {t.count(chr(10))}")
        if " (" in s["fr"] and cle.startswith("dronecat.") and "(" not in t:
            defauts.append(f"parenthèse : {cle} doit garder la liste de modèles entre parenthèses")
        if re.search(r"\\u[0-9a-fA-F]{4}|&#\d+;", t) and not re.search(r"&#\d+;", s["fr"]):
            defauts.append(f"caractère codé au lieu d'être écrit tel quel : {cle}")
    for cle in trad:
        if cle not in src:
            defauts.append(f"en trop : {cle}")
    return defauts, {k: trad[k] for k in src if isinstance(trad.get(k), str)}


# Mots du métier : leur traduction déjà employée sur le site, pour que le traducteur
# garde les mêmes (« devis » et pas « citation », « pilote » et pas « passager »).
LEXIQUE = ["Pilot", "Pilots", "Drone pilot", "Client", "Clients", "Quote", "Quotes", "My quotes",
           "Your quote", "Quotes received", "Quotes sent", "Request a quote", "Send the quote",
           "Quote accepted", "Withdraw my quote", "On quote",
           "Booking", "Bookings", "Mission", "Missions", "Message", "Messages", "Dispute", "Deliverables",
           "Payment", "Payments", "Deposit", "Refund", "Withdraw", "Profile", "Settings", "Dashboard",
           "Review", "Reviews", "Certificates", "Insurance", "Commission", "Package", "Packages",
           "Portfolio", "Feed", "Jobs", "Tenders", "Schools", "Companies", "Sign up", "Log in", "Log out",
           "Cancel", "Save", "Send", "Delete", "Publish", "Compare", "Verified", "Country", "City",
           "Price", "Contract", "Invoice", "Payout", "Payouts", "Escrow", "Fleet", "Equipment"]


def lexique(i18n, code):
    vus = {}
    for e in i18n._T.values():
        en, t = (e.get("en") or "").strip(), (e.get(code) or "").strip()
        cle = en.rstrip(".:!?").strip()
        if cle in LEXIQUE and t and t != en and cle not in vus:
            vus[cle] = t
    return {k: vus[k] for k in LEXIQUE if k in vus}


def manquants(dossier, codes):
    i18n = table_du_site()
    table = lire(os.path.join(RACINE, "translations", "_interface.json"))
    codes = codes or [c for c in i18n.SUPPORTED if c not in ("fr", "en")]
    groupes = {}
    for code in codes:
        cles = tuple(k for k, e in table.items() if e.get("fr") and not (e.get(code) or "").strip())
        if cles:
            groupes.setdefault(cles, []).append(code)
    os.makedirs(os.path.join(dossier, "lexique"), exist_ok=True)
    for n, (cles, langues) in enumerate(sorted(groupes.items(), key=lambda g: (-len(g[0]), g[1])), 1):
        g = os.path.join(dossier, f"g{n}")
        os.makedirs(os.path.join(g, "src2"), exist_ok=True)
        for vieux in glob.glob(os.path.join(g, "src2", "nv_*.json")):
            os.remove(vieux)
        toutes = {k: {"fr": table[k]["fr"], "en": table[k].get("en") or ""} for k in cles}
        vus, uniques, jumeaux = {}, {}, {}
        for k, e in toutes.items():
            sig = (e["fr"].strip(), e["en"].strip())
            if sig in vus:
                jumeaux[k] = vus[sig]
            else:
                vus[sig] = k
                uniques[k] = e
        noms = list(uniques)
        paquets = max(1, -(-len(noms) // TAILLE))
        taille = -(-len(noms) // paquets)
        for i in range(0, len(noms), taille):
            ecrire(os.path.join(g, "src2", f"nv_{i // taille + 1:02d}.json"), {k: uniques[k] for k in noms[i:i + taille]})
        ecrire(os.path.join(g, "src2", "_toutes.json"), toutes)
        ecrire(os.path.join(g, "src2", "_reprises.json"), {})
        ecrire(os.path.join(g, "src2", "_jumeaux.json"), jumeaux)
        with open(os.path.join(g, "langues.txt"), "w", encoding="utf-8") as f:
            f.write(" ".join(langues) + "\n")
        for code in langues:
            ecrire(os.path.join(dossier, "lexique", f"{code}.json"), lexique(i18n, code))
        print(f"g{n} : {len(noms)} textes à traduire ({len(jumeaux)} jumeaux) en {paquets} paquet(s) "
              f"pour {len(langues)} langue(s) : {' '.join(langues)}")


def main():
    a = sys.argv[1:]
    if len(a) < 3 or "--dossier" not in a:
        print(__doc__)
        sys.exit(1)
    dossier = a[a.index("--dossier") + 1]
    reste = [x for i, x in enumerate(a) if i not in (a.index("--dossier"), a.index("--dossier") + 1)]
    action = reste[0]
    if action == "source":
        toutes = staging()
        cles, reprises, jumeaux = repartir(toutes)
        os.makedirs(os.path.join(dossier, "src2"), exist_ok=True)
        for vieux in glob.glob(os.path.join(dossier, "src2", "nv_*.json")):
            os.remove(vieux)
        noms = list(cles)
        paquets = max(1, -(-len(noms) // TAILLE))
        taille = -(-len(noms) // paquets)  # paquets de taille égale, jamais un reste de 3 clés
        for i in range(0, len(noms), taille):
            ecrire(os.path.join(dossier, "src2", f"nv_{i // taille + 1:02d}.json"), {k: cles[k] for k in noms[i:i + taille]})
        ecrire(os.path.join(dossier, "src2", "_reprises.json"), reprises)
        ecrire(os.path.join(dossier, "src2", "_jumeaux.json"), jumeaux)
        ecrire(os.path.join(dossier, "src2", "_toutes.json"), toutes)
        print(f"{len(toutes)} clés : {len(noms)} à traduire en {paquets} paquet(s) dans {dossier}/src2, "
              f"{len(reprises)} reprises d'un texte déjà traduit, {len(jumeaux)} jumelles")
    elif action == "reference":
        code = reste[1]
        i18n = table_du_site()
        nouvelles = staging()
        ref = {}
        for cle, e in i18n._T.items():
            if cle not in nouvelles and e.get(code) and e.get("fr"):
                ref[cle] = {"fr": e["fr"], code: e[code]}
        if not ref:  # langue pas encore branchée : ses fichiers de travail
            src = {}
            for f in sorted(glob.glob(os.path.join(dossier, "src", "ui_*.json"))):
                src.update(lire(f))
            for f in sorted(glob.glob(os.path.join(dossier, "out", code, "ui_*.json"))):
                for cle, t in lire(f).items():
                    if cle in src:
                        ref[cle] = {"fr": src[cle]["fr"], code: t}
        os.makedirs(os.path.join(dossier, "ref"), exist_ok=True)
        ecrire(os.path.join(dossier, "ref", f"{code}.json"), ref)
        # les libellés courts : le vocabulaire du site, assez petit pour être lu en entier
        courts = {}
        for e in ref.values():
            fr = e["fr"].strip()
            if 2 < len(fr) <= 30 and "{" not in fr and "<" not in fr and fr not in courts:
                courts[fr] = e[code]
        ecrire(os.path.join(dossier, "ref", f"{code}_courts.json"), courts)
        print(f"{code} : {len(ref)} textes de référence dans {dossier}/ref/{code}.json, "
              f"{len(courts)} libellés courts dans {dossier}/ref/{code}_courts.json")
    elif action == "manquants":
        manquants(dossier, reste[1:])
    elif action == "verifier":
        code = reste[1]
        defauts, trad = controler(code, dossier)
        print(f"{code} : {len(trad)} / {len(sources(dossier))} textes ; {len(defauts)} défaut(s)")
        for d in defauts[:80]:
            print("  -", d)
        sys.exit(1 if defauts else 0)
    elif action == "fusionner":
        src = sources(dossier)
        toutes = lire(os.path.join(dossier, "src2", "_toutes.json"))
        reprises = lire(os.path.join(dossier, "src2", "_reprises.json"))
        jumeaux = lire(os.path.join(dossier, "src2", "_jumeaux.json"))
        i18n = table_du_site()
        cible = os.path.join(RACINE, "translations", "_interface.json")
        table = lire(cible) if os.path.exists(cible) else {}
        for cle, s in toutes.items():
            table.setdefault(cle, {})
            table[cle]["fr"] = s["fr"]
            if s["en"]:
                table[cle]["en"] = s["en"]
        codes = reste[1:] or sorted(os.path.basename(p) for p in glob.glob(os.path.join(dossier, "out2", "*")) if os.path.isdir(p))
        pris, refuses = [], []
        for code in codes:
            defauts, trad = controler(code, dossier)
            sans_reprise = [c for c, existante in reprises.items() if not i18n._T.get(existante, {}).get(code)]
            if defauts or sans_reprise:
                refuses.append(f"{code} ({len(defauts)} défauts, {len(sans_reprise)} reprises introuvables)")
                continue
            for cle, t in trad.items():
                table[cle][code] = t
            for cle, existante in reprises.items():
                table[cle][code] = i18n._T[existante][code]
            for cle, jumelle in jumeaux.items():
                table[cle][code] = trad[jumelle]
            pris.append(code)
        ecrire(cible, table)
        print(f"{len(toutes)} clés ({len(src)} traduites, {len(reprises)} reprises, {len(jumeaux)} jumelles) ; "
              f"langues fusionnées ({len(pris)}) : {' '.join(pris)}")
        if refuses:
            print("refusées :", ", ".join(refuses))
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
