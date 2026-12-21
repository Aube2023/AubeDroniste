#!/usr/bin/env python3
"""repondre_gmail.py : répondre dans un fil Gmail existant (coordination.aube, AubeNavigator), un fil à la fois.

Mode d'emploi :  python3 tools/repondre_gmail.py reponses.json
  reponses.json : {"recherche": "Calama", "reponses": {"courriel@du.correspondant": "texte", ...}}
Pour chaque correspondant non encore fait : cherche le fil (recherche Gmail + from:courriel), l'ouvre,
clique sur Répondre (ou « Répondre à tous » si "repondre_a_tous": true, ex. une personne ajoutée en copie), écrit le texte, VÉRIFIE que le seul destinataire est ce
courriel, envoie, exige « Message envoyé », puis note "fait" dans le fichier (aucun doublon à la reprise).
S'arrête au premier doute. Créé le 2026-12-21 (réponses aux pilotes de la mission de Calama).
"""
import json, sys, time, urllib.parse
sys.path.insert(0, __import__("os").path.dirname(__file__))
from envoi_gmail import nav, js  # même pilote AubeNavigator

OUVRIR = """await new Promise(r=>setTimeout(r,4500));
const rows=[...document.querySelectorAll('div[role="main"] tr')].filter(r=>r.offsetParent&&r.querySelector('[email="%(c)s"]'));
if(rows.length<1) return 'aucun fil';
rows[0].click(); await new Promise(r=>setTimeout(r,4000));
const b=[...document.querySelectorAll('[role="button"],span[role="link"]')].filter(x=>(%(tous)s?/^(Répondre à tous|Reply all)$/:/^(Répondre|Reply)$/).test(x.textContent.trim())&&x.offsetParent);
if(!b.length) return 'pas de bouton Répondre';
for(const t of ['mousedown','mouseup','click']) b[b.length-1].dispatchEvent(new MouseEvent(t,{bubbles:true,cancelable:true,view:window}));
await new Promise(r=>setTimeout(r,3000));
const c=[...document.querySelectorAll('[role="textbox"][contenteditable="true"]')].filter(x=>x.offsetParent);
if(c.length!==1) return 'zones de texte : '+c.length;
c[0].focus(); document.execCommand('insertText',false,%(t)s);
await new Promise(r=>setTimeout(r,1200));
const box=c[0].closest('table')?.closest('div[role="region"],td,div.M9')||document;
const to=[...new Set([...document.querySelectorAll('div.M9 [data-hovercard-id], [role="region"] [data-hovercard-id]')].filter(e=>e.offsetParent).map(e=>e.getAttribute('data-hovercard-id')))].filter(x=>x!=='coordination.aube@gmail.com');
return {to, debut:c[0].innerText.slice(0,40)}"""
ENVOYER = """const b=[...document.querySelectorAll('[role="button"]')].filter(x=>/^(Envoyer|Send)/.test(x.textContent.trim())&&x.offsetParent&&x.getAttribute('aria-disabled')!=='true');
if(b.length!==1) return 'boutons:'+b.length;
for(const t of ['mousedown','mouseup','click']) b[0].dispatchEvent(new MouseEvent(t,{bubbles:true,cancelable:true,view:window}));
for(let i=0;i<12;i++){await new Promise(r=>setTimeout(r,1000)); const s=document.body.textContent.match(/Message envoyé|Message sent/); if(s) return s[0];}
return 'pas de preuve'"""

def main():
    f = sys.argv[1]; d = json.load(open(f)); fait = d.setdefault("fait", {})
    for c, texte in d["reponses"].items():
        if c in fait: continue
        q = urllib.parse.quote(f'{d["recherche"]} from:{c}')
        o = nav("ouvrir", url="https://mail.google.com/mail/u/0/#search/" + q, arrierePlan=True); t = o.get("onglet")
        if not t: sys.exit(f"ouverture : {o}")
        tous = bool(d.get("repondre_a_tous"))
        r = js(t, OUVRIR % {"c": c, "t": json.dumps(texte), "tous": "true" if tous else "false"})
        bon = isinstance(r, dict) and (c in r.get("to", []) if tous else r.get("to") == [c])
        if not bon:
            print("ARRÊT avant envoi", c, r); sys.exit(1)
        s = js(t, ENVOYER)
        if s not in ("Message envoyé", "Message sent"):
            print("ARRÊT après clic, à vérifier", c, s); sys.exit(1)
        fait[c] = time.strftime("%Y-%m-%d %H:%M"); json.dump(d, open(f, "w"), ensure_ascii=False, indent=1)
        nav("fermer", onglet=t); print("répondu", c, "|", s, flush=True); time.sleep(20)

if __name__ == "__main__":
    main()
