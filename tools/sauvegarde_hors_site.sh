#!/bin/bash
# Sauvegarde HORS SITE d'AubePilot : rapatrie sur le Mac la dernière copie de la base
# de prod (faite à 03:00 sur le VPS dans /var/backups/aubepilot) et les fichiers
# téléversés (/var/lib/aubepilot/uploads), pour qu'une panne du VPS ne perde rien.
# Destination : ~/Sauvegardes/aubepilot (hors iCloud), 30 copies de base gardées.
# Lancé chaque jour à 09:30 par launchd (~/Library/LaunchAgents/com.aube.aubepilot-sauvegarde.plist).
# À la main : bash tools/sauvegarde_hors_site.sh ; journal : ~/Sauvegardes/aubepilot/journal.log
set -euo pipefail
VPS=root@155.138.136.149
DEST="$HOME/Sauvegardes/aubepilot"
mkdir -p "$DEST/base" "$DEST/uploads"
exec >>"$DEST/journal.log" 2>&1
echo "== $(date '+%F %T')"
DERNIER=$(ssh -o ConnectTimeout=20 -o BatchMode=yes "$VPS" 'ls -t /var/backups/aubepilot/aubepilot-*.db | head -1')
NOM=$(basename "$DERNIER")
if [ ! -s "$DEST/base/$NOM.gz" ]; then
  ssh -o BatchMode=yes "$VPS" "gzip -c '$DERNIER'" > "$DEST/base/$NOM.gz.part"
  gunzip -t "$DEST/base/$NOM.gz.part"
  mv "$DEST/base/$NOM.gz.part" "$DEST/base/$NOM.gz"
  echo "base : $NOM ($(du -h "$DEST/base/$NOM.gz" | cut -f1))"
fi
/usr/bin/rsync -a --delete-after -e "ssh -o BatchMode=yes" "$VPS:/var/lib/aubepilot/uploads/" "$DEST/uploads/"
echo "uploads : $(du -sh "$DEST/uploads" | cut -f1)"
ls -t "$DEST/base"/*.gz | tail -n +31 | xargs -r rm -f
echo "ok"
