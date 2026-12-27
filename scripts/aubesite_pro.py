#!/usr/bin/env python3
"""Forfait Pro d'AubeSite offert aux pilotes, entreprises et écoles VÉRIFIÉS d'AubePilot
(décision de Nicolas du 2026-12-27 ; l'offre est affichée dans le Hangar, poste Site web).

Toutes les 10 minutes (deploy/aubepilot-aubesite-pro.timer, sur le serveur, en root pour
lire /opt/aubesite/.env) :
  1. adresses des comptes vérifiés d'AubePilot : courriel AubeMail et adresse des avis
     confirmée (users.email, users.notify_email), rôle pilot ou both, is_verified=1 ;
  2. dans la base d'AubeSite (table "User", par psql) : UN SEUL compte par pilote, au
     forfait Gratuit et sans abonnement Stripe, passe au forfait Pro normal (2 sites, rien de
     plus) : celui de l'adresse AubeMail s'il existe, sinon celui de l'adresse des avis.
     Deux comptes AubeSite pour un même pilote ne font donc pas 4 sites. Un pilote qui a déjà
     un compte AubeSite payant (abonnement) ou au Pro n'en reçoit pas un deuxième ;
  3. un compte passé en Pro par ce script qui n'est plus celui d'un pilote vérifié revient au
     Gratuit, s'il n'a toujours pas d'abonnement : un abonnement payé n'est JAMAIS touché.
     Rien n'est effacé : AubeSite garde les sites en trop, il empêche seulement d'en ajouter ;
  4. la liste des comptes passés en Pro ici est gardée dans $AUBEPILOT_DATA/aubesite_pro.json :
     c'est elle qui dit lesquels reprendre.
AubeSite n'a rien à changer : son forfait se lit dans "User".plan (src/lib/plans.ts, planOf) ;
sans abonnement, sa page Forfait affiche « Forfait en cours ». Un abonné payant garde son
abonnement ; s'il l'arrête, il retombe au Gratuit, puis repasse en Pro au tour suivant.

    python scripts/aubesite_pro.py            applique
    python scripts/aubesite_pro.py --essai    dit ce qu'il ferait, sans rien changer
"""
import json
import os
import re
import sqlite3
import subprocess
import sys

DATA_DIR = os.environ.get("AUBEPILOT_DATA", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data"))
BASE_PILOT = os.path.join(DATA_DIR, "aubepilot.db")
ETAT = os.path.join(DATA_DIR, "aubesite_pro.json")
ENV_AUBESITE = os.environ.get("AUBESITE_ENV", "/opt/aubesite/.env")
ID_PRISMA = re.compile(r"^[a-z0-9]{8,40}$")   # identifiants cuid de Prisma


def membres(chemin=BASE_PILOT) -> dict:
    """{id du pilote: [adresse AubeMail, adresse des avis]} (en minuscules) des pilotes,
    entreprises et écoles VÉRIFIÉS, dans l'ordre de préférence."""
    con = sqlite3.connect(f"file:{chemin}?mode=ro", uri=True)
    try:
        rangs = con.execute("SELECT id, email, notify_email FROM users WHERE role IN ('pilot', 'both') "
                            "AND is_verified=1 AND deleted_at IS NULL").fetchall()
    finally:
        con.close()
    pilotes = {}
    for uid, *adresses in rangs:
        propres = []
        for a in adresses:
            a = (a or "").strip().lower()
            if "@" in a and a not in propres:
                propres.append(a)
        if propres:
            pilotes[uid] = propres
    return pilotes


def decider(pilotes: dict, comptes: list, offerts: set):
    """pilotes = membres() ; comptes = [{"id", "email", "plan", "abonne"}] d'AubeSite ;
    offerts = ids passés en Pro ici. Un seul compte Pro offert par pilote.
    Rend (à passer en Pro, à remettre au Gratuit, offerts après)."""
    par_id = {c["id"]: c for c in comptes}
    par_adresse = {c["email"]: c for c in comptes}
    garder, a_offrir = set(), []
    for adresses in pilotes.values():
        siens = [par_adresse[a] for a in adresses if a in par_adresse]
        if any(c["abonne"] for c in siens):
            continue                                  # il paie déjà AubeSite : pas de cadeau en plus
        deja = [c for c in siens if c["plan"] == "pro" and c["id"] in offerts]
        if deja:
            garder.add(deja[0]["id"])                 # le cadeau reste sur le même compte
        elif any(c["plan"] != "free" for c in siens):
            continue                                  # Pro donné autrement : c'est déjà son forfait
        elif siens and siens[0]["id"] not in garder:
            a_offrir.append(siens[0]["id"])
            garder.add(siens[0]["id"])
    a_reprendre = sorted(i for i in offerts if i in par_id and i not in garder
                         and par_id[i]["plan"] == "pro" and not par_id[i]["abonne"])
    return sorted(a_offrir), a_reprendre, garder


def url_aubesite(env=ENV_AUBESITE) -> str:
    with open(env, encoding="utf-8") as f:
        for ligne in f:
            if ligne.startswith("DATABASE_URL="):
                # psql refuse les paramètres propres à Prisma (?schema=public…)
                return ligne.split("=", 1)[1].strip().strip('"').split("?", 1)[0]
    raise SystemExit(f"DATABASE_URL absent de {env}")


def psql(url: str, sql: str) -> str:
    return subprocess.run(["psql", "-X", "-v", "ON_ERROR_STOP=1", "-At", "-F", "\t", "-d", url, "-c", sql],
                          capture_output=True, text=True, check=True, timeout=60).stdout


def comptes_aubesite(url: str) -> list:
    rangs = psql(url, 'SELECT id, lower(email), plan, ("stripeSubscriptionId" IS NOT NULL) FROM "User"')
    return [{"id": i, "email": e, "plan": p, "abonne": a == "t"}
            for i, e, p, a in (l.split("\t") for l in rangs.splitlines() if l)]


def changer(url: str, ids: list, de: str, vers: str) -> None:
    ids = [i for i in ids if ID_PRISMA.match(i)]
    if ids:
        liste = ", ".join(f"'{i}'" for i in ids)
        psql(url, f"UPDATE \"User\" SET plan='{vers}' WHERE id IN ({liste}) "
                  f"AND plan='{de}' AND \"stripeSubscriptionId\" IS NULL")


def main(essai=False):
    try:
        with open(ETAT, encoding="utf-8") as f:
            offerts = set(json.load(f))
    except (OSError, ValueError):
        offerts = set()
    url = url_aubesite()
    a_offrir, a_reprendre, apres = decider(membres(), comptes_aubesite(url), offerts)
    print(f"AubeSite Pro offert : {len(a_offrir)} à passer en Pro, {len(a_reprendre)} à remettre au Gratuit, "
          f"{len(apres)} offerts en tout{' (essai, rien de changé)' if essai else ''}")
    if essai:
        return
    changer(url, a_offrir, "free", "pro")
    changer(url, a_reprendre, "pro", "free")
    tmp = ETAT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(sorted(apres), f)
    os.replace(tmp, ETAT)


if __name__ == "__main__":
    main(essai="--essai" in sys.argv)
