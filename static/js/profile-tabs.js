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
      // Sur téléphone, l'onglet actif reste visible dans la barre qui défile
      // (défilement horizontal seulement : la page ne bouge pas).
      if (on && nav.scrollWidth > nav.clientWidth && getComputedStyle(nav).direction !== "rtl") {
        nav.scrollLeft = Math.max(0, t.offsetLeft - (nav.clientWidth - t.offsetWidth) / 2);
      }
    });
    edge();
  }

  // Fondu à droite tant qu'il reste des onglets cachés (voir .ptabs.at-end).
  function edge() {
    nav.classList.toggle("at-end", Math.abs(nav.scrollLeft) + nav.clientWidth >= nav.scrollWidth - 4);
  }
  nav.addEventListener("scroll", edge, { passive: true });

  function fromHash() {
    var h = location.hash.slice(1);
    if (!h) return false;
    var el = document.getElementById(h);
    if (!el) return false;
    var panel = el.classList.contains("tab-panel") ? el : el.closest(".tab-panel");
    if (!panel) return false;
    activate(panel.dataset.tab);
    requestAnimationFrame(function () { el.scrollIntoView({ block: "start" }); });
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

  var last = null;
  try { last = sessionStorage.getItem(KEY); sessionStorage.removeItem(KEY); } catch (e) {}
  if (!fromHash()) activate(last || "profil");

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
