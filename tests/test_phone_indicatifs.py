"""Sélecteur d'indicatif téléphonique : tous les pays de l'inscription y sont.

Le 2026-12-27, un pilote du Niger a écrit qu'il ne trouvait pas son pays à
l'inscription : la liste des indicatifs (static/js/phone.js, avant le champ
« pays ») n'avait que 63 pays et pas le Niger. Ces essais empêchent qu'un pays
de config.COUNTRIES manque de nouveau, et vérifient l'inscription depuis le
lien d'invitation envoyé au Niger (?pays=NE).
"""
import os
import re

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _indicatifs():
    with open(os.path.join(RACINE, "static", "js", "phone.js"), encoding="utf-8") as f:
        js = f.read()
    bloc = js[js.index("var INDICATIFS = ["):js.index("];", js.index("var INDICATIFS = ["))]
    return re.findall(r"""\['(\+\d+)','([^']+)',(?:'([^']+)'|"([^"]+)")\]""", bloc)


def test_tous_les_pays_ont_un_indicatif():
    import config
    noms = [a or b for _, _, a, b in _indicatifs()]
    manquants = [c for c in config.COUNTRIES if c not in noms]
    assert not manquants, f"pays sans indicatif dans phone.js : {manquants}"
    inconnus = [n for n in noms if n not in config.COUNTRIES]
    assert not inconnus, f"noms absents de config.COUNTRIES (la synchro pays ne marcherait pas) : {inconnus}"
    assert len(noms) == len(set(noms))


def test_indicatifs_connus():
    par_nom = {(a or b): code for code, _, a, b in _indicatifs()}
    assert par_nom["Niger"] == "+227"
    assert par_nom["Nigeria"] == "+234"
    assert par_nom["Canada"] == "+1" and par_nom["France"] == "+33"
    assert par_nom["Tchad"] == "+235" and par_nom["Mali"] == "+223"


def test_champ_telephone_cale_sur_la_liste_des_pays():
    # La liste des pays est un <select> : l'ancien sélecteur « input[name=country] »
    # ne la trouvait pas, et l'indicatif ne suivait jamais le pays choisi.
    with open(os.path.join(RACINE, "templates", "_phone_field.html"), encoding="utf-8") as f:
        assert 'data-country="[name=country]"' in f.read()


def test_inscription_depuis_le_niger(client, app_ctx):
    import db
    page = client.get("/inscription?src=afr-ne&pays=NE").get_data(as_text=True)
    assert '<option value="Niger" selected>' in page
    r = client.post("/inscription", data={
        "accept_terms": "1", "username": "pilote_niamey", "password": "demo1234",
        "confirm": "demo1234", "full_name": "Pilote Niamey", "role": "pilot",
        "country": "Niger", "city": "Niamey", "phone": "+227 90 12 34 56",
    })
    assert r.status_code == 302
    row = db.fetchone("SELECT country, phone, signup_source FROM users WHERE username='pilote_niamey'")
    assert row["country"] == "Niger" and row["phone"] == "+227 90 12 34 56"
    assert row["signup_source"] == "afr-ne"


# ---------------------------------------------------------------------------
# Territoires (2026-12-27) : Hong Kong, Taïwan, Kosovo, La Réunion, Porto Rico…
# ---------------------------------------------------------------------------

TERRITOIRES = {"Hong Kong": "+852", "Taïwan": "+886", "Macao": "+853", "Kosovo": "+383",
               "Porto Rico": "+1", "La Réunion": "+262", "Guadeloupe": "+590",
               "Martinique": "+596", "Guyane française": "+594", "Mayotte": "+262",
               "Nouvelle-Calédonie": "+687", "Polynésie française": "+689",
               "Saint-Pierre-et-Miquelon": "+508", "Groenland": "+299", "Jersey": "+44"}


def test_territoires_dans_la_liste_et_les_indicatifs():
    import config
    par_nom = {(a or b): code for code, _, a, b in _indicatifs()}
    for nom, indicatif in TERRITOIRES.items():
        assert nom in config.COUNTRIES, nom
        assert par_nom[nom] == indicatif, nom
    assert "Sahara occidental" not in config.COUNTRIES   # disputé : on choisit le Maroc


def test_chaque_pays_a_un_nom_dans_chaque_langue():
    import config
    import i18n
    manquants = {}
    for langue in i18n.SUPPORTED:
        if langue == "fr":
            continue
        table = i18n._COUNTRY_NAMES.get(langue, {})
        absents = [c for c in config.COUNTRIES if not table.get(c)]
        if absents:
            manquants[langue] = absents
    assert not manquants, manquants


def test_noms_des_territoires_traduits():
    import i18n
    assert i18n.country_name("Taïwan", "en") == "Taiwan"
    assert i18n.country_name("Hong Kong", "zh") == "中国香港"
    assert i18n.country_name("Hong Kong", "zh-hant") == "香港"
    assert i18n.country_name("La Réunion", "es") == "Reunión"
    assert i18n.fr_in_country("La Réunion") == "à La Réunion"
    assert i18n.fr_in_country("Île de Man") == "à l'Île de Man"
    assert i18n.fr_in_country("Samoa américaines") == "aux Samoa américaines"


def test_inscription_depuis_la_reunion(client, app_ctx):
    import db
    page = client.get("/inscription?pays=RE").get_data(as_text=True)
    assert '<option value="La Réunion" selected>' in page
    r = client.post("/inscription", data={
        "accept_terms": "1", "username": "pilote_reunion", "password": "demo1234",
        "confirm": "demo1234", "full_name": "Pilote Réunion", "role": "pilot",
        "country": "La Réunion", "city": "Saint-Denis",
    })
    assert r.status_code == 302
    assert db.fetchone("SELECT country FROM users WHERE username='pilote_reunion'")["country"] == "La Réunion"
