/* Mascottes des pays sur la carte (2026-12-14).
   Quand la carte montre un pays (zoom 3 à 10, centre dans le pays), sa mascotte
   entre par la droite, traverse le bas de la carte, fait coucou, puis s'assoit
   dans le coin en bas à gauche et ne bouge plus. Un clic sur elle : petit saut
   et un bonjour. Une seule traversée par pays et par visite (sessionStorage).
   Canada = l'ourson à la tuque (comme la barre de recherche), France = le coq,
   États-Unis = l'aigle. Pays reconnus par des cadres approximatifs : un pays
   absent de PAYS n'a pas de mascotte. Décor seulement : aria-hidden, coupé
   par « Effets : Aucun », sans marche si animations réduites.
   Branché sur window.AubeMap (templates/_map.html) sans toucher à la carte. */
(function () {
  var root = document.documentElement;
  var calme = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;

  // --- dessins (vus de profil, tournés vers la droite) ----------------------
  var PATTES = function (c, s) {
    return '<g class="mm-patte mm-a"><rect x="21" y="52" width="6" height="10" rx="3" fill="' + c + '" stroke="' + s + '" stroke-width="1.2"/></g>' +
           '<g class="mm-patte mm-b"><rect x="31" y="52" width="6" height="10" rx="3" fill="' + c + '" stroke="' + s + '" stroke-width="1.2"/></g>';
  };
  var PATTES_OISEAU = '<g class="mm-patte mm-a" stroke="#c98a12" stroke-width="2.2" stroke-linecap="round" fill="none"><path d="M24 50 V60 M24 60 L20 62 M24 60 L28 62"/></g>' +
                      '<g class="mm-patte mm-b" stroke="#c98a12" stroke-width="2.2" stroke-linecap="round" fill="none"><path d="M32 50 V60 M32 60 L28 62 M32 60 L36 62"/></g>';
  var OEIL = function (x, y, r) {
    return '<g class="mm-oeil"><ellipse cx="' + x + '" cy="' + y + '" rx="' + r + '" ry="' + (r * 1.2) + '" fill="#fff" stroke="#2a1a12" stroke-width=".8"/>' +
           '<ellipse cx="' + (x + .6) + '" cy="' + (y + .4) + '" rx="' + (r * .72) + '" ry="' + (r * .9) + '" fill="#2a1a12"/>' +
           '<circle cx="' + (x - .2) + '" cy="' + (y - r * .45) + '" r="' + (r * .32) + '" fill="#fff"/></g>';
  };
  var DESSINS = {
    ourson:
      PATTES("#8a5a36", "#4a2c18") +
      '<ellipse cx="29" cy="44" rx="14" ry="12" fill="#8a5a36" stroke="#4a2c18" stroke-width="1.3"/>' +
      '<ellipse cx="31" cy="46" rx="8" ry="7" fill="#d9a882"/>' +
      '<g class="mm-bras"><ellipse cx="38" cy="42" rx="3.4" ry="6" fill="#8a5a36" stroke="#4a2c18" stroke-width="1.2"/></g>' +
      '<circle cx="24" cy="14" r="5.5" fill="#8a5a36" stroke="#4a2c18" stroke-width="1.2"/><circle cx="24" cy="14" r="2.8" fill="#e8b89a"/>' +
      '<circle cx="40" cy="14" r="5.5" fill="#8a5a36" stroke="#4a2c18" stroke-width="1.2"/><circle cx="40" cy="14" r="2.8" fill="#e8b89a"/>' +
      '<ellipse cx="32" cy="25" rx="14" ry="12.5" fill="#9a6640" stroke="#4a2c18" stroke-width="1.3"/>' +
      '<ellipse cx="39" cy="30" rx="7" ry="5.4" fill="#f1d2b6" stroke="#4a2c18" stroke-width="1"/>' +
      '<path d="M40 27 C40 25.4 44.6 25.4 44.6 27 C44.6 28.6 43 29.4 42.3 29.4 C41.6 29.4 40 28.6 40 27 Z" fill="#2a1a12"/>' +
      '<path d="M37 32.4 Q39.5 34.6 42.4 32.6" fill="none" stroke="#4a2c18" stroke-width="1.1" stroke-linecap="round"/>' +
      OEIL(29.5, 23, 2.6) + OEIL(37.5, 23, 2.6) +
      '<ellipse cx="27" cy="29" rx="2.4" ry="1.3" fill="#ff8f8f" opacity=".5"/>' +
      '<path d="M21 15 C21 6 27 2 32 2 C37 2 43 6 43 15 Z" fill="#d52b1e" stroke="#7a1410" stroke-width="1.1"/>' +
      '<rect x="19.5" y="13" width="25" height="5" rx="2.5" fill="#fff" stroke="#7a1410" stroke-width="1"/>' +
      '<circle cx="32" cy="2.4" r="3" fill="#fff" stroke="#7a1410" stroke-width="1"/>',
    coq:
      PATTES_OISEAU +
      '<path d="M18 40 C8 34 6 22 12 14 C14 24 18 28 22 32 Z" fill="#2b4fb8" stroke="#152a66" stroke-width="1.1"/>' +
      '<path d="M18 42 C6 40 2 30 5 22 C9 30 14 34 21 36 Z" fill="#fff" stroke="#9aa3b8" stroke-width="1.1"/>' +
      '<path d="M19 45 C8 46 3 40 3 33 C8 38 14 40 21 40 Z" fill="#d52b1e" stroke="#7a1410" stroke-width="1.1"/>' +
      '<ellipse cx="29" cy="40" rx="13" ry="11" fill="#fbf6ea" stroke="#8a7a5a" stroke-width="1.2"/>' +
      '<g class="mm-bras"><path d="M22 38 C26 34 34 35 35 42 C30 44 25 43 22 38 Z" fill="#efe4c8" stroke="#8a7a5a" stroke-width="1"/></g>' +
      '<ellipse cx="37" cy="23" rx="8.6" ry="9.4" fill="#fbf6ea" stroke="#8a7a5a" stroke-width="1.2"/>' +
      '<path d="M31 15 C31 10 33 9 34.5 12 C35 7 38 7 38.6 11.5 C40 8 43 9 42 14 C40 15.5 34 16 31 15 Z" fill="#e02a2a" stroke="#8a1414" stroke-width="1"/>' +
      '<path d="M44.6 21.5 L51 24 L44.6 26.4 Z" fill="#f2b21b" stroke="#a87410" stroke-width="1" stroke-linejoin="round"/>' +
      '<path d="M44 27 C46 28 46 32 43.5 32.5 C42 31 42.4 28.4 44 27 Z" fill="#e02a2a" stroke="#8a1414" stroke-width=".9"/>' +
      OEIL(39.8, 21.4, 2.3) +
      '<ellipse cx="36" cy="27" rx="2" ry="1.1" fill="#ff8f8f" opacity=".55"/>',
    aigle:
      PATTES_OISEAU +
      '<path d="M17 44 L6 48 L8 42 L4 40 L9 37 L17 38 Z" fill="#fff" stroke="#9aa3b8" stroke-width="1.1" stroke-linejoin="round"/>' +
      '<ellipse cx="28" cy="40" rx="13" ry="12" fill="#6b4226" stroke="#3a2212" stroke-width="1.2"/>' +
      '<g class="mm-bras"><path d="M20 36 C26 30 36 32 36 42 C30 46 22 44 20 36 Z" fill="#5a361e" stroke="#3a2212" stroke-width="1"/></g>' +
      '<path d="M25 30 Q34 34 43 29 L43 33 Q34 38 25 34 Z" fill="#d52b1e" stroke="#7a1410" stroke-width=".9"/>' +
      '<path d="M28 31.6 Q34 34.6 41 31" fill="none" stroke="#fff" stroke-width="1.1"/>' +
      '<ellipse cx="35" cy="21" rx="10" ry="9.6" fill="#fff" stroke="#8a93a8" stroke-width="1.2"/>' +
      '<path d="M43.6 18.5 C49 18 51.5 21 50 25 C48.8 23.6 47 23.6 44.6 24.4 Z" fill="#f2b21b" stroke="#a87410" stroke-width="1" stroke-linejoin="round"/>' +
      '<path d="M35.6 16.6 Q39 15.2 42 17" fill="none" stroke="#3a2212" stroke-width="1.3" stroke-linecap="round"/>' +
      OEIL(38.6, 19.8, 2.3) +
      '<ellipse cx="34" cy="25" rx="2" ry="1.1" fill="#ff8f8f" opacity=".5"/>'
  };

  // --- pays : cadre approximatif -> mascotte et bonjour ---------------------
  function canada(lng, lat) {
    if (lng < -141 || lng > -52 || lat > 84) return false;
    if (lat >= 49) return true;
    if (lat >= 45 && lng >= -95) {
      if (lng >= -71.1 && lng <= -66.9 && lat <= 47.4) return false;   // Maine
      if (lng < -84 && lat < 48.3) return false;                      // Michigan, Wisconsin, Minnesota
      return true;
    }
    if (lng >= -83.2 && lng <= -74.4 && lat >= 42) {                  // sud de l'Ontario
      if (lng > -79.1 && lat < 43.6) return false;                    // État de New York
      if (lng < -82.4 && lat < 42.4) return false;                    // Détroit
      return lat < 45;
    }
    return false;
  }
  var PAYS = [
    { cc: "CA", qui: "ourson", bonjour: "Salut ! / Hi!", test: canada },
    { cc: "FR", qui: "coq", bonjour: "Bonjour !", test: function (g, a) {
        if (g >= 8.5 && g <= 9.6 && a >= 41.3 && a <= 43.1) return true;           // Corse
        if (g < -5.2 || g > 8.3 || a < 42.4 || a > 51.1) return false;
        if (a > 49.6 && g > 2.6) return false;                                       // Belgique, Luxembourg, Allemagne
        if (g > 6.6 && a > 45.9 && a < 47.5) return false;                           // Suisse
        return !(g > 7.6 && a < 45.9 && a > 44) ;                                    // Italie
      } },
    { cc: "US", qui: "aigle", bonjour: "Howdy!", test: function (g, a) {
        return (g >= -125 && g <= -66.9 && a >= 24.5 && a <= 49.2 && !canada(g, a)) || (g >= -170 && g <= -141 && a >= 51 && a <= 72);
      } }
  ];
  function paysAu(lng, lat) {
    for (var i = 0; i < PAYS.length; i++) if (PAYS[i].test(lng, lat)) return PAYS[i];
    return null;
  }

  // --- la mascotte ----------------------------------------------------------
  function brancher(map) {
    var box = map.getContainer();
    var el = document.createElement("div");
    el.className = "map-mascotte";
    el.setAttribute("aria-hidden", "true");
    el.innerHTML = '<span class="mm-bulle"></span><svg viewBox="0 0 56 64" width="74" height="85"></svg>';
    box.appendChild(el);
    var svg = el.querySelector("svg"), bulle = el.querySelector(".mm-bulle");
    var actuel = null, minuteur = 0, marcheT = [];

    function vu(cc) { try { return sessionStorage.getItem("aube-mm-" + cc) === "1"; } catch (e) { return false; } }
    function noter(cc) { try { sessionStorage.setItem("aube-mm-" + cc, "1"); } catch (e) {} }
    function annuler() { marcheT.forEach(clearTimeout); marcheT = []; }
    function plus_tard(fn, ms) { marcheT.push(setTimeout(fn, ms)); }
    function dire(txt, ms) {
      bulle.textContent = txt; el.classList.add("parle");
      plus_tard(function () { el.classList.remove("parle"); }, ms || 1800);
    }

    function montrer(p) {
      annuler();
      actuel = p;
      el.className = "map-mascotte mm-" + p.qui;
      svg.innerHTML = DESSINS[p.qui];
      var largeur = box.clientWidth;
      if (calme || vu(p.cc)) {             // déjà venue : elle est assise dans son coin
        el.style.transition = "none";
        el.style.transform = "translateX(0)";
        el.classList.add("on", "assise");
        return;
      }
      noter(p.cc);
      // départ hors de la carte à droite, tournée vers la gauche
      el.style.transition = "none";
      el.style.transform = "translateX(" + (largeur + 20) + "px)";
      el.classList.add("on", "gauche", "marche");
      void el.offsetWidth;
      var duree = Math.max(2600, Math.min(5200, largeur * 4.2));
      // elle s'arrête au milieu pour faire coucou
      el.style.transition = "transform " + (duree / 2) + "ms linear";
      el.style.transform = "translateX(" + Math.round(largeur * .5) + "px)";
      plus_tard(function () {
        el.classList.remove("marche", "gauche");
        el.classList.add("coucou");
        dire(p.bonjour, 1700);
      }, duree / 2);
      plus_tard(function () {
        el.classList.remove("coucou");
        el.classList.add("marche", "gauche");
        el.style.transition = "transform " + (duree / 2) + "ms linear";
        el.style.transform = "translateX(0)";
      }, duree / 2 + 1800);
      plus_tard(function () {
        el.classList.remove("marche", "gauche");
        el.classList.add("assise");
      }, duree + 1800);
    }
    function cacher() {
      annuler();
      actuel = null;
      el.classList.remove("on", "assise", "marche", "coucou", "parle");
    }

    function verifier() {
      if (root.getAttribute("data-fx") === "off") { cacher(); return; }
      var z = map.getZoom(), c = map.getCenter();
      var p = (z >= 3 && z <= 10.5) ? paysAu(c.lng, c.lat) : null;
      if (!p) { if (actuel) cacher(); return; }
      if (actuel && actuel.cc === p.cc) return;
      montrer(p);
    }
    map.on("moveend", function () { clearTimeout(minuteur); minuteur = setTimeout(verifier, 500); });
    el.addEventListener("click", function () {
      if (!actuel || !el.classList.contains("assise")) return;
      el.classList.remove("saute"); void el.offsetWidth; el.classList.add("saute");
      dire(actuel.bonjour, 1500);
    });
    verifier();
  }

  function attendre() {
    if (window.AubeMap && window.AubeMap.map) {
      brancher(window.AubeMap.map);   // pas besoin du fond : on ne lit que le centre et le zoom
      return;
    }
    if (document.getElementById("aube-map")) setTimeout(attendre, 300);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", attendre);
  else attendre();
})();
