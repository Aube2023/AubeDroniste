// Le Hangar : scène 3D de la page templates/hangar.html.
// Les données viennent de hangar.scene() (hangar.py), dans #hangar-data.
// Tout ce que montre la scène existe aussi dans les onglets : sans WebGL, la page marche.
import * as THREE from '../vendor/three-0.161.0/three.module.min.js';
import { OrbitControls } from '../vendor/three-0.161.0/OrbitControls.js';

const page = document.querySelector('[data-hangar]');
const D = JSON.parse(document.getElementById('hangar-data').textContent);
const side = page.querySelector('.hgr-side');
const stage = page.querySelector('[data-stage]');
const canvas = page.querySelector('[data-canvas]');
const tagsBox = page.querySelector('[data-tags]');
const calme = matchMedia('(prefers-reduced-motion: reduce)').matches;
const L = 13, P = 15;                       // demi-largeur et demi-profondeur du bâtiment (m)

// ------------------------------------------------------------------ Onglets
const tabs = [...side.querySelectorAll('[role="tab"]')];
const panels = [...side.querySelectorAll('.hgr-panel')];
let scene3d = null;

function ouvrir(poste, { itemId = null, camera = true } = {}) {
  const panel = panels.find((p) => p.id === poste);
  if (panel) {
    panels.forEach((p) => p.classList.toggle('on', p === panel));
    tabs.forEach((a) => {
      const on = a.dataset.view === poste;
      a.setAttribute('aria-selected', on);
      a.tabIndex = on ? 0 : -1;
      if (on && a.parentNode.scrollWidth > a.parentNode.clientWidth) a.parentNode.scrollLeft = a.offsetLeft - 40;
    });
  }
  side.querySelectorAll('.is-hit').forEach((x) => x.classList.remove('is-hit'));
  if (itemId) {
    const li = side.querySelector(`[data-item="${itemId}"]`);
    if (li) { li.classList.add('is-hit'); panel.scrollTop = li.offsetTop - panel.offsetTop - 60; }
  }
  if (camera && scene3d) scene3d.aller(poste);
}

side.classList.add('js-hgr');
page.addEventListener('click', (e) => {
  const v = e.target.closest('[data-view]');
  if (v) { e.preventDefault(); ouvrir(v.dataset.view); }
  const z = e.target.closest('[data-zoom]');
  if (z && scene3d) scene3d.zoom(Number(z.dataset.zoom));
});
side.querySelector('[role="tablist"]').addEventListener('keydown', (e) => {
  const pas = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
  if (!pas) return;
  const sens = document.documentElement.dir === 'rtl' ? -pas : pas;
  const i = (tabs.indexOf(document.activeElement) + sens + tabs.length) % tabs.length;
  tabs[i].focus();
  ouvrir(tabs[i].dataset.view);
});

// ------------------------------------------------------------------ Textures dessinées
function toile(w, h, dessin, { couleur = true } = {}) {
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  const x = c.getContext('2d');
  x.direction = document.documentElement.dir || 'ltr';
  dessin(x, w, h);
  const t = new THREE.CanvasTexture(c);
  if (couleur) t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  return t;
}
const POLICE = "'Plus Jakarta Sans', Inter, system-ui, sans-serif";
function ecrire(x, texte, cx, cy, max, taille, { gras = 700, couleur = '#fff', aligne = 'center' } = {}) {
  let s = taille;
  do { x.font = `${gras} ${s}px ${POLICE}`; s -= 2; } while (x.measureText(texte).width > max && s > taille * 0.45);
  let t = texte;
  while (x.measureText(t).width > max && t.length > 2) t = t.slice(0, -2).trimEnd() + '…';
  x.fillStyle = couleur; x.textAlign = aligne; x.textBaseline = 'middle';
  x.fillText(t, cx, cy);
}
const repete = (t, rx, ry) => { t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(rx, ry); return t; };
const hasard = (n) => { const s = Math.sin(n * 127.1) * 43758.5453; return s - Math.floor(s); };   // le même à chaque visite
function grain(x, w, h, n, force, r = 1.6) {
  for (let i = 0; i < n; i++) {
    x.fillStyle = `rgba(${Math.random() > 0.5 ? '255,255,255' : '20,24,34'},${Math.random() * force})`;
    x.beginPath(); x.arc(Math.random() * w, Math.random() * h, Math.random() * r + 0.3, 0, 7); x.fill();
  }
}

// Chaque sol rend sa couleur et son poli (vert de la carte de rugosité : clair = mat).
const SOLS = {
  beton: [4, 5, 0.62, (x, w, h) => {
    x.fillStyle = '#a3a5a8'; x.fillRect(0, 0, w, h);
    for (let i = 0; i < 26; i++) {
      const g = x.createRadialGradient(0, 0, 0, 0, 0, 1), px = Math.random() * w, py = Math.random() * h, r = 60 + Math.random() * 170;
      g.addColorStop(0, `rgba(${Math.random() > 0.5 ? '214,214,212' : '110,113,120'},.16)`); g.addColorStop(1, 'rgba(128,128,128,0)');
      for (const dx of [-w, 0, w]) for (const dy of [-h, 0, h]) { x.save(); x.translate(px + dx, py + dy); x.scale(r, r * 0.7); x.fillStyle = g; x.fillRect(-1, -1, 2, 2); x.restore(); }
    }
    grain(x, w, h, 9000, 0.09);
    x.strokeStyle = 'rgba(38,42,52,.55)'; x.lineWidth = 3; x.strokeRect(0, 0, w, h);
    x.strokeStyle = 'rgba(255,255,255,.16)'; x.lineWidth = 1; x.strokeRect(3, 3, w - 6, h - 6);
  }],
  bois: [5, 6, 0.55, (x, w, h) => {
    const teintes = ['#9a6f47', '#a67a50', '#8e643e', '#ad835a', '#97704c'];
    for (let r = 0; r < 8; r++) for (let k = -1; k < 5; k++) {
      const d = ((r * 97) % 256), X = k * 256 + d, Y = r * (h / 8), H = h / 8;
      x.fillStyle = teintes[(r * 3 + k * 2 + 10) % 5]; x.fillRect(X, Y, 256, H);
      for (let n = 0; n < 9; n++) { x.strokeStyle = `rgba(58,32,12,${0.06 + Math.random() * 0.12})`; x.lineWidth = 0.6 + Math.random() * 1.4; const y = Y + Math.random() * H; x.beginPath(); x.moveTo(X, y); x.bezierCurveTo(X + 80, y + 4 - Math.random() * 8, X + 170, y + 4 - Math.random() * 8, X + 256, y); x.stroke(); }
      x.strokeStyle = 'rgba(36,20,8,.6)'; x.lineWidth = 2; x.strokeRect(X, Y, 256, H);
    }
  }],
  damier: [6, 7, 0.4, (x, w, h) => {
    for (const [i, j] of [[0, 0], [1, 0], [0, 1], [1, 1]]) {
      x.fillStyle = (i + j) % 2 ? '#d8dade' : '#3b404c'; x.fillRect(i * w / 2, j * h / 2, w / 2, h / 2);
      x.strokeStyle = 'rgba(20,22,30,.5)'; x.lineWidth = 2; x.strokeRect(i * w / 2, j * h / 2, w / 2, h / 2);
    }
    grain(x, w, h, 2600, 0.05);
  }],
};
const poli = (rx, ry, base) => repete(toile(512, 512, (x, w, h) => {
  const v = Math.round(base * 255); x.fillStyle = `rgb(${v},${v},${v})`; x.fillRect(0, 0, w, h);
  for (let i = 0; i < 46; i++) {
    const g = x.createRadialGradient(0, 0, 0, 0, 0, 1), r = 30 + Math.random() * 110;
    g.addColorStop(0, `rgba(${Math.random() > 0.4 ? '255,255,255' : '40,40,40'},.22)`); g.addColorStop(1, 'rgba(128,128,128,0)');
    x.save(); x.translate(Math.random() * w, Math.random() * h); x.scale(r, r * 0.55); x.fillStyle = g; x.fillRect(-1, -1, 2, 2); x.restore();
  }
}, { couleur: false }), rx, ry);

// Tôle nervurée : le relief est dans la carte de normales. sens 'u' = nervures debout, 'v' = en travers de la voûte.
function tole(sens, n) {
  const N = 256, h = (t) => { const p = ((t % 1) + 1) % 1; return THREE.MathUtils.smoothstep(p, 0.1, 0.24) - THREE.MathUtils.smoothstep(p, 0.6, 0.74); };
  const dim = sens === 'u' ? [N, 4] : [4, N];
  const bande = (f, o) => toile(...dim, (x) => { for (let i = 0; i < N; i++) { x.fillStyle = f(i / N); sens === 'u' ? x.fillRect(i, 0, 1, 4) : x.fillRect(0, N - 1 - i, 4, 1); } }, o);
  const relief = bande((t) => {
    const d = -(h(t + 0.01) - h(t - 0.01)) * 2.6, l = Math.hypot(d, 1), c = (v) => Math.round((v / l * 0.5 + 0.5) * 255);
    return sens === 'u' ? `rgb(${c(d)},128,${c(1)})` : `rgb(128,${c(d)},${c(1)})`;
  }, { couleur: false });
  const teinte = bande((t) => { const v = Math.round(214 + h(t) * 41); return `rgb(${v},${v},${v})`; });
  const r = sens === 'u' ? [n, 1] : [1, n];
  return { map: repete(teinte, ...r), normalMap: repete(relief, ...r) };
}
const boisTex = () => toile(512, 256, (x, w, h) => {
  x.fillStyle = '#b58a5e'; x.fillRect(0, 0, w, h);
  for (let n = 0; n < 90; n++) { x.strokeStyle = `rgba(${Math.random() > 0.5 ? '92,56,24' : '222,184,136'},${0.05 + Math.random() * 0.13})`; x.lineWidth = 0.6 + Math.random() * 2.2; const y = Math.random() * h; x.beginPath(); x.moveTo(0, y); x.bezierCurveTo(170, y + 9 - Math.random() * 18, 340, y + 9 - Math.random() * 18, w, y); x.stroke(); }
  for (const y of [64, 128, 192]) { x.fillStyle = 'rgba(52,30,12,.4)'; x.fillRect(0, y, w, 1.5); }
});
const carboneTex = () => repete(toile(32, 32, (x) => {
  for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) { const g = x.createLinearGradient(i * 8, j * 8, i * 8 + ((i + j) % 2 ? 8 : 0), j * 8 + ((i + j) % 2 ? 0 : 8)); g.addColorStop(0, '#15181d'); g.addColorStop(0.5, '#353a42'); g.addColorStop(1, '#15181d'); x.fillStyle = g; x.fillRect(i * 8, j * 8, 8, 8); }
}), 3, 3);
const degrade = (rond) => toile(128, 128, (x) => {
  const g = rond ? x.createRadialGradient(64, 64, 4, 64, 64, 64) : x.createLinearGradient(0, 0, 0, 128);
  g.addColorStop(0, 'rgba(255,255,255,1)'); g.addColorStop(0.45, 'rgba(255,255,255,.42)'); g.addColorStop(1, 'rgba(255,255,255,0)');
  x.fillStyle = g; x.fillRect(0, 0, 128, 128);
});

const LUMIERES = {
  aube: { ciel: ['#2b4384', '#7d7fbf', '#e9a58f', '#ffdcb0'], nuage: '255,206,190', hemi: ['#dfe4ff', '#8d8078', 0.75], soleil: ['#ffc796', 3.1, [-13, 10, 25]], lampe: 60, reflet: 0.75, sol: '#74796c', piste: '#62646d', monts: ['#6c6795', '#3d4260'] },
  jour: { ciel: ['#2f73c4', '#74aee4', '#c3def2', '#e8f3fa'], nuage: '255,255,255', hemi: ['#ffffff', '#a09c92', 1.0], soleil: ['#fff3df', 3.8, [13, 19, 23]], lampe: 14, reflet: 1, sol: '#6f8a57', piste: '#85878a', monts: ['#8ba8bd', '#3f5e49'] },
  nuit: { ciel: ['#040712', '#0a1230', '#182552', '#2c3a70'], nuage: '70,86,140', hemi: ['#7086cc', '#191a22', 0.3], soleil: ['#a9bcff', 0.65, [-12, 18, 20]], lampe: 165, reflet: 0.3, sol: '#1e2430', piste: '#2b2e3a', monts: ['#141c3c', '#0a0e1e'], etoiles: true },
};
// Ciel panoramique : dégradé, nuages, deux lignes de montagnes et une lisière d'épinettes.
const cielTex = (lu) => toile(innerWidth < 900 ? 2048 : 4096, 1024, (x, w, h) => {
  const g = x.createLinearGradient(0, 0, 0, h);
  lu.ciel.forEach((k, i) => g.addColorStop([0.05, 0.3, 0.45, 0.505][i], k));
  x.fillStyle = g; x.fillRect(0, 0, w, h);
  if (lu.etoiles) for (let i = 0; i < 900; i++) { x.fillStyle = `rgba(255,255,255,${hasard(i) * 0.8})`; x.fillRect(hasard(i + 0.3) * w, hasard(i + 0.7) ** 1.4 * h * 0.46, w / 1900, 1); }
  for (let i = 0; i < 26; i++) {
    const cx = hasard(i + 11) * w, cy = h * (0.27 + hasard(i + 23) * 0.185), L0 = 90 + hasard(i + 31) * 260;
    for (let k = 0; k < 26; k++) {
      const px = cx + (hasard(i * 40 + k) - 0.5) * L0 * 2, py = cy + (hasard(i * 41 + k) - 0.5) * 18, r = 24 + hasard(i * 42 + k) * 62;
      const n = x.createRadialGradient(0, 0, 0, 0, 0, 1); n.addColorStop(0, `rgba(${lu.nuage},.13)`); n.addColorStop(1, `rgba(${lu.nuage},0)`);
      x.save(); x.translate(px, py); x.scale(r * 1.9, r * 0.36); x.fillStyle = n; x.fillRect(-1, -1, 2, 2); x.restore();
    }
  }
  // Un grain très fin casse les bandes du dégradé.
  const g8 = document.createElement('canvas'); g8.width = g8.height = 256;
  const c8 = g8.getContext('2d'), d8 = c8.createImageData(256, 256);
  for (let i = 0; i < d8.data.length; i += 4) { d8.data.fill(Math.random() * 255, i, i + 3); d8.data[i + 3] = 4; }
  c8.putImageData(d8, 0, 0); x.fillStyle = x.createPattern(g8, 'repeat'); x.fillRect(0, 0, w, h);
  const crete = (couleur, base, amp, f, ph) => { x.fillStyle = couleur; x.beginPath(); x.moveTo(0, h); for (let i = 0; i <= w; i += 6) { const a = i / w * Math.PI * 2; x.lineTo(i, h * base - amp * (0.5 + 0.28 * Math.sin(a * f + ph) + 0.16 * Math.sin(a * f * 2 + ph * 2) + 0.09 * Math.sin(a * f * 5 + 1) + 0.04 * Math.sin(a * f * 13))); } x.lineTo(w, h); x.fill(); };
  crete(lu.monts[0], 0.505, 74, 5, 1.2);
  x.globalAlpha = 0.55; crete(lu.monts[1], 0.507, 40, 7, 3.1); x.globalAlpha = 1;
  x.fillStyle = lu.monts[1];
  for (let i = 0, px = 0; px < w; i++) { const a = 11 + hasard(i + 0.9) * 17; px += 3 + hasard(i + 0.1) * 6; x.beginPath(); x.moveTo(px - a * 0.24, h * 0.52); x.lineTo(px, h * 0.507 - a); x.lineTo(px + a * 0.24, h * 0.52); x.fill(); }
  x.fillRect(0, h * 0.506, w, h * 0.03);
});

// ------------------------------------------------------------------ Matières et formes
const mat = (couleur, o = {}) => new THREE.MeshStandardMaterial({ color: couleur, roughness: 0.6, metalness: 0, ...o });
const M = {
  sombre: mat('#2a2e37', { roughness: 0.5 }), noir: mat('#111318', { roughness: 0.36 }), caout: mat('#1a1b1e', { roughness: 0.95 }),
  acier: mat('#a8adb5', { metalness: 0.85, roughness: 0.36 }), poutre: mat('#7e858f', { metalness: 0.55, roughness: 0.5 }), chrome: mat('#e3e6ea', { metalness: 1, roughness: 0.16 }),
  blanc: mat('#eceef1', { roughness: 0.42 }), bois: mat('#ffffff', { map: boisTex(), roughness: 0.55 }), indigo: mat('#4257b2'), marine: mat('#0d2a48'),
  rouge: mat('#b3261e', { roughness: 0.32, metalness: 0.25 }), orange: mat('#ec6a1c', { roughness: 0.6 }), jaune: mat('#f2b921', { roughness: 0.55 }), olive: mat('#59603f', { roughness: 0.7 }),
  carton: mat('#b48d5f', { roughness: 0.95 }), cuivre: mat('#c07a45', { metalness: 1, roughness: 0.35 }), carbone: mat('#ffffff', { map: carboneTex(), roughness: 0.34, metalness: 0.2 }),
  lentille: mat('#0a1226', { roughness: 0.04, metalness: 0.6 }), argile: mat('#a9abb0', { roughness: 0.95 }), papier: mat('#f4f2ec', { roughness: 0.9 }),
  verre: new THREE.MeshStandardMaterial({ color: '#dcecfa', transparent: true, opacity: 0.2, roughness: 0.05, metalness: 0.2, side: THREE.DoubleSide, depthWrite: false }),
  plan: new THREE.MeshBasicMaterial({ color: '#3f9df0', transparent: true, opacity: 0.16, depthWrite: false }),
  trait: new THREE.LineBasicMaterial({ color: '#8fd0ff', transparent: true, opacity: 0.85 }),
  souffle: new THREE.MeshBasicMaterial({ color: '#20242f', transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false }),
  ledV: new THREE.MeshBasicMaterial({ color: '#3dff9a', toneMapped: false }), ledR: new THREE.MeshBasicMaterial({ color: '#ff4a3d', toneMapped: false }), ledB: new THREE.MeshBasicMaterial({ color: '#7cc4ff', toneMapped: false }),
  tube: new THREE.MeshBasicMaterial({ color: '#fff3dc', toneMapped: false }),
};
M.bois.map.wrapS = M.bois.map.wrapT = THREE.RepeatWrapping;
const OMBRE = new THREE.MeshBasicMaterial({ color: '#05070d', map: degrade(true), transparent: true, opacity: 0.5, depthWrite: false });

function piece(geo, m, x = 0, y = 0, z = 0, ombre = true) {
  const o = new THREE.Mesh(geo, m);
  o.position.set(x, y, z);
  o.castShadow = ombre; o.receiveShadow = true;
  return o;
}
const boite = (w, h, d, m, x, y, z) => piece(new THREE.BoxGeometry(w, h, d), m, x, y, z);
const tube = (r, h, m, x, y, z, r2 = r, n = 24) => piece(new THREE.CylinderGeometry(r2, r, h, n), m, x, y, z);
const ecran = (w, h, map, x, y, z) => piece(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ map, toneMapped: false }), x, y, z, false);
// Volume aux angles arrondis (superellipsoïde) : coques, coussins, valises.
function galet(w, h, d, m, x = 0, y = 0, z = 0, n = 4) {
  const g = new THREE.SphereGeometry(1, 36, 24), p = g.attributes.position, nn = g.attributes.normal, v = new THREE.Vector3();
  for (let i = 0; i < p.count; i++) {
    v.fromBufferAttribute(p, i);
    v.multiplyScalar((Math.abs(v.x) ** n + Math.abs(v.y) ** n + Math.abs(v.z) ** n) ** (-1 / n));
    p.setXYZ(i, v.x * w / 2, v.y * h / 2, v.z * d / 2);
    v.set(Math.sign(v.x) * Math.abs(v.x) ** (n - 1) / w, Math.sign(v.y) * Math.abs(v.y) ** (n - 1) / h, Math.sign(v.z) * Math.abs(v.z) ** (n - 1) / d).normalize();
    nn.setXYZ(i, v.x, v.y, v.z);
  }
  return piece(g, m, x, y, z);
}
// Caisse aux arêtes arrondies : meubles, valises, cartons.
function caisse(w, h, d, r, m, x = 0, y = 0, z = 0) {
  const g = new THREE.BoxGeometry(w, h, d, 6, 6, 6), p = g.attributes.position, nn = g.attributes.normal, v = new THREE.Vector3(), c = new THREE.Vector3();
  const demi = [w / 2, h / 2, d / 2];
  for (let i = 0; i < p.count; i++) {
    v.fromBufferAttribute(p, i);
    ['x', 'y', 'z'].forEach((a, k) => {
      const t = Math.round((v[a] / demi[k] + 1) * 3), bord = demi[k] - r;
      v[a] = [-demi[k], -bord - r * 0.45, -bord, 0, bord, bord + r * 0.45, demi[k]][t];
      c[a] = THREE.MathUtils.clamp(v[a], -bord, bord);
    });
    v.sub(c).normalize(); nn.setXYZ(i, v.x, v.y, v.z);
    p.setXYZ(i, c.x + v.x * r, c.y + v.y * r, c.z + v.z * r);
  }
  return piece(g, m, x, y, z);
}
// Plaque aux coins ronds, tranche biseautée : téléphones, écrans, plateaux.
function dalle(w, h, e, r, m, x = 0, y = 0, z = 0) {
  const s = new THREE.Shape(), b = Math.min(e * 0.22, 0.02), W = w / 2 - b, H = h / 2 - b;
  s.moveTo(-W + r, -H); s.lineTo(W - r, -H); s.absarc(W - r, -H + r, r, -Math.PI / 2, 0); s.lineTo(W, H - r); s.absarc(W - r, H - r, r, 0, Math.PI / 2); s.lineTo(-W + r, H); s.absarc(-W + r, H - r, r, Math.PI / 2, Math.PI); s.lineTo(-W, -H + r); s.absarc(-W + r, -H + r, r, Math.PI, Math.PI * 1.5);
  const g = new THREE.ExtrudeGeometry(s, { depth: e - 2 * b, bevelSize: b, bevelThickness: b, bevelSegments: 2, curveSegments: 8 });
  g.translate(0, 0, -e / 2 + b);
  return piece(g, m, x, y, z);
}
// Tige entre deux points : bras, pieds, câbles tendus.
function tige(a, b, r1, m, r2 = r1, n = 14) {
  const A = new THREE.Vector3(...a), B = new THREE.Vector3(...b), d = B.clone().sub(A);
  const o = piece(new THREE.CylinderGeometry(r2, r1, d.length(), n), m);
  o.position.copy(A).addScaledVector(d, 0.5);
  o.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), d.normalize());
  return o;
}
function ombreSol(w, d, x, z, force = 1) {
  const m = force === 1 ? OMBRE : Object.assign(OMBRE.clone(), { opacity: OMBRE.opacity * force });
  const o = piece(new THREE.PlaneGeometry(w, d).rotateX(-Math.PI / 2), m, x, 0.008, z, false);
  o.renderOrder = 1; o.userData.seul = true;
  return o;
}

// Réunit les pièces fixes d'un groupe par matière : dix fois moins d'appels de dessin.
function fondre(groupe) {
  groupe.updateMatrixWorld(true);
  const inverse = groupe.matrixWorld.clone().invert(), lots = new Map();
  (function visite(o) {
    if (o !== groupe && o.userData.seul) return;
    if (o.isMesh && !o.material.map?.isCanvasTexture || o.isMesh && [M.bois, M.carbone].includes(o.material)) {
      const k = `${o.material.uuid}${o.castShadow}`;
      if (!lots.has(k)) lots.set(k, []);
      lots.get(k).push(o);
    }
    o.children.forEach(visite);
  })(groupe);
  for (const lot of lots.values()) {
    if (lot.length < 2 || lot.some((o) => o.children.length)) continue;
    const geos = lot.map((o) => { const g = o.geometry.index ? o.geometry.toNonIndexed() : o.geometry.clone(); return g.applyMatrix4(inverse.clone().multiply(o.matrixWorld)); });
    const f = new THREE.BufferGeometry();
    for (const [nom, t] of [['position', 3], ['normal', 3], ['uv', 2]]) {
      const tout = new Float32Array(geos.reduce((s, g) => s + g.attributes[nom].array.length, 0));
      let i = 0; for (const g of geos) { tout.set(g.attributes[nom].array, i); i += g.attributes[nom].array.length; }
      f.setAttribute(nom, new THREE.BufferAttribute(tout, t));
    }
    groupe.add(piece(f, lot[0].material, 0, 0, 0, lot[0].castShadow));
    lot.forEach((o) => { o.removeFromParent(); o.geometry.dispose(); });
  }
  return groupe;
}

// ------------------------------------------------------------------ Drones
const helices = [];
function pale(r) {      // une pale vrillée, large au tiers, fine au bout
  const s = new THREE.Shape(); s.moveTo(0, -0.03 * r); s.bezierCurveTo(r * 0.2, -0.1 * r, r * 0.4, -0.12 * r, r * 0.96, -0.035 * r); s.quadraticCurveTo(r, 0, r * 0.96, 0.02 * r); s.bezierCurveTo(r * 0.5, 0.07 * r, r * 0.2, 0.05 * r, 0, 0.03 * r);
  const g = new THREE.ExtrudeGeometry(s, { depth: 0.006, bevelEnabled: false, curveSegments: 10 }).rotateX(-Math.PI / 2), p = g.attributes.position;
  for (let i = 0; i < p.count; i++) { const a = 0.42 - 0.34 * Math.min(p.getX(i) / r, 1), y = p.getY(i), z = p.getZ(i); p.setY(i, y * Math.cos(a) - z * Math.sin(a)); p.setZ(i, y * Math.sin(a) + z * Math.cos(a)); }
  g.computeVertexNormals();
  return g;
}
function helice(r, x, y, z, m = M.noir) {
  const g = new THREE.Group(), geo = pale(r);
  const a = piece(geo, m), b = piece(geo, m); b.rotation.y = Math.PI;
  const flou = piece(new THREE.CircleGeometry(r, 32).rotateX(-Math.PI / 2), M.souffle, 0, 0.004, 0, false);
  g.add(a, b, tube(r * 0.07, 0.035, M.acier, 0, 0.008, 0, r * 0.045, 14), flou);
  g.position.set(x, y, z); g.rotation.y = hasard(x * 7 + z * 13 + r) * 6.28;
  g.userData.seul = true;
  helices.push(g);
  return g;
}
function moteur(g, x, y, z, t = 1) {
  g.add(tube(0.05 * t, 0.045 * t, M.noir, x, y, z), tube(0.044 * t, 0.018 * t, M.cuivre, x, y + 0.03 * t, z), tube(0.054 * t, 0.05 * t, M.acier, x, y + 0.063 * t, z, 0.048 * t));
  return y + 0.1 * t;
}
function nacelle(g, y, z, t = 1) {
  g.add(tube(0.045 * t, 0.05 * t, M.sombre, 0, y + 0.1 * t, z), galet(0.16 * t, 0.035 * t, 0.06 * t, M.sombre, 0, y + 0.075 * t, z), galet(0.03 * t, 0.14 * t, 0.06 * t, M.sombre, 0.085 * t, y + 0.015 * t, z));
  g.add(galet(0.135 * t, 0.12 * t, 0.15 * t, M.noir, 0, y - 0.01 * t, z + 0.01 * t, 5));
  const o = tube(0.042 * t, 0.05 * t, M.sombre, 0, y - 0.005 * t, z + 0.095 * t); o.rotation.x = Math.PI / 2;
  const l = tube(0.034 * t, 0.012 * t, M.lentille, 0, y - 0.005 * t, z + 0.122 * t); l.rotation.x = Math.PI / 2;
  g.add(o, l);
}
function voilure(envergure, corde, m, { effile = 0.62, fleche = 0.14 } = {}) {      // demi-ailes au profil galbé
  const s = new THREE.Shape(); s.moveTo(-corde * 0.5, 0); s.bezierCurveTo(-corde * 0.48, corde * 0.1, -corde * 0.1, corde * 0.115, corde * 0.5, 0.004); s.lineTo(corde * 0.5, -0.004); s.bezierCurveTo(0, -corde * 0.025, -corde * 0.42, -corde * 0.045, -corde * 0.5, 0);
  const G = new THREE.Group();
  for (const c of [1, -1]) {
    const g = new THREE.ExtrudeGeometry(s, { depth: envergure / 2, bevelEnabled: false, steps: 6, curveSegments: 14 }), p = g.attributes.position;
    for (let i = 0; i < p.count; i++) { const k = p.getZ(i) / (envergure / 2), e = 1 - (1 - effile) * k; p.setXYZ(i, p.getX(i) * e + fleche * k * corde, p.getY(i) * e + k * 0.05, p.getZ(i)); }
    g.rotateY(Math.PI / 2);
    if (c < 0) { g.scale(-1, 1, 1); const ix = g.attributes.position.array; for (let i = 0; i < ix.length; i += 9) for (let k = 0; k < 3; k++) { const t = ix[i + k]; ix[i + k] = ix[i + 6 + k]; ix[i + 6 + k] = t; } }
    g.computeVertexNormals();
    G.add(piece(g, m));
  }
  return G;
}
const TEINTES = { micro: '#cfd3d8', pro_camera: '#8b9097', cinema: '#1d2025', rtk: '#eceef0', agri: '#e9ebe6', inspection: '#3d424a', livraison: '#e7e9ec', vtol: '#f1f2f3' };
// Appareils d'environ 1,6 m d'envergure ; l'échelle se règle ensuite. L'avant est vers +z.
function appareil(categorie) {
  const g = new THREE.Group(), coque = mat(TEINTES[categorie] || '#8b9097', { roughness: 0.38 });
  if (categorie === 'vtol') {
    const y = 0.4, prof = [[0, -0.72], [0.035, -0.68], [0.055, -0.5], [0.1, -0.2], [0.125, 0.1], [0.12, 0.4], [0.085, 0.62], [0.04, 0.73], [0, 0.755]].map(([r, h]) => new THREE.Vector2(r, h));
    const f = piece(new THREE.LatheGeometry(new THREE.SplineCurve(prof).getPoints(40).map((p) => new THREE.Vector2(Math.max(p.x, 0), p.y)), 28).rotateX(Math.PI / 2), coque, 0, y, 0); g.add(f);
    const aile = voilure(2.5, 0.36, coque); aile.position.set(0, y + 0.09, 0.04); aile.rotation.y = Math.PI; g.add(aile);
    for (const s of [-1, 1]) {
      const v = voilure(0.62, 0.2, s < 0 ? M.orange : coque, { fleche: 0.3 }); v.children[s < 0 ? 0 : 1].removeFromParent(); v.position.set(0, y + 0.05, -0.62); v.rotation.set(0, Math.PI, s * 0.62); g.add(v);
      g.add(tige([s * 0.6, y + 0.08, -0.6], [s * 0.6, y + 0.08, 0.6], 0.027, M.carbone));
      for (const z of [-0.55, 0.55]) g.add(helice(0.3, s * 0.6, moteur(g, s * 0.6, y + 0.12, z, 0.85), z));
      for (const z of [-0.28, 0.34]) g.add(tige([s * 0.06, y - 0.08, z], [s * 0.26, 0.02, z], 0.012, M.carbone));
      g.add(tige([s * 0.26, 0.02, -0.4], [s * 0.26, 0.02, 0.46], 0.014, M.caout));
      const led = tube(0.014, 0.02, s > 0 ? M.ledV : M.ledR, s * 1.24, y + 0.15, 0.03); led.castShadow = false; g.add(led);
    }
    const nez = tube(0.03, 0.05, M.lentille, 0, y - 0.09, 0.42); g.add(nez);
    return fondre(g);
  }
  if (categorie === 'loisir') {        // FPV : châssis de carbone, caméra d'action, batterie sanglée
    const y = 0.13;
    for (const s of [-1, 1]) for (const z of [-1, 1]) {
      const x0 = s * 0.44, z0 = z * 0.42, b = dalle(0.62, 0.075, 0.03, 0.02, M.carbone); b.rotation.set(-Math.PI / 2, 0, -Math.atan2(z0, x0)); b.position.set(x0 / 2, y, z0 / 2); g.add(b);
      g.add(helice(0.29, x0, moteur(g, x0, y + 0.035, z0, 0.95), z0, z > 0 ? M.orange : M.noir), tube(0.02, 0.09, M.caout, x0, 0.07, z0));
      for (const k of [-0.13, 0.17]) g.add(tube(0.011, 0.13, M.acier, s * 0.055, y + 0.08, k));
    }
    g.add(dalle(0.17, 0.5, 0.022, 0.05, M.carbone, 0, y, 0), dalle(0.15, 0.44, 0.018, 0.05, M.carbone, 0, y + 0.15, 0));
    g.children.slice(-2).forEach((o) => { o.rotation.x = -Math.PI / 2; });
    g.add(boite(0.1, 0.05, 0.12, M.indigo, 0, y + 0.045, 0), caisse(0.13, 0.1, 0.27, Math.min(0.13, 0.1, 0.27) * 0.16, M.noir, 0, y + 0.215, -0.04), boite(0.14, 0.012, 0.05, M.jaune, 0, y + 0.268, -0.04));
    const c = galet(0.12, 0.09, 0.07, M.sombre, 0, y + 0.225, 0.19, 6); c.rotation.x = -0.45; const l = tube(0.03, 0.02, M.lentille, 0, y + 0.243, 0.228); l.rotation.x = 1.12;
    const l2 = tube(0.026, 0.05, M.lentille, 0, y + 0.075, 0.25); l2.rotation.x = 1.2;
    g.add(c, l, l2, tige([0.03, y + 0.15, -0.24], [0.07, y + 0.34, -0.36], 0.007, M.caout), tube(0.022, 0.05, M.orange, 0.072, y + 0.355, -0.367));
    return fondre(g);
  }
  const gros = ['agri', 'livraison', 'cinema'].includes(categorie), haut = categorie === 'micro' || categorie === 'pro_camera' ? 0.24 : gros ? 0.62 : 0.52;
  const n = gros ? 6 : 4, bras = gros ? 0.84 : 0.7, r = gros ? 0.37 : 0.39, petit = haut < 0.3;
  g.add(galet(gros ? 0.5 : 0.31, 0.19, gros ? 0.56 : 0.64, coque, 0, haut, 0, 4.5), galet(gros ? 0.34 : 0.24, 0.08, gros ? 0.4 : 0.42, M.sombre, 0, haut + 0.095, -0.05, 5));
  for (let i = 0; i < 4; i++) { const d = boite(0.018, 0.006, 0.01, M.ledV, -0.045 + i * 0.03, haut + 0.137, -0.18); d.castShadow = false; g.add(d); }
  if (!gros) for (const s of [-1, 1]) { const c = tube(0.024, 0.014, M.lentille, s * 0.08, haut + 0.025, 0.312); c.rotation.x = Math.PI / 2; g.add(c); }
  for (let i = 0; i < n; i++) {
    const a = (i + 0.5) * (2 * Math.PI / n) + (n === 4 ? 0 : 0), x = Math.sin(a) * bras, z = Math.cos(a) * bras, y = haut + (petit ? 0.03 : 0.07);
    g.add(tige([Math.sin(a) * 0.16, haut + 0.01, Math.cos(a) * 0.19], [x, y, z], petit ? 0.04 : 0.032, petit ? coque : M.carbone, petit ? 0.028 : 0.03));
    if (!petit) g.add(tube(0.045, 0.09, M.sombre, Math.sin(a) * 0.3, haut + 0.03, Math.cos(a) * 0.3));
    const top = moteur(g, x, y + 0.03, z, gros ? 1.2 : 1);
    g.add(helice(r, x, top, z, M.noir));
    const led = tube(0.016, 0.014, z > 0 ? M.ledR : M.ledV, x, y - 0.03, z); led.castShadow = false; g.add(led);
    if (petit) g.add(tige([x, y - 0.02, z], [x, 0.01, z], 0.02, coque, 0.012));
  }
  if (!petit) for (const s of [-1, 1]) {
    const px = s * (gros ? 0.4 : 0.33);
    g.add(tige([px, 0.02, -0.36], [px, 0.02, 0.36], 0.019, M.carbone), tige([px, 0.02, -0.41], [px, 0.02, -0.3], 0.026, M.caout), tige([px, 0.02, 0.3], [px, 0.02, 0.41], 0.026, M.caout));
    for (const z of [-0.13, 0.13]) g.add(tige([s * 0.14, haut - 0.05, z], [px, 0.03, z * 1.3], 0.016, M.carbone));
  }
  if (categorie === 'agri') {
    g.add(galet(0.56, 0.32, 0.42, mat('#f3f5f1', { transparent: true, opacity: 0.82, roughness: 0.25 }), 0, haut - 0.24, -0.02, 5), tube(0.07, 0.04, M.sombre, 0, haut - 0.07, 0.12), galet(0.12, 0.12, 0.08, M.noir, 0, haut - 0.06, 0.31));
    for (const s of [-1, 1]) { g.add(tige([s * 0.1, haut - 0.34, -0.3], [s * 0.72, haut - 0.2, -0.42], 0.011, M.carbone)); for (const k of [0.36, 0.72]) g.add(tube(0.028, 0.08, M.jaune, s * k, haut - 0.3 + k * 0.06, -0.36 - k * 0.08, 0.018)); }
  } else if (categorie === 'livraison') g.add(caisse(0.42, 0.32, 0.46, Math.min(0.42, 0.32, 0.46) * 0.16, M.carton, 0, haut - 0.27, 0), boite(0.425, 0.325, 0.05, M.indigo, 0, haut - 0.27, 0), boite(0.16, 0.03, 0.2, M.sombre, 0, haut - 0.1, 0));
  else if (categorie === 'cinema') { nacelle(g, haut - 0.27, 0.16, 1.7); g.add(tube(0.07, 0.16, M.noir, 0, haut - 0.28, 0.42)); g.children.at(-1).rotation.x = Math.PI / 2; }
  else if (petit) nacelle(g, haut - 0.045, 0.27, 0.85);
  else nacelle(g, haut - 0.21, 0.24, 1.25);
  if (categorie === 'rtk' || categorie === 'inspection') g.add(tube(0.02, 0.1, M.sombre, 0.07, haut + 0.17, -0.22), tube(0.06, 0.035, M.blanc, 0.07, haut + 0.235, -0.22, 0.05));
  return fondre(g);
}

// Idée = plan bleu translucide ; en construction = maquette grise ; terminé = matières réelles.
function selonEtat(groupe, etat) {
  if (etat === 'done') return groupe;
  const faits = [];
  groupe.traverse((o) => { if (o.isMesh) faits.push(o); });
  faits.forEach((o) => {
    if (o.material === M.souffle) return;
    o.material = etat === 'idea' ? M.plan : M.argile;
    if (etat === 'idea') { o.castShadow = false; const l = new THREE.LineSegments(new THREE.EdgesGeometry(o.geometry, 32), M.trait); l.userData.seul = true; o.add(l); }
  });
  return groupe;
}

function plaque(texte, largeur = 1.9, fond = '#14233a') {
  const g = new THREE.Group(), h = largeur * 0.2;
  const t = toile(640, 128, (x, w, H) => { x.fillStyle = fond; x.fillRect(0, 0, w, H); ecrire(x, texte, w / 2, H / 2 + 3, w - 50, 58, { gras: 600 }); });
  g.add(dalle(largeur, h, 0.035, 0.03, M.sombre), piece(new THREE.PlaneGeometry(largeur - 0.05, h - 0.05), mat('#ffffff', { map: t, roughness: 0.9, emissive: '#ffffff', emissiveMap: t, emissiveIntensity: 0.35, envMapIntensity: 0.2 }), 0, 0, 0.0185, false));
  g.userData.seul = true;
  return g;
}

function telephone(titre, etat) {
  const g = new THREE.Group(), fini = etat === 'done', idee = etat === 'idea';
  const vue = toile(600, 1240, (x, w, h) => {
    x.fillStyle = idee ? '#0e1830' : '#f4f6fb'; x.beginPath(); x.roundRect(0, 0, w, h, 62); x.fill(); x.save(); x.clip();
    const d = x.createLinearGradient(0, 0, w, 400); d.addColorStop(0, fini ? '#3a4fb0' : idee ? '#173157' : '#8d93a0'); d.addColorStop(1, fini ? '#7a5fc4' : idee ? '#1d3f6e' : '#a4a9b5');
    x.fillStyle = d; x.fillRect(0, 0, w, 420);
    ecrire(x, '9:41', 92, 48, 200, 32, { gras: 600 }); x.fillStyle = '#0a0c12'; x.beginPath(); x.roundRect(w / 2 - 84, 22, 168, 48, 24); x.fill();
    x.fillStyle = 'rgba(255,255,255,.95)'; x.fillRect(w - 98, 36, 46, 24);
    ecrire(x, titre, w / 2, 262, w - 80, 78, { gras: 800 });
    for (let i = 0; i < 4; i++) {
      const y = 380 + i * 178; x.fillStyle = idee ? '#1a2a4b' : '#ffffff'; x.shadowColor = 'rgba(20,30,60,.16)'; x.shadowBlur = idee ? 0 : 18; x.beginPath(); x.roundRect(34, y, w - 68, 154, 30); x.fill(); x.shadowBlur = 0;
      x.fillStyle = fini ? ['#f2a23c', '#2f9bdb', '#1e7a6a', '#c2453a'][i] : idee ? '#2b4a7c' : '#b8bcc6'; x.beginPath(); x.roundRect(60, y + 32, 90, 90, 24); x.fill();
      x.fillStyle = idee ? '#2b4a7c' : '#c9cede'; x.beginPath(); x.roundRect(178, y + 46, 260 - i * 30, 22, 11); x.fill(); x.beginPath(); x.roundRect(178, y + 86, 330 - ((i * 47) % 120), 16, 8); x.fill();
    }
    x.fillStyle = idee ? '#101c38' : '#ffffff'; x.fillRect(0, h - 128, w, 128);
    for (let i = 0; i < 4; i++) { x.fillStyle = i ? '#b9bfce' : fini ? '#3a4fb0' : '#8d93a0'; x.beginPath(); x.arc(90 + i * 140, h - 74, 21, 0, 7); x.fill(); }
    x.restore();
  });
  const e = ecran(0.8, 1.655, vue, 0, 0.9, 0.0465); e.material.transparent = true;
  g.add(dalle(0.86, 1.72, 0.085, 0.1, M.chrome, 0, 0.9, 0), dalle(0.835, 1.695, 0.088, 0.095, M.noir, 0, 0.9, 0), e);
  g.add(dalle(0.62, 0.46, 0.04, 0.06, M.sombre, 0, 0.02, -0.06), tige([0, 0.03, -0.2], [0, 0.72, -0.05], 0.026, M.acier));
  g.children[3].rotation.x = -Math.PI / 2;
  return g;
}

// Une page web sur son écran, comme dans un navigateur.
function ecranWeb(titre, etat, w) {
  const h = w * 0.6, g = new THREE.Group(), fini = etat === 'done', idee = etat === 'idea';
  const vue = toile(1280, 768, (x, W, H) => {
    x.fillStyle = idee ? '#0e1830' : '#ffffff'; x.fillRect(0, 0, W, H);
    x.fillStyle = idee ? '#1a2a4b' : '#e4e7ee'; x.fillRect(0, 0, W, 62);
    ['#ed6a5e', '#f4bf4f', '#61c554'].forEach((c, i) => { x.fillStyle = fini ? c : '#9aa0ad'; x.beginPath(); x.arc(36 + i * 32, 31, 10, 0, 7); x.fill(); });
    x.fillStyle = idee ? '#0e1830' : '#ffffff'; x.beginPath(); x.roundRect(320, 13, 640, 36, 18); x.fill();
    const d = x.createLinearGradient(0, 62, W, 430); (fini ? ['#0f4c5c', '#1e7a6a', '#e9a96a'] : idee ? ['#16305a', '#1d3f6e', '#1d3f6e'] : ['#8d93a0', '#a4a9b5', '#bfc3cc']).forEach((c, i) => d.addColorStop(i / 2, c));
    x.fillStyle = d; x.fillRect(0, 62, W, 380);
    if (fini) { x.fillStyle = 'rgba(8,38,44,.55)'; x.beginPath(); x.moveTo(0, 442); for (let i = 0; i <= W; i += 20) x.lineTo(i, 380 - 46 * Math.sin(i / 170) - 22 * Math.sin(i / 61)); x.lineTo(W, 442); x.fill(); }
    ecrire(x, titre, W / 2, 214, W - 160, 104, { gras: 800 });
    x.fillStyle = 'rgba(255,255,255,.92)'; x.beginPath(); x.roundRect(W / 2 - 120, 300, 240, 58, 29); x.fill();
    for (let i = 0; i < 3; i++) { x.fillStyle = idee ? '#1a2a4b' : '#eef0f5'; x.beginPath(); x.roundRect(56 + i * 400, 486, 368, 236, 20); x.fill(); x.fillStyle = fini ? ['#8fc3d8', '#e8b98a', '#a9c9a4'][i] : idee ? '#2b4a7c' : '#c3c7d0'; x.beginPath(); x.roundRect(56 + i * 400, 486, 368, 134, 20); x.fill(); x.fillStyle = idee ? '#2b4a7c' : '#b9bfcc'; x.fillRect(80 + i * 400, 646, 210, 16); x.fillRect(80 + i * 400, 678, 290, 12); }
  });
  g.add(dalle(w + 0.09, h + 0.09, 0.07, 0.03, M.noir), ecran(w, h, vue, 0, 0, 0.0365));
  return g;
}

// La maquette ressemble au projet quand son nom le dit.
const FORMES = [['vtol', /\b(ailes?|avion|wing|plane|vtol|planeur|ala|avi[oó]n)\b/i], ['loisir', /\b(fpv|racer|racing|freestyle)\b/i], ['agri', /agri|pulv|spray|semis/i], ['livraison', /livr|deliver|levage|cargo|entrega|hexa/i], ['cinema', /cin[eé]|film/i]];
function objet(item) {
  if (item.kind === 'app') return telephone(item.title, item.status);
  const g = new THREE.Group();
  if (item.kind === 'drone') { const a = appareil((FORMES.find(([, re]) => re.test(item.title)) || [['rtk', 'inspection', 'pro_camera'][item.id % 3]])[0]); a.scale.setScalar(0.92); return selonEtat(a, item.status); }
  if (item.kind === 'course') {      // classeur ouvert sur un lutrin
    for (const s of [-1, 1]) { const p = dalle(0.58, 0.8, 0.05, 0.02, M.papier, s * 0.295, 0.45, 0.02); p.rotation.set(-0.75, s * -0.1, 0); g.add(p); }
    const dos = dalle(1.26, 0.88, 0.03, 0.03, M.marine, 0, 0.42, -0.02); dos.rotation.x = -0.75;
    g.add(dos, tige([-0.4, 0.02, 0.25], [-0.3, 0.55, -0.24], 0.018, M.acier), tige([0.4, 0.02, 0.25], [0.3, 0.55, -0.24], 0.018, M.acier), tige([0, 0.02, -0.4], [0, 0.6, -0.24], 0.018, M.acier));
  } else valise(g, 1.02, 0.52, 0.72, M.noir, 0, 0, 0);
  return selonEtat(fondre(g), item.status);
}
function valise(g, w, h, d, m, x, y, z) {      // caisse de transport étanche
  g.add(caisse(w, h * 0.6, d, Math.min(w, h * 0.6, d) * 0.16, m, x, y + h * 0.31, z), caisse(w, h * 0.42, d, Math.min(w, h * 0.42, d) * 0.16, m, x, y + h * 0.8, z), caisse(w * 1.02, h * 0.07, d * 1.02, Math.min(w * 1.02, h * 0.07, d * 1.02) * 0.16, M.caout, x, y + h * 0.6, z));
  for (const s of [-1, 1]) g.add(boite(0.1, h * 0.24, 0.03, M.acier, x + s * w * 0.3, y + h * 0.6, z + d * 0.5));
  g.add(tige([x - 0.14, y + h * 0.42, z + d * 0.55], [x + 0.14, y + h * 0.42, z + d * 0.55], 0.018, M.caout));
}

// ------------------------------------------------------------------ La scène
function monter() {
  const petit = innerWidth < 900;
  const rendu = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
  let finesse = Math.min(devicePixelRatio, petit ? 1.75 : 2);
  rendu.setPixelRatio(finesse);
  rendu.shadowMap.enabled = true;
  rendu.shadowMap.type = THREE.PCFSoftShadowMap;
  rendu.shadowMap.autoUpdate = false;           // la scène est fixe : l'ombre se refait quand quelque chose bouge
  rendu.toneMapping = THREE.ACESFilmicToneMapping;
  rendu.toneMappingExposure = 1.05;
  const monde = new THREE.Scene();
  const cam = new THREE.PerspectiveCamera(44, 1, 0.1, 420);

  const hemi = new THREE.HemisphereLight();
  const soleil = new THREE.DirectionalLight();
  soleil.castShadow = true;
  soleil.shadow.mapSize.setScalar(petit ? 1024 : 2048);
  Object.assign(soleil.shadow.camera, { left: -19, right: 19, top: 19, bottom: -19, near: 1, far: 75 });
  soleil.shadow.bias = -0.0005; soleil.shadow.normalBias = 0.035; soleil.shadow.radius = 5;
  soleil.target.position.set(0, 0, -2);
  monde.add(hemi, soleil, soleil.target);

  // Suspensions industrielles et leur halo
  const halo = new THREE.SpriteMaterial({ map: degrade(true), color: '#ffd9a0', transparent: true, blending: THREE.AdditiveBlending, depthWrite: false });
  const lampes = [], plafond = new THREE.Group();
  for (const [x, z] of [[-5.2, -8], [5.2, -8], [-5.2, 0], [5.2, 0], [-5.2, 8], [5.2, 8]]) {
    const cloche = piece(new THREE.LatheGeometry([[0.07, 0.5], [0.12, 0.42], [0.16, 0.3], [0.42, 0.12], [0.52, 0]].map(([r, h]) => new THREE.Vector2(r, h)), 32), Object.assign(M.sombre.clone(), { side: THREE.DoubleSide }), x, 6.1, z, false);
    const fil = tige([x, 6.6, z], [x, 8.4, z], 0.012, M.noir); fil.castShadow = false;
    const h = new THREE.Sprite(halo); h.position.set(x, 6.05, z); h.scale.setScalar(2.5);
    plafond.add(cloche, fil, piece(new THREE.CircleGeometry(0.44, 28).rotateX(Math.PI / 2), M.tube, x, 6.13, z, false), h);
  }
  monde.add(plafond);
  for (const z of [-7.5, 5]) { const p = new THREE.PointLight('#ffd9a8', 1, 32, 1.7); p.position.set(0, 5.7, z); lampes.push(p); monde.add(p); }

  // Dehors : terrain, tarmac, balises et manche à air
  const terrain = piece(new THREE.CircleGeometry(300, 64).rotateX(-Math.PI / 2), mat('#777', { roughness: 1, map: repete(toile(256, 256, (x, w, h) => { x.fillStyle = '#d9d9d9'; x.fillRect(0, 0, w, h); grain(x, w, h, 5000, 0.35, 2); }), 90, 90) }), 0, -0.06, 0, false);
  const piste = piece(new THREE.PlaneGeometry(44, 150).rotateX(-Math.PI / 2), mat('#777', { roughness: 0.92, map: repete(toile(512, 512, (x, w, h) => { x.fillStyle = '#dcdcdc'; x.fillRect(0, 0, w, h); grain(x, w, h, 14000, 0.28, 1.4); x.strokeStyle = 'rgba(30,30,36,.5)'; x.lineWidth = 2; x.strokeRect(0, 0, w, h); }), 6, 20) }), 0, -0.03, 72, false);
  const peinture = mat('#f2f2ee', { transparent: true, opacity: 0.85, roughness: 0.8 }), peintureJ = mat('#e6b21f', { transparent: true, opacity: 0.9, roughness: 0.8 });
  monde.add(terrain, piste);
  const abords = new THREE.Group();
  for (let i = 0; i < 9; i++) abords.add(piece(new THREE.PlaneGeometry(0.32, 3.2).rotateX(-Math.PI / 2), peintureJ, 0, -0.015, 22 + i * 6, false));
  for (const s of [-1, 1]) {
    abords.add(piece(new THREE.PlaneGeometry(0.2, 60).rotateX(-Math.PI / 2), peinture, s * 11.5, -0.015, 46, false));
    for (let i = 0; i < 6; i++) abords.add(tube(0.07, 0.16, M.ledB, s * 14.6, 0.06, 18 + i * 5, 0.05, 12));
  }
  abords.add(tige([18, 0, 9], [18, 5.6, 9], 0.06, M.blanc, 0.04));
  for (let i = 0; i < 5; i++) { const c = piece(new THREE.CylinderGeometry(0.34 - i * 0.045, 0.38 - i * 0.045, 0.46, 18, 1, true), i % 2 ? M.blanc : M.orange, 18.3 + i * 0.44, 5.42 - i * 0.05, 9); c.rotation.z = -Math.PI / 2 - 0.1; c.material = Object.assign(c.material.clone(), { side: THREE.DoubleSide }); abords.add(c); }
  monde.add(abords);

  // ---------------------------------------------------------------- Bâtiment
  const debout = tole('u', 44), travers = tole('v', 40);
  const matMur = new THREE.MeshStandardMaterial({ roughness: 0.5, metalness: 0.12, ...debout });
  const matToit = new THREE.MeshStandardMaterial({ roughness: 0.5, metalness: 0.12, side: THREE.DoubleSide, ...travers });
  const lisse = tole('u', 1); for (const t of Object.values(lisse)) t.repeat.set(0.55, 1);
  const matFond = new THREE.MeshStandardMaterial({ roughness: 0.75, ...lisse, normalScale: new THREE.Vector2(0.45, 0.45) });
  const matBas = new THREE.MeshStandardMaterial({ roughness: 0.7 });
  const matSol = new THREE.MeshStandardMaterial({ metalness: 0.02 });
  const sol = piece(new THREE.PlaneGeometry(2 * L, 2 * P).rotateX(-Math.PI / 2), matSol, 0, 0, 0, false);
  const coque = new THREE.Group();
  monde.add(sol, coque, boite(2 * L + 0.6, 0.14, 0.4, M.poutre, 0, -0.06, P + 0.1));
  // Ombres douces au pied des murs
  const pied = Object.assign(OMBRE.clone(), { map: degrade(false), opacity: 0.42 });
  for (const [w, x, z, r] of [[2 * L, 0, -P + 1, 0], [2 * P, -L + 1, 0, Math.PI / 2], [2 * P, L - 1, 0, -Math.PI / 2]]) { const o = piece(new THREE.PlaneGeometry(w, 2).rotateX(-Math.PI / 2).rotateY(r), pied, x, 0.006, z, false); o.renderOrder = 1; monde.add(o); }

  const vitrage = new THREE.MeshBasicMaterial({ toneMapped: false });
  function batir(style) {
    coque.traverse((o) => o.geometry && o.geometry.dispose());
    coque.clear();
    const forme = new THREE.Shape(), acier = new THREE.Group();
    const mur = (geo, m = matMur) => { const o = piece(geo, m, 0, 0, 0, false); coque.add(o); return o; };
    const barre = (a, b, e = 0.1) => { const o = tige(a, b, e, M.poutre, e, 8); o.castShadow = false; acier.add(o); };
    if (style === 'arche') {
      const arc = (z, r, e, m) => { const o = piece(new THREE.TorusGeometry(r, e, 10, 56, Math.PI), m, 0, 0, z, false); o.scale.y = 0.72; acier.add(o); };
      const o = mur(new THREE.CylinderGeometry(L, L, 2 * P, 72, 1, true, Math.PI / 2, Math.PI).rotateX(Math.PI / 2), matToit); o.scale.y = 0.72;
      for (let i = 0; i <= 6; i++) { arc(-P + i * 5, L - 0.12, 0.09, M.poutre); arc(-P + i * 5, L - 0.5, 0.05, M.poutre); }
      for (let k = 1; k < 8; k++) { const a = Math.PI * k / 8; barre([Math.cos(a) * (L - 0.3), Math.sin(a) * (L - 0.3) * 0.72, -P], [Math.cos(a) * (L - 0.3), Math.sin(a) * (L - 0.3) * 0.72, P], 0.035); }
      for (let i = 0; i <= 6; i++) for (let k = 0; k < 24; k++) { const p = (r, j) => [Math.cos(Math.PI * j / 24) * r, Math.sin(Math.PI * j / 24) * r * 0.72, -P + i * 5]; barre(p(L - 0.12, k), p(L - 0.5, k + 1), 0.022); }
      arc(P, L, 0.2, M.poutre);
      for (const s of [-1, 1]) acier.add(boite(0.5, 0.34, 2 * P, matBas, s * (L - 0.2), 0.17, 0));
      forme.absellipse(0, 0, L, L * 0.72, 0, Math.PI);
    } else {
      const bas = style === 'atelier' ? 5.6 : 4.6, faite = 9.2, vitre = style === 'verriere';
      const pente = Math.hypot(L, faite - bas), angle = Math.atan2(faite - bas, L);
      for (const s of [-1, 1]) {
        const cote = mur(new THREE.PlaneGeometry(2 * P, bas)); cote.rotation.y = -s * Math.PI / 2; cote.position.set(s * L, bas / 2, 0);
        const toit = mur(new THREE.PlaneGeometry(pente, 2 * P).rotateX(Math.PI / 2), vitre ? M.verre : matToit);
        toit.rotation.z = -s * angle; toit.position.set(s * L / 2, (bas + faite) / 2, 0);
        acier.add(boite(0.12, 0.9, 2 * P, matBas, s * (L - 0.05), 0.45, 0));
        for (let i = 0; i < 6; i++) {
          const z = -12.5 + i * 5, v = piece(new THREE.PlaneGeometry(3.7, 1.35), vitrage, s * (L - 0.05), bas - 1.05, z, false); v.rotation.y = -s * Math.PI / 2; coque.add(v);
          for (const k of [-1.85, 0, 1.85]) acier.add(boite(0.1, 1.45, 0.08, M.sombre, s * (L - 0.06), bas - 1.05, z + k));
          for (const k of [-0.7, 0.7]) acier.add(boite(0.1, 0.08, 3.78, M.sombre, s * (L - 0.06), bas - 1.05 + k, z));
        }
        for (let k = 0; k <= (vitre ? 5 : 4); k++) { const t = k / (vitre ? 5 : 4); barre([s * L * t, faite - (faite - bas) * t - 0.1, -P], [s * L * t, faite - (faite - bas) * t - 0.1, P], 0.045); }
      }
      for (let i = 0; i <= (vitre ? 12 : 6); i++) {
        const z = -P + (2 * P * i) / (vitre ? 12 : 6), ferme = !vitre || i % 2 === 0;
        for (const s of [-1, 1]) {
          barre([0, faite - 0.12, z], [s * L, bas - 0.12, z], ferme ? 0.1 : 0.04);
          if (!ferme) continue;
          acier.add(boite(0.22, bas, 0.24, M.poutre, s * (L - 0.14), bas / 2, z));
          barre([0, faite - 0.85, z], [s * L * 0.86, bas + (faite - bas) * 0.14 - 0.6, z], 0.05);      // membrure basse le long du toit : l'enseigne reste visible
          for (let k = 0; k < 9; k++) { const X = (t) => s * L * 0.86 * t / 9, h = (t) => faite - (faite - bas) * 0.86 * t / 9 - (k % 2 === t % 2 ? 0.85 : 0.15); barre([X(k), h(k), z], [X(k + 1), h(k + 1), z], 0.03); }
        }
        if (ferme) barre([0, faite - 0.1, z], [0, faite - 0.85, z], 0.05);
      }
      forme.moveTo(-L, 0); forme.lineTo(L, 0); forme.lineTo(L, bas); forme.lineTo(0, faite); forme.lineTo(-L, bas);
    }
    const fond = mur(new THREE.ShapeGeometry(forme, 48), matFond); fond.position.z = -P;
    acier.traverse((o) => { o.castShadow = false; });
    coque.add(fondre(acier));
  }

  const dome = piece(new THREE.SphereGeometry(290, 48, 32), new THREE.MeshBasicMaterial({ side: THREE.BackSide, fog: false, toneMapped: false }), 0, 0, 0, false);
  dome.rotation.y = 0.6;
  monde.add(dome);
  // Reflets : une petite pièce lumineuse (murs, grande porte, rangées de lampes) filtrée une fois par lumière.
  const pmrem = new THREE.PMREMGenerator(rendu), reflets = {};
  function reflet(nom) {
    if (reflets[nom]) return reflets[nom];
    const lu = LUMIERES[nom], s = new THREE.Scene(), b = (c, k) => new THREE.MeshBasicMaterial({ color: new THREE.Color(c).multiplyScalar(k), side: THREE.DoubleSide });
    const boiteR = new THREE.Mesh(new THREE.BoxGeometry(26, 9, 30), b(nom === 'nuit' ? '#3a3f55' : '#9a9da6', 0.55)); s.add(boiteR);
    const porte = new THREE.Mesh(new THREE.PlaneGeometry(24, 7.5), b(lu.ciel[3], nom === 'nuit' ? 0.5 : 3.2)); porte.position.set(0, 0, 14.8); s.add(porte);
    for (const x of [-5.2, 5.2]) for (const z of [-8, 0, 8]) { const l = new THREE.Mesh(new THREE.CircleGeometry(0.9, 20).rotateX(Math.PI / 2), b('#ffe2b8', nom === 'jour' ? 5 : 16)); l.position.set(x, 4, z); s.add(l); }
    reflets[nom] = pmrem.fromScene(s, 0.03).texture;
    s.traverse((o) => { o.geometry?.dispose(); o.material?.dispose(); });
    return reflets[nom];
  }

  let decor = { ...D.decor }, vus = {};
  function decorer(d) {
    decor = { ...decor, ...d };
    const lu = LUMIERES[decor.light], murs = new THREE.Color(D.walls[decor.wall]);
    if (vus.style !== decor.style) batir(decor.style);
    if (vus.floor !== decor.floor) {
      const [rx, ry, r, dessin] = SOLS[decor.floor];
      matSol.map?.dispose(); matSol.roughnessMap?.dispose();
      matSol.map = repete(toile(1024, 1024, dessin), rx, ry); matSol.roughnessMap = poli(rx * 0.7, ry * 0.7, r); matSol.roughness = 1; matSol.needsUpdate = true;
    }
    if (vus.light !== decor.light) { dome.material.map?.dispose(); dome.material.map = cielTex(lu); dome.material.needsUpdate = true; monde.environment = reflet(decor.light); }
    matMur.color.copy(murs); matToit.color.copy(murs).lerp(new THREE.Color('#ffffff'), 0.16);
    matFond.color.copy(murs).multiplyScalar(0.94); matBas.color.copy(murs).multiplyScalar(0.42);
    vitrage.color.set(decor.light === 'nuit' ? '#1b2748' : decor.light === 'aube' ? '#ffd2ab' : '#e2f1ff');
    hemi.color.set(lu.hemi[0]); hemi.groundColor.set(lu.hemi[1]); hemi.intensity = lu.hemi[2];
    soleil.color.set(lu.soleil[0]); soleil.intensity = lu.soleil[1]; soleil.position.set(...lu.soleil[2]);
    lampes.forEach((p) => { p.intensity = lu.lampe; });
    halo.opacity = decor.light === 'jour' ? 0.16 : decor.light === 'aube' ? 0.42 : 0.75;
    terrain.material.color.set(lu.sol); piste.material.color.set(lu.piste);
    monde.traverse((o) => { if (o.material?.isMeshStandardMaterial) o.material.envMapIntensity = lu.reflet; });
    monde.fog = new THREE.Fog(new THREE.Color(lu.ciel[3]).lerp(new THREE.Color(lu.monts[1]), 0.45), 70, 330);
    vus = { ...decor };
    rendu.shadowMap.needsUpdate = true;
  }

  // ---------------------------------------------------------------- Postes
  const cliquables = [];
  const poste = (nom, x, y, z, ry = 0) => { const g = new THREE.Group(); g.position.set(x, y, z); g.rotation.y = ry; g.userData.poste = nom; monde.add(g); cliquables.push(g); return g; };

  // Mur du fond : enseigne, fiche et équipement
  const profil = poste('profil', 0, 0, -P + 0.12);
  const cadreE = dalle(9.7, 1.5, 0.16, 0.2, new THREE.MeshBasicMaterial({ color: '#10233c' }), 0, 6.35, 0.06); cadreE.castShadow = false;
  let enseigne = null;
  profil.add(cadreE);
  function nommer(nom) {
    if (enseigne) { enseigne.material.map.dispose(); profil.remove(enseigne); }
    const t = toile(1536, 240, (x, w, h) => { x.shadowColor = '#ffbf73'; x.shadowBlur = 34; ecrire(x, nom, w / 2, h / 2 + 5, w - 150, 132, { gras: 800, couleur: '#fff4e0' }); x.shadowBlur = 0; ecrire(x, nom, w / 2, h / 2 + 5, w - 150, 132, { gras: 800, couleur: '#fff9ee' }); });
    enseigne = ecran(9.6, 1.5, t, 0, 6.35, 0.15); enseigne.material.transparent = true;
    profil.add(enseigne);
  }
  const fiche = (photo) => toile(1600, 800, (x, w, h) => {
    const d = x.createLinearGradient(0, 0, w, h); d.addColorStop(0, '#ffffff'); d.addColorStop(1, '#e9edf6'); x.fillStyle = d; x.fillRect(0, 0, w, h);
    x.save(); x.beginPath(); x.arc(310, h / 2, 210, 0, 7); x.clip();
    if (photo) { const c = Math.min(photo.width, photo.height); x.drawImage(photo, (photo.width - c) / 2, (photo.height - c) / 2, c, c, 100, h / 2 - 210, 420, 420); }
    else { x.fillStyle = '#4257b2'; x.fillRect(100, h / 2 - 210, 420, 420); ecrire(x, (D.who[0] || '').toUpperCase(), 310, h / 2 + 10, 380, 240); }
    x.restore();
    const rtl = x.direction === 'rtl', bord = rtl ? w - 70 : 600, al = rtl ? 'right' : 'left';
    ecrire(x, D.who, bord, D.headline ? 290 : 380, w - 670, 100, { gras: 800, couleur: '#14161f', aligne: al });
    const lignes = ['']; x.font = `500 52px ${POLICE}`;
    for (const m of D.headline.split(' ')) { const e = `${lignes.at(-1)} ${m}`.trim(); if (x.measureText(e).width > w - 690) lignes.push(m); else lignes[lignes.length - 1] = e; }
    lignes.slice(0, 3).forEach((l, i) => ecrire(x, i === 2 && lignes.length > 3 ? `${l}…` : l, bord, 400 + i * 70, w - 670, 52, { gras: 500, couleur: '#3a3f52', aligne: al }));
    if (D.score !== null) { x.fillStyle = '#d5d9e6'; x.beginPath(); x.roundRect(600, 670, 800, 26, 13); x.fill(); x.fillStyle = '#1e7a6a'; x.beginPath(); x.roundRect(600, 670, 800 * D.score / 100, 26, 13); x.fill(); }
  });
  const affiche = ecran(6.2, 3.1, fiche(null), 0, 3.4, 0.155);
  profil.add(dalle(6.36, 3.26, 0.12, 0.05, M.noir, 0, 3.4, 0.09), affiche);
  if (D.avatar) { const im = new Image(); im.onload = () => { affiche.material.map.dispose(); affiche.material.map = fiche(im); affiche.material.needsUpdate = true; }; im.src = D.avatar; }
  const murFond = new THREE.Group();
  // porte de service, extincteur, tableau électrique, chemin de câbles
  murFond.add(boite(1.3, 2.5, 0.1, M.sombre, -6.6, 1.25, 0.02), boite(1.12, 2.36, 0.12, M.poutre, -6.6, 1.2, 0.03), tige([-6.2, 1.05, 0.13], [-6.2, 1.25, 0.13], 0.02, M.chrome));
  murFond.add(tube(0.13, 0.52, M.rouge, 5.1, 0.95, 0.2), galet(0.26, 0.16, 0.26, M.rouge, 5.1, 1.22, 0.2, 2.4), tube(0.03, 0.12, M.noir, 5.1, 1.34, 0.2), tige([5.1, 1.36, 0.2], [5.24, 0.92, 0.3], 0.018, M.caout));
  murFond.add(boite(0.9, 1.3, 0.24, M.poutre, 6.7, 1.7, 0.08), boite(0.82, 1.22, 0.02, M.sombre, 6.7, 1.7, 0.21), tige([6.7, 2.35, 0.08], [6.7, 4.4, 0.06], 0.035, M.acier), tige([6.7, 4.4, 0.06], [4.9, 4.4, 0.06], 0.035, M.acier));
  murFond.position.z = -P + 0.02; monde.add(fondre(murFond));
  const picto = (w, h, fond, dessin, x, y) => { const e = ecran(w, h, toile(256, Math.round(256 * h / w), (c, W, H) => { c.fillStyle = fond; c.fillRect(0, 0, W, H); c.fillStyle = c.strokeStyle = '#fff'; c.lineCap = c.lineJoin = 'round'; dessin(c, W, H); }), x, y, -P + 0.14); monde.add(e); };
  picto(0.95, 0.38, '#0f8a4d', (c) => { c.fillRect(24, 16, 46, 70); c.lineWidth = 12; c.beginPath(); c.moveTo(108, 51); c.lineTo(222, 51); c.moveTo(188, 22); c.lineTo(222, 51); c.lineTo(188, 80); c.stroke(); }, -6.6, 2.82);
  picto(0.4, 0.4, '#c22a20', (c) => { c.beginPath(); c.roundRect(92, 92, 72, 130, 22); c.fill(); c.fillRect(112, 56, 32, 34); c.lineWidth = 13; c.beginPath(); c.moveTo(128, 56); c.lineTo(188, 44); c.moveTo(128, 66); c.quadraticCurveTo(66, 70, 62, 136); c.stroke(); }, 5.1, 1.98);

  // La marque : bannière à l'entrée et logo peint au sol
  const marque = new Image();
  const banniere = toile(2048, 320, () => {}), logoSol = toile(1024, 320, () => {});
  function peindreMarque() {
    let x = banniere.image.getContext('2d');
    const d = x.createLinearGradient(0, 0, 2048, 0); d.addColorStop(0, '#082744'); d.addColorStop(1, '#0b4e7b'); x.fillStyle = d; x.fillRect(0, 0, 2048, 320);
    x.strokeStyle = 'rgba(255,255,255,.35)'; x.lineWidth = 4; x.setLineDash([18, 12]); x.strokeRect(16, 16, 2016, 288); x.setLineDash([]);
    if (marque.width) x.drawImage(marque, 70, 42, 236, 236);
    ecrire(x, D.words.offert, 1170, 168, 1640, 142, { gras: 800 });
    banniere.needsUpdate = true;
    x = logoSol.image.getContext('2d'); x.clearRect(0, 0, 1024, 320);
    if (marque.width) x.drawImage(marque, 40, 30, 260, 260);
    ecrire(x, 'AubePilot', 660, 168, 690, 156, { gras: 800, couleur: '#ffffff' });
    logoSol.needsUpdate = true;
  }
  marque.onload = peindreMarque; marque.src = D.mark; peindreMarque();
  const entree = D.owner ? poste('offert', 0, 7.7, P + 0.45) : new THREE.Group();
  if (!D.owner) { entree.position.set(0, 7.7, P + 0.45); monde.add(entree); }
  const toileB = piece(new THREE.PlaneGeometry(6.4, 1, 24, 1), new THREE.MeshStandardMaterial({ map: banniere, roughness: 0.85, side: THREE.DoubleSide, emissive: '#ffffff', emissiveMap: banniere, emissiveIntensity: 0.42 }), 0, 0, 0);
  { const p = toileB.geometry.attributes.position; for (let i = 0; i < p.count; i++) p.setZ(i, Math.sin(p.getX(i) * 1.9) * 0.05); toileB.geometry.computeVertexNormals(); }
  entree.add(toileB, tige([-3.3, 0.52, 0], [3.3, 0.52, 0], 0.03, M.acier), tige([-3.3, -0.5, 0], [3.3, -0.5, 0], 0.02, M.acier), tige([-2.9, 0.52, 0], [-2.9, 0.95, -0.35], 0.01, M.noir), tige([2.9, 0.52, 0], [2.9, 0.95, -0.35], 0.01, M.noir));
  const auSol = piece(new THREE.PlaneGeometry(6.4, 2).rotateX(-Math.PI / 2), mat('#ffffff', { map: logoSol, transparent: true, opacity: 0.82, roughness: 0.6 }), 0, 0.012, 11.4, false);
  monde.add(auSol);

  // Aires d'atterrissage : les vrais appareils du pilote, posés, moteurs coupés
  const flotte = D.drones.slice(0, 9), volants = [];
  const cols = flotte.length <= 2 ? Math.max(flotte.length, 1) : 3, rangs = Math.ceil(Math.max(flotte.length, 1) / cols);
  const aire = toile(1024, 1024, (x) => {
    x.fillStyle = 'rgba(28,34,50,.93)'; x.beginPath(); x.arc(512, 512, 500, 0, 7); x.fill();
    x.lineWidth = 26; x.strokeStyle = '#e9b530'; x.beginPath(); x.arc(512, 512, 456, 0, 7); x.stroke();
    x.lineWidth = 6; x.strokeStyle = 'rgba(255,255,255,.7)'; x.beginPath(); x.arc(512, 512, 410, 0, 7); x.stroke();
    ecrire(x, 'H', 512, 530, 600, 420, { gras: 800, couleur: 'rgba(240,240,236,.86)' });
    x.globalCompositeOperation = 'source-atop'; grain(x, 1024, 1024, 5200, 0.2, 2.2);
  });
  const matAire = new THREE.MeshStandardMaterial({ map: aire, transparent: true, roughness: 0.72 });
  (flotte.length ? flotte : [null]).forEach((d, i) => {
    const nb = Math.min(cols, Math.max(flotte.length, 1) - Math.floor(i / cols) * cols);
    const x = ((i % cols) - (nb - 1) / 2) * 5, z = (Math.floor(i / cols) - (rangs - 1) / 2) * 4.8 - 1.4, g = poste('drones', x, 0, z), e = flotte.length <= 2 ? 2.1 : 1.65;
    g.add(piece(new THREE.CircleGeometry(e * 1.04, 64).rotateX(-Math.PI / 2), matAire, 0, 0.01, 0, false));
    const a = d ? appareil(d.category) : selonEtat(appareil('pro_camera'), 'idea');
    a.scale.setScalar(e * ({ micro: 0.62, loisir: 0.7, pro_camera: 0.86 }[d?.category] || 1));
    a.rotation.y = 0.35 - x * 0.05; a.position.y = 0.015;
    const om = ombreSol(e * 1.7, e * 1.7, 0, 0); om.position.y = 0.014;
    g.add(a, om);
    volants.push({ a, om, phase: i * 1.7, vole: Boolean(d) });
    const nom = d ? d.label : D.owner ? D.words.add : '';
    if (nom) { const p = plaque(nom, e * 1.02); p.position.set(0, 0.2, e * 1.17); p.rotation.x = -0.55; g.add(p); }
  });

  // Établis : projets à gauche, applications à droite
  function etabli(nom, x, z, long, ry, objets, vide) {
    const g = poste(nom, x, 0, z, ry), meuble = new THREE.Group();
    const dessus = dalle(long, 1.7, 0.1, 0.03, M.bois, 0, 1.02, 0); dessus.rotation.x = -Math.PI / 2;
    meuble.add(dessus, boite(long - 0.2, 0.1, 0.05, M.sombre, 0, 0.91, 0.74), boite(long - 0.2, 0.1, 0.05, M.sombre, 0, 0.91, -0.74), boite(long - 0.3, 0.05, 1.3, M.poutre, 0, 0.3, 0));
    const n = Math.max(2, Math.round(long / 3.6));
    for (let i = 0; i <= n; i++) for (const s of [-1, 1]) meuble.add(boite(0.09, 0.98, 0.09, M.sombre, -long / 2 + 0.2 + (long - 0.4) * i / n, 0.49, s * 0.72));
    for (let i = 0; i < 2; i++) { meuble.add(boite(0.9, 0.24, 1.3, M.poutre, long / 2 - 0.9 - i * 0.98, 0.79, 0), tige([long / 2 - 1.1 - i * 0.98, 0.8, 0.68], [long / 2 - 0.7 - i * 0.98, 0.8, 0.68], 0.014, M.chrome)); }
    valise(meuble, 1.1, 0.46, 0.8, M.noir, -long / 2 + 1.2, 0.33, 0); valise(meuble, 0.8, 0.4, 0.6, M.olive, -long / 2 + 2.4, 0.33, 0);
    g.add(fondre(meuble), ombreSol(long * 1.12, 3, 0, 0, 1.2));
    const pas = Math.min(2.3, (long - 0.6) / Math.max(objets.length, 1));
    objets.forEach((it, i) => {
      const c = new THREE.Group(), o = objet(it);
      c.add(o); c.position.set((i - (objets.length - 1) / 2) * pas, 1.075, -0.2);
      o.scale.multiplyScalar(Math.min(1, pas / 1.9)); c.userData.seul = true;
      if (it.id) c.userData.item = it.id;
      if (it.kind !== 'app') { const p = plaque(it.title, Math.min(1.7, pas * 0.88)); p.position.set(0, 0.17, 0.92); p.rotation.x = -0.3; c.add(p); }
      const om = ombreSol(1.7, 1.5, 0, 0, 0.8); om.position.y = 0.004; c.add(om);
      g.add(c);
    });
    if (!objets.length && vide) { const o = selonEtat(appareil('rtk'), 'idea'); o.position.set(0, 1.08, -0.1); g.add(o); const p = plaque(vide, 2.1); p.position.set(0, 1.25, 0.76); p.rotation.x = -0.3; g.add(p); }
    return g;
  }
  const apps = D.items.filter((i) => i.kind === 'app'), sites = D.items.filter((i) => i.kind === 'site');
  const projets = D.items.filter((i) => i.kind !== 'app' && i.kind !== 'site');
  etabli('projets', -L + 2, -1.5, 14, Math.PI / 2, projets.slice(0, 8), D.owner ? D.words.new : '');
  const tableau = poste('projets', -L + 1.6, 0, -2.5, Math.PI / 2);
  const plan = toile(1400, 560, (x, w, h) => {
    x.fillStyle = '#123a70'; x.fillRect(0, 0, w, h); x.lineWidth = 1;
    for (let i = 0; i < w; i += 20) { x.strokeStyle = `rgba(255,255,255,${i % 100 ? 0.07 : 0.17})`; x.beginPath(); x.moveTo(i, 0); x.lineTo(i, h); x.stroke(); } for (let i = 0; i < h; i += 20) { x.strokeStyle = `rgba(255,255,255,${i % 100 ? 0.07 : 0.17})`; x.beginPath(); x.moveTo(0, i); x.lineTo(w, i); x.stroke(); }
    x.strokeStyle = '#e3eefc'; x.lineWidth = 3.5; const cx = 470, cy = 280;
    for (const [dx, dy] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) { x.beginPath(); x.moveTo(cx + dx * 46, cy + dy * 34); x.lineTo(cx + dx * 210, cy + dy * 142); x.stroke(); x.beginPath(); x.arc(cx + dx * 210, cy + dy * 142, 92, 0, 7); x.stroke(); x.beginPath(); x.arc(cx + dx * 210, cy + dy * 142, 13, 0, 7); x.stroke(); }
    x.beginPath(); x.roundRect(cx - 56, cy - 84, 112, 168, 26); x.stroke();
    x.lineWidth = 1.6; x.beginPath(); x.moveTo(cx - 210, 522); x.lineTo(cx + 210, 522); x.moveTo(cx - 210, 508); x.lineTo(cx - 210, 536); x.moveTo(cx + 210, 508); x.lineTo(cx + 210, 536); x.stroke();
    x.lineWidth = 3; x.beginPath(); x.roundRect(960, 150, 180, 74, 24); x.moveTo(850, 160); x.lineTo(1250, 160); x.moveTo(990, 224); x.lineTo(950, 330); x.moveTo(1110, 224); x.lineTo(1150, 330); x.moveTo(910, 330); x.lineTo(1190, 330); x.stroke(); for (const k of [850, 1250]) { x.beginPath(); x.ellipse(k, 138, 100, 9, 0, 0, 7); x.stroke(); }
    x.lineWidth = 2; x.strokeRect(930, 410, 430, 122); for (const y of [450, 490]) { x.beginPath(); x.moveTo(930, y); x.lineTo(1360, y); x.stroke(); } x.beginPath(); x.moveTo(1130, 410); x.lineTo(1130, 532); x.stroke();
  });
  tableau.add(dalle(4.5, 1.95, 0.06, 0.03, M.poutre, 0, 3.3, 0), piece(new THREE.PlaneGeometry(4.36, 1.8), mat('#ffffff', { map: plan, roughness: 0.75, emissive: '#ffffff', emissiveMap: plan, emissiveIntensity: 0.25 }), 0, 3.3, 0.035, false));

  const banc = etabli('apps', L - 2, 5, 7.6, -Math.PI / 2, apps.length ? apps.slice(0, 6) : [{ kind: 'app', title: D.owner ? 'AubeApp' : D.words.apps, status: D.owner ? 'done' : 'idea' }], '');
  const nomApps = plaque(D.owner ? 'AubeApp' : D.words.apps, 2.9, '#3a4fb0'); nomApps.position.set(0, 3.55, -0.3); banc.add(nomApps);

  // Mobilier d'atelier : étagère de valises, servante d'outils, cônes, armoire de charge
  const meubles = new THREE.Group();
  const etagere = new THREE.Group();
  for (const x of [-1.6, 1.6]) for (const z of [-0.42, 0.42]) etagere.add(boite(0.07, 2.7, 0.07, M.marine, x, 1.35, z));
  for (const y of [0.25, 1.1, 1.95]) etagere.add(boite(3.3, 0.06, 0.95, M.poutre, 0, y, 0), boite(3.3, 0.1, 0.04, M.orange, 0, y - 0.02, 0.46));
  valise(etagere, 1.25, 0.55, 0.75, M.noir, -0.85, 0.28, 0); valise(etagere, 1.25, 0.55, 0.75, M.noir, 0.7, 0.28, 0); valise(etagere, 0.95, 0.46, 0.7, M.olive, -1, 1.13, 0); valise(etagere, 1.1, 0.5, 0.72, M.orange, 0.2, 1.13, 0);
  etagere.add(caisse(0.62, 0.44, 0.6, Math.min(0.62, 0.44, 0.6) * 0.16, M.carton, 1.2, 1.36, 0), caisse(0.8, 0.5, 0.6, Math.min(0.8, 0.5, 0.6) * 0.16, M.carton, -1.05, 2.24, 0), caisse(0.62, 0.36, 0.6, Math.min(0.62, 0.36, 0.6) * 0.16, M.carton, -0.2, 2.17, 0), caisse(0.7, 0.3, 0.6, Math.min(0.7, 0.3, 0.6) * 0.16, M.blanc, 0.85, 2.14, 0));
  etagere.position.set(-L + 2.1, 0, -11.9); etagere.rotation.y = Math.PI / 2 - 0.12;
  const servante = new THREE.Group();
  servante.add(caisse(1.5, 1.02, 0.8, Math.min(1.5, 1.02, 0.8) * 0.16, M.rouge, 0, 0.68, 0), dalle(1.5, 0.82, 0.05, 0.04, M.caout, 0, 1.21, 0));
  servante.children[1].rotation.x = -Math.PI / 2;
  for (let i = 0; i < 5; i++) servante.add(boite(1.36, 0.012, 0.02, M.noir, 0, 0.32 + i * 0.19, 0.4), tige([-0.5, 0.42 + i * 0.185, 0.43], [0.5, 0.42 + i * 0.185, 0.43], 0.016, M.chrome));
  for (const x of [-0.6, 0.6]) for (const z of [-0.3, 0.3]) { const r = tube(0.09, 0.06, M.caout, x, 0.09, z); r.rotation.z = Math.PI / 2; servante.add(r); }
  servante.add(tige([-0.45, 1.27, 0.1], [0.1, 1.27, -0.08], 0.018, M.chrome), tige([0.2, 1.27, 0.12], [0.55, 1.27, 0], 0.024, M.jaune), tube(0.05, 0.14, M.blanc, 0.5, 1.31, -0.22));
  servante.position.set(-L + 2.2, 0, 7.6); servante.rotation.y = Math.PI / 2 - 0.25;
  meubles.add(etagere); if (!D.owner) meubles.add(servante);
  for (const [x, z] of [[-6.9, 8.6], [6.9, 8.6]]) { const c = new THREE.Group(); c.add(boite(0.5, 0.05, 0.5, M.caout, 0, 0.025, 0), tube(0.18, 0.62, M.orange, 0, 0.36, 0, 0.035), tube(0.135, 0.1, M.blanc, 0, 0.36, 0, 0.11)); c.position.set(x, 0, z); meubles.add(c); }
  monde.add(fondre(meubles), ombreSol(2.2, 4.6, -L + 2.1, -11.9, 1.2), ombreSol(1, 1, -6.9, 8.6, 0.7), ombreSol(1, 1, 6.9, 8.6, 0.7));
  if (!D.owner) monde.add(ombreSol(1.9, 2.4, -L + 2.2, 7.6, 1.2));
  else {
    // Outils : panneau des services Aube, imprimante 3D en plein travail, servante
    const g = poste('outils', -L + 2, 0, 7.55, Math.PI / 2), atelier = new THREE.Group(), teintes = ['#4fa3e0', '#f0974a', '#5cc79a', '#e9c04a', '#b39af0', '#ef7d86'];
    const pan = toile(1400, 620, (x, w, h) => {
      x.fillStyle = '#131b30'; x.fillRect(0, 0, w, h);
      D.tools.forEach((n, i) => {
        const X = 40 + (i % 2) * 670, Y = 34 + Math.floor(i / 2) * 190;
        x.fillStyle = '#1f2b4a'; x.beginPath(); x.roundRect(X, Y, 650, 168, 22); x.fill();
        x.fillStyle = teintes[i % 6]; x.beginPath(); x.roundRect(X + 26, Y + 34, 14, 100, 7); x.fill();
        ecrire(x, n, X + 345, Y + 70, 540, 76, { gras: 700 });
        ecrire(x, D.words.soon, X + 345, Y + 132, 540, 34, { gras: 500, couleur: '#9fb0d0' });   // pas encore ouvert
      });
    });
    g.add(dalle(4.3, 1.96, 0.08, 0.04, M.noir, 0, 3.2, -0.36), ecran(4.18, 1.85, pan, 0, 3.2, -0.315));
    for (const s of [-1, 1]) atelier.add(tige([s * 1.7, 0.02, -0.42], [s * 1.7, 2.4, -0.42], 0.04, M.acier));
    const dessus = dalle(2.3, 1.3, 0.08, 0.03, M.bois, 0.85, 0.94, 0); dessus.rotation.x = -Math.PI / 2; atelier.add(dessus);
    for (const x of [-0.2, 1.9]) for (const z of [-0.52, 0.52]) atelier.add(boite(0.08, 0.92, 0.08, M.sombre, x, 0.46, z));
    atelier.add(boite(2.1, 0.05, 1.05, M.poutre, 0.85, 0.28, 0), caisse(0.7, 0.42, 0.6, 0.06, M.carton, 0.4, 0.52, 0), tube(0.24, 0.12, M.orange, 1.4, 0.37, 0), tube(0.24, 0.12, M.blanc, 1.4, 0.51, 0));
    const im = new THREE.Group();   // l'imprimante : portique, plateau, buse et bobine
    im.add(caisse(1.15, 0.16, 1, 0.05, M.noir, 0, 0.08, 0), boite(0.86, 0.03, 0.8, M.sombre, 0, 0.2, 0.04), boite(0.07, 1.15, 0.07, M.acier, -0.52, 0.72, -0.2), boite(0.07, 1.15, 0.07, M.acier, 0.52, 0.72, -0.2),
      boite(1.11, 0.07, 0.07, M.acier, 0, 1.3, -0.2), boite(1.06, 0.05, 0.05, M.chrome, 0, 0.56, -0.14), caisse(0.2, 0.24, 0.16, 0.03, M.rouge, 0.12, 0.56, -0.02), tube(0.012, 0.12, M.jaune, 0.12, 0.39, 0, 0.03));
    const bobine = tube(0.23, 0.12, M.orange, -0.2, 1.52, -0.2); bobine.rotation.x = Math.PI / 2; im.add(bobine);
    for (const [a, b] of [[1, 1], [-1, 1], [1, -1], [-1, -1]]) im.add(tige([0, 0.24, 0.04], [a * 0.28, 0.24, 0.04 + b * 0.26], 0.035, M.orange), tube(0.07, 0.07, M.orange, a * 0.28, 0.25, 0.04 + b * 0.26));   // la pièce : un châssis de drone
    im.add(caisse(0.2, 0.1, 0.24, 0.03, M.orange, 0, 0.26, 0.04));
    im.position.set(0.85, 0.98, 0); atelier.add(im);
    servante.position.set(-1.45, 0, 0.1); servante.rotation.y = 0.12; atelier.add(servante);
    g.add(fondre(atelier), ombreSol(3, 2.2, 0.85, 0, 1.1), ombreSol(2.4, 1.9, -1.45, 0.1, 1.2));
  }
  // Lignes de circulation
  for (const s of [-1, 1]) monde.add(piece(new THREE.PlaneGeometry(0.11, 24).rotateX(-Math.PI / 2), peintureJ, s * 8.2, 0.009, -1.6, false));
  monde.add(piece(new THREE.PlaneGeometry(16.5, 0.11).rotateX(-Math.PI / 2), peintureJ, 0, 0.009, -13.6, false));

  // Sites web : un écran par site, sur pied
  if (D.owner || sites.length) {
    const web = poste('site', L - 2.1, 0, -2.3, -Math.PI / 2);
    const faits = sites.length ? sites.slice(0, 3) : [{ title: 'AubeSite', status: 'done' }], w = [3.6, 2.2, 1.5][faits.length - 1];
    faits.forEach((it, i) => {
      const c = new THREE.Group(), e = ecranWeb(it.title, it.status, w), base = dalle(Math.min(w * 0.55, 1.4), 0.8, 0.05, 0.1, M.sombre, 0, 0.03, -0.05);
      e.position.y = 2.15; base.rotation.x = -Math.PI / 2;
      c.add(e, tige([0, 0.05, -0.1], [0, 2.2, -0.1], 0.05, M.acier), base, ombreSol(w * 0.9, 1.6, 0, 0));
      c.position.x = (i - (faits.length - 1) / 2) * (w + 0.22);
      if (it.id) c.userData.item = it.id;
      web.add(c);
    });
  }

  if (D.owner) {
    // Poste de conduite AubeCrew
    const crew = poste('crew', L - 2.6, 0, -8, -Math.PI / 2 + 0.25), bureau = new THREE.Group();
    const plateau = dalle(5.4, 1.5, 0.07, 0.08, M.blanc, 0, 1.02, 0); plateau.rotation.x = -Math.PI / 2;
    bureau.add(plateau);
    for (const s of [-1, 1]) bureau.add(boite(0.08, 0.98, 0.08, M.sombre, s * 2.4, 0.5, 0.5), boite(0.08, 0.98, 0.08, M.sombre, s * 2.4, 0.5, -0.5), boite(0.08, 0.06, 1.1, M.sombre, s * 2.4, 0.04, 0));
    bureau.add(caisse(0.75, 0.9, 0.8, Math.min(0.75, 0.9, 0.8) * 0.16, M.poutre, -1.7, 0.5, 0), caisse(1.1, 0.04, 0.36, Math.min(1.1, 0.04, 0.36) * 0.16, M.sombre, 0, 1.075, 0.38), galet(0.14, 0.06, 0.22, M.sombre, 0.8, 1.085, 0.4, 2.6), tube(0.07, 0.17, M.blanc, 1.5, 1.14, 0.35, 0.075));
    for (let r = 0; r < 4; r++) for (let k = 0; k < 13; k++) bureau.add(boite(0.066, 0.014, 0.062, M.noir, -0.48 + k * 0.08, 1.1, 0.26 + r * 0.08));
    const vue = (k) => toile(960, 600, (x, w, h) => {
      const d = x.createLinearGradient(0, 0, 0, h); d.addColorStop(0, '#0b1222'); d.addColorStop(1, '#121d35'); x.fillStyle = d; x.fillRect(0, 0, w, h);
      if (k === 0) { ecrire(x, 'AubeCrew', w / 2, 230, w - 90, 156, { gras: 800 }); x.fillStyle = '#2f9bdb'; x.fillRect(w / 2 - 90, 338, 180, 8); ecrire(x, `${D.words.drones} · ${D.drones.length}`, w / 2, 430, w - 120, 68, { gras: 500, couleur: '#b9c8ea' }); return; }
      if (k < 0) { for (let i = 0; i < 4; i++) { const X = 84 + i * 206; x.fillStyle = '#1d2b49'; x.beginPath(); x.roundRect(X, 140, 164, 340, 22); x.fill(); x.fillRect(X + 52, 116, 60, 26); const p = 300 - i * 46, v = x.createLinearGradient(0, 470 - p, 0, 470); v.addColorStop(0, '#6fe3c2'); v.addColorStop(1, '#2a9d83'); x.fillStyle = v; x.beginPath(); x.roundRect(X + 16, 464 - p, 132, p, 12); x.fill(); } return; }
      x.lineWidth = 2; for (let i = 0; i < 60; i++) { x.fillStyle = `rgba(${i % 3 ? '46,84,70' : '40,60,92'},.35)`; x.beginPath(); x.ellipse(hasard(i) * w, hasard(i + 0.5) * h, 40 + hasard(i + 0.2) * 100, 26 + hasard(i + 0.8) * 60, hasard(i) * 3, 0, 7); x.fill(); }
      x.strokeStyle = '#ffb066'; x.lineWidth = 9; x.lineJoin = 'round'; x.beginPath(); for (let i = 0; i < 6; i++) { x.lineTo(190 + (i % 2 ? 560 : 0), 110 + i * 74); x.lineTo(190 + (i % 2 ? 0 : 560), 110 + i * 74); } x.stroke();
      x.fillStyle = '#ffffff'; x.beginPath(); x.arc(520, 258, 20, 0, 7); x.fill();
    });
    [-1, 0, 1].forEach((k) => {
      const e = new THREE.Group(), w = k ? 1.75 : 2.3, h = w * 0.625;
      e.add(dalle(w + 0.06, h + 0.06, 0.06, 0.03, M.noir), ecran(w, h, vue(k), 0, 0, 0.032), tige([0, -h / 2 - 0.42, -0.1], [0, 0, -0.06], 0.035, M.acier));
      e.position.set(k * 2.02, 2.12, k ? 0.05 : -0.25); e.rotation.y = -k * 0.38; crew.add(e);
    });
    const siege = new THREE.Group();
    for (let i = 0; i < 5; i++) { const a = i * Math.PI * 0.4; siege.add(tige([0, 0.14, 0], [Math.sin(a) * 0.4, 0.09, Math.cos(a) * 0.4], 0.03, M.sombre, 0.02), galet(0.09, 0.1, 0.09, M.caout, Math.sin(a) * 0.4, 0.05, Math.cos(a) * 0.4, 2.2)); }
    siege.add(tube(0.035, 0.42, M.chrome, 0, 0.34, 0), galet(0.74, 0.16, 0.7, M.sombre, 0, 0.62, 0, 3.4)); const dos = galet(0.7, 0.92, 0.13, M.sombre, 0, 1.17, 0.36, 3.6); dos.rotation.x = 0.14;
    siege.add(dos, tige([0, 0.6, 0.3], [0, 1, 0.42], 0.03, M.sombre)); for (const s of [-1, 1]) siege.add(tige([s * 0.38, 0.62, 0.1], [s * 0.4, 0.88, 0.1], 0.02, M.sombre), galet(0.09, 0.05, 0.36, M.noir, s * 0.4, 0.9, 0.06, 3));
    siege.position.set(0.3, 0, 1.5); siege.rotation.y = 0.4;
    // armoire de charge des batteries
    const charge = new THREE.Group(); charge.add(caisse(1.5, 2.1, 0.7, Math.min(1.5, 2.1, 0.7) * 0.16, M.poutre, 0, 1.06, 0), boite(1.32, 1.86, 0.03, M.noir, 0, 1.08, 0.34));
    for (let r = 0; r < 4; r++) { charge.add(boite(1.28, 0.03, 0.12, M.poutre, 0, 0.3 + r * 0.46, 0.38)); for (let k = 0; k < 4; k++) { charge.add(galet(0.24, 0.3, 0.12, M.sombre, -0.46 + k * 0.31, 0.48 + r * 0.46, 0.38, 6)); const d = boite(0.1, 0.018, 0.01, (r * 4 + k) % 5 ? M.ledV : M.ledR, -0.46 + k * 0.31, 0.56 + r * 0.46, 0.445); d.castShadow = false; charge.add(d); } }
    charge.position.set(-4.6, 0, 0.5); charge.rotation.y = 0.15;
    crew.add(fondre(bureau), fondre(siege), fondre(charge), ombreSol(6, 2.6, 0, 0, 1.1), ombreSol(1.4, 1.4, 0.3, 1.5), ombreSol(2.2, 1.5, -4.6, 0.5, 1.2));

    // Vitrine : le panneau à l'entrée dit si le public peut entrer
    const vit = poste('vitrine', -9.2, 0, 12.2, 0.42);
    const pan = toile(768, 1080, (x, w, h) => {
      const d = x.createLinearGradient(0, 0, 0, h); (D.public ? ['#23917d', '#14594d'] : ['#39415a', '#1f2536']).forEach((c, i) => d.addColorStop(i, c)); x.fillStyle = d; x.fillRect(0, 0, w, h);
      ecrire(x, D.public ? D.words.open : D.words.closed, w / 2, 200, w - 90, 140, { gras: 800 });
      x.strokeStyle = '#fff'; x.lineWidth = 22; x.lineJoin = 'round'; x.beginPath(); x.moveTo(190, 930); x.lineTo(190, 560); x.arc(384, 560, 194, Math.PI, 0); x.lineTo(578, 930); x.closePath(); x.stroke();
      if (!D.public) { x.lineWidth = 14; for (let y = 640; y < 930; y += 62) { x.beginPath(); x.moveTo(200, y); x.lineTo(568, y); x.stroke(); } }
    });
    const socle = dalle(2.2, 0.95, 0.12, 0.08, M.sombre, 0, 0.06, 0); socle.rotation.x = -Math.PI / 2;
    vit.add(dalle(2.06, 2.86, 0.16, 0.06, M.acier, 0, 1.6, 0), ecran(1.94, 2.74, pan, 0, 1.6, 0.0815), socle, ombreSol(3.2, 2, 0, 0, 1.2));

    // Décor : pots de peinture, rouleau et escabeau
    const deco = poste('decor', 9.4, 0, 12, -0.4), coin = new THREE.Group();
    [['#4257b2', -0.75, 0.1], ['#a5523b', 0, 0.45], ['#4f7a63', 0.72, 0.05]].forEach(([c, x, z]) => { const an = piece(new THREE.TorusGeometry(0.31, 0.012, 8, 28, Math.PI), M.acier, x, 0.52, z); an.rotation.x = 0.9; coin.add(tube(0.3, 0.56, M.acier, x, 0.28, z), tube(0.312, 0.025, M.chrome, x, 0.56, z), tube(0.282, 0.012, mat(c, { roughness: 0.15 }), x, 0.572, z), an, tube(0.304, 0.26, mat(c), x, 0.27, z)); });
    for (const s of [-1, 1]) { coin.add(tige([s * 0.5, 0.02, -0.55], [s * 0.36, 2.45, -1.2], 0.035, M.orange), tige([s * 0.5, 0.02, -1.85], [s * 0.36, 2.4, -1.24], 0.028, M.acier)); }
    for (let i = 0; i < 6; i++) { const t = (i + 0.7) / 6.6; coin.add(boite(0.98 - t * 0.26, 0.035, 0.13, M.acier, 0, 2.43 * t, -0.55 - 0.65 * t)); }
    coin.add(caisse(0.72, 0.06, 0.34, Math.min(0.72, 0.06, 0.34) * 0.16, M.orange, 0, 2.47, -1.2));
    deco.add(fondre(coin), ombreSol(2.8, 3.4, 0, -0.5, 1.1));
  }
  nommer(D.sign);
  decorer({});

  // ---------------------------------------------------------------- Caméra
  const VUES = {
    ensemble: [[0, 5.6, 32.5], [0, 4.1, -3]], profil: [[0, 4.4, -2.6], [0, 4.6, -P]], drones: [[2.2, 4.4, 9.6], [0, 0.8, -1.4]],
    projets: [[-2.6, 3.4, 1], [-L + 1.4, 1.9, -1.7]], apps: [[4.2, 2.8, 6.4], [L - 1.6, 2.1, 5]], crew: [[3.6, 3.1, -5.6], [L - 2.4, 1.7, -8.4]], site: [[4.4, 2.9, -2.9], [L - 2.1, 2.05, -2.3]],
    outils: [[-3.6, 2.9, 8.5], [-L + 1.4, 2.2, 7.55]],
    vitrine: [[-5.4, 2.6, 19.6], [-9, 1.8, 12]], decor: [[10.5, 8.6, 22], [-1, 2.6, -2]], offert: [[0, 5.4, 25], [0, 6.1, 10]],
  };
  const ctrl = new OrbitControls(cam, canvas);
  Object.assign(ctrl, { enableDamping: true, dampingFactor: 0.08, enableZoom: false, enablePan: false, minPolarAngle: 0.55, maxPolarAngle: 1.62, rotateSpeed: 0.55 });
  canvas.style.touchAction = 'pan-y';      // le doigt vertical continue de faire défiler la page
  let vol = null;
  const recul = () => (cam.aspect < 1 ? 1.14 : 1);
  function viser(nom) {
    const [p, t] = VUES[nom] || VUES.ensemble;
    const cible = new THREE.Vector3(...t);
    return [new THREE.Vector3(...p).sub(cible).multiplyScalar(nom === 'ensemble' ? recul() : Math.min(recul(), 1.2)).add(cible), cible];
  }
  let courant = 'ensemble', leve = 0;
  function aller(nom, direct = calme) {
    courant = VUES[nom] ? nom : 'ensemble';
    const [p, t] = viser(courant);
    if (direct) { cam.position.copy(p); ctrl.target.copy(t); ctrl.update(); vol = null; return; }
    vol = { de: cam.position.clone(), deT: ctrl.target.clone(), p, t, d: performance.now() };
  }
  ctrl.addEventListener('start', () => { vol = null; });
  function zoom(k) {
    const v = cam.position.clone().sub(ctrl.target);
    v.setLength(THREE.MathUtils.clamp(v.length() * k, 3, 46));
    vol = { de: cam.position.clone(), deT: ctrl.target.clone(), p: v.add(ctrl.target), t: ctrl.target.clone(), d: performance.now() - 500 };
  }
  // Pavé tactile et molette : on avance vers l'objet sous le pointeur et on s'arrête devant, on recule vers la vue du poste.
  const [PRES, LOIN] = [3, 46], fuite = new THREE.Vector3(), regard = new THREE.Vector3();
  let elan = 0, geste = -1e4, prise = false;
  const portee = () => cam.position.distanceTo(ctrl.target);
  function pointer(e) {
    const r = canvas.getBoundingClientRect();
    souris.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    rayon.setFromCamera(souris, cam);
  }
  // Début d'un geste : le pivot se met à la profondeur de l'objet visé, sur l'axe du regard (l'image ne bouge pas).
  function saisir(e) {
    pointer(e);
    const h = rayon.intersectObject(monde, true).find((x) => x.object.isMesh && x.object.renderOrder !== 1 && x.distance < 60);
    if (!h) return;
    cam.getWorldDirection(regard);
    ctrl.target.copy(cam.position).addScaledVector(regard, Math.max(h.point.sub(cam.position).dot(regard), PRES));
  }
  function pousser(d, e) {
    vol = null;
    elan = THREE.MathUtils.clamp(elan + d, -1.2, 1.2);
    pointer(e);
  }
  function glisser(dt) {
    const part = calme || Math.abs(elan) < 0.002 ? elan : elan * (1 - Math.exp(-dt * 14)), l = portee();
    elan -= part;
    const k = THREE.MathUtils.clamp(l * Math.exp(part), PRES, LOIN) / l;
    if (k < 1) {
      cam.getWorldDirection(regard);
      rayon.setFromCamera(souris, cam);
      const versCible = fuite.copy(ctrl.target).sub(cam.position).dot(regard) / rayon.ray.direction.dot(regard);
      fuite.copy(rayon.ray.direction).multiplyScalar(versCible).add(cam.position).sub(ctrl.target).multiplyScalar(1 - k);
    } else fuite.set(...(VUES[courant][1])).sub(ctrl.target).multiplyScalar(1 - 1 / k);
    fuite.add(ctrl.target);
    fuite.set(THREE.MathUtils.clamp(fuite.x, 1.2 - L, L - 1.2), THREE.MathUtils.clamp(fuite.y, 0.6, 6.5), THREE.MathUtils.clamp(fuite.z, 1 - P, P + 8));
    regard.copy(cam.position).sub(ctrl.target).multiplyScalar(k);
    ctrl.target.copy(fuite); cam.position.copy(fuite).add(regard);
  }
  // Un défilement de la page qui passe sur la scène continue de défiler ; au bout du zoom, le geste suivant aussi.
  addEventListener('wheel', (e) => {
    if (e.timeStamp - geste > 220 && (prise = stage.contains(e.target))) {
      if (e.deltaY < 0) { vol = null; saisir(e); }
      prise = !(e.deltaY > 0 ? portee() > LOIN - 0.2 : portee() < PRES + 0.1);
    }
    geste = e.timeStamp;
  }, { capture: true, passive: true });
  stage.addEventListener('wheel', (e) => {
    if (!e.ctrlKey && (!prise || Math.abs(e.deltaX) > Math.abs(e.deltaY))) return;
    if (e.cancelable) e.preventDefault();
    pousser(e.deltaY * (e.deltaMode ? 16 : 1) * (e.ctrlKey ? 0.012 : 0.0018), e);      // ctrlKey : pincement (Chrome, Firefox)
  }, { passive: false });
  let echelle = 1;                                                                    // pincement dans Safari
  stage.addEventListener('gesturestart', (e) => { e.preventDefault(); echelle = 1; vol = null; saisir(e); });
  stage.addEventListener('gesturechange', (e) => { e.preventDefault(); pousser(Math.log(echelle / e.scale), e); echelle = e.scale; });

  // ---------------------------------------------------------------- Étiquettes et clics
  const ANCRES = { profil: [0, 7.6, -P], drones: [0, 2.7, -1.4], projets: [-L + 1.6, 5.1, -1.5], outils: [-L + 1.6, 4.7, 7.55], apps: [L - 1.8, 4.5, 5], site: [L - 2.1, 5.7, -2.3], crew: [L - 2.6, 3.5, -8], vitrine: [-9.2, 3.7, 12.2], decor: [9.4, 3.2, 11.4] };
  const tags = Object.keys(ANCRES).filter((k) => document.getElementById(k)).map((k) => {
    const b = document.createElement('button');
    b.type = 'button'; b.tabIndex = -1; b.dataset.view = k; b.textContent = D.words[k];
    if (D.owner && D.gratuits[k]) { const s = document.createElement('small'); s.textContent = D.gratuits[k]; b.append(s); }
    tagsBox.append(b);
    return { b, k, v: new THREE.Vector3(...ANCRES[k]) };
  });
  const rayon = new THREE.Raycaster(), souris = new THREE.Vector2(), tmp = new THREE.Vector3();
  function sous(e) {
    const r = canvas.getBoundingClientRect();
    souris.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    rayon.setFromCamera(souris, cam);
    let o = rayon.intersectObjects(cliquables, true).find((h) => h.object.isMesh && h.object.renderOrder !== 1)?.object, item = null;
    while (o && !o.userData.poste) { item = item || o.userData.item; o = o.parent; }
    return o ? { poste: o.userData.poste, itemId: item } : null;
  }
  let bas = null, survol = 0;
  canvas.addEventListener('pointerdown', (e) => { bas = [e.clientX, e.clientY]; });
  canvas.addEventListener('pointerup', (e) => {
    if (!bas || Math.hypot(e.clientX - bas[0], e.clientY - bas[1]) > 6) return;
    const s = sous(e);
    if (s) ouvrir(s.poste, { itemId: s.itemId });
  });
  canvas.addEventListener('pointermove', (e) => { if (e.pointerType === 'mouse' && !e.buttons && e.timeStamp - survol > 60) { survol = e.timeStamp; canvas.classList.toggle('on-poste', Boolean(sous(e))); } });

  // ---------------------------------------------------------------- Boucle
  function taille() {
    const w = stage.clientWidth, h = stage.clientHeight;
    if (!w || !h) return;
    rendu.setPixelRatio(finesse);
    rendu.setSize(w, h, false);
    cam.aspect = w / h; cam.fov = cam.aspect < 1 ? 58 : 44; cam.updateProjectionMatrix();
  }
  let visible = true, avant = 0, debutBoucle = 0, images = 0, lent = 0, alertes = 0;
  function image(ms) {
    requestAnimationFrame(image);
    if (!visible || document.hidden) { avant = 0; return; }
    const s = ms / 1000, ecart = avant ? s - avant : 0.016, dt = Math.min(ecart, 0.05); avant = s;
    // Appareil lent : moins de pixels plutôt que des saccades.
    debutBoucle ||= ms;
    if (ms - debutBoucle > 3000 && ecart < 0.3) { images += 1; lent += ecart; }
    if (images === 45) {
      alertes = lent / images > 0.034 ? alertes + 1 : 0;
      if (alertes === 2 && finesse > 1) { finesse = Math.max(finesse * 0.75, 1); alertes = 0; taille(); }
      images = 0; lent = 0;
    }
    if (vol) {
      const k = Math.min((ms - vol.d) / 1100, 1), e = k < 0.5 ? 4 * k ** 3 : 1 - (-2 * k + 2) ** 3 / 2;
      cam.position.lerpVectors(vol.de, vol.p, e); ctrl.target.lerpVectors(vol.deT, vol.t, e);
      if (k === 1) vol = null;
    }
    if (elan) glisser(dt);
    ctrl.update();
    // Au poste Drones, les moteurs démarrent et les appareils décollent ; ailleurs, ils restent posés.
    const but = courant === 'drones' && !calme ? 1 : 0;
    if (leve !== but || but) {
      leve = THREE.MathUtils.clamp(leve + Math.sign(but - leve) * dt / 2.2, 0, 1);
      const haut = THREE.MathUtils.smoothstep(leve, 0.45, 1);
      helices.forEach((h, i) => { h.rotation.y += dt * leve * 26 * (i % 2 ? 1 : -1); });
      M.souffle.opacity = 0.2 * leve;
      volants.forEach((v) => { if (!v.vole) return; v.a.position.y = 0.015 + haut * (0.62 + Math.sin(s * 1.3 + v.phase) * 0.05); v.a.rotation.z = haut * Math.sin(s * 0.9 + v.phase) * 0.025; v.om.material.opacity = 0.5; v.om.scale.setScalar(1 + haut * 0.25); });
      rendu.shadowMap.needsUpdate = true;
    }
    const w = stage.clientWidth, h = stage.clientHeight, pris = [];
    for (const { b, k, v } of tags) {
      tmp.copy(v).project(cam);
      const x = (tmp.x + 1) / 2 * w, y = (1 - tmp.y) / 2 * h, l = b.offsetWidth / 2 + 6;
      const cx = Math.min(Math.max(x, l), w - l);
      let off = courant !== 'ensemble' || tmp.z > 1 || y < 14 || y > h - 60 || Math.abs(cx - x) > 60;
      if (!off && pris.some(([a, c, m]) => Math.abs(a - cx) < m + l && Math.abs(c - y) < b.offsetHeight + 4)) off = true;
      if (!off) pris.push([cx, y, l]);
      b.classList.toggle('off', off);
      b.style.transform = `translate(${cx}px, ${y}px) translate(-50%, -50%)`;
    }
    rendu.render(monde, cam);
  }
  new ResizeObserver(taille).observe(stage);
  new IntersectionObserver(([e]) => { visible = e.isIntersecting; }).observe(stage);
  taille();
  aller('ensemble', true);
  requestAnimationFrame(image);
  return { aller, zoom, decorer, nommer };
}

try {
  await Promise.race([document.fonts.load(`700 40px 'Plus Jakarta Sans'`), new Promise((r) => setTimeout(r, 1200))]).catch(() => {});
  scene3d = monter();
} catch (err) {
  console.error('hangar 3D', err);
  page.querySelector('[data-no3d]').hidden = false;
  canvas.hidden = true;
}

// ------------------------------------------------------------------ Décor : montré tout de suite, enregistré dans la foulée
const form = side.querySelector('[data-decor]');
if (form) {
  const etat = form.querySelector('[data-state]');
  let attente = 0, tour = 0;
  const garder = async () => {
    const n = ++tour;
    let ok = false;
    try {
      ok = (await fetch(form.action, { method: 'POST', body: new FormData(form), headers: { 'X-Requested-With': 'fetch' }, redirect: 'manual' })).status === 204;
    } catch { /* hors ligne : dit plus bas */ }
    if (n !== tour) return;
    etat.textContent = ok ? form.dataset.saved : form.dataset.failed;
    etat.classList.toggle('bad', !ok);
  };
  form.addEventListener('input', () => {
    const f = new FormData(form), nom = f.get('name').trim() || D.who;
    page.querySelector('[data-sign]').textContent = nom;
    scene3d?.decorer({ style: f.get('style'), wall: f.get('wall'), floor: f.get('floor'), light: f.get('light') });
    scene3d?.nommer(nom);
    clearTimeout(attente);
    attente = setTimeout(garder, 450);
  });
  form.addEventListener('submit', (e) => { e.preventDefault(); clearTimeout(attente); garder(); });
}

// ------------------------------------------------------------------ Retour d'un formulaire : #projet-12, #vitrine…
function selonAdresse(camera) {
  const h = decodeURIComponent(location.hash.slice(1));
  const li = h ? document.getElementById(h) : null;
  if (li?.dataset.item) ouvrir(li.closest('.hgr-panel').id, { itemId: li.dataset.item, camera });
  else ouvrir(panels.some((p) => p.id === h) ? h : 'profil', { camera: camera && Boolean(h) });
  scrollTo({ top: 0 });
}
selonAdresse(true);
addEventListener('hashchange', () => selonAdresse(true));
