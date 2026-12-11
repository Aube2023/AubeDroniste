#!/usr/bin/env python3
"""audit_langues.py : état de chaque langue d'AubePilot, clé par clé.

Mode d'emploi (depuis la racine du projet) :
    .venv/bin/python tools/audit_langues.py              tableau par langue
    .venv/bin/python tools/audit_langues.py cs           détail d'une langue (clés en cause)
    .venv/bin/python tools/audit_langues.py --json f.json   tout le détail dans un fichier

Ce qui est contrôlé, pour chaque langue de i18n.SUPPORTED, contre le français :
    manquantes   clé de i18n._T sans texte dans la langue (le site retombe sur le français)
    variables    les {variables} ne sont pas les mêmes que dans le texte français
    balises      les balises HTML ne sont pas les mêmes que dans le texte français
    = français   texte identique au français (souvent un oubli ; les noms propres sont ignorés)
    = anglais    texte identique à l'anglais, pour une langue qui n'est pas l'anglais
    seo, pays, mois   sections du fichier translations/<code>.json
"""
import json
import os
import re
import sys

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
os.chdir(RACINE)
import config  # noqa: E402
import i18n  # noqa: E402

VAR = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)[^{}]*\}")
BALISE = re.compile(r"</?([a-zA-Z][a-zA-Z0-9]*)\b[^>]*>")
LETTRE = re.compile(r"[^\W\d_]", re.UNICODE)


def variables(txt):
    return sorted(set(VAR.findall(txt or "")))


def balises(txt):
    return sorted(m.group(0).split()[0].strip("<>/").lower() for m in BALISE.finditer(txt or ""))


def mots(txt):
    """Vrai si le texte porte assez de lettres pour qu'une identité soit suspecte."""
    sans_var = BALISE.sub("", VAR.sub("", txt or ""))
    return len(LETTRE.findall(sans_var)) >= 12 and " " in sans_var.strip()


def audit(code):
    r = {"manquantes": [], "variables": [], "balises": [], "= français": [], "= anglais": []}
    for cle, entree in i18n._T.items():
        fr = entree.get("fr") or ""
        if not fr:
            continue
        txt = entree.get(code)
        if not txt:
            r["manquantes"].append(cle)
            continue
        if variables(txt) != variables(fr):
            r["variables"].append(cle)
        if balises(txt) != balises(fr):
            r["balises"].append(cle)
        if code != "fr" and txt.strip() == fr.strip() and mots(fr):
            r["= français"].append(cle)
        en = entree.get("en") or ""
        if code not in ("fr", "en") and en and txt.strip() == en.strip() and mots(en) and en.strip() != fr.strip():
            r["= anglais"].append(cle)
    if code in i18n.EXTRA_LANGS:
        d = i18n.load_extra(code)
        ref = i18n.load_extra("de")
        r["seo manquant"] = sorted(set(ref.get("seo") or {}) - set(d.get("seo") or {}))
        r["pays manquants"] = [p for p in config.COUNTRIES if not (d.get("countries") or {}).get(p)]
        r["mois"] = [] if len(d.get("months") or ()) == 12 else ["months"]
        r["ui inconnues"] = sorted(k for k in (d.get("ui") or {}) if k not in i18n._T)
    else:
        r["pays manquants"] = [] if code == "fr" else [p for p in config.COUNTRIES if not i18n._COUNTRY_NAMES.get(code, {}).get(p)]
        r["mois"] = [] if code in i18n.MONTHS else ["months"]
    return r


def main():
    args = sys.argv[1:]
    tout = {c: audit(c) for c in i18n.SUPPORTED}
    if args[:1] == ["--json"]:
        json.dump(tout, open(args[1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("écrit :", args[1])
        return
    if args:
        for c in args:
            print("==", c, i18n.lang_name(c))
            for nom, cles in tout[c].items():
                if cles:
                    print(f"  {nom} ({len(cles)}) :", ", ".join(cles[:400]))
        return
    total = sum(1 for e in i18n._T.values() if e.get("fr"))
    colonnes = ["manquantes", "variables", "balises", "= français", "= anglais", "seo manquant", "pays manquants", "mois", "ui inconnues"]
    print(f"{total} textes par langue ; {len(i18n.SUPPORTED)} langues")
    print("code " + " ".join(f"{c[:11]:>11}" for c in colonnes))
    for c in i18n.SUPPORTED:
        r = tout[c]
        print(f"{c:<4} " + " ".join(f"{len(r.get(k, [])):>11}" for k in colonnes))


if __name__ == "__main__":
    main()
