#!/usr/bin/env python3
"""Forfait Pro d'AubeSite offert aux pilotes, entreprises et écoles VÉRIFIÉS d'AubePilot
(décision de Nicolas du 2026-12-27 ; l'offre est affichée dans le Hangar, poste Site web).

Toutes les 10 minutes (deploy/aubepilot-aubesite-pro.timer, sur le serveur, en root pour
lire /opt/aubesite/.env) :
  1. adresses des comptes vérifiés d'AubePilot : courriel AubeMail et adresse des avis
     confirmée (users.email, users.notify_email), rôle pilot ou both, is_verified=1 ;
  2. dans la base d'AubeSite (table "User", par psql) : un compte au forfait Gratuit, sans
     abonnement Stripe, qui porte une de ces adresses passe au forfait Pro ;
  3. un compte passé en Pro par ce script qui n'est plus vérifié revient au Gratuit, s'il
     n'a toujours pas d'abonnement : un abonnement payé n'est JAMAIS touché ;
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


def membres(chemin=BASE_PILOT) -> set:
    """Adresses (en minuscules) des pilotes, entreprises et écoles vérifiés."""
    con = sqlite3.connect(f"file:{chemin}?mode=ro", uri=True)
    try:
        rangs = con.execute("SELECT email, notify_email FROM users WHERE role IN ('pilot', 'both') "
                            "AND is_verified=1 AND deleted_at IS NULL").fetchall()
    finally:
        con.close()
    return {a.strip().lower() for r in rangs for a in r if a and "@" in a}


def decider(adresses: set, comptes: list, offerts: set):
    """comptes = [{"id", "email", "plan", "abonne"}] d'AubeSite ; offerts = ids passés en Pro ici.
    Rend (à passer en Pro, à remettre au Gratuit, offerts après)."""
    par_id = {c["id"]: c for c in comptes}
    a_offrir = sorted(c["id"] for c in comptes
                      if c["email"] in adresses and c["plan"] == "free" and not c["abonne"])
    a_reprendre = sorted(i for i in offerts if i in par_id and par_id[i]["email"] not in adresses
                         and par_id[i]["plan"] == "pro" and not par_id[i]["abonne"])
    # Un compte effacé, abonné ou changé de forfait par AubeSite n'est plus à nous.
    apres = {i for i in (set(offerts) | set(a_offrir)) - set(a_reprendre)
             if i in par_id and not par_id[i]["abonne"]
             and (par_id[i]["plan"] == "pro" or i in a_offrir)}
    return a_offrir, a_reprendre, apres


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
