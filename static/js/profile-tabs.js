/* Onglets de « Mon profil pilote » (Profil, Medias, Paiement, Brevets, Flotte).
   - Sans JavaScript, tous les blocs restent affiches les uns sous les autres.
   - Une ancre (#specialites, #assurance...) ouvre l'onglet qui la contient.
   - Apres l'envoi d'un formulaire, on revient sur le meme onglet.
   - Modifications non enregistrees du formulaire principal : pastille sur
     l'onglet Profil et avertissement avant de quitter la page. */
(function () {
  var nav = document.querySelector(".ptabs");
  if (!nav) return;
  var panels = Array.prototype.slice.call(document.querySelectorAll(".tab-panel[data-tab]"));
  var tabs = Array.prototype.slice.call(nav.querySelectorAll("[data-tab]"));
  document.documentElement.classList.add("js-tabs");
  var KEY = "aubepilot.profileTab";

  function activate(name, focusTab) {
    if (!panels.some(function (p) { return p.dataset.tab === name; })) name = "profil";
    panels.forEach(function (p) { p.hidden = p.dataset.tab !== name; });
    tabs.forEach(function (t) {
      var on = t.dataset.tab === name;
      t.setAttribute("aria-selected", on ? "true" : "false");
      t.classList.toggle("on", on);
      t.tabIndex = on ? 0 : -1;
      if (on && focusTab) t.focus();
    });
  }

  function fromHash() {
    var h = decodeURIComponent((location.hash || "").slice(1));
    if (!h) return false;
    var el = document.getElementById(h);
    if (!el) return false;
    var panel = el.classList.contains("tab-panel") ? el : el.closest(".tab-panel");
    if (!panel) return false;
    activate(panel.dataset.tab);
    if (el !== panel) setTimeout(function () { el.scrollIntoView({ block: "start" }); }, 0);
    return true;
  }

  tabs.forEach(function (t, i) {
    t.addEventListener("click", function (e) {
      e.preventDefault();
      activate(t.dataset.tab);
      history.replaceState(null, "", "#t-" + t.dataset.tab);
    });
    t.addEventListener("keydown", function (e) {
      var d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
      if (!d) return;
      e.preventDefault();
      var n = tabs[(i + d + tabs.length) % tabs.length];
      activate(n.dataset.tab, true);
      history.replaceState(null, "", "#t-" + n.dataset.tab);
    });
  });
  window.addEventListener("hashchange", fromHash);

  if (!fromHash()) {
    var last = null;
    try { last = sessionStorage.getItem(KEY); sessionStorage.removeItem(KEY); } catch (e) {}
    activate(last || "profil");
  }

  // Revenir sur le meme onglet apres un envoi (le serveur renvoie sur la page).
  document.addEventListener("submit", function (e) {
    var p = e.target.closest && e.target.closest(".tab-panel");
    if (p) { try { sessionStorage.setItem(KEY, p.dataset.tab); } catch (err) {} }
  }, true);

  // Modifications non enregistrees du formulaire principal.
  var form = document.getElementById("profile-form");
  if (form) {
    var dirty = false;
    var tab = nav.querySelector('[data-tab="profil"]');
    var mark = function () {
      if (dirty) return;
      dirty = true;
      if (tab) tab.classList.add("dirty");
      form.classList.add("dirty");
    };
    form.addEventListener("input", mark);
    form.addEventListener("change", mark);
    form.addEventListener("submit", function () { dirty = false; });
    window.addEventListener("beforeunload", function (e) {
      if (!dirty) return;
      e.preventDefault();
      e.returnValue = "";
    });
  }
})();
