/* Mascottes des pays sur la carte (2026-12-14).
   Quand la carte montre un pays (zoom 3 à 10, centre dans le pays), sa mascotte
   entre par la droite, traverse le bas de la carte, fait coucou, puis s'assoit
   dans le coin en bas à gauche et ne bouge plus. Un clic sur elle : petit saut
   et un bonjour. Une seule traversée par pays et par visite (sessionStorage).
   Canada = l'ourson à la tuque (comme la barre de recherche), France = le coq,
   États-Unis = l'aigle, Royaume-Uni = le lion, Australie = le kangourou,
   Inde = le tigre, Chine = le panda. Pays reconnus par des cadres approximatifs : un pays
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
  var CRINIERE = function (cx, cy, r) {
    var t = '<circle cx="' + cx + '" cy="' + cy + '" r="' + r + '" fill="#b8661c"/>';
    for (var i = 0; i < 14; i++) {
      var a = i / 14 * Math.PI * 2;
      t += '<circle cx="' + (cx + Math.cos(a) * r).toFixed(1) + '" cy="' + (cy + Math.sin(a) * r).toFixed(1) + '" r="4.2" fill="#b8661c" stroke="#7a3a0a" stroke-width=".8"/>';
    }
    return t;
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
      '<ellipse cx="34" cy="25" rx="2" ry="1.1" fill="#ff8f8f" opacity=".5"/>',
    tigre:
      '<path d="M16 46 C5 44 5 31 11 28" fill="none" stroke="#7a3a0a" stroke-width="5.6" stroke-linecap="round"/>' +
      '<path d="M16 46 C5 44 5 31 11 28" fill="none" stroke="#f08a24" stroke-width="3.6" stroke-linecap="round"/>' +
      '<path d="M7 36 l3.4 .6 M8.4 31.4 l3 1.6" stroke="#222" stroke-width="1.5"/>' +
      PATTES("#f08a24", "#7a3a0a") +
      '<ellipse cx="29" cy="44" rx="14" ry="12" fill="#f08a24" stroke="#7a3a0a" stroke-width="1.3"/>' +
      '<ellipse cx="31" cy="47" rx="8" ry="6.5" fill="#fff4e4"/>' +
      '<path d="M19 38 q3 3 1 7 M23 34.5 q3 4 1 8 M28 33 q2.4 3.4 .6 6.6" fill="none" stroke="#222" stroke-width="1.5" stroke-linecap="round"/>' +
      '<g class="mm-bras"><ellipse cx="38" cy="42" rx="3.4" ry="6" fill="#f08a24" stroke="#7a3a0a" stroke-width="1.2"/></g>' +
      '<circle cx="23" cy="14" r="5" fill="#f08a24" stroke="#7a3a0a" stroke-width="1.2"/><circle cx="23" cy="14" r="2.4" fill="#fff4e4"/>' +
      '<circle cx="41" cy="14" r="5" fill="#f08a24" stroke="#7a3a0a" stroke-width="1.2"/><circle cx="41" cy="14" r="2.4" fill="#fff4e4"/>' +
      '<ellipse cx="32" cy="25" rx="14" ry="12.5" fill="#f08a24" stroke="#7a3a0a" stroke-width="1.3"/>' +
      '<path d="M32 13.4 V17.6 M28 14 l1 3.4 M36 14 l-1 3.4 M18.4 24 h4 M18.8 27.4 h3.4" stroke="#222" stroke-width="1.5" stroke-linecap="round"/>' +
      '<ellipse cx="39" cy="30" rx="7.4" ry="5.4" fill="#fff4e4" stroke="#7a3a0a" stroke-width=".9"/>' +
      '<path d="M40.4 26.6 H45 L42.7 29 Z" fill="#e0607a" stroke="#7a3a0a" stroke-width=".7" stroke-linejoin="round"/>' +
      '<path d="M42.7 29 V30.6 M39.6 31.4 Q41.2 33 42.7 30.6 Q44.2 33 45.6 31.2" fill="none" stroke="#7a3a0a" stroke-width="1" stroke-linecap="round"/>' +
      OEIL(29.5, 22.6, 2.6) + OEIL(37.5, 22.6, 2.6),
    lion:
      '<path d="M16 46 C6 46 5 37 9 33" fill="none" stroke="#e0a640" stroke-width="3.4" stroke-linecap="round"/><circle cx="9" cy="32" r="3.4" fill="#b8661c"/>' +
      PATTES("#e0a640", "#7a5010") +
      '<ellipse cx="29" cy="44" rx="14" ry="12" fill="#e0a640" stroke="#7a5010" stroke-width="1.3"/>' +
      '<ellipse cx="31" cy="47" rx="8" ry="6.5" fill="#f6dc9e"/>' +
      '<g class="mm-bras"><ellipse cx="38" cy="42" rx="3.4" ry="6" fill="#e0a640" stroke="#7a5010" stroke-width="1.2"/></g>' +
      CRINIERE(33, 25, 13.5) +
      '<circle cx="26" cy="16.4" r="3.6" fill="#e0a640" stroke="#7a5010" stroke-width="1"/><circle cx="40" cy="16.4" r="3.6" fill="#e0a640" stroke="#7a5010" stroke-width="1"/>' +
      '<ellipse cx="33" cy="25" rx="11.4" ry="11" fill="#e0a640" stroke="#7a5010" stroke-width="1.2"/>' +
      '<ellipse cx="39" cy="30" rx="6.4" ry="4.8" fill="#f6dc9e" stroke="#7a5010" stroke-width=".9"/>' +
      '<path d="M40.6 26.8 H44.6 L42.6 29 Z" fill="#6a3a1a"/>' +
      '<path d="M42.6 29 V30.4 M39.8 31.2 Q41.2 32.8 42.6 30.4 Q44 32.8 45.4 31" fill="none" stroke="#7a5010" stroke-width="1" stroke-linecap="round"/>' +
      OEIL(30, 23, 2.5) + OEIL(37.6, 23, 2.5) +
      '<path d="M25.5 11.5 L26.6 4.6 L30 8.4 L33 3.2 L36 8.4 L39.4 4.6 L40.5 11.5 Z" fill="#f5c518" stroke="#9a7410" stroke-width="1" stroke-linejoin="round"/>' +
      '<circle cx="33" cy="9.2" r="1.3" fill="#d52b1e"/>',
    panda:
      PATTES("#222", "#000") +
      '<ellipse cx="29" cy="44" rx="14" ry="12" fill="#fff" stroke="#555" stroke-width="1.3"/>' +
      '<path d="M16 40 C22 35 36 35 42 40 L42 44 C36 40 22 40 16 44 Z" fill="#222"/>' +
      '<g class="mm-bras"><path d="M40 33 L44.6 53" stroke="#4f9a2c" stroke-width="2.6" stroke-linecap="round"/>' +
      '<path d="M41.2 38 l4.6 -3 M42.6 44.4 l4.6 -2.2" stroke="#4f9a2c" stroke-width="1.6" stroke-linecap="round"/>' +
      '<ellipse cx="38" cy="42" rx="3.6" ry="6" fill="#222"/></g>' +
      '<circle cx="22.6" cy="14" r="5.4" fill="#222"/><circle cx="41.4" cy="14" r="5.4" fill="#222"/>' +
      '<ellipse cx="32" cy="25" rx="14" ry="12.5" fill="#fff" stroke="#555" stroke-width="1.3"/>' +
      '<ellipse cx="28.6" cy="23.6" rx="4.2" ry="5.4" transform="rotate(22 28.6 23.6)" fill="#222"/>' +
      '<ellipse cx="37.6" cy="23.6" rx="4.2" ry="5.4" transform="rotate(-22 37.6 23.6)" fill="#222"/>' +
      OEIL(29.2, 23, 2.2) + OEIL(37.2, 23, 2.2) +
      '<ellipse cx="38.4" cy="29.6" rx="2.4" ry="1.6" fill="#222"/>' +
      '<path d="M38.4 31.2 V32.4 M35.8 33 Q37.1 34.4 38.4 32.4 Q39.7 34.4 41 33" fill="none" stroke="#333" stroke-width="1" stroke-linecap="round"/>' +
      '<ellipse cx="25" cy="29.6" rx="2.4" ry="1.3" fill="#ff8f8f" opacity=".55"/>',
    kangourou:
      '<path d="M20 52 C11 55 5 58 2 62" fill="none" stroke="#6a3a12" stroke-width="7" stroke-linecap="round"/>' +
      '<path d="M20 52 C11 55 5 58 2 62" fill="none" stroke="#c98a4b" stroke-width="5" stroke-linecap="round"/>' +
      '<g class="mm-patte mm-a"><path d="M23 52 L23 61 L34 62 L34 59.6 L28 58 L29 52 Z" fill="#c98a4b" stroke="#6a3a12" stroke-width="1.1" stroke-linejoin="round"/></g>' +
      '<g class="mm-patte mm-b"><path d="M27 52 L27 60 L37 61 L37 58.8 L31 57.4 L32 52 Z" fill="#b87a3e" stroke="#6a3a12" stroke-width="1.1" stroke-linejoin="round"/></g>' +
      '<ellipse cx="28" cy="42" rx="12" ry="14" fill="#c98a4b" stroke="#6a3a12" stroke-width="1.3"/>' +
      '<ellipse cx="31" cy="45" rx="7" ry="9" fill="#f1d6b0"/>' +
      '<g class="mm-bras"><ellipse cx="37" cy="37" rx="2.6" ry="5.2" fill="#c98a4b" stroke="#6a3a12" stroke-width="1.1"/></g>' +
      '<ellipse cx="28" cy="8" rx="3" ry="7.4" transform="rotate(-14 28 8)" fill="#c98a4b" stroke="#6a3a12" stroke-width="1.1"/>' +
      '<ellipse cx="28" cy="8.6" rx="1.4" ry="5" transform="rotate(-14 28 8.6)" fill="#f0b0a0"/>' +
      '<ellipse cx="35" cy="7.4" rx="3" ry="7.4" transform="rotate(12 35 7.4)" fill="#c98a4b" stroke="#6a3a12" stroke-width="1.1"/>' +
      '<ellipse cx="35" cy="8" rx="1.4" ry="5" transform="rotate(12 35 8)" fill="#f0b0a0"/>' +
      '<ellipse cx="33" cy="20" rx="9.4" ry="8.6" fill="#c98a4b" stroke="#6a3a12" stroke-width="1.2"/>' +
      '<ellipse cx="40.6" cy="23" rx="6" ry="4" fill="#f1d6b0" stroke="#6a3a12" stroke-width=".9"/>' +
      '<ellipse cx="45.2" cy="21.8" rx="1.8" ry="1.3" fill="#2a1a12"/>' +
      '<path d="M40 25.4 Q42.4 27 44.6 25" fill="none" stroke="#6a3a12" stroke-width="1" stroke-linecap="round"/>' +
      OEIL(31.4, 18.4, 2.3) + OEIL(37.4, 18.4, 2.2) +
      '<ellipse cx="30" cy="23.6" rx="2" ry="1.1" fill="#ff8f8f" opacity=".5"/>'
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
        if (g < 1.7 && a > 48.9 + (g + 5) * .227) return false;                     // la Manche : sud de l'Angleterre
        if (g > 6.0 && a > 46.15 && a < 47.5) return false;                        // Suisse
        return !(g > 7.6 && a < 45.9 && a > 44) ;                                    // Italie
      } },
    { cc: "GB", qui: "lion", bonjour: "Hiya!", test: function (g, a) {
        if (g < -8.2 || g > 1.8 || a < 49.9 || a > 60.9) return false;
        if (g < -5.5 && a < 54) return false;                                        // Irlande
        return !(g < -7.3 && a < 55.4);
      } },
    { cc: "AU", qui: "kangourou", bonjour: "G'day!", test: function (g, a) { return g >= 112.9 && g <= 153.7 && a >= -43.7 && a <= -10.6; } },
    { cc: "IN", qui: "tigre", bonjour: "Namaste!", test: function (g, a) {
        if (g < 68 || g > 97.4 || a < 6.6 || a > 35.5) return false;
        if (a >= 24 && g < 70.5 + Math.max(0, a - 28) * 1.15) return false;               // Pakistan
        if (g >= 80 && g <= 88.2 && a > 26.6 + (88.2 - g) * .25) return false;      // Népal
        if (g >= 88.7 && g <= 92.1 && a >= 26.7 && a <= 28.3) return false;        // Bhoutan
        if (g >= 88.1 && g <= 92.7 && a >= 20.7 && a <= 26.3 && !(g > 91.8 && a > 25)) return false; // Bangladesh
        if (a > 30.5 && g > 79.5 || a > 29.5 && g > 81) return false;               // Tibet
        if (g > 94.5 && a < 27) return false;                                       // Birmanie
        return !(a < 10 && g > 79.6);                                               // Sri Lanka
      } },
    { cc: "CN", qui: "panda", bonjour: "你好！", test: function (g, a) {
        if (g < 73.5 || g > 135 || a < 18 || a > 53.6) return false;
        if (a < 28.5 && g < 97) return false;                                       // Inde, Népal, Bhoutan, Birmanie
        if (a > 43 && g >= 88 && g <= 118) return false;                            // Mongolie
        if (a > 42 && g < 80.5) return false;                                       // Kazakhstan
        if (g < 78 && a < 36.5) return false;                                       // Pakistan, Cachemire
        if (g > 124.5 && a < 40.5) return false;                                    // Corée, Japon
        if (g > 119.5 && a < 25.5) return false;                                    // Taïwan
        if (a < 21.5 && g < 108) return false;                                      // Viêt Nam, Laos
        return !(a > 49.5 && g < 116);                                              // Russie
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
