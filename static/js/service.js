/* Page d'un service (templates/service_detail.html, 2026-12-28).
   - Onglets des niveaux (Basique, Standard, Premium) de la boîte de
     réservation : clic, flèches gauche/droite, Début/Fin. Sans JavaScript,
     seul le premier niveau s'affiche et le tableau « Comparer » montre tout.
   - Galerie : une vignette remplace la grande image (le zoom suit). */
(function () {
  var tabs = [].slice.call(document.querySelectorAll('.svc-tabs [role="tab"]'));
  function choisir(tab, focus) {
    tabs.forEach(function (t) {
      var on = t === tab;
      t.setAttribute('aria-selected', on ? 'true' : 'false');
      t.tabIndex = on ? 0 : -1;
      var panel = document.getElementById(t.getAttribute('aria-controls'));
      if (panel) panel.hidden = !on;
    });
    if (focus) tab.focus();
  }
  tabs.forEach(function (tab, i) {
    tab.addEventListener('click', function () { choisir(tab, false); });
    tab.addEventListener('keydown', function (e) {
      var rtl = document.documentElement.dir === 'rtl';
      var j = null;
      if (e.key === (rtl ? 'ArrowLeft' : 'ArrowRight')) j = (i + 1) % tabs.length;
      else if (e.key === (rtl ? 'ArrowRight' : 'ArrowLeft')) j = (i - 1 + tabs.length) % tabs.length;
      else if (e.key === 'Home') j = 0;
      else if (e.key === 'End') j = tabs.length - 1;
      if (j === null) return;
      e.preventDefault();
      choisir(tabs[j], true);
    });
  });

  var stage = document.getElementById('svc-stage-img');
  [].forEach.call(document.querySelectorAll('.svc-thumb'), function (b) {
    b.addEventListener('click', function () {
      if (!stage) return;
      stage.src = b.getAttribute('data-src');
      stage.setAttribute('data-full', b.getAttribute('data-full'));
      [].forEach.call(document.querySelectorAll('.svc-thumb.on'), function (o) { o.classList.remove('on'); });
      b.classList.add('on');
    });
  });
})();
