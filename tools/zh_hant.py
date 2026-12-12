#!/usr/bin/env python3
"""zh_hant.py : fabriquer le chinois traditionnel (zh-hant) depuis le chinois simplifié (zh).

Pour Hong Kong, Taïwan et Macao. La conversion est faite par OpenCC (bibliothèque
libre, conversion caractère ET vocabulaire) avec la table « s2twp » : simplifié vers
traditionnel avec les mots de Taïwan (软件 -> 軟體, 视频 -> 影片, 网络 -> 網路).

À relancer chaque fois que translations/zh.json ou les textes « zh » de
translations/_interface.json changent, sinon le traditionnel prend du retard.

Mode d'emploi (depuis la racine du projet) :
    .venv/bin/pip install opencc        # une fois, sur le Mac seulement (pas en prod) ;
                                        # si pip pend dans iCloud : python3 -m venv /tmp/cc && /tmp/cc/bin/pip install opencc
                                        # puis lancer ce script avec /tmp/cc/bin/python
    .venv/bin/python tools/zh_hant.py   # écrit translations/zh-hant.json et complète tous les translations/_*.json

Le serveur n'a pas besoin d'OpenCC : il lit les fichiers déjà convertis.
"""
import json
import os
import re

import opencc

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TR = os.path.join(RACINE, "translations")
CODE = "zh-hant"
_conv = opencc.OpenCC("s2twp")
# Ne pas toucher aux {variables} ni aux balises : OpenCC ne change que le chinois,
# mais on protège quand même ce qui n'est pas du texte.
_PROTEGE = re.compile(r"(\{[^{}]*\}|<[^<>]*>|https?://\S+)")


def convertir(texte):
    if not isinstance(texte, str):
        return texte
    morceaux = _PROTEGE.split(texte)
    return "".join(m if _PROTEGE.fullmatch(m) else _conv.convert(m) for m in morceaux)


def profond(valeur):
    if isinstance(valeur, dict):
        return {k: profond(v) for k, v in valeur.items()}
    if isinstance(valeur, list):
        return [profond(v) for v in valeur]
    return convertir(valeur)


def main():
    with open(os.path.join(TR, "zh.json"), encoding="utf-8") as f:
        zh = json.load(f)
    hant = {sec: (profond(v) if sec != "countries" else {k: convertir(n) for k, n in v.items()})
            for sec, v in zh.items()}
    with open(os.path.join(TR, f"{CODE}.json"), "w", encoding="utf-8") as f:
        json.dump(hant, f, ensure_ascii=False, indent=1)
        f.write("\n")

    # Tous les fichiers partagés translations/_*.json : chaque entrée qui a un « zh »
    # reçoit son « zh-hant » (on le refait à chaque passage, pour suivre le simplifié).
    total = []
    for nom in sorted(os.listdir(TR)):
        if not (nom.startswith("_") and nom.endswith(".json")):
            continue
        chemin = os.path.join(TR, nom)
        with open(chemin, encoding="utf-8") as f:
            brut = f.read()
        donnees = json.loads(brut)
        # Garder l'indentation du fichier (1 ou 2 espaces selon les fichiers) : diff propre.
        ligne2 = brut.split("\n", 2)[1] if brut.count("\n") > 1 else ""
        retrait = (len(ligne2) - len(ligne2.lstrip(" "))) or 1
        n = [0]

        def completer(noeud):
            if isinstance(noeud, dict):
                if isinstance(noeud.get("zh"), str) and noeud["zh"].strip():
                    noeud[CODE] = convertir(noeud["zh"])
                    n[0] += 1
                for v in list(noeud.values()):
                    completer(v)
            elif isinstance(noeud, list):
                for v in noeud:
                    completer(v)

        completer(donnees)
        if n[0]:
            with open(chemin, "w", encoding="utf-8") as f:
                json.dump(donnees, f, ensure_ascii=False, indent=retrait)
                f.write("\n")
            total.append(f"{nom} {n[0]}")
    print(f"{CODE}.json : {sum(len(v) for v in hant.values() if isinstance(v, (dict, list)))} textes ; "
          + ", ".join(total))

if __name__ == "__main__":
    main()
