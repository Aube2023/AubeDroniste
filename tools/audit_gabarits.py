#!/usr/bin/env python3
"""audit_gabarits.py : textes écrits EN DUR dans les gabarits (templates/*.html),
donc affichés en français dans toutes les langues.

Mode d'emploi (depuis la racine du projet) :
    .venv/bin/python tools/audit_gabarits.py            nombre de textes en dur par gabarit
    .venv/bin/python tools/audit_gabarits.py mission_detail.html    les textes d'un gabarit
    .venv/bin/python tools/audit_gabarits.py --json f.json          tout, par gabarit

Un texte en dur = un morceau de texte visible (entre balises, ou dans placeholder,
title, aria-label, alt) qui ne sort pas d'une expression {{ ... }}. Les gabarits de
l'administration (admin_*.html) sont comptés à part : seul Nicolas les voit.
"""
import json
import os
import re
import sys

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GAB = os.path.join(RACINE, "templates")
MOT = re.compile(r"[A-Za-zÀ-ÿ]{3,}")
BRUIT = re.compile(r"^(AubePilot|Stripe|PDF|PNG|JPG|QR|URL|GPS|RTK|PPK|EASA|FAA|DGAC|ADS-B|OK|km|EUR|CAD|USD|LinkedIn|Facebook|Instagram|AubeMail|L'Aube Étoilée|Google|Android|iPhone|iOS|App Store|Play|MapLibre|OpenStreetMap|OpenFreeMap|YouTube|WhatsApp|AubeDrive|AubePhotos|AubeCaptcha)$", re.I)


def textes_en_dur(src):
    src = re.sub(r"(?s)\{#.*?#\}", " ", src)
    src = re.sub(r"(?is)<(script|style|svg)\b.*?</\1>", " ", src)
    src = re.sub(r"(?s)<!--.*?-->", " ", src)
    trouves = []
    for attr in re.findall(r"(?:placeholder|title|aria-label|alt)=\"([^\"]*)\"", src):
        trouves.append(attr)
    corps = re.sub(r"(?s)<[^<>]*?>", "\x00", re.sub(r"(?s)\{%.*?%\}", "\x00", src))
    trouves += corps.split("\x00")
    out = []
    for t in trouves:
        t = re.sub(r"(?s)\{\{.*?\}\}", " ", t)
        t = " ".join(t.split())
        mots = [m for m in MOT.findall(t) if not BRUIT.match(m)]
        if len(mots) >= 1 and not BRUIT.match(t) and len("".join(mots)) >= 4:
            out.append(t)
    return out


def main():
    args = sys.argv[1:]
    tout = {}
    for dossier, _, fichiers in os.walk(GAB):
        for f in sorted(fichiers):
            if f.endswith(".html"):
                chemin = os.path.join(dossier, f)
                tout[os.path.relpath(chemin, GAB)] = textes_en_dur(open(chemin, encoding="utf-8").read())
    if args[:1] == ["--json"]:
        json.dump(tout, open(args[1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("écrit :", args[1])
        return
    if args:
        for nom in args:
            for t in tout.get(nom, []):
                print(" -", t[:200])
        return
    pub = {k: v for k, v in tout.items() if v and not os.path.basename(k).startswith("admin")}
    adm = {k: v for k, v in tout.items() if v and os.path.basename(k).startswith("admin")}
    print(f"gabarits publics avec du texte en dur : {len(pub)} ; textes : {sum(len(v) for v in pub.values())}")
    for k, v in sorted(pub.items(), key=lambda kv: -len(kv[1])):
        print(f"{len(v):>5} {k}")
    print(f"administration (hors périmètre) : {len(adm)} gabarits, {sum(len(v) for v in adm.values())} textes")


if __name__ == "__main__":
    main()
