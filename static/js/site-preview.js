/* Site web du membre, parcouru depuis sa fiche (templates/_site_card.html).
   Le site n'est chargé qu'au clic, dans un cadre isolé : il ne peut ni remplacer
   la page ni lire quoi que ce soit chez nous. Fermer le décharge. Sans
   JavaScript (ou sans <dialog>), l'image ouvre simplement le site à part. */
(function () {
  var dialog = document.getElementById('site-dialog');
  if (!dialog || !dialog.showModal) return;
  var stage = dialog.querySelector('.site-stage');

  function ouvrir(e) {
    // Clic molette, Cmd ou Ctrl : le visiteur veut un nouvel onglet.
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;
    e.preventDefault();
    var frame = document.createElement('iframe');
    frame.setAttribute('sandbox', 'allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox');
    frame.setAttribute('allow', 'fullscreen');
    frame.referrerPolicy = 'strict-origin-when-cross-origin';
    frame.title = dialog.getAttribute('aria-label');
    frame.addEventListener('load', function () { stage.classList.add('ready'); });
    frame.src = dialog.getAttribute('data-src');
    stage.classList.remove('ready');
    stage.appendChild(frame);
    document.documentElement.classList.add('site-open');
    dialog.showModal();
  }

  [].forEach.call(document.querySelectorAll('[data-site-open]'), function (b) {
    b.hidden = false;
    b.addEventListener('click', ouvrir);
  });
  dialog.querySelector('[data-site-close]').addEventListener('click', function () { dialog.close(); });
  // Bouton, touche Échap ou retour : même ménage.
  dialog.addEventListener('close', function () {
    var frame = stage.querySelector('iframe');
    if (frame) frame.remove();
    document.documentElement.classList.remove('site-open');
  });
})();
