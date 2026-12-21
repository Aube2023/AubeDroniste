#!/usr/bin/env node
// aubenav2.js : piloter un AubeNavigator, y compris la SECONDE copie où se trouve
// la session Facebook de Nicolas (profil ~/.aubecv-postule/navigateur).
//
// Pourquoi : les outils mcp__aubenavigator__* de Claude Code ne parlent qu'au
// navigateur principal. Le serveur source ~/AubeNavigator/mcp/serveur.js (1.1.0)
// sait en piloter plusieurs (paramètre « navigateur ») ; ce script lui parle par stdin.
//
// Mode d'emploi
//   1. Ouvrir la seconde copie (si elle ne tourne pas ; vérifier d'abord que le robot
//      de candidatures d'AubeCV ne s'en sert pas : ps ax | grep aubecv-postule) :
//        AUBE_PROFILE="$HOME/.aubecv-postule/navigateur" \
//          /Applications/AubeNavigator.app/Contents/MacOS/AubeNavigator &
//   2. node tools/aubenav2.js navigateurs '{}'
//        -> « principal » et « aubecv-postule »
//   3. node tools/aubenav2.js ouvrir   '{"navigateur":"aubecv-postule","url":"https://www.facebook.com/groups/joins/"}'
//      node tools/aubenav2.js lire     '{"navigateur":"aubecv-postule","onglet":2,"mode":"elements"}'
//      node tools/aubenav2.js cliquer  '{"navigateur":"aubecv-postule","onglet":2,"ref":17}'
//      node tools/aubenav2.js executer @/chemin/appel.json     (arguments lus dans un fichier JSON)
//   4. Fermer la seconde copie à la fin (elle a été lancée par nous).
//
// Pièges vus le 2026-12-11 (Facebook) : cliquer par ref (pas par coordonnées) ; le texte
// d'une publication se pose par un évènement « paste » (DataTransfer) dans l'éditeur du
// dialogue « Créer une publication », puis on le relit avant « Publier » ; « executer » a une
// limite de 90 s. Jamais de rafale : quelques groupes par jour, règles du groupe lues avant.
"use strict";
const { spawn } = require("child_process");
const fs = require("fs");
const path = require("path");

const outil = process.argv[2];
if (!outil) { console.error("usage : node aubenav2.js <outil> '<json>' | @fichier.json"); process.exit(1); }
let brut = process.argv[3] || "{}";
if (brut.startsWith("@")) brut = fs.readFileSync(brut.slice(1), "utf8");
const args = JSON.parse(brut);
const serveur = process.env.AUBENAV_SERVEUR || path.join(process.env.HOME, "AubeNavigator", "mcp", "serveur.js");
const p = spawn("node", [serveur], { stdio: ["pipe", "pipe", "inherit"] });
let tampon = "";
const envoyer = (o) => p.stdin.write(JSON.stringify(o) + "\n");
const fin = setTimeout(() => { console.log(JSON.stringify({ erreur: "délai dépassé (100 s)" })); p.kill(); process.exit(2); }, 100000);
p.stdout.on("data", (d) => {
  tampon += d.toString("utf8");
  let i;
  while ((i = tampon.indexOf("\n")) >= 0) {
    const ligne = tampon.slice(0, i).trim(); tampon = tampon.slice(i + 1);
    if (!ligne) continue;
    let m; try { m = JSON.parse(ligne); } catch (_) { continue; }
    if (m.id === 1) {
      envoyer({ jsonrpc: "2.0", method: "notifications/initialized" });
      envoyer({ jsonrpc: "2.0", id: 2, method: "tools/call", params: { name: outil, arguments: args } });
    }
    if (m.id === 2) {
      clearTimeout(fin);
      if (m.error) console.log(JSON.stringify({ erreur: m.error }));
      else console.log(((m.result && m.result.content) || []).map((x) => x.text || "").join("\n"));
      p.kill(); process.exit(0);
    }
  }
});
envoyer({ jsonrpc: "2.0", id: 1, method: "initialize", params: { protocolVersion: "2024-11-05", capabilities: {}, clientInfo: { name: "aubenav2", version: "1" } } });
