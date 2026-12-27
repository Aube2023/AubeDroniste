// Widget téléphone Aube : sélecteur d'indicatif pays + numéro auto-espacé.
// S'applique à tout conteneur `.js-phone` contenant un `input[name="phone"]`
// caché ; construit le sélecteur + le champ numéro, et tient le champ caché à
// jour (« +33 06 12 34 56 78 »). Réutilisable : inscription, profil, réglages.
(function () {
  // [ indicatif, drapeau, nom FR ] — pays du réseau d'abord, puis le monde.
  // Le nom FR est la valeur du champ « pays » (config.COUNTRIES) : c'est lui
  // qui cale l'indicatif sur le pays choisi. Tous les pays doivent y être
  // (tests/test_phone_indicatifs.py), sinon une personne ne trouve pas le sien.
  var INDICATIFS = [
    ['+1','🇨🇦','Canada'], ['+33','🇫🇷','France'], ['+32','🇧🇪','Belgique'], ['+41','🇨🇭','Suisse'],
    ['+352','🇱🇺','Luxembourg'], ['+212','🇲🇦','Maroc'], ['+213','🇩🇿','Algérie'],
    ['+216','🇹🇳','Tunisie'], ['+1','🇺🇸','États-Unis'], ['+221','🇸🇳','Sénégal'],
    ['+225','🇨🇮',"Côte d'Ivoire"], ['+237','🇨🇲','Cameroun'], ['+241','🇬🇦','Gabon'],
    ['+243','🇨🇩','Congo (RDC)'], ['+44','🇬🇧','Royaume-Uni'], ['+353','🇮🇪','Irlande'],
    ['+34','🇪🇸','Espagne'], ['+351','🇵🇹','Portugal'], ['+39','🇮🇹','Italie'],
    ['+49','🇩🇪','Allemagne'], ['+31','🇳🇱','Pays-Bas'], ['+43','🇦🇹','Autriche'],
    ['+45','🇩🇰','Danemark'], ['+46','🇸🇪','Suède'], ['+47','🇳🇴','Norvège'],
    ['+358','🇫🇮','Finlande'], ['+48','🇵🇱','Pologne'], ['+30','🇬🇷','Grèce'],
    ['+420','🇨🇿','République tchèque'], ['+36','🇭🇺','Hongrie'], ['+40','🇷🇴','Roumanie'],
    ['+380','🇺🇦','Ukraine'], ['+7','🇷🇺','Russie'], ['+90','🇹🇷','Turquie'],
    ['+972','🇮🇱','Israël'], ['+971','🇦🇪','Émirats arabes unis'],
    ['+966','🇸🇦','Arabie saoudite'], ['+974','🇶🇦','Qatar'], ['+965','🇰🇼','Koweït'],
    ['+961','🇱🇧','Liban'], ['+20','🇪🇬','Égypte'], ['+27','🇿🇦','Afrique du Sud'],
    ['+234','🇳🇬','Nigeria'], ['+254','🇰🇪','Kenya'], ['+91','🇮🇳','Inde'],
    ['+92','🇵🇰','Pakistan'], ['+86','🇨🇳','Chine'], ['+81','🇯🇵','Japon'],
    ['+82','🇰🇷','Corée du Sud'], ['+84','🇻🇳','Viêt Nam'], ['+66','🇹🇭','Thaïlande'],
    ['+62','🇮🇩','Indonésie'], ['+63','🇵🇭','Philippines'], ['+60','🇲🇾','Malaisie'],
    ['+65','🇸🇬','Singapour'], ['+61','🇦🇺','Australie'], ['+64','🇳🇿','Nouvelle-Zélande'],
    ['+52','🇲🇽','Mexique'], ['+55','🇧🇷','Brésil'], ['+54','🇦🇷','Argentine'],
    ['+56','🇨🇱','Chili'], ['+57','🇨🇴','Colombie'], ['+51','🇵🇪','Pérou'],
    // Puis tous les autres pays de config.COUNTRIES, par ordre alphabétique.
    ['+93','🇦🇫','Afghanistan'], ['+355','🇦🇱','Albanie'], ['+376','🇦🇩','Andorre'],
    ['+244','🇦🇴','Angola'], ['+1','🇦🇮','Anguilla'], ['+1','🇦🇬','Antigua-et-Barbuda'],
    ['+374','🇦🇲','Arménie'], ['+297','🇦🇼','Aruba'], ['+994','🇦🇿','Azerbaïdjan'],
    ['+1','🇧🇸','Bahamas'], ['+973','🇧🇭','Bahreïn'], ['+880','🇧🇩','Bangladesh'],
    ['+1','🇧🇧','Barbade'], ['+501','🇧🇿','Belize'], ['+229','🇧🇯','Bénin'],
    ['+1','🇧🇲','Bermudes'], ['+975','🇧🇹','Bhoutan'], ['+375','🇧🇾','Biélorussie'],
    ['+95','🇲🇲','Birmanie'], ['+591','🇧🇴','Bolivie'], ['+387','🇧🇦','Bosnie-Herzégovine'],
    ['+267','🇧🇼','Botswana'], ['+673','🇧🇳','Brunei'], ['+359','🇧🇬','Bulgarie'],
    ['+226','🇧🇫','Burkina Faso'], ['+257','🇧🇮','Burundi'], ['+855','🇰🇭','Cambodge'],
    ['+238','🇨🇻','Cap-Vert'], ['+357','🇨🇾','Chypre'], ['+269','🇰🇲','Comores'],
    ['+242','🇨🇬','Congo'], ['+850','🇰🇵','Corée du Nord'], ['+506','🇨🇷','Costa Rica'],
    ['+385','🇭🇷','Croatie'], ['+53','🇨🇺','Cuba'], ['+599','🇨🇼','Curaçao'],
    ['+253','🇩🇯','Djibouti'], ['+1','🇩🇲','Dominique'], ['+593','🇪🇨','Équateur'],
    ['+291','🇪🇷','Érythrée'], ['+372','🇪🇪','Estonie'], ['+268','🇸🇿','Eswatini'],
    ['+251','🇪🇹','Éthiopie'], ['+679','🇫🇯','Fidji'], ['+220','🇬🇲','Gambie'],
    ['+995','🇬🇪','Géorgie'], ['+233','🇬🇭','Ghana'], ['+350','🇬🇮','Gibraltar'],
    ['+1','🇬🇩','Grenade'], ['+299','🇬🇱','Groenland'], ['+590','🇬🇵','Guadeloupe'],
    ['+1','🇬🇺','Guam'], ['+502','🇬🇹','Guatemala'], ['+44','🇬🇬','Guernesey'],
    ['+224','🇬🇳','Guinée'], ['+240','🇬🇶','Guinée équatoriale'], ['+245','🇬🇼','Guinée-Bissau'],
    ['+592','🇬🇾','Guyana'], ['+594','🇬🇫','Guyane française'], ['+509','🇭🇹','Haïti'],
    ['+504','🇭🇳','Honduras'], ['+852','🇭🇰','Hong Kong'], ['+61','🇨🇽','Île Christmas'],
    ['+44','🇮🇲','Île de Man'], ['+672','🇳🇫','Île Norfolk'], ['+358','🇦🇽','Îles Åland'],
    ['+1','🇰🇾','Îles Caïmans'], ['+61','🇨🇨','Îles Cocos'], ['+682','🇨🇰','Îles Cook'],
    ['+298','🇫🇴','Îles Féroé'], ['+500','🇫🇰','Îles Malouines'],
    ['+1','🇲🇵','Îles Mariannes du Nord'], ['+692','🇲🇭','Îles Marshall'],
    ['+64','🇵🇳','Îles Pitcairn'], ['+677','🇸🇧','Îles Salomon'],
    ['+1','🇹🇨','Îles Turques-et-Caïques'], ['+1','🇻🇬','Îles Vierges britanniques'],
    ['+1','🇻🇮','Îles Vierges des États-Unis'], ['+964','🇮🇶','Irak'], ['+98','🇮🇷','Iran'],
    ['+354','🇮🇸','Islande'], ['+1','🇯🇲','Jamaïque'], ['+44','🇯🇪','Jersey'],
    ['+962','🇯🇴','Jordanie'], ['+7','🇰🇿','Kazakhstan'], ['+996','🇰🇬','Kirghizistan'],
    ['+686','🇰🇮','Kiribati'], ['+383','🇽🇰','Kosovo'], ['+262','🇷🇪','La Réunion'],
    ['+856','🇱🇦','Laos'], ['+266','🇱🇸','Lesotho'], ['+371','🇱🇻','Lettonie'],
    ['+231','🇱🇷','Liberia'], ['+218','🇱🇾','Libye'], ['+423','🇱🇮','Liechtenstein'],
    ['+370','🇱🇹','Lituanie'], ['+853','🇲🇴','Macao'], ['+389','🇲🇰','Macédoine du Nord'],
    ['+261','🇲🇬','Madagascar'], ['+265','🇲🇼','Malawi'], ['+960','🇲🇻','Maldives'],
    ['+223','🇲🇱','Mali'], ['+356','🇲🇹','Malte'], ['+596','🇲🇶','Martinique'],
    ['+230','🇲🇺','Maurice'], ['+222','🇲🇷','Mauritanie'], ['+262','🇾🇹','Mayotte'],
    ['+691','🇫🇲','Micronésie'], ['+373','🇲🇩','Moldavie'], ['+377','🇲🇨','Monaco'],
    ['+976','🇲🇳','Mongolie'], ['+382','🇲🇪','Monténégro'], ['+1','🇲🇸','Montserrat'],
    ['+258','🇲🇿','Mozambique'], ['+264','🇳🇦','Namibie'], ['+674','🇳🇷','Nauru'],
    ['+977','🇳🇵','Népal'], ['+505','🇳🇮','Nicaragua'], ['+227','🇳🇪','Niger'],
    ['+683','🇳🇺','Niue'], ['+687','🇳🇨','Nouvelle-Calédonie'], ['+968','🇴🇲','Oman'],
    ['+256','🇺🇬','Ouganda'], ['+998','🇺🇿','Ouzbékistan'], ['+680','🇵🇼','Palaos'],
    ['+970','🇵🇸','Palestine'], ['+507','🇵🇦','Panama'],
    ['+675','🇵🇬','Papouasie-Nouvelle-Guinée'], ['+595','🇵🇾','Paraguay'],
    ['+599','🇧🇶','Pays-Bas caribéens'], ['+689','🇵🇫','Polynésie française'],
    ['+1','🇵🇷','Porto Rico'], ['+236','🇨🇫','République centrafricaine'],
    ['+1','🇩🇴','République dominicaine'], ['+250','🇷🇼','Rwanda'],
    ['+590','🇧🇱','Saint-Barthélemy'], ['+1','🇰🇳','Saint-Christophe-et-Niévès'],
    ['+378','🇸🇲','Saint-Marin'], ['+590','🇲🇫','Saint-Martin'],
    ['+1','🇸🇽','Saint-Martin (partie néerlandaise)'], ['+508','🇵🇲','Saint-Pierre-et-Miquelon'],
    ['+1','🇻🇨','Saint-Vincent-et-les-Grenadines'], ['+290','🇸🇭','Sainte-Hélène'],
    ['+1','🇱🇨','Sainte-Lucie'], ['+503','🇸🇻','Salvador'], ['+685','🇼🇸','Samoa'],
    ['+1','🇦🇸','Samoa américaines'], ['+239','🇸🇹','São Tomé-et-Principe'],
    ['+381','🇷🇸','Serbie'], ['+248','🇸🇨','Seychelles'], ['+232','🇸🇱','Sierra Leone'],
    ['+421','🇸🇰','Slovaquie'], ['+386','🇸🇮','Slovénie'], ['+252','🇸🇴','Somalie'],
    ['+249','🇸🇩','Soudan'], ['+211','🇸🇸','Soudan du Sud'], ['+94','🇱🇰','Sri Lanka'],
    ['+597','🇸🇷','Suriname'], ['+963','🇸🇾','Syrie'], ['+992','🇹🇯','Tadjikistan'],
    ['+886','🇹🇼','Taïwan'], ['+255','🇹🇿','Tanzanie'], ['+235','🇹🇩','Tchad'],
    ['+670','🇹🇱','Timor oriental'], ['+228','🇹🇬','Togo'], ['+690','🇹🇰','Tokelau'],
    ['+676','🇹🇴','Tonga'], ['+1','🇹🇹','Trinité-et-Tobago'], ['+993','🇹🇲','Turkménistan'],
    ['+688','🇹🇻','Tuvalu'], ['+598','🇺🇾','Uruguay'], ['+678','🇻🇺','Vanuatu'],
    ['+39','🇻🇦','Vatican'], ['+58','🇻🇪','Venezuela'], ['+681','🇼🇫','Wallis-et-Futuna'],
    ['+967','🇾🇪','Yémen'], ['+260','🇿🇲','Zambie'], ['+263','🇿🇼','Zimbabwe']
  ];
  // Regroupement des chiffres par pays (le reste : paires de 2, norme
  // Europe / Maghreb). Ex. Canada 3-3-4, France 2-2-2-2-2.
  var GROUPES = { '+1': [3, 3, 4], '+44': [4, 3, 3], '+61': [4, 3, 3], '+91': [5, 5] };

  function formater(code, valeur) {
    var chiffres = (valeur || '').replace(/\D/g, '').slice(0, 14);
    var motif = GROUPES[code] || null;
    var out = [], i = 0, g = 0;
    while (i < chiffres.length) {
      var taille = motif ? (motif[g] || motif[motif.length - 1] || 2) : 2;
      out.push(chiffres.substr(i, taille));
      i += taille; g++;
    }
    return out.join(' ');
  }

  // Sépare « +33 06 12 34 56 78 » -> { code:'+33', national:'0612345678' }.
  // Numéro sans indicatif reconnu -> { code:null, national:<chiffres> }.
  function analyser(valeur) {
    valeur = (valeur || '').trim();
    if (!valeur) return { code: null, national: '' };
    var best = null;
    for (var i = 0; i < INDICATIFS.length; i++) {
      var c = INDICATIFS[i][0];
      if (valeur.indexOf(c) === 0 && (!best || c.length > best.length)) best = c;
    }
    if (best) return { code: best, national: valeur.slice(best.length).replace(/\D/g, '') };
    return { code: null, national: valeur.replace(/\D/g, '') };
  }

  function init(wrap) {
    if (!wrap || wrap.__phoneInit) return;
    var hidden = wrap.querySelector('input[name="phone"]');
    if (!hidden) return;
    wrap.__phoneInit = true;

    var selCode = document.createElement('select');
    selCode.className = 'phone-code';
    selCode.setAttribute('aria-label', 'Indicatif du pays');
    var numero = document.createElement('input');
    numero.type = 'tel'; numero.className = 'phone-number';
    numero.setAttribute('inputmode', 'tel');
    numero.setAttribute('autocomplete', 'tel-national');

    // Champ « pays » du même formulaire : il cale l'indicatif et, si c'est une
    // liste, donne le nom du pays dans la langue de la page (sinon le nom FR).
    var sel = wrap.getAttribute('data-country');
    var portee = (wrap.closest && wrap.closest('form')) || document;
    var champPays = sel ? portee.querySelector(sel) : null;
    var noms = {};
    if (champPays && champPays.options) {
      for (var k = 0; k < champPays.options.length; k++) {
        var o = champPays.options[k];
        if (o.value) noms[o.value] = o.textContent.trim();
      }
    }

    var parPays = {};
    INDICATIFS.forEach(function (e, i) {
      var opt = document.createElement('option');
      opt.value = e[0];
      opt.textContent = e[1] + ' ' + e[0] + ' · ' + (noms[e[2]] || e[2]);
      selCode.appendChild(opt);
      if (parPays[e[2].toLowerCase()] == null) parPays[e[2].toLowerCase()] = i;
    });

    wrap.insertBefore(selCode, hidden);
    wrap.insertBefore(numero, hidden);

    // Valeur existante (formulaire d'édition) : on préremplit sans écraser.
    var initial = (hidden.value || '').trim();
    var parsed = analyser(initial);
    var idx = 0;
    if (parsed.code) {
      for (var j = 0; j < selCode.options.length; j++) {
        if (selCode.options[j].value === parsed.code) { idx = j; break; }
      }
    }
    selCode.selectedIndex = idx;                    // Canada (0) par défaut
    numero.value = formater(selCode.value, parsed.national);

    function combiner() {
      var n = numero.value.trim();
      hidden.value = n ? (selCode.value + ' ' + n) : '';
    }
    function majPlaceholder() { numero.placeholder = formater(selCode.value, '5551234567'); }
    majPlaceholder();

    // Reformate pendant la frappe en gardant le curseur au bon endroit.
    function reformater() {
      var avant = numero.value;
      var pos = numero.selectionStart == null ? avant.length : numero.selectionStart;
      var chiffresAvant = avant.slice(0, pos).replace(/\D/g, '').length;
      var apres = formater(selCode.value, avant);
      numero.value = apres;
      var p = 0, vus = 0;
      while (p < apres.length && vus < chiffresAvant) {
        if (/\d/.test(apres.charAt(p))) vus++;
        p++;
      }
      try { numero.setSelectionRange(p, p); } catch (e) { /* champ masqué */ }
      combiner();
    }
    numero.addEventListener('input', reformater);

    // Un champ déjà rempli est considéré « figé » : on ne resynchronise pas
    // l'indicatif d'après le pays (on respecte ce qui est enregistré).
    var codeManuel = !!initial;
    selCode.addEventListener('change', function () {
      codeManuel = true;
      numero.value = formater(selCode.value, numero.value);
      majPlaceholder();
      combiner();
    });

    // Cale l'indicatif sur le pays saisi (uniquement pour un champ vide, ex.
    // inscription) tant que l'usager n'a pas choisi lui-même l'indicatif.
    if (champPays) {
      function synchroniserPays() {
        if (codeManuel) return;
        var p = champPays.value.trim().toLowerCase();
        if (parPays[p] != null) {
          selCode.selectedIndex = parPays[p];
          numero.value = formater(selCode.value, numero.value);
          majPlaceholder();
          combiner();
        }
      }
      champPays.addEventListener('change', synchroniserPays);
      champPays.addEventListener('blur', synchroniserPays);
      synchroniserPays();
    }
  }

  window.AubePhone = { init: init, formater: formater, analyser: analyser };
  document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('.js-phone').forEach(init);
  });
})();
