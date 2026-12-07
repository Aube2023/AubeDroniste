/* Vue de fiche pilote : comptee seulement si la page a vraiment ete affichee
   (onglet visible au moins 2,5 s). Envoie le jeton signe de la page et le
   referent ; aucun cookie, aucun identifiant. */
(function () {
  var el = document.querySelector("[data-view-beacon]");
  if (!el || !navigator.sendBeacon || !window.FormData) return;
  var sent = false, shown = 0, timer = null;
  function send() {
    if (sent) return;
    sent = true;
    var fd = new FormData();
    fd.append("t", el.getAttribute("data-token"));
    fd.append("r", document.referrer || "");
    navigator.sendBeacon(el.getAttribute("data-url"), fd);
  }
  function arm() {
    if (sent || document.visibilityState !== "visible") return;
    shown = Date.now();
    clearTimeout(timer);
    timer = setTimeout(send, 2500);
  }
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible") arm(); else clearTimeout(timer);
  });
  arm();
})();
