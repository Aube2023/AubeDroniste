#!/usr/bin/env python3
"""cherche_entreprises.py : trouver des entreprises du drone d'un pays et l'adresse qu'ELLES publient, sans agent.

Mode d'emploi (trois étapes, chacune relisible) :
  python3 tools/cherche_entreprises.py rechercher requetes.json resultats.json
      requetes.json = [["MX", "es-MX", "servicios con drones Monterrey"], ...]
      Les requêtes partent du SearXNG installé sur le VPS (127.0.0.1:18099, joint par ssh root@155.138.136.149),
      2,5 s entre deux requêtes pour ne pas faire suspendre les moteurs.
  python3 tools/cherche_entreprises.py filtrer resultats.json candidats.json
      Écarte les gros sites (boutiques, réseaux, médias, annuaires, places de marché, administrations),
      les domaines hors pays (sauf .com/.net... qui parlent de drone) et tout domaine ou adresse déjà
      contacté dans prospection/*.json.
  python3 tools/cherche_entreprises.py verifier candidats.json verifies.json
      Lit chaque site (accueil + pages contact, voir trouve_courriel.py) : adresse du MÊME domaine avec MX,
      nombre de mots « drone », signes du pays (indicatif, nom, villes), mention de refus des sollicitations.
      Affiche le nombre retenu (adresse + au moins 3 mots drone + pays + pas de refus).
Ensuite, À LA MAIN : relire titre et description, écarter revendeurs, places de marché concurrentes et sites
d'un autre pays (indicatif +34 sur un « .com » mexicain, etc.), écrire le nom et l'activité de chacun, puis
assembler le lot et l'envoyer avec tools/envoi_gmail.py.
Avant de choisir un pays, vérifier la loi : pas de courriel de prospection là où l'accord préalable est exigé
même entre entreprises (voir la mémoire « pays fermés à la prospection par courriel »).
Créé le 2026-12-28 (lot Mexique, Colombie, Argentine, Australie, Nouvelle-Zélande : 112 requêtes, 892 sites,
300 retenus par le script, 124 après relecture), à la place de deux agents de recherche.
"""
import base64, glob, html, json, os, re, subprocess, sys, urllib.parse
from concurrent.futures import ThreadPoolExecutor

ICI = os.path.dirname(os.path.abspath(__file__))
PROSPECTION = os.path.join(os.path.dirname(ICI), "prospection")
VPS = "root@155.138.136.149"

SUR_LE_VPS = r'''
import json, sys, time, urllib.parse, urllib.request
Q = json.load(sys.stdin); out = []
for pays, langue, q in Q:
    u = "http://127.0.0.1:18099/search?" + urllib.parse.urlencode({"q": q, "format": "json", "language": langue})
    try:
        d = json.load(urllib.request.urlopen(u, timeout=30))
        for r in d.get("results", []):
            out.append({"pays": pays, "q": q, "url": r.get("url"), "titre": r.get("title", ""), "extrait": (r.get("content") or "")[:200]})
    except Exception as e:
        out.append({"pays": pays, "q": q, "erreur": str(e)[:100]})
    time.sleep(2.5)
print(json.dumps(out, ensure_ascii=False))
'''

GROS = re.compile(
    r"(amazon|walmart|bestbuy|dji\.com|instagram|facebook|youtube|linkedin|wikipedia|mercadoli|mercadoshop|tiktok|twitter|"
    r"x\.com|pinterest|reddit|yelp|airtasker|hipages|oneflare|seek\.|indeed|glassdoor|computrabajo|sortlist|clutch|bark\.com|"
    r"yellow|paginasamarillas|truelocal|gov\.|\.gov|\.edu|\.ac\.|edu\.|universidad|news|noticias|diario|periodico|blogspot|"
    r"wordpress\.com|wixsite|medium\.com|google\.|apple\.com|microsoft|ebay|aliexpress|alibaba|temu|shein|olx|gumtree|trademe|"
    r"tripadvisor|booking|expedia|airbnb|udemy|coursera|scribd|issuu|slideshare|researchgate|casa\.gov|aerocivil|afac|anac|"
    r"caa\.govt|parrot\.com|autelrobotics|skydio|dronedeploy|pix4d|propelleraero|garmin|gopro|cylex|hotfrog|infobel|"
    r"startpage|bing\.com|duckduckgo|brave\.com|yahoo|dronesforhire)", re.I)
GENERIQUES = r"\.(com|net|io|co|tech|pro|aero)$"
PAYS = {  # indices du pays sur la page d'accueil (indicatif, nom, régions)
    "MX": r"\+52|M[ée]xico|CDMX|Jalisco|Nuevo Le[óo]n", "CO": r"\+57|Colombia|Bogot[áa]|Medell[íi]n|Antioquia",
    "AR": r"\+54|Argentina|Buenos Aires|C[óo]rdoba|Santa Fe|Mendoza", "AU": r"\+61|Australia|NSW|QLD|Victoria|ABN",
    "NZ": r"\+64|New Zealand|Aotearoa|Auckland|Wellington|Canterbury|NZBN", "BR": r"\+55|Brasil|CNPJ",
    "US": r"\+1[\s(]|United States|USA", "GB": r"\+44|United Kingdom|England|Scotland|Wales", "FR": r"\+33|France",
    "IN": r"\+91|India", "PH": r"\+63|Philippines", "KE": r"\+254|Kenya", "NG": r"\+234|Nigeria"}
NON = re.compile(r"unsolicited|no solicitation|do not (send|contact).{0,40}(marketing|sales|solicit)|"
                 r"no (deseamos|aceptamos) (recibir )?publicidad|no spam", re.I)


def deja_contactes():
    adr, dom = set(), set()
    for f in glob.glob(os.path.join(PROSPECTION, "*.json")):
        try:
            d = json.load(open(f))
        except (ValueError, OSError):
            continue
        msgs = d.get("messages") if isinstance(d, dict) else d
        for m in msgs if isinstance(msgs, list) else []:
            if not isinstance(m, dict):
                continue
            c = (m.get("courriel") or m.get("email") or "").lower().strip()
            if "@" in c:
                adr.add(c); dom.add(c.split("@")[1])
            s = re.sub(r"^www\.", "", re.sub(r"^https?://", "", m.get("site") or "").split("/")[0].lower())
            if s:
                dom.add(s)
    return adr, dom


def rechercher(entree, sortie):
    q = open(entree).read()
    # ssh recolle les arguments en une ligne de shell : le script voyage en base64 (aucun caractère spécial).
    b64 = base64.b64encode(SUR_LE_VPS.encode()).decode()
    r = subprocess.run(["ssh", "-o", "ConnectTimeout=15", VPS,
                        f"python3 -c 'import base64,sys; exec(base64.b64decode(sys.argv[1]))' {b64}"], input=q,
                       capture_output=True, text=True, timeout=3600)
    if r.returncode:
        sys.exit("recherche : " + r.stderr[-400:])
    out = json.loads(r.stdout)
    json.dump(out, open(sortie, "w"), ensure_ascii=False)
    print(len(out), "résultats,", sum(1 for x in out if x.get("erreur")), "requêtes en erreur")


def filtrer(entree, sortie):
    _, deja_d = deja_contactes()
    cand = {}
    for r in json.load(open(entree)):
        u = r.get("url") or ""
        h = re.sub(r"^www\d?\.", "", urllib.parse.urlparse(u).netloc.lower().split(":")[0])
        if not h or GROS.search(h) or GROS.search(u.split("?")[0]) or h in deja_d:
            continue
        tld = r"\." + r["pays"].lower() + "$"
        if not re.search(tld, h):
            if not re.search(GENERIQUES, h):
                continue
            if not re.search(r"dron|uav|rpas|vant|aerial|a[ée]re|topograf|survey|inspec", r["titre"] + " " + r["extrait"] + " " + h, re.I):
                continue
        c = cand.setdefault(h, {"site": "https://" + h + "/", "pays": r["pays"], "titre": r["titre"][:90], "extrait": r["extrait"][:160], "n": 0})
        c["n"] += 1
    json.dump(list(cand.values()), open(sortie, "w"), ensure_ascii=False, indent=0)
    print(len(cand), "sites candidats")


def verifier(entree, sortie):
    sys.path.insert(0, ICI)
    import trouve_courriel as t
    t.CHEMINS = ["", "/contact", "/contacto", "/contactenos", "/contactanos", "/contact-us", "/contact/", "/nosotros",
                 "/about", "/about-us", "/quienes-somos", "/contato", "/fale-conosco"]
    t.MAUVAIS = re.compile(t.MAUVAIS.pattern[:-1] + r"|example|ejemplo|tucorreo|tuemail|youremail|correo@|email@|name@|nombre@|user@)", re.I)

    def un(c):
        try:
            site = c["site"]; dom = t.racine(urllib.parse.urlparse(site).netloc)
            _, acc = t.lire(site)
            if not acc:
                return dict(c, rien="site illisible")
            a = html.unescape(acc)
            ti = re.search(r"<title[^>]*>(.*?)</title>", acc, re.S | re.I)
            de = (re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)', acc, re.I)
                  or re.search(r'<meta[^>]+content=["\']([^"\']*)["\'][^>]+name=["\']description', acc, re.I))
            texte = re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", a, flags=re.S | re.I))
            motif = PAYS.get(c["pays"])
            r = dict(c, titre=html.unescape(ti.group(1)).strip()[:110] if ti else "",
                     desc=html.unescape(de.group(1)).strip()[:220] if de else "",
                     mots_drone=len(re.findall(r"dron|uav|uas|rpas|vant|aeronave no tripulada", texte, re.I)),
                     pays_ok=bool(re.search(motif, texte)) if motif else None, refus=bool(NON.search(texte)))
            vu = t.chercher(site)
            miens = {m: s for m, s in vu.items() if t.racine(m.split("@")[1]) == dom}
            ordre = t.PREFERES + ["ventas", "contacto", "hola", "contato"]
            choix = sorted(miens, key=lambda m: next((i for i, p in enumerate(ordre) if m.startswith(p)), 99))
            if choix and t.a_un_mx(choix[0].split("@")[1]):
                r.update(courriel=choix[0], page_source=miens[choix[0]], autres=choix[1:4])
            else:
                r.update(rien="pas d'adresse du domaine" if not choix else "pas de MX", vues=list(vu)[:4])
            return r
        except Exception as e:  # un site cassé ne doit pas arrêter les autres
            return dict(c, rien="erreur " + str(e)[:80])

    with ThreadPoolExecutor(24) as ex:
        out = list(ex.map(un, json.load(open(entree))))
    json.dump(out, open(sortie, "w"), ensure_ascii=False, indent=0)
    ok = [r for r in out if r.get("courriel") and int(r.get("mots_drone") or 0) >= 3 and r.get("pays_ok") is not False and not r.get("refus")]
    print(len(out), "sites lus,", sum(1 for r in out if r.get("courriel")), "avec adresse,", len(ok),
          "retenus (adresse + drone + pays + sans refus),", sum(1 for r in out if r.get("refus")), "avec refus")


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] not in ("rechercher", "filtrer", "verifier"):
        sys.exit(__doc__)
    {"rechercher": rechercher, "filtrer": filtrer, "verifier": verifier}[sys.argv[1]](sys.argv[2], sys.argv[3])
