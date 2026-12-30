// Visionneuse des fichiers STL d'un projet (templates/project_detail.html).
// Le premier modèle s'affiche seul s'il est léger ; les autres, au bouton « Voir en 3D ».
// Sans WebGL ou devant un fichier illisible, la vue reste cachée et le téléchargement marche.
import * as THREE from '../vendor/three-0.161.0/three.module.min.js';
import { OrbitControls } from '../vendor/three-0.161.0/OrbitControls.js';

const AUTO_MAX = 3 * 1024 * 1024;
const stage = document.querySelector('[data-stl-stage]');
const buttons = [...document.querySelectorAll('[data-stl]')];
let view = null;

// STL binaire (80 octets, nombre, 50 octets par facette) ou texte (« vertex x y z »).
function triangles(buffer) {
  const data = new DataView(buffer);
  const n = buffer.byteLength >= 84 ? data.getUint32(80, true) : 0;
  if (n && buffer.byteLength >= 84 + n * 50) {
    const out = new Float32Array(n * 9);
    for (let i = 0; i < n; i++) for (let k = 0; k < 9; k++) out[i * 9 + k] = data.getFloat32(84 + i * 50 + 12 + k * 4, true);
    return out;
  }
  const text = new TextDecoder().decode(buffer);
  const out = [];
  for (const m of text.matchAll(/vertex\s+(\S+)\s+(\S+)\s+(\S+)/g)) out.push(+m[1], +m[2], +m[3]);
  return new Float32Array(out.slice(0, out.length - (out.length % 9)));
}

function build() {
  const canvas = stage.querySelector('canvas');
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(35, 1, 0.1, 1e6);
  camera.up.set(0, 0, 1);                    // les pièces à imprimer ont Z vers le haut
  scene.add(new THREE.HemisphereLight(0xffffff, 0x8890b0, 2.2));
  const sun = new THREE.DirectionalLight(0xffffff, 2);
  camera.add(sun);
  sun.position.set(1, 1.4, 1);
  scene.add(camera);
  const controls = new OrbitControls(camera, canvas);
  controls.enableZoom = false;               // la molette fait défiler la page ; zoom après un clic
  canvas.addEventListener('pointerdown', () => { controls.enableZoom = true; });
  canvas.addEventListener('pointerleave', () => { controls.enableZoom = false; });
  const material = new THREE.MeshStandardMaterial({ color: 0x6b7fd0, roughness: 0.62, metalness: 0.08, flatShading: true, side: THREE.DoubleSide });
  const mesh = new THREE.Mesh(new THREE.BufferGeometry(), material);
  scene.add(mesh);
  const draw = () => renderer.render(scene, camera);
  controls.addEventListener('change', draw);
  const resize = () => {
    const w = stage.clientWidth, h = stage.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    draw();
  };
  new ResizeObserver(resize).observe(stage);
  return {
    show(points) {
      mesh.geometry.dispose();
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.BufferAttribute(points, 3));
      g.center();
      g.computeVertexNormals();
      g.computeBoundingSphere();
      mesh.geometry = g;
      const r = g.boundingSphere.radius || 1;
      camera.near = r / 100;
      camera.far = r * 100;
      camera.position.set(r * 1.55, -r * 2.05, r * 1.35);
      controls.target.set(0, 0, 0);
      controls.update();
      resize();
    },
  };
}

async function show(button, scroll) {
  button.disabled = true;
  try {
    const r = await fetch(button.dataset.stl, { signal: AbortSignal.timeout(60000) });
    if (!r.ok) throw new Error(r.status);
    const points = triangles(await r.arrayBuffer());
    if (!points.length) throw new Error('STL vide');
    stage.hidden = false;
    view = view || build();
    view.show(points);
    stage.querySelector('[data-stl-name]').textContent = button.dataset.name;
    if (scroll) stage.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  } catch (err) {
    console.warn('modèle 3D non affiché', err);
    if (!view) stage.hidden = true;
  }
  button.disabled = false;
}

buttons.forEach((b) => b.addEventListener('click', () => show(b, true)));
const first = buttons.find((b) => +b.dataset.size <= AUTO_MAX);
if (first) show(first, false);
