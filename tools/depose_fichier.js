#!/usr/bin/env node
// depose_fichier.js : déposer un gros fichier du Mac dans un champ <input type=file>
// d'une page ouverte dans AubeNavigator (ex. un .aab dans la Google Play Console).
//
//   node tools/depose_fichier.js <navigateur> <onglet> <fichier> ['<sélecteur css>']
//
// Le pilotage refuse les appels de plus de 1 Mo : le fichier part en morceaux par
// l'outil « executer » du serveur MCP, l'empreinte SHA-256 est revérifiée dans la
// page, et le champ n'est rempli que si elle est identique. Ne clique sur rien.
"use strict";
const { spawn } = require("child_process");
const fs = require("fs"), path = require("path"), crypto = require("crypto");
const [nav, ong, fichier, sel = "input[type=file]"] = process.argv.slice(2);
if (!fichier) { console.error("usage : depose_fichier.js <navigateur> <onglet> <fichier> [sélecteur]"); process.exit(1); }
const p = spawn("node", [path.join(process.env.HOME, "AubeNavigator", "mcp", "serveur.js")], { stdio: ["pipe", "pipe", "inherit"] });
const attente = new Map(); let n = 0, tampon = "";
p.stdout.on("data", (d) => {
  tampon += d.toString("utf8"); let i;
  while ((i = tampon.indexOf("\n")) >= 0) {
    const l = tampon.slice(0, i).trim(); tampon = tampon.slice(i + 1);
    if (!l) continue; const m = JSON.parse(l); const f = attente.get(m.id);
    if (f) { attente.delete(m.id); f(m); }
  }
});
const rpc = (method, params) => new Promise((ok) => { const id = ++n; attente.set(id, ok); p.stdin.write(JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n"); });
async function executer(code) {
  const m = await rpc("tools/call", { name: "executer", arguments: { navigateur: nav, onglet: Number(ong), code } });
  const t = ((m.result && m.result.content) || []).map((x) => x.text).join("");
  if (m.error || (m.result && m.result.isError)) throw new Error(t || JSON.stringify(m.error));
  return JSON.parse(t).resultat;
}
(async () => {
  await rpc("initialize", { protocolVersion: "2024-11-05", capabilities: {}, clientInfo: { name: "depose", version: "1" } });
  p.stdin.write(JSON.stringify({ jsonrpc: "2.0", method: "notifications/initialized" }) + "\n");
  const o = fs.readFileSync(fichier), sha = crypto.createHash("sha256").update(o).digest("hex"), PAS = 690000;
  await executer("window.__depot=[]; return 1");
  for (let i = 0, k = 0; i < o.length; i += PAS, k++) {
    const r = await executer(`const b=atob("${o.subarray(i, i + PAS).toString("base64")}");const u=new Uint8Array(b.length);for(let j=0;j<b.length;j++)u[j]=b.charCodeAt(j);window.__depot[${k}]=u;return window.__depot.length`);
    if (r !== k + 1) throw new Error("morceau " + k + " perdu");
  }
  console.log(JSON.stringify(await executer(`
    const f=new File(window.__depot,${JSON.stringify(path.basename(fichier))},{type:"application/octet-stream"});delete window.__depot;
    const h=[...new Uint8Array(await crypto.subtle.digest("SHA-256",await f.arrayBuffer()))].map(x=>x.toString(16).padStart(2,"0")).join("");
    if(h!=="${sha}")return {erreur:"empreinte différente",h};
    const c=document.querySelectorAll(${JSON.stringify(sel)});if(c.length!==1)return {erreur:c.length+" champs trouvés"};
    const d=new DataTransfer();d.items.add(f);c[0].files=d.files;
    c[0].dispatchEvent(new Event("input",{bubbles:true}));c[0].dispatchEvent(new Event("change",{bubbles:true}));
    return {depose:f.name,octets:f.size,sha256:h}`)));
  p.kill(); process.exit(0);
})().catch((e) => { console.error("ÉCHEC", e.message); p.kill(); process.exit(2); });
