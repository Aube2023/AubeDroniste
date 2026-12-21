#!/usr/bin/env python3
"""trouve_courriel.py : trouver l'adresse PUBLIÉE par une entreprise sur son propre site, et la prouver.

Mode d'emploi :  python3 tools/trouve_courriel.py candidats.json sortie.json
  candidats.json : [{"nom":..., "site":"https://exemple.com", "pays":"EG", "type":"entreprise"}, ...]
Pour chaque site : lit l'accueil puis les pages de contact usuelles (et les liens « contact » trouvés),
extrait les adresses (texte, mailto:, adresses masquées Cloudflare), garde celles du même domaine
(ou d'un domaine voisin), vérifie que le domaine a un MX (dig), note la page où l'adresse est écrite.
Sortie : la liste avec "courriel", "page_source", ou "rien" + raison. N'envoie rien.
Créé le 2026-12-21 (lot Égypte + Asie) : les recherches donnent les noms, rarement l'adresse.
"""
import json, re, subprocess, sys, urllib.parse, urllib.request, ssl, html

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
CHEMINS = ["", "/contact", "/contact-us", "/contacts", "/contact.html", "/contact-us/", "/about", "/en/contact", "/en/contact-us"]
RE_MAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
MAUVAIS = re.compile(r"(\.png|\.jpg|\.jpeg|\.gif|\.webp|\.svg|example\.|sentry|wixpress|domain\.com|email\.com|yourmail|godaddy|@2x)", re.I)
PREFERES = ["info", "contact", "hello", "sales", "enquir", "inquir", "office", "admin", "mail", "support"]
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE

def lire(url):
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=15, context=CTX)
        return r.geturl(), r.read(600000).decode("utf-8", "ignore")
    except Exception:
        return None, ""

def cf(page):  # adresses masquées par Cloudflare (data-cfemail)
    out = []
    for h in re.findall(r'data-cfemail="([0-9a-f]+)"', page):
        k = int(h[:2], 16); out.append("".join(chr(int(h[i:i+2], 16) ^ k) for i in range(2, len(h), 2)))
    return out

def racine(dom):
    p = dom.lower().split("."); return ".".join(p[-3:]) if len(p) > 2 and len(p[-1]) == 2 and p[-2] in ("co", "com", "net", "org", "gov", "edu", "ac") else ".".join(p[-2:])

def a_un_mx(dom):
    try: return bool(subprocess.run(["dig", "+short", "MX", dom], capture_output=True, text=True, timeout=20).stdout.strip())
    except Exception: return True

def chercher(site):
    base = site.rstrip("/"); vu = {}; pages = [base + c for c in CHEMINS]; faites = set()
    while pages and len(faites) < 12:
        u = pages.pop(0)
        if u in faites: continue
        faites.add(u); finale, p = lire(u)
        if not p: continue
        if u == base:  # liens « contact » réels du site
            for h in re.findall(r'href="([^"]+)"', p):
                if re.search(r"contact|about|kontak|lien-he|liên|ติดต่อ|اتصل", h, re.I):
                    pages.insert(0, urllib.parse.urljoin(finale or base, h).split("#")[0])
        texte = html.unescape(p)
        for m in RE_MAIL.findall(texte) + cf(p):
            m = m.strip(".").lower()
            if not MAUVAIS.search(m): vu.setdefault(m, finale or u)
    return vu

def main():
    cands = json.load(open(sys.argv[1])); out = []
    for c in cands:
        dom = racine(urllib.parse.urlparse(c["site"]).netloc)
        vu = chercher(c["site"])
        _, accueil = lire(c["site"])  # titre + mots « drone » : un domaine deviné peut être une autre entreprise
        t = re.search(r"<title[^>]*>(.*?)</title>", accueil, re.S | re.I)
        c = dict(c, titre=html.unescape(t.group(1)).strip()[:100] if t else "",
                 mots_drone=len(re.findall(r"drone|uav|uas|rpas|БПЛА|дрон|flycam|โดรน|無人機|ड्रोन", accueil, re.I)))
        miens = {m: s for m, s in vu.items() if racine(m.split("@")[1]) == dom}
        choix = sorted(miens, key=lambda m: next((i for i, p in enumerate(PREFERES) if m.startswith(p)), 99))
        r = dict(c)
        if choix and a_un_mx(choix[0].split("@")[1]):
            r.update(courriel=choix[0], page_source=miens[choix[0]], autres=choix[1:4])
        else:
            r.update(rien="pas d'adresse du domaine publiée" if not choix else "domaine sans MX", vues=list(vu)[:5])
        out.append(r); print(c["nom"], "→", r.get("courriel") or r["rien"], "|", r.get("titre", ""), "| drone:", r.get("mots_drone"), flush=True)
    json.dump(out, open(sys.argv[2], "w"), ensure_ascii=False, indent=1)

if __name__ == "__main__":
    main()
