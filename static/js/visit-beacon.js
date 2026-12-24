/* Page vue par un visiteur : comptee seulement si la page a vraiment ete
   affichee (onglet visible 1,5 s). Renvoie le jeton signe recu avec la page,
   rien d'autre : ni cookie, ni identifiant. Un collecteur qui telecharge la
   page sans l'executer n'arrive pas jusqu'ici (voir app.py, visit_beacon). */
(function () {
  var el = document.querySelector("[data-visit-beacon]");
  if (!el || navigator.webdriver || !navigator.sendBeacon || !window.FormData) return;
  var sent = false, timer = null;
  function send() {
    if (sent) return;
    sent = true;
    var fd = new FormData();
    fd.append("t", el.getAttribute("data-token"));
    navigator.sendBeacon(el.getAttribute("data-url"), fd);
  }
  function arm() {
    clearTimeout(timer);
    if (!sent && document.visibilityState === "visible") timer = setTimeout(send, 1500);
  }
  document.addEventListener("visibilitychange", arm);
  arm();
})();
