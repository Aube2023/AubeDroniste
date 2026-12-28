/* Mascotte (2026-12-14) : l’ourson pilote (tuque, lunettes) qui passe la tête
   au-dessus de la barre de recherche (templates/_mascotte.html).
   - il sort de derrière la barre peu après l'arrivée sur la page ;
   - ses yeux suivent la souris (ou regardent le champ quand on y tape) ;
   - il cligne des yeux de temps en temps, penche la tête quand on l'oublie ;
   - survol : il fait coucou ; clic : il met le curseur dans le champ « Où » ;
   - on tape : il sourit, le drone accélère ; on lance la recherche : il saute.
   Décor seulement. Animations réduites : il apparaît, immobile. Coupé avec
   le menu « Effets » = Aucun (html[data-fx=off], cf. style.css). */
(function () {
  var calme = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;

  function vivre(m) {
    var bar = m.parentNode;
    var mains = bar.querySelector(".mascotte-mains");
    var tete = m.querySelector(".m-tete");
    var yeux = [].slice.call(m.querySelectorAll(".m-oeil"));
    var champ = bar.querySelector('input[name="near"]') || bar.querySelector("input, select");
    var form = bar.closest("form");
    var both = function (fn) { fn(m); if (mains) fn(mains); };
    var etat = function (cls, on) { both(function (el) { el.classList.toggle(cls, on); }); };
    var joieT = 0, oubliT = 0;

    setTimeout(function () { etat("on", true); }, calme ? 0 : 700);
    if (calme) return;

    // --- regard -----------------------------------------------------------
    function regarder(px, py) {
      var r = tete.getBoundingClientRect();
      if (!r.width) return;
      var k = r.width / 100;
      yeux.forEach(function (oe) {
        var cx = r.left + (+oe.dataset.cx) * k, cy = r.top + (+oe.dataset.cy) * k;
        var dx = px - cx, dy = py - cy, d = Math.hypot(dx, dy) || 1;
        var f = Math.min(1, d / 160);
        oe.querySelector(".m-iris").setAttribute("transform",
          "translate(" + (dx / d * 2.6 * f).toFixed(2) + " " + (dy / d * 2.4 * f).toFixed(2) + ")");
      });
    }
    var raf = 0, mx = 0, my = 0;
    document.addEventListener("pointermove", function (e) {
      if (e.pointerType !== "mouse") return;
      mx = e.clientX; my = e.clientY;
      if (document.activeElement === champ) return;
      if (!raf) raf = requestAnimationFrame(function () { raf = 0; regarder(mx, my); });
      reveil();
    }, { passive: true });

    // --- clignements --------------------------------------------------------
    (function cligne() {
      setTimeout(function () {
        yeux.forEach(function (oe) { oe.classList.add("cligne"); });
        setTimeout(function () { yeux.forEach(function (oe) { oe.classList.remove("cligne"); }); }, 120);
        cligne();
      }, 2200 + Math.random() * 3800);
    })();

    // --- on l'oublie : il penche la tête -----------------------------------
    // Vitesse (2026-12-28) : hélices, drone et oreilles animés sans fin
    // redessinaient l'ourson 60 fois par seconde tant que la page restait
    // ouverte. Il s'endort (animations en pause, classe « dort ») quand on
    // l'oublie ou qu'il sort de l'écran, et se réveille au moindre geste.
    var vu = true;
    function reveil() {
      m.classList.remove("penche");
      m.classList.toggle("dort", !vu);
      clearTimeout(oubliT);
      oubliT = setTimeout(function () { m.classList.add("penche", "dort"); }, 9000);
    }
    reveil();
    if ("IntersectionObserver" in window) new IntersectionObserver(function (es) {
      vu = es[0].isIntersecting;
      if (vu) reveil(); else m.classList.add("dort");
    }).observe(m);

    // --- coucou au survol, clic = aller au champ ---------------------------
    tete.addEventListener("pointerenter", function () { etat("coucou", true); });
    tete.addEventListener("pointerleave", function () { etat("coucou", false); });
    tete.addEventListener("click", function () {
      etat("coucou", false);
      m.classList.remove("bond"); void m.offsetWidth; m.classList.add("bond");
      if (champ) champ.focus();
    });

    // --- on tape ------------------------------------------------------------
    if (champ) {
      var regardChamp = function () {
        var r = champ.getBoundingClientRect();
        regarder(r.left + Math.min(r.width, 12 + (champ.value || "").length * 8), r.top + r.height / 2);
      };
      champ.addEventListener("focus", function () { regardChamp(); reveil(); });
      champ.addEventListener("blur", function () { etat("joie", false); });
      champ.addEventListener("input", function () {
        regardChamp(); reveil();
        etat("joie", true);
        clearTimeout(joieT);
        joieT = setTimeout(function () { etat("joie", false); }, 1400);
      });
    }
    if (form) form.addEventListener("submit", function () {
      etat("joie", true);
      m.classList.remove("bond"); void m.offsetWidth; m.classList.add("bond");
    });
  }

  function go() { [].forEach.call(document.querySelectorAll(".mascotte"), vivre); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", go);
  else go();
})();
