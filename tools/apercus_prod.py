#!/usr/bin/env python3
"""Fait sur le Mac les images des sites web des membres et les envoie à la production.

Le serveur n'a ni navigateur ni mémoire pour en faire tourner un. Le Mac demande
la liste des sites à faire, ouvre chacun dans Chrome sans fenêtre (site_capture.py)
et envoie image, titre et description. Le serveur vérifie et range
(scripts/apercus_sites.py --recevoir). Mac éteint : rien ne casse, l'image attend.

    python3 tools/apercus_prod.py                 fait ce qui manque
    python3 tools/apercus_prod.py --essai         montre la liste, sans rien faire
    python3 tools/apercus_prod.py --membre 149    refait un membre tout de suite
    python3 tools/apercus_prod.py --installer     tâche du Mac, toutes les 30 minutes
    python3 tools/apercus_prod.py --desinstaller  retire la tâche

La tâche tourne sur une COPIE dans ~/Library/Application Support/AubePilot-apercus
(une tâche de fond ne lit pas bien iCloud) : relancer --installer après avoir
changé ce fichier ou site_capture.py. Journal : apercus.log dans ce dossier.
"""
import argparse
import base64
import json
import os
import plistlib
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import site_capture  # noqa: E402

VPS = "root@155.138.136.149"
SITE = "https://pilot.aubeetoilee.com"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
LABEL = "com.aube.aubepilot-apercus"
HOME = os.path.expanduser("~")
COPIE = os.path.join(HOME, "Library/Application Support/AubePilot-apercus")
PLIST = os.path.join(HOME, "Library/LaunchAgents", LABEL + ".plist")
# Même compte et mêmes réglages que les minuteries d'AubePilot, sans lire les secrets ici.
DISTANT = ("systemd-run --quiet --pipe --wait --collect -p User=aube -p WorkingDirectory=/srv/aubepilot "
           "-p EnvironmentFile=/etc/aubepilot.env -p Environment=AUBEPILOT_DATA=/var/lib/aubepilot "
           "-p Environment=HOME=/var/lib/aubepilot -p ProtectSystem=strict "
           "-p 'ReadWritePaths=/var/lib/aubepilot /var/log/aubepilot' -p PrivateTmp=yes -p NoNewPrivileges=yes "
           "/srv/aubepilot/.venv/bin/python /srv/aubepilot/scripts/apercus_sites.py ")


def serveur(args: str, entree: str = "") -> str:
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", VPS, DISTANT + args],
                       input=entree, capture_output=True, text=True, timeout=300)
    if r.returncode:
        raise SystemExit(f"serveur : code {r.returncode}\n{r.stderr[-800:]}")
    return r.stdout


def installer() -> None:
    os.makedirs(COPIE, exist_ok=True)
    for f in (os.path.abspath(__file__), os.path.abspath(site_capture.__file__)):
        if os.path.dirname(f) != COPIE:
            shutil.copy(f, COPIE)
    journal = os.path.join(COPIE, "apercus.log")
    with open(PLIST, "wb") as f:
        plistlib.dump({"Label": LABEL, "StartInterval": 1800, "RunAtLoad": False, "ProcessType": "Background",
                       "LowPriorityIO": True, "StandardOutPath": journal, "StandardErrorPath": journal,
                       "ProgramArguments": [shutil.which("python3") or sys.executable,
                                            os.path.join(COPIE, "apercus_prod.py")]}, f)
    domaine = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", f"{domaine}/{LABEL}"], capture_output=True)
    subprocess.run(["launchctl", "bootstrap", domaine, PLIST], check=True)
    print("Tâche installée, toutes les 30 minutes :", PLIST)


def desinstaller() -> None:
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)
    if os.path.exists(PLIST):
        os.remove(PLIST)
    print("Tâche retirée. La copie reste dans", COPIE)


def main() -> int:
    p = argparse.ArgumentParser(description="Images des sites web des membres, du Mac vers la production")
    p.add_argument("--essai", action="store_true")
    p.add_argument("--membre", type=int)
    p.add_argument("--installer", action="store_true")
    p.add_argument("--desinstaller", action="store_true")
    a = p.parse_args()
    if a.installer or a.desinstaller:
        installer() if a.installer else desinstaller()
        return 0
    # La liste est la dernière ligne ; avant elle, le serveur peut journaliser.
    todo = json.loads(serveur("--liste" + (f" --membre {a.membre}" if a.membre else "")).strip().splitlines()[-1])
    if not todo:
        return 0
    print(time.strftime("%Y-%m-%d %H:%M"), len(todo), "site(s) à faire", flush=True)
    for i in range(0, len(todo), 5):          # par cinq : un arrêt en route ne perd presque rien
        lignes = []
        for user_id, url in todo[i:i + 5]:
            if a.essai:
                print(f"  {user_id}  {url}")
                continue
            envoi = {"id": user_id, "url": url}
            try:
                r = site_capture.capture(url, CHROME, SITE)
                envoi["result"] = {**r, "image": base64.b64encode(r["image"]).decode()}
            except site_capture.PreviewError as exc:
                envoi["error"] = str(exc)
            except Exception as exc:          # un site bizarre n'arrête pas les autres
                envoi["error"] = type(exc).__name__
            lignes.append(json.dumps(envoi))
        if lignes:
            print(serveur("--recevoir", "\n".join(lignes) + "\n").rstrip(), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
