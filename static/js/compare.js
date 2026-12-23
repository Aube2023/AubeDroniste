/* Comparer des pilotes : bouton « Comparer » sur chaque carte et sur la fiche,
   barre en bas de page avec la selection (4 au plus), gardee sur l'appareil
   (localStorage). La page /pilotes/comparer lit les numeros dans son adresse,
   donc le lien se partage. Sert aussi l'envoi automatique du menu « Trier par ». */
(function () {
  "use strict";
  var KEY = "aube-compare", MAX = 4;
  var cfg = document.getElementById("compare-cfg");

  document.addEventListener("change", function (e) {
    if (e.target.matches && e.target.matches("select[data-autosubmit]")) e.target.form.submit();
  });
  if (!cfg) return;
  var L = cfg.dataset, list = [];

  function clean(a) {
    var out = [];
    (Array.isArray(a) ? a : []).forEach(function (x) {
      if (x && /^\d+$/.test(String(x.id)) && !out.some(function (y) { return y.id === String(x.id); }))
        out.push({ id: String(x.id), name: String(x.name || "").slice(0, 80) });
    });
    return out.slice(0, MAX);
  }
  function load() { try { list = clean(JSON.parse(localStorage.getItem(KEY))); } catch (e) { list = []; } }
  function save() { try { localStorage.setItem(KEY, JSON.stringify(list)); } catch (e) {} }
  function has(id) { return list.some(function (x) { return x.id === id; }); }

  var bar = document.createElement("div");
  bar.className = "cmp-bar"; bar.hidden = true;
  bar.setAttribute("role", "region"); bar.setAttribute("aria-label", L.title);
  document.body.appendChild(bar);
  var live = document.createElement("div");
  live.className = "cmp-live"; live.setAttribute("aria-live", "polite");
  document.body.appendChild(live);

  function el(tag, cls, text) {
    var n = document.createElement(tag); n.className = cls; n.textContent = text; return n;
  }
  function render() {
    document.querySelectorAll("[data-compare]").forEach(function (b) {
      var on = has(b.dataset.compare);
      b.classList.toggle("on", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
      b.textContent = (on ? "✓ " : "⇄ ") + L.add;
    });
    bar.textContent = "";
    bar.hidden = !list.length || L.page === "1";
    document.documentElement.classList.toggle("has-cmp-bar", !bar.hidden);
    if (bar.hidden) return;
    list.forEach(function (x) {
      var b = el("button", "cmp-chip", x.name + " ✕");
      b.type = "button"; b.dataset.drop = x.id; b.setAttribute("aria-label", L.remove + " : " + x.name);
      bar.appendChild(b);
    });
    var go = el("a", "cta", L.add + " (" + list.length + ")");
    go.href = L.url + "?ids=" + list.map(function (x) { return x.id; }).join(",");
    bar.appendChild(go);
  }
  function drop(id) { list = list.filter(function (x) { return x.id !== id; }); save(); render(); }
  function toggle(b) {
    load();
    var id = b.dataset.compare;
    if (has(id)) return drop(id);
    if (list.length >= MAX) {
      live.textContent = L.max; live.classList.add("show");
      setTimeout(function () { live.classList.remove("show"); live.textContent = ""; }, 3500);
      return;
    }
    list.push({ id: id, name: b.dataset.name || "" }); save(); render();
  }

  // Le bouton est pose par script : la carte entiere est un lien, il ne doit
  // exister que si l'on peut empecher ce lien de partir.
  document.querySelectorAll(".pilot-card[data-pilot-id]").forEach(function (card) {
    var name = card.querySelector(".name-text"), foot = card.querySelector(".foot");
    if (!foot) return;
    var b = el("button", "cmp-btn", "");
    b.type = "button"; b.dataset.compare = card.dataset.pilotId;
    b.dataset.name = name ? name.textContent.trim() : "";
    foot.insertBefore(b, foot.lastElementChild);
  });
  document.addEventListener("click", function (e) {
    if (!e.target.closest) return;
    var b = e.target.closest("[data-compare]");
    if (b) { e.preventDefault(); e.stopPropagation(); return toggle(b); }
    var d = e.target.closest("[data-drop]");
    if (d) return drop(d.dataset.drop);
    var r = e.target.closest("[data-compare-remove]");
    if (r) drop(r.dataset.compareRemove);          // puis le lien recharge la page
  }, true);
  document.addEventListener("keydown", function (e) {
    if ((e.key === "Enter" || e.key === " ") && e.target.matches && e.target.matches(".pilot-card [data-compare]"))
      e.stopPropagation();
  }, true);
  window.addEventListener("pageshow", function () { load(); render(); });
  load(); render();
})();
