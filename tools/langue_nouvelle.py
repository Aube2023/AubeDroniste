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
    .venv/bin/python tools/langue_nouvelle.py preparer <code> [<code> ...] --dossier <travail> [--cldr <dossier>]
        fabrique les sources depuis le site (src/ui_NN.json = {clé: {fr, en}}, src/seo.json,
        src/pays.json), le travail du traducteur (agent/NN.json : chaque texte UNE seule fois,
        {"id": "anglais"} ou {"id": ["anglais", "français"]} pour les textes courts, plus
        ambigus) et, sans traduction, les pays et les mois de chaque langue tirés du CLDR
        (out/<code>/pays.json, mois.json). --cldr = dossier « main » du paquet npm
        cldr-localenames-full (noms des territoires) ; les mois viennent de Babel.
    .venv/bin/python tools/langue_nouvelle.py relire <code> --dossier <travail> [01 02 ...]
        contrôle du traducteur sur ses fichiers agent/<code>/NN.json (numéros, {variables},
        balises, textes vides ou restés en anglais), avant de rentrer.
    .venv/bin/python tools/langue_nouvelle.py rentrer <code> --dossier <travail>
        remet les traductions du traducteur (agent/<code>/NN.json, {"id": "texte"}) sous
        leurs clés : out/<code>/ui_NN.json et out/<code>/seo.json. Puis verifier.
À l'assemblage, les textes de translations/_interface.json y sont rangés (comme pour les
autres langues), le reste va dans translations/<code>.json.
Reste à faire à la main après l'assemblage : ajouter le code à SUPPORTED, EXTRA_LANGS,
LANGUAGE_META et LOCALES dans i18n.py (et à reference.PDF_LANGS si
tools/audit_polices_pdf.py l'accepte), puis lancer les essais.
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


def ecrire(chemin, contenu):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(contenu, f, ensure_ascii=False, indent=1)
        f.write("\n")


def site():
    sys.path.insert(0, RACINE)
    import config
    import i18n
    import seo
    return config, i18n, seo


TAILLE_SOURCE = 300      # clés par src/ui_NN.json
TAILLE_AGENT = 400       # textes par agent/NN.json
COURT = 60               # en deçà, le français accompagne l'anglais (libellés ambigus)
# Codes du site -> locale CLDR quand ils diffèrent ; HK et MO gardent la forme courte.
CLDR_DE = {"zh": "zh", "zh-hant": "zh-Hant", "tl": "fil", "sr": "sr-Latn", "nb": "nb"}
FORME_COURTE = {"HK", "MO"}


def pays_cldr(code, cldr, config):
    """{nom français: nom dans la langue} pour tout config.COUNTRIES, d'après le CLDR."""
    with open(os.path.join(RACINE, "geodata", "country_iso2.json"), encoding="utf-8") as f:
        iso_de = {nom: iso for iso, nom in json.load(f).items()}
    loc = CLDR_DE.get(code, code)
    with open(os.path.join(cldr, loc, "territories.json"), encoding="utf-8") as f:
        t = json.load(f)["main"][loc]["localeDisplayNames"]["territories"]
    noms = {}
    for nom in config.COUNTRIES:
        iso = iso_de[nom]
        noms[nom] = t.get(f"{iso}-alt-short") if iso in FORME_COURTE and f"{iso}-alt-short" in t else t[iso]
    return noms


def mois_cldr(code):
    from babel import Locale   # forme « format » : celle d'une date (« 12 mars 2026 »)
    m = Locale.parse(CLDR_DE.get(code, code).replace("-", "_")).months["format"]["wide"]
    return [m[i] for i in range(1, 13)]


def preparer(dossier, codes, cldr):
    config, i18n, seo = site()
    src = os.path.join(dossier, "src")
    cles = [k for k, e in i18n._T.items() if (e.get("fr") or "").strip()]
    for n in range(0, len(cles), TAILLE_SOURCE):
        ecrire(os.path.join(src, f"ui_{n // TAILLE_SOURCE + 1:02d}.json"),
               {k: {"fr": i18n._T[k]["fr"], "en": i18n._T[k].get("en") or i18n._T[k]["fr"]}
                for k in cles[n:n + TAILLE_SOURCE]})
    seo_src = {k: {"fr": e["fr"], "en": e.get("en") or e["fr"]} for k, e in seo._S.items() if e.get("fr")}
    ecrire(os.path.join(src, "seo.json"), seo_src)
    ecrire(os.path.join(src, "pays.json"), {nom: {} for nom in config.COUNTRIES})
    # Travail du traducteur : chaque (français, anglais) une seule fois, sous un numéro.
    ids, carte = {}, {}
    entrees = [("ui", k, i18n._T[k]["fr"], i18n._T[k].get("en") or i18n._T[k]["fr"]) for k in cles]
    entrees += [("seo", k, e["fr"], e["en"]) for k, e in seo_src.items()]
    for sorte, k, fr, en in entrees:
        sig = (fr.strip(), en.strip())
        carte[f"{sorte}:{k}"] = ids.setdefault(sig, str(len(ids) + 1))
    textes = [(i, en if len(en) > COURT else [en, fr]) for (fr, en), i in ids.items()]
    for n in range(0, len(textes), TAILLE_AGENT):
        ecrire(os.path.join(dossier, "agent", f"{n // TAILLE_AGENT + 1:02d}.json"), dict(textes[n:n + TAILLE_AGENT]))
    ecrire(os.path.join(dossier, "agent", "carte.json"), carte)
    for code in codes:
        ecrire(os.path.join(dossier, "out", code, "pays.json"), pays_cldr(code, cldr, config))
        ecrire(os.path.join(dossier, "out", code, "mois.json"), mois_cldr(code))
    print(f"{len(cles)} clés d'interface + {len(seo_src)} seo = {len(ids)} textes à traduire, "
          f"{len(glob.glob(os.path.join(dossier, 'agent', '[0-9]*.json')))} fichiers agent/NN.json ; "
          f"pays et mois écrits pour : {' '.join(codes)}")


def rentrer(dossier, code):
    carte = lire(os.path.join(dossier, "agent", "carte.json"))
    trad = {}
    for f in sorted(glob.glob(os.path.join(dossier, "agent", code, "[0-9]*.json"))):
        trad.update(lire(f))
    src = os.path.join(dossier, "src")
    for f in sorted(glob.glob(os.path.join(src, "ui_*.json"))):
        ecrire(os.path.join(dossier, "out", code, os.path.basename(f)),
               {k: trad[carte[f"ui:{k}"]] for k in lire(f) if carte.get(f"ui:{k}") in trad})
    ecrire(os.path.join(dossier, "out", code, "seo.json"),
           {k: trad[carte[f"seo:{k}"]] for k in lire(os.path.join(src, "seo.json")) if carte.get(f"seo:{k}") in trad})
    print(f"{code} : {len(trad)} / {len(set(carte.values()))} textes rentrés")


def relire(dossier, code, numeros):
    """Contrôle du traducteur, fichier par fichier : numéros manquants ou en trop,
    {variables}, balises, textes vides ou restés en anglais. Rend le nombre de défauts."""
    defauts = 0
    for f in sorted(glob.glob(os.path.join(dossier, "agent", "[0-9]*.json"))):
        nn = os.path.basename(f)[:2]
        if numeros and nn not in numeros:
            continue
        source, cible = lire(f), os.path.join(dossier, "agent", code, os.path.basename(f))
        if not os.path.exists(cible):
            print(f"{nn} : fichier {cible} absent"); defauts += 1; continue
        try:
            trad = lire(cible)
        except ValueError as exc:
            print(f"{nn} : JSON invalide ({exc})"); defauts += 1; continue
        pb = [f"{i} manquant" for i in source if not isinstance(trad.get(i), str) or not trad[i].strip()]
        pb += [f"{i} en trop" for i in trad if i not in source]
        for i, v in source.items():
            en, fr = (v, v) if isinstance(v, str) else v
            t = trad.get(i)
            if not isinstance(t, str) or not t.strip():
                continue
            if "{in_place}" in t:
                pb.append(f"{i} : {{in_place}} est réservé au français (« à Montréal ») ; écris {{place}} comme l'anglais")
            elif variables(t) not in (variables(en), variables(fr)):
                pb.append(f"{i} variables : attendu {variables(en)} trouvé {variables(t)}")
            if balises(t) not in (balises(en), balises(fr)):
                pb.append(f"{i} balises : attendu {balises(en)} trouvé {balises(t)}")
            if t.strip() == en.strip() and len(LETTRE.findall(VAR.sub("", en))) >= 14 and " " in en.strip():
                pb.append(f"{i} resté en anglais")
        carte = lire(os.path.join(dossier, "agent", "carte.json"))
        for cle, maxi in (("seo:home.title", 60), ("seo:home.description", 160)):
            t = trad.get(carte.get(cle))
            if isinstance(t, str) and len(t) > maxi:
                pb.append(f"{carte[cle]} trop long pour un moteur de recherche ({len(t)} > {maxi} caractères)")
        print(f"{nn} : {len(trad)} / {len(source)} textes ; {len(pb)} défaut(s)")
        for d in pb[:40]:
            print("   -", d)
        defauts += len(pb)
    return defauts


def main():
    if len(sys.argv) >= 5 and sys.argv[1] == "relire" and sys.argv[3] == "--dossier":
        sys.exit(1 if relire(sys.argv[4], sys.argv[2], sys.argv[5:]) else 0)
    if len(sys.argv) >= 4 and sys.argv[1] == "preparer" and "--dossier" in sys.argv:
        args = sys.argv[2:]
        dossier = args[args.index("--dossier") + 1]
        cldr = args[args.index("--cldr") + 1] if "--cldr" in args else os.path.join(
            os.path.dirname(dossier.rstrip("/")), "cldr", "package", "main")
        codes = [a for i, a in enumerate(args) if not a.startswith("--") and args[i - 1] not in ("--dossier", "--cldr")]
        preparer(dossier, codes, cldr)
        return
    if len(sys.argv) == 5 and sys.argv[1] == "rentrer" and sys.argv[3] == "--dossier":
        rentrer(sys.argv[4], sys.argv[2])
        return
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
        # Les textes de _interface.json y restent, comme pour les autres langues.
        interface = os.path.join(RACINE, "translations", "_interface.json")
        table = lire(interface)
        for cle in [k for k in contenu["ui"] if k in table]:
            table[cle][code] = contenu["ui"].pop(cle)
        ecrire(interface, table)
        cible = os.path.join(RACINE, "translations", f"{code}.json")
        ecrire(cible, contenu)
        print("écrit :", cible, "et", interface)
    sys.exit(1 if defauts else 0)


if __name__ == "__main__":
    main()
