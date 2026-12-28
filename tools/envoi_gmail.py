#!/usr/bin/env python3
"""envoi_gmail.py : envoyer un lot d'invitations par Gmail web (AubeNavigator), un courriel à la fois.

Mode d'emploi :  python3 tools/envoi_gmail.py prospection/envoi_gmail_AAAA-MM-JJ_lotN.json [nombre]
Le fichier : {"expediteur": ..., "messages": [{courriel, objet, corps, lien, envoye}]}.
Pour chaque message non envoyé : ouvre un brouillon prérempli dans un onglet neuf, VÉRIFIE
expéditeur, destinataire unique, objet et lien, clique sur Envoyer, exige une preuve, note le
résultat dans le fichier (reprise possible), puis attend 30 à 45 s. S'arrête au premier doute :
relire alors les messages envoyés avant de relancer, pour ne jamais écrire deux fois.
La boucle est ICI et non dans la page (onglet en arrière-plan = minuteries ralenties, doublons).
Avant chaque message, le domaine doit avoir un serveur de courrier (MX, via dig) : sinon le message
est sauté et noté « ecarte » (2026-12-20 : 8 domaines morts tirés d'une vieille liste officielle).
Toute adresse ou tout domaine de prospection/ne_plus_contacter.json (désabonnements) est refusé
et noté « ecarte » : ajouter chaque nouvelle demande de désabonnement à ce fichier.
"""
import json, os, random, subprocess, sys, time, urllib.parse
ICI = os.path.dirname(os.path.abspath(__file__))

def nav(outil, **a):
    a.setdefault("navigateur", "principal")
    r = subprocess.run(["node", os.path.join(ICI, "aubenav2.js"), outil, json.dumps(a)], capture_output=True, text=True, timeout=130)
    try: return json.loads(r.stdout)
    except ValueError: return {"erreur": (r.stdout + r.stderr)[:400]}

def js(onglet, code):
    r = nav("executer", onglet=onglet, code=code)
    return r.get("resultat", r) if isinstance(r, dict) else r

LIRE = """const b=[...document.querySelectorAll('[role="button"]')].filter(x=>/^(Envoyer|Send)/.test(x.textContent.trim())&&x.getAttribute('aria-disabled')!=='true');
const c=document.querySelector('[role="textbox"][contenteditable="true"]');
return {titre:document.title,to:[...document.querySelectorAll('[data-hovercard-id]')].map(e=>e.getAttribute('data-hovercard-id')).concat([...document.querySelectorAll('input[name="to"]')].map(e=>e.value)).filter(Boolean),
objet:document.querySelector('input[name="subjectbox"]')?.value,corps:c?.textContent||'',boutons:b.length,u:location.href.slice(0,60),de:[...document.querySelectorAll('input[name="from"]')].map(e=>e.value),page:document.body.textContent.includes(%s)}"""
CLIC = """const b=[...document.querySelectorAll('[role="button"]')].filter(x=>/^(Envoyer|Send)/.test(x.textContent.trim())&&x.getAttribute('aria-disabled')!=='true');
if(b.length!==1)return 'non';for(const t of ['mousedown','mouseup','click'])b[0].dispatchEvent(new MouseEvent(t,{bubbles:true,cancelable:true,view:window}));return 'clic'"""

def a_un_mx(courriel):
    """Vrai si le domaine a un enregistrement MX (ou si dig manque : on ne bloque pas)."""
    try:
        r = subprocess.run(["dig", "+short", "MX", courriel.split("@")[1]], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return True
    return bool(r.stdout.strip())

def refuses():
    """Adresses et domaines qui ont demandé à ne plus être contactés (prospection/ne_plus_contacter.json)."""
    f = os.path.join(os.path.dirname(ICI), "prospection", "ne_plus_contacter.json")
    adr, dom = set(), set()
    for m in json.load(open(f, encoding="utf-8")).get("messages", []):
        c = (m.get("courriel") or "").lower().strip()
        if "@" in c:
            adr.add(c); dom.add(c.split("@")[1])
        if m.get("site"):
            dom.add(m["site"].lower().removeprefix("www."))
    return adr, dom

def main():
    f = sys.argv[1]; n = int(sys.argv[2]) if len(sys.argv) > 2 else 999
    d = json.load(open(f)); exp = d["expediteur"]
    global NON_ADR, NON_DOM
    NON_ADR, NON_DOM = refuses()
    for m in [x for x in d["messages"] if not x.get("envoye") and not x.get("ecarte")][:n]:
        if m.get("a_verifier"): sys.exit(f"À VÉRIFIER d'abord : {m['courriel']}")
        c = m["courriel"].lower().strip()
        if c in NON_ADR or c.split("@")[1] in NON_DOM:
            m["ecarte"] = "a demandé à ne plus être contacté (prospection/ne_plus_contacter.json)"
            json.dump(d, open(f, "w"), ensure_ascii=False, indent=1)
            print("refusé (désabonné)", m["courriel"]); continue
        if not a_un_mx(m["courriel"]):
            m["ecarte"] = "domaine sans serveur de courrier (MX)"; json.dump(d, open(f, "w"), ensure_ascii=False, indent=1)
            print("sauté (pas de MX)", m["courriel"]); continue
        q = urllib.parse.urlencode({"view": "cm", "fs": "1", "to": m["courriel"], "su": m["objet"], "body": m["corps"]}, quote_via=urllib.parse.quote)
        for essai in range(4):  # rien n'est parti a ce stade : rouvrir est sans risque de doublon
            o = nav("ouvrir", url="https://mail.google.com/mail/u/0/?" + q, arrierePlan=True, **({"fenetre": d["fenetre"]} if d.get("fenetre") else {}))
            t = o.get("onglet")
            if t: break
            time.sleep(15)
        if not t: sys.exit(f"ouverture : {o}")
        ok = False
        for _ in range(12):
            time.sleep(4); e = js(t, LIRE % json.dumps(exp))
            if isinstance(e, dict) and e.get("boutons") == 1 and m["lien"] in e.get("corps", "").replace(" ", " "): ok = True; break
        dest = {x.lower().strip(" ,<>") for x in (e.get("to") or []) if "@" in x} - {exp} if ok else set()
        if not ok or not any(m["courriel"] in x for x in dest) or any(m["courriel"] not in x for x in dest) or e["objet"] != m["objet"] or not (e["page"] or exp in e["titre"] or exp in e["de"]):
            print("ARRÊT avant envoi", m["courriel"], json.dumps(e, ensure_ascii=False)[:900]); sys.exit(1)
        if "--essai" in sys.argv: print(json.dumps(e, ensure_ascii=False)[:700]); return
        m["a_verifier"] = True; json.dump(d, open(f, "w"), ensure_ascii=False, indent=1)
        c = js(t, CLIC); preuve = None
        for _ in range(8):
            time.sleep(3)
            l = nav("onglets").get("onglets", [])
            if l and t not in [x["onglet"] for x in l]: preuve = "onglet de rédaction fermé par Gmail"; break
            s = js(t, "return document.body.textContent.match(/Message envoyé|Message sent|Votre message a été envoyé|Your message has been sent/)?.[0]||''")
            if isinstance(s, str) and s: preuve = "Gmail « %s »" % s; nav("fermer", onglet=t); break
        if c != "clic" or not preuve: print("ARRÊT après clic, à vérifier", m["courriel"], c); sys.exit(1)
        m.update(envoye=True, preuve=preuve, heure=time.strftime("%H:%M")); m.pop("a_verifier")
        json.dump(d, open(f, "w"), ensure_ascii=False, indent=1)
        print("envoyé", m["courriel"], "|", preuve, flush=True)
        time.sleep(random.uniform(30, 45))
if __name__ == "__main__":
    main()
