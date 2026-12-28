"""Vraies photos de modèles de drones, sous licence libre (Wikimedia Commons).

Sert à montrer la photo du modèle (DJI Matrice 4T, Mini 4 Pro…) sur la fiche d'un
pilote qui n'a pas photographié son appareil. Seulement des fichiers CC0, domaine
public, CC BY ou CC BY-SA (jamais NC ni ND), avec l'auteur et la licence affichés
sur la carte (voir drone_photos.py). Les photos des fabricants ne sont pas libres :
ne jamais les reprendre.

Mode d'emploi :
  1. Chercher des candidats (planche numérotée + JSON dans <dossier>) :
       .venv/bin/python -I tools/drones_photos_commons.py chercher "Category:DJI Mini 4 Pro" <dossier>
       .venv/bin/python -I tools/drones_photos_commons.py chercher "Mavic 3 Thermal" <dossier>
  2. Importer celle qu'on a choisie (recadrée en 16:10, 960x600 WEBP) :
       .venv/bin/python -I tools/drones_photos_commons.py importer mini-4-pro "File:2024 Dron DJI Mini 4 Pro (13).jpg" --garde 0.62
     Options : --cx/--cy (centre du recadrage, 0 à 1), --garde (part de la largeur
     gardée, < 1 = zoom), --entier (photo de studio sur fond uni : posée entière).
  3. Coller la ligne imprimée dans PHOTOS de drone_photos.py et ajouter le motif
     du modèle dans MOTIFS. tests/test_drone_illustration.py vérifie le tout.
"""
import io
import json
import os
import re
import subprocess
import sys
import urllib.parse

from PIL import Image, ImageDraw

UA = "AubePilot-catalogue/1.0 (https://pilot.aubeetoilee.com)"
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SORTIE = os.path.join(RACINE, "static", "img", "drones", "modeles")
LIBRE = re.compile(r"CC BY|CC0|Public domain", re.I)
PAS_LIBRE = re.compile(r"\bNC\b|\bND\b|-NC|-ND")


def _curl(url: str) -> bytes:
    return subprocess.run(["curl", "-s", "-L", "-A", UA, url], capture_output=True, check=True).stdout


def _api(**params) -> dict:
    params.setdefault("action", "query")
    params["format"] = "json"
    return json.loads(_curl("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params)))


def _info(page: dict) -> dict:
    ii = (page.get("imageinfo") or [{}])[0]
    em = ii.get("extmetadata", {})
    auteur = re.sub(r"\s+", " ", re.sub("<[^>]+>", "", em.get("Artist", {}).get("value") or "")).strip()
    return {"titre": page["title"], "page": ii.get("descriptionurl"), "thumb": ii.get("thumburl") or ii.get("url"),
            "w": ii.get("width"), "h": ii.get("height"), "licence": em.get("LicenseShortName", {}).get("value") or "",
            "licence_url": em.get("LicenseUrl", {}).get("value") or "", "auteur": auteur}


def chercher(requete: str, dossier: str) -> None:
    props = {"prop": "imageinfo", "iiprop": "url|extmetadata|size", "iiurlwidth": 360}
    if requete.startswith("Category:"):
        d = _api(generator="categorymembers", gcmtitle=requete, gcmtype="file", gcmlimit=50, **props)
    else:
        d = _api(generator="search", gsrsearch=requete + " filetype:bitmap", gsrnamespace=6, gsrlimit=30, **props)
    pages = sorted((d.get("query", {}).get("pages") or {}).values(), key=lambda p: (p.get("index", 0), p["title"]))
    fs = [f for f in map(_info, pages) if LIBRE.search(f["licence"]) and not PAS_LIBRE.search(f["licence"])]
    os.makedirs(dossier, exist_ok=True)
    nom = re.sub(r"\W+", "_", requete)
    json.dump(fs, open(os.path.join(dossier, nom + ".json"), "w"), ensure_ascii=False, indent=1)
    W, H, cols = 240, 170, 6
    planche = Image.new("RGB", (W * cols, (H + 30) * max(1, -(-len(fs) // cols))), "white")
    dessin = ImageDraw.Draw(planche)
    for i, f in enumerate(fs):
        try:
            im = Image.open(io.BytesIO(_curl(f["thumb"]))).convert("RGB")
            im.thumbnail((W, H))
            x, y = (i % cols) * W, (i // cols) * (H + 30)
            planche.paste(im, (x, y))
            dessin.text((x + 3, y + H + 2), f"{i} {f['w']}x{f['h']} {f['licence'][:12]}", fill="black")
            dessin.text((x + 3, y + H + 14), f["titre"][5:42], fill="gray")
        except Exception as e:  # une vignette illisible ne bloque pas la planche
            print("vignette illisible :", f["titre"], e)
    chemin = os.path.join(dossier, nom + ".jpg")
    planche.save(chemin, quality=85)
    print(f"{len(fs)} photo(s) libre(s) -> {chemin}")
    for i, f in enumerate(fs):
        print(i, f["titre"], "|", f["licence"], "|", f["auteur"][:40])


def recadrer(im: Image.Image, cx=0.5, cy=0.5, garde=1.0, entier=False) -> Image.Image:
    W, H = im.size
    if entier:
        fond = im.getpixel((4, 4))
        h = int(W / 1.6) if W / H > 1.6 else H
        w = int(h * 1.6)
        toile = Image.new("RGB", (w, h), fond)
        toile.paste(im, ((w - W) // 2, (h - H) // 2))
        return toile.resize((960, 600), Image.Resampling.LANCZOS)
    w = min(W, H * 1.6) * garde
    h = w / 1.6
    x0 = min(max(cx * W - w / 2, 0), W - w)
    y0 = min(max(cy * H - h / 2, 0), H - h)
    return im.crop((int(x0), int(y0), int(x0 + w), int(y0 + h))).resize((960, 600), Image.Resampling.LANCZOS)


def importer(slug: str, titre: str, **reglage) -> dict:
    d = _api(titles=titre, prop="imageinfo", iiprop="url|extmetadata|size", iiurlwidth=1920)
    f = _info(list(d["query"]["pages"].values())[0])
    if not LIBRE.search(f["licence"]) or PAS_LIBRE.search(f["licence"]):
        sys.exit(f"Licence non libre ({f['licence']}) : refusé.")
    im = recadrer(Image.open(io.BytesIO(_curl(f["thumb"]))).convert("RGB"), **reglage)
    os.makedirs(SORTIE, exist_ok=True)
    chemin = os.path.join(SORTIE, slug + ".webp")
    im.save(chemin, "WEBP", quality=82, method=6)
    auteur = re.sub(r"^(Courtesy of|Photo by)\s+", "", f["auteur"], flags=re.I) or "Wikimedia Commons"
    ligne = {"auteur": auteur, "licence": f["licence"], "licence_url": f["licence_url"], "page": f["page"]}
    print(f"{chemin} {os.path.getsize(chemin) // 1024} ko")
    print(f'    "{slug}": {json.dumps(ligne, ensure_ascii=False)},')
    return ligne


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) >= 3 and a[0] == "chercher":
        chercher(a[1], a[2])
    elif len(a) >= 3 and a[0] == "importer":
        opts, i = {}, 3
        while i < len(a):
            if a[i] == "--entier":
                opts["entier"] = True
                i += 1
            else:
                opts[a[i].lstrip("-")] = float(a[i + 1])
                i += 2
        importer(a[1], a[2], **opts)
    else:
        sys.exit(__doc__)
