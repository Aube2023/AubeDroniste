// Visite guidée des nouveaux pilotes (templates/_bienvenue.html) : une bulle à la fois,
// avec une flèche vers le vrai endroit de la page et le reste assombri.
// Étapes et textes dans <script type="application/json" id="decouverte-data">.
// Démarre seule une fois par appareil (localStorage), puis par le bouton [data-decouverte].
(function () {
  'use strict';
  const src = document.getElementById('decouverte-data');
  if (!src) return;
  const D = JSON.parse(src.textContent);
  const CLE = 'ap_decouverte_vue';
  const doux = matchMedia('(prefers-reduced-motion: reduce)').matches;
  let i = -1, etapes = [], cible = null, voile, bulle;

  const visible = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden'; };
  const trouver = (sels) => { for (const s of sels) { for (const el of document.querySelectorAll(s)) if (visible(el)) return el; } return null; };

  function construire() {
    voile = document.createElement('div'); voile.className = 'tour-spot'; voile.setAttribute('aria-hidden', 'true');
    bulle = document.createElement('div'); bulle.className = 'tour-bulle'; bulle.setAttribute('role', 'dialog');
    bulle.setAttribute('aria-modal', 'false'); bulle.tabIndex = -1;
    bulle.innerHTML = '<span class="tour-fleche" aria-hidden="true"></span><p class="tour-n"></p><h3></h3><p class="tour-t"></p>' +
      '<div class="tour-btns"><button type="button" class="tour-passer"></button><span></span>' +
      '<button type="button" class="ghost tour-prec"></button><button type="button" class="cta tour-suiv"></button></div>';
    bulle.querySelector('.tour-passer').textContent = D.words.skip;
    bulle.querySelector('.tour-prec').textContent = D.words.prev;
    bulle.querySelector('.tour-passer').addEventListener('click', fermer);
    bulle.querySelector('.tour-prec').addEventListener('click', () => aller(i - 1));
    bulle.querySelector('.tour-suiv').addEventListener('click', () => aller(i + 1));
    document.body.append(voile, bulle);
  }

  function placer() {
    if (!cible) return;
    const r = cible.getBoundingClientRect(), m = 6, vw = innerWidth, vh = innerHeight;
    Object.assign(voile.style, { left: r.left - m + 'px', top: r.top - m + 'px', width: r.width + 2 * m + 'px', height: r.height + 2 * m + 'px' });
    const bw = Math.min(340, vw - 24), bh = bulle.offsetHeight;
    const dessous = r.bottom + 16 + bh < vh || r.top - 16 - bh < 0;
    const top = dessous ? r.bottom + 16 : r.top - 16 - bh;
    const cx = r.left + r.width / 2;
    const left = Math.max(12, Math.min(vw - bw - 12, cx - bw / 2));
    Object.assign(bulle.style, { width: bw + 'px', left: left + 'px', top: Math.max(12, Math.min(vh - bh - 12, top)) + 'px' });
    bulle.classList.toggle('en-haut', !dessous);
    bulle.querySelector('.tour-fleche').style.left = Math.max(18, Math.min(bw - 18, cx - left)) + 'px';
  }

  function aller(n) {
    if (n < 0) return;
    if (n >= etapes.length) return fermer();
    i = n; const e = etapes[i]; cible = e.el;
    bulle.querySelector('.tour-n').textContent = (i + 1) + ' / ' + etapes.length;
    bulle.querySelector('h3').textContent = e.titre;
    bulle.querySelector('.tour-t').textContent = e.texte;
    bulle.querySelector('.tour-prec').hidden = i === 0;
    bulle.querySelector('.tour-suiv').textContent = i === etapes.length - 1 ? D.words.done : D.words.next;
    cible.scrollIntoView({ block: 'center', behavior: doux ? 'auto' : 'smooth' });
    placer(); setTimeout(placer, doux ? 0 : 400);
    bulle.focus({ preventScroll: true });
  }

  function ouvrir() {
    etapes = D.steps.map((s) => ({ ...s, el: trouver(s.sel) })).filter((s) => s.el);
    if (!etapes.length) return;
    if (!bulle) construire();
    document.documentElement.classList.add('tour-on');
    voile.hidden = bulle.hidden = false;
    addEventListener('scroll', placer, { passive: true }); addEventListener('resize', placer);
    aller(0);
  }

  function fermer() {
    try { localStorage.setItem(CLE, '1'); } catch (_) { /* navigation privée */ }
    document.documentElement.classList.remove('tour-on');
    if (bulle) { voile.hidden = bulle.hidden = true; }
    removeEventListener('scroll', placer); removeEventListener('resize', placer);
    cible = null; const b = document.querySelector('[data-decouverte]'); if (b) b.focus();
  }

  document.addEventListener('keydown', (ev) => {
    if (!cible) return;
    if (ev.key === 'Escape') fermer();
    else if (ev.key === 'ArrowRight') aller(i + 1);
    else if (ev.key === 'ArrowLeft') aller(i - 1);
  });
  document.querySelectorAll('[data-decouverte]').forEach((b) => b.addEventListener('click', ouvrir));
  let vue = false; try { vue = localStorage.getItem(CLE) === '1'; } catch (_) { vue = true; }
  if (!vue && D.auto) setTimeout(ouvrir, 700);
})();
