"""Internationalisation AubePilot, multilingue.

Approche minimaliste, sans dependance externe :
- table de traductions plate `_T = {key: {'fr': ..., 'en': ...}}`
- `resolve_lang()` lit le cookie `aube_lang` puis l'en-tete Accept-Language
- `t(key, **kwargs)` avec interpolation {var}
- exposes `t` et `lang` comme globals Jinja via le context_processor d'app.py
- `lang_dir()` donne le sens d'ecriture (ourdou = rtl), pose sur <html dir>

Les emails sont bilingues empiles (FR puis EN) pour qu'un destinataire
recoive toujours sa langue, peu importe sa preference cote serveur.
"""
import json
import os
import re
from typing import Optional

from flask import request

from config import PILOT_SHARE_PCT, PLATFORM_FEE_PCT

# Variables toujours disponibles dans les traductions (pas de "30 %" en dur) :
#   {fee} = commission plateforme, {pilot_share} = part reversee au pilote.
_FMT_DEFAULTS = {"fee": int(PLATFORM_FEE_PCT), "pilot_share": int(PILOT_SHARE_PCT)}

# Ordre du menu : les neuf premieres vivent dans _T ci-dessous ; les cinq
# suivantes (ajoutees le 2026-09-13 d'apres la provenance des visiteurs :
# monde arabe, Bresil, Allemagne, Vietnam, Indonesie) sont dans
# translations/<code>.json et fusionnees a l'import (voir _load_extra).
SUPPORTED = ("fr", "en", "es", "ru", "hi", "uk", "tr", "ur", "bn", "ar", "pt", "de", "vi", "id",
             "zh", "zh-hant", "ja", "it", "sw", "tl", "fa", "ko", "pl",
             "am", "ne", "th", "ta", "he", "ha", "nl", "el", "ro",
             "sv", "cs", "hu", "da", "fi", "nb",
             "sk", "bg", "hr", "sl", "lt", "lv", "et",
             "sr", "ms", "ca", "sq", "mk", "is", "af", "kk", "mr", "ka", "pa", "te", "mn",
             "tg", "ky", "tk", "ps", "az", "uz", "hy",
               "gu", "kn", "ml", "yo", "ig", "so", "zu")
DEFAULT = "fr"
COOKIE = "aube_lang"
COOKIE_MAX_AGE = 60 * 60 * 24 * 365  # 1 an
# Codes annonces par les navigateurs qui different du notre.
# Norvegien : « no » (generique) et « nn » (nynorsk) menent au bokmal.
# Chinois : Taiwan, Hong Kong et Macao lisent le traditionnel (zh-hant, fabrique
# depuis zh par tools/zh_hant.py) ; « zh » seul et zh-CN/zh-SG restent en simplifie.
ACCEPT_ALIASES = {"fil": "tl", "no": "nb", "nn": "nb",
                  "zh-tw": "zh-hant", "zh-hk": "zh-hant", "zh-mo": "zh-hant"}

# Metadonnees d'affichage du selecteur : nom natif + drapeau. Seules les langues
# de SUPPORTED apparaissent dans le menu ; les autres sont pretes pour le jour ou
# on les activera (il suffira de les ajouter a SUPPORTED une fois traduites).
LANGUAGE_META = {
    "fr": ("Français",   "🇫🇷"),
    "en": ("English",    "🇬🇧"),
    "es": ("Español",    "🇪🇸"),
    "pt": ("Português",  "🇵🇹"),
    "de": ("Deutsch",    "🇩🇪"),
    "it": ("Italiano",   "🇮🇹"),
    "ru": ("Русский",    "🇷🇺"),
    "ar": ("العربية",     "🇸🇦"),
    "zh": ("中文",        "🇨🇳"),
    "zh-hant": ("繁體中文",  "🇭🇰"),
    "hi": ("हिन्दी",       "🇮🇳"),
    "uk": ("Українська", "🇺🇦"),
    "tr": ("Türkçe",     "🇹🇷"),
    "ur": ("اردو",        "🇵🇰"),
    "bn": ("বাংলা",       "🇧🇩"),
    "vi": ("Tiếng Việt", "🇻🇳"),
    "id": ("Indonesia",  "🇮🇩"),
    "ja": ("日本語",      "🇯🇵"),
    "sw": ("Kiswahili",  "🇰🇪"),
    "tl": ("Filipino",   "🇵🇭"),
    "fa": ("فارسی",       "🇮🇷"),
    "ko": ("한국어",       "🇰🇷"),
    "pl": ("Polski",     "🇵🇱"),
    "am": ("አማርኛ",       "🇪🇹"),
    "ne": ("नेपाली",       "🇳🇵"),
    "th": ("ไทย",         "🇹🇭"),
    "ta": ("தமிழ்",        "🇮🇳"),
    "he": ("עברית",       "🇮🇱"),
    "ha": ("Hausa",      "🇳🇬"),
    "nl": ("Nederlands", "🇳🇱"),
    "el": ("Ελληνικά",   "🇬🇷"),
    "ro": ("Română",     "🇷🇴"),
    "sv": ("Svenska",    "🇸🇪"),
    "cs": ("Čeština",    "🇨🇿"),
    "hu": ("Magyar",     "🇭🇺"),
    "da": ("Dansk",      "🇩🇰"),
    "fi": ("Suomi",      "🇫🇮"),
    "nb": ("Norsk",      "🇳🇴"),
    "sk": ("Slovenčina", "🇸🇰"),
    "bg": ("Български",  "🇧🇬"),
    "hr": ("Hrvatski",   "🇭🇷"),
    "sl": ("Slovenščina", "🇸🇮"),
    "lt": ("Lietuvių",   "🇱🇹"),
    "lv": ("Latviešu",   "🇱🇻"),
    "et": ("Eesti",      "🇪🇪"),
    # Vingt langues du 2026-12-11 : Balkans et Europe (serbe en alphabet latin),
    # Asie du Sud-Est, Inde, Caucase, Asie centrale et Afghanistan.
    "sr": ("Srpski",        "🇷🇸"),
    "ms": ("Bahasa Melayu", "🇲🇾"),
    "ca": ("Català",        "🇦🇩"),
    "sq": ("Shqip",         "🇦🇱"),
    "mk": ("Македонски",    "🇲🇰"),
    "is": ("Íslenska",      "🇮🇸"),
    "af": ("Afrikaans",     "🇿🇦"),
    "ka": ("ქართული",       "🇬🇪"),
    "kk": ("Қазақша",       "🇰🇿"),
    "te": ("తెలుగు",         "🇮🇳"),
    "mr": ("मराठी",          "🇮🇳"),
    "pa": ("ਪੰਜਾਬੀ",         "🇮🇳"),
    "tg": ("Тоҷикӣ",        "🇹🇯"),
    "uz": ("Oʻzbekcha",     "🇺🇿"),
    "ky": ("Кыргызча",      "🇰🇬"),
    "tk": ("Türkmençe",     "🇹🇲"),
    "ps": ("پښتو",          "🇦🇫"),
    "az": ("Azərbaycanca",  "🇦🇿"),
    "mn": ("Монгол",        "🇲🇳"),
    "hy": ("Հայերեն",       "🇦🇲"),
    # Sept langues du 2026-12-27 : Inde (gujarati, kannada, malayalam), Nigeria
    # (yoruba, igbo), Somalie, Afrique du Sud (zoulou).
    "gu": ("ગુજરાતી", "🇮🇳"),
    "kn": ("ಕನ್ನಡ", "🇮🇳"),
    "ml": ("മലയാളം", "🇮🇳"),
    "yo": ("Yorùbá", "🇳🇬"),
    "ig": ("Igbo", "🇳🇬"),
    "so": ("Soomaali", "🇸🇴"),
    "zu": ("isiZulu", "🇿🇦"),
}

# Palettes d'accent de l'interface : le nom est celui d'un ciel, la couleur
# celle des boutons, liens et reperes. Definies dans style.css sous
# [data-accent="..."] ; « aube » est la palette d'origine (indigo).
ACCENTS = ("aube", "ambre", "emeraude", "corail", "azur", "ardoise")
DEFAULT_ACCENT = "aube"

# Noms de mois, pour « Membre depuis mai 2026 » dans la langue de la page.
MONTHS = {
    "fr": ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"),
    "en": ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"),
    "es": ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"),
    "ru": ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"),
    "hi": ("जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"),
    "uk": ("січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня", "вересня", "жовтня", "листопада", "грудня"),
    "tr": ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"),
    "ur": ("جنوری", "فروری", "مارچ", "اپریل", "مئی", "جون", "جولائی", "اگست", "ستمبر", "اکتوبر", "نومبر", "دسمبر"),
    "bn": ("জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর", "নভেম্বর", "ডিসেম্বর"),
}


def month_year(date_str, lang: str = DEFAULT) -> str:
    """'2026-05-06 12:00:00' -> « mai 2026 » (ou '' si la date est absente)."""
    s = str(date_str or "")
    if len(s) < 7 or not s[:4].isdigit() or not s[5:7].isdigit():
        return ""
    m = int(s[5:7])
    if not 1 <= m <= 12:
        return ""
    names = MONTHS.get(lang) or MONTHS[DEFAULT]
    return f"{names[m - 1]} {s[:4]}"


# Langues ecrites de droite a gauche : <html dir="rtl"> + surcharges CSS.
RTL = ("ur", "ar", "fa", "he", "ps")

# Locale Open Graph (og:locale) par langue.
LOCALES = {
    "fr": "fr_CA", "en": "en_US", "es": "es_ES", "pt": "pt_BR", "de": "de_DE",
    "it": "it_IT", "ru": "ru_RU", "ar": "ar_AR", "zh": "zh_CN", "zh-hant": "zh_TW", "hi": "hi_IN",
    "uk": "uk_UA", "tr": "tr_TR", "ur": "ur_PK", "bn": "bn_BD", "vi": "vi_VN", "id": "id_ID",
    "sv": "sv_SE", "cs": "cs_CZ", "hu": "hu_HU", "da": "da_DK", "fi": "fi_FI", "nb": "nb_NO",
    "sk": "sk_SK", "bg": "bg_BG", "hr": "hr_HR", "sl": "sl_SI", "lt": "lt_LT", "lv": "lv_LV", "et": "et_EE",
    "sr": "sr_RS", "ms": "ms_MY", "ca": "ca_ES", "sq": "sq_AL", "mk": "mk_MK", "is": "is_IS", "af": "af_ZA",
    "ka": "ka_GE", "kk": "kk_KZ", "te": "te_IN", "mr": "mr_IN", "pa": "pa_IN", "tg": "tg_TJ", "uz": "uz_UZ",
    "ky": "ky_KG", "tk": "tk_TM", "ps": "ps_AF", "az": "az_AZ", "mn": "mn_MN", "hy": "hy_AM",
    "gu": "gu_IN", "kn": "kn_IN", "ml": "ml_IN", "yo": "yo_NG", "ig": "ig_NG", "so": "so_SO", "zu": "zu_ZA",
}


def lang_name(code: str) -> str:
    return LANGUAGE_META.get(code, (code.upper(), "🌐"))[0]


def lang_flag(code: str) -> str:
    return LANGUAGE_META.get(code, (code.upper(), "🌐"))[1]


def lang_dir(code: str) -> str:
    """Sens d'ecriture pour l'attribut <html dir>."""
    return "rtl" if code in RTL else "ltr"


def og_locale(code: str) -> str:
    return LOCALES.get(code, LOCALES[DEFAULT])


# Noms de pays par langue : geodata/country_names.json = {lang: {nom_fr: nom}}.
# Les pays sont stockes en francais (config.COUNTRIES) ; sans table pour une
# langue, on affiche le nom tel qu'en base.
_COUNTRY_NAMES: dict = {}
try:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "geodata", "country_names.json"), encoding="utf-8") as _f:
        _COUNTRY_NAMES = json.load(_f)
except (OSError, ValueError):
    _COUNTRY_NAMES = {}


def country_name(name: str, lang: str) -> str:
    return _COUNTRY_NAMES.get(lang, {}).get(name) or name


# ---------------------------------------------------------------------------
# « à Casablanca » mais « au Maroc », « en France », « aux Pays-Bas » : en
# francais la preposition depend du pays. Les autres langues ont choisi des
# tournures qui acceptent un nom propre tel quel ({place}) ; le francais
# recoit {in_place}, deja compose ici.
# ---------------------------------------------------------------------------
_FR_AUX = {"États-Unis", "Pays-Bas", "Émirats arabes unis", "Philippines", "Maldives",
           "Comores", "Seychelles", "Bahamas", "Fidji", "Tonga", "Samoa", "Palaos",
           "Bermudes", "Antilles néerlandaises", "Tuvalu"}
_FR_A = {"Cuba", "Madagascar", "Malte", "Monaco", "Singapour", "Maurice",
         "Chypre", "Bahreïn", "Djibouti", "Taïwan", "Hong Kong", "Macao",
         "Trinité-et-Tobago", "Kiribati", "Nauru", "Vanuatu", "Saint-Marin",
         "Sainte-Lucie", "Saint-Kitts-et-Nevis", "Saint-Vincent-et-les-Grenadines",
         "Antigua-et-Barbuda", "Porto Rico", "Guam", "Sao Tomé-et-Principe",
         "São Tomé-et-Principe", "Gibraltar", "Saint-Christophe-et-Niévès"}
# Territoires ajoutés le 2026-12-27 : ce sont des îles ou des villes, on dit
# « à La Réunion », « à Mayotte », « à Curaçao », « à l'Île de Man ».
_FR_A |= {"La Réunion", "Mayotte", "Saint-Pierre-et-Miquelon", "Wallis-et-Futuna",
          "Saint-Barthélemy", "Saint-Martin", "Saint-Martin (partie néerlandaise)",
          "Anguilla", "Montserrat", "Aruba", "Curaçao", "Jersey", "Guernesey",
          "Sainte-Hélène", "Niue"}
_FR_AUX |= {"Samoa américaines", "Pays-Bas caribéens", "Tokelau"}
_FR_EN = {"Haïti"}                     # h aspire mais « en Haïti » est l'usage
_FR_A_LA = {"Barbade", "Dominique", "Grenade", "Réunion", "Martinique", "Guadeloupe"}
_FR_AU = {"Mexique", "Cambodge", "Mozambique", "Zimbabwe", "Belize", "Suriname",
          "Vatican", "Kosovo", "Monténégro", "Brunei", "Timor oriental", "Salvador",
          "El Salvador", "Royaume-Uni", "Yémen", "Sri Lanka"}
_FR_VOWELS = "AEIOUÉÈÊÀÂÎÏÔÛaeiouéèêàâîïôû"


def fr_in_country(name: str) -> str:
    """'Maroc' -> 'au Maroc', 'France' -> 'en France', 'Pays-Bas' -> 'aux Pays-Bas'."""
    n = " ".join((name or "").split())
    if not n:
        return ""
    if n in _FR_AUX or n.startswith(("Îles ", "Iles ")):
        return "aux " + n
    if n in _FR_A:
        return "à " + n
    if n.startswith("Île "):
        return "à l'" + n
    if n in _FR_A_LA:
        return "à la " + n
    if n in _FR_AU:
        return "au " + n[3:] if n.startswith("El ") else "au " + n
    if n in _FR_EN:
        return "en " + n
    # Le genre est celui du premier mot : « Corée du Sud », « Guinée-Bissau »
    head = re.split(r" (?:du|de|des|d')\s*|-", n)[0]
    if head.endswith("e") or head[0] in _FR_VOWELS:
        return "en " + n
    return "au " + n


def fr_place(city: str = "", country: str = "") -> str:
    """Complement de lieu francais : ville -> « à Ville[, Pays] », sinon pays.
    Les villes a article se contractent : « au Havre », « aux Sables-d'Olonne »."""
    if city:
        c = " ".join(city.split())
        if c.startswith("Le "):
            loc = "au " + c[3:]
        elif c.startswith("Les "):
            loc = "aux " + c[4:]
        else:
            loc = "à " + c
        return loc + (", " + country if country else "")
    return fr_in_country(country)


# ---------------------------------------------------------------------------
# Une URL par langue (referencement)
#
# La langue par defaut vit a la racine (/pilotes/5) ; les autres sont prefixees
# (/en/pilotes/5). Un moteur ne lit pas les cookies : sans URL distincte, une
# seule langue existe pour lui. app.py enregistre les regles prefixees pour
# les pages publiques et injecte le prefixe dans url_for().
# ---------------------------------------------------------------------------

def url_prefix(code: str) -> str:
    """'' pour la langue par defaut, '/en' pour les autres."""
    return "" if code == DEFAULT or code not in SUPPORTED else "/" + code


def split_prefix(path: str):
    """'/en/pilotes/5' -> ('en', '/pilotes/5') ; '/pilotes/5' -> (None, '/pilotes/5')."""
    parts = path.split("/", 2)
    if len(parts) >= 2 and parts[1] in SUPPORTED and parts[1] != DEFAULT:
        rest = "/" + parts[2] if len(parts) == 3 else "/"
        return parts[1], rest
    return None, path


def localized_path(path: str, code: str) -> str:
    """Remplace (ou pose) le prefixe de langue d'un chemin. Un chemin qui
    commencerait par plusieurs barres est ramene a une seule : « //hote »
    serait lu comme une URL externe par le navigateur."""
    _cur, bare = split_prefix(re.sub(r"^/+", "/", path or "/"))
    return url_prefix(code) + bare


def resolve_lang() -> str:
    """Cookie -> Accept-Language -> defaut."""
    try:
        cookie = request.cookies.get(COOKIE)
    except RuntimeError:
        return DEFAULT
    if cookie in SUPPORTED:
        return cookie
    try:
        best = request.accept_languages.best_match(SUPPORTED + tuple(ACCEPT_ALIASES))
        return ACCEPT_ALIASES.get(best, best) or DEFAULT
    except Exception:
        return DEFAULT


def t(key: str, lang: Optional[str] = None, **kwargs) -> str:
    """Traduit `key` en `lang`. Si la cle manque, retourne la cle telle quelle
    (visible pour repérer les manques)."""
    if lang not in SUPPORTED:
        lang = DEFAULT
    entry = _T.get(key)
    if not entry:
        return key
    val = entry.get(lang) or entry.get(DEFAULT) or key
    if "{" in val:
        try:
            val = val.format(**{**_FMT_DEFAULTS, **kwargs})
        except (KeyError, IndexError, ValueError):
            pass
    return val


# ---------------------------------------------------------------------------
# Table de traductions
# ---------------------------------------------------------------------------

_T = {
    # ---- Navigation
    "nav.home":         {"fr": "Accueil",            "en": "Home",     "es": "Inicio",       "ru": "Главная",              "hi": "मुख्य पृष्ठ", "uk": "Головна", "tr": "Ana sayfa", "ur": "صفحۂ اول", "bn": "হোম"},
    "nav.publish_short":{"fr": "Publier",            "en": "Post",     "es": "Publicar",     "ru": "Опубликовать",         "hi": "पोस्ट करें", "uk": "Опублікувати", "tr": "Yayınla", "ur": "شائع کریں", "bn": "পোস্ট করুন"},
    # Opportunites (appels d'offres publics) ; les autres langues arrivent par translations/.
    "opp.home_lead": {"fr": "Les avis publics pour les pros du drone, repris chaque nuit des portails officiels. Gratuit.", "en": "Public notices for drone professionals, collected nightly from official portals. Free.", "es": "Los avisos públicos para profesionales del dron, recogidos cada noche de los portales oficiales. Gratis.", "ru": "Государственные тендеры для специалистов по дронам, ежедневно с официальных порталов. Бесплатно.", "hi": "ड्रोन पेशेवरों के लिए सार्वजनिक निविदाएँ, हर रात आधिकारिक पोर्टलों से। निःशुल्क।", "uk": "Державні тендери для фахівців з дронів, щоночі з офіційних порталів. Безкоштовно.", "tr": "Drone profesyonelleri için kamu ihaleleri, her gece resmi portallardan derlenir. Ücretsiz.", "ur": "ڈرون پیشہ ور افراد کے لیے سرکاری ٹینڈر، ہر رات سرکاری پورٹلز سے۔ مفت۔", "bn": "ড্রোন পেশাদারদের জন্য সরকারি দরপত্র, প্রতি রাতে সরকারি পোর্টাল থেকে সংগৃহীত। বিনামূল্যে।"},
    "opp.filter_country": {"fr": "Pays", "en": "Country", "es": "País", "ru": "Страна", "hi": "देश", "uk": "Країна", "tr": "Ülke", "ur": "ملک", "bn": "দেশ"},
    "opp.all_countries": {"fr": "Tous les pays", "en": "All countries", "es": "Todos los países", "ru": "Все страны", "hi": "सभी देश", "uk": "Усі країни", "tr": "Tüm ülkeler", "ur": "تمام ممالک", "bn": "সব দেশ"},
    "opp.name_recheck": {"fr": "Si vous changez de nom, vos brevets vérifiés repassent en vérification (48 h).", "en": "If you change your name, your verified licences go back to review (48 h).", "es": "Si cambia de nombre, sus licencias verificadas vuelven a revisión (48 h).", "ru": "Если вы измените имя, проверенные удостоверения снова уйдут на проверку (48 ч).", "hi": "नाम बदलने पर आपके सत्यापित लाइसेंस फिर से समीक्षा में जाएँगे (48 घंटे)।", "uk": "Якщо ви зміните ім'я, перевірені посвідчення знову підуть на перевірку (48 год).", "tr": "Adınızı değiştirirseniz doğrulanmış lisanslarınız yeniden incelemeye alınır (48 sa).", "ur": "نام بدلنے پر آپ کے تصدیق شدہ لائسنس دوبارہ جانچ میں جائیں گے (48 گھنٹے)۔", "bn": "নাম বদলালে আপনার যাচাই করা লাইসেন্স আবার পর্যালোচনায় যাবে (৪৮ ঘণ্টা)।"},
    "opp.name_edit_in_settings": {"fr": "Modifier mon nom dans les paramètres →", "en": "Edit my name in settings →", "es": "Cambiar mi nombre en ajustes →", "ru": "Изменить имя в настройках →", "hi": "सेटिंग्स में नाम बदलें →", "uk": "Змінити ім'я в налаштуваннях →", "tr": "Adımı ayarlardan değiştir →", "ur": "ترتیبات میں نام تبدیل کریں ←", "bn": "সেটিংসে নাম পরিবর্তন করুন →"},
    "opp.nav": {"fr": "Appels d'offres", "en": "Tenders", "es": "Licitaciones", "ru": "Тендеры", "hi": "निविदाएँ", "uk": "Тендери", "tr": "İhaleler", "ur": "ٹینڈرز", "bn": "দরপত্র"},
    "opp.eyebrow": {"fr": "Opportunités", "en": "Opportunities", "es": "Oportunidades", "ru": "Возможности", "hi": "अवसर", "uk": "Можливості", "tr": "Fırsatlar", "ur": "مواقع", "bn": "সুযোগ"},
    "opp.h1": {"fr": "Appels d'offres et contrats drone", "en": "Drone tenders and contracts", "es": "Licitaciones y contratos de dron", "ru": "Тендеры и контракты для дронов", "hi": "ड्रोन निविदाएँ और अनुबंध", "uk": "Тендери та контракти для дронів", "tr": "Drone ihaleleri ve sözleşmeleri", "ur": "ڈرون ٹینڈرز اور معاہدے", "bn": "ড্রোন দরপত্র ও চুক্তি"},
    "opp.lead": {"fr": "Les appels d'offres publics pour les pros du drone, repris chaque nuit des portails officiels, classés par province et par spécialité. Gratuit, sans inscription.", "en": "Public tenders for drone professionals, collected nightly from official portals, sorted by province and specialty. Free, no sign-up.", "es": "Las licitaciones públicas para profesionales del dron, recogidas cada noche de los portales oficiales y clasificadas por provincia y especialidad. Gratis, sin registro.", "ru": "Государственные тендеры для профессионалов дронов, собираемые каждую ночь с официальных порталов и отсортированные по провинции и специализации. Бесплатно, без регистрации.", "hi": "ड्रोन पेशेवरों के लिए सार्वजनिक निविदाएँ, हर रात आधिकारिक पोर्टलों से ली गईं, प्रांत और विशेषज्ञता के अनुसार वर्गीकृत। निःशुल्क, बिना पंजीकरण।", "uk": "Державні тендери для професіоналів дронів, які щоночі збираються з офіційних порталів і сортуються за провінцією та спеціалізацією. Безкоштовно, без реєстрації.", "tr": "Drone profesyonelleri için kamu ihaleleri, her gece resmi portallardan alınır, eyalete ve uzmanlığa göre sınıflandırılır. Ücretsiz, kayıt gerekmez.", "ur": "ڈرون پیشہ ور افراد کے لیے سرکاری ٹینڈرز، ہر رات سرکاری پورٹلز سے لیے جاتے ہیں، صوبے اور اسپیشلٹی کے مطابق ترتیب دیے گئے۔ مفت، بغیر رجسٹریشن۔", "bn": "ড্রোন পেশাদারদের জন্য সরকারি দরপত্র, প্রতি রাতে সরকারি পোর্টাল থেকে সংগৃহীত, প্রদেশ ও বিশেষত্ব অনুযায়ী সাজানো। বিনামূল্যে, নিবন্ধন ছাড়াই।"},
    "opp.filter_q": {"fr": "Mot-clé", "en": "Keyword", "es": "Palabra clave", "ru": "Ключевое слово", "hi": "कीवर्ड", "uk": "Ключове слово", "tr": "Anahtar kelime", "ur": "کلیدی لفظ", "bn": "কীওয়ার্ড"},
    "opp.filter_q_ph": {"fr": "LiDAR, inspection, orthophoto…", "en": "LiDAR, inspection, orthophoto…", "es": "LiDAR, inspección, ortofoto…", "ru": "LiDAR, инспекция, ортофото…", "hi": "LiDAR, निरीक्षण, ऑर्थोफ़ोटो…", "uk": "LiDAR, інспекція, ортофото…", "tr": "LiDAR, denetim, ortofoto…", "ur": "LiDAR، انسپیکشن، آرتھوفوٹو…", "bn": "LiDAR, পরিদর্শন, অর্থোফটো…"},
    "opp.filter_region": {"fr": "Province", "en": "Province", "es": "Provincia", "ru": "Провинция", "hi": "प्रांत", "uk": "Провінція", "tr": "Eyalet", "ur": "صوبہ", "bn": "প্রদেশ"},
    "opp.all_regions": {"fr": "Toutes les provinces", "en": "All provinces", "es": "Todas las provincias", "ru": "Все провинции", "hi": "सभी प्रांत", "uk": "Усі провінції", "tr": "Tüm eyaletler", "ur": "تمام صوبے", "bn": "সব প্রদেশ"},
    "opp.all_cities": {"fr": "Toutes les villes", "en": "All cities", "es": "Todas las ciudades", "ru": "Все города", "hi": "सभी शहर", "uk": "Усі міста", "tr": "Tüm şehirler", "ur": "تمام شہر", "bn": "সব শহর"},
    "opp.filter_specialty": {"fr": "Spécialité", "en": "Specialty", "es": "Especialidad", "ru": "Специализация", "hi": "विशेषज्ञता", "uk": "Спеціалізація", "tr": "Uzmanlık", "ur": "اسپیشلٹی", "bn": "বিশেষত্ব"},
    "opp.all_specialties": {"fr": "Toutes spécialités", "en": "All specialties", "es": "Todas las especialidades", "ru": "Все специализации", "hi": "सभी विशेषज्ञताएँ", "uk": "Усі спеціалізації", "tr": "Tüm uzmanlıklar", "ur": "تمام اسپیشلٹیز", "bn": "সব বিশেষত্ব"},
    "opp.filter_btn": {"fr": "Filtrer", "en": "Filter", "es": "Filtrar", "ru": "Фильтровать", "hi": "फ़िल्टर करें", "uk": "Фільтрувати", "tr": "Filtrele", "ur": "فلٹر کریں", "bn": "ফিল্টার করুন"},
    "opp.count": {"fr": "{n} avis ouvert(s)", "en": "{n} open notice(s)", "es": "{n} aviso(s) abierto(s)", "ru": "Открытых объявлений: {n}", "hi": "{n} खुली सूचनाएँ", "uk": "Відкритих оголошень: {n}", "tr": "{n} açık ilan", "ur": "{n} کھلے نوٹس", "bn": "{n}টি খোলা নোটিশ"},
    "opp.kind_tender": {"fr": "Appel d'offres", "en": "Tender", "es": "Licitación", "ru": "Тендер", "hi": "निविदा", "uk": "Тендер", "tr": "İhale", "ur": "ٹینڈر", "bn": "দরপত্র"},
    "opp.kind_job": {"fr": "Emploi", "en": "Job", "es": "Empleo", "ru": "Вакансия", "hi": "नौकरी", "uk": "Вакансія", "tr": "İş ilanı", "ur": "ملازمت", "bn": "চাকরি"},
    "opp.closes": {"fr": "Clôture le", "en": "Closes on", "es": "Cierra el", "ru": "Закрывается", "hi": "समापन तिथि", "uk": "Закривається", "tr": "Kapanış tarihi", "ur": "آخری تاریخ", "bn": "শেষ তারিখ"},
    "opp.closes_none": {"fr": "Sans date de clôture", "en": "No closing date", "es": "Sin fecha de cierre", "ru": "Без даты закрытия", "hi": "समापन तिथि नहीं", "uk": "Без дати закриття", "tr": "Kapanış tarihi yok", "ur": "آخری تاریخ نہیں", "bn": "শেষ তারিখ নেই"},
    "opp.view": {"fr": "Voir l'avis →", "en": "View the notice →", "es": "Ver el aviso →", "ru": "Открыть объявление →", "hi": "सूचना देखें →", "uk": "Переглянути оголошення →", "tr": "İlanı gör →", "ur": "نوٹس دیکھیں ←", "bn": "নোটিশ দেখুন →"},
    "opp.source": {"fr": "Source :", "en": "Source:", "es": "Fuente:", "ru": "Источник:", "hi": "स्रोत:", "uk": "Джерело:", "tr": "Kaynak:", "ur": "ماخذ:", "bn": "উৎস:"},
    "opp.empty": {"fr": "Aucun avis ouvert pour ces critères.", "en": "No open notice for these filters.", "es": "Ningún aviso abierto con estos criterios.", "ru": "По этим критериям нет открытых объявлений.", "hi": "इन मानदंडों के लिए कोई खुली सूचना नहीं।", "uk": "За цими критеріями немає відкритих оголошень.", "tr": "Bu ölçütlere uyan açık ilan yok.", "ur": "ان معیارات کے لیے کوئی کھلا نوٹس نہیں۔", "bn": "এই শর্তে কোনো খোলা নোটিশ নেই।"},
    "opp.empty_hint": {"fr": "Élargissez la province ou la spécialité : la liste est rafraîchie chaque nuit.", "en": "Widen the province or specialty: the list is refreshed every night.", "es": "Amplíe la provincia o la especialidad: la lista se actualiza cada noche.", "ru": "Расширьте провинцию или специализацию: список обновляется каждую ночь.", "hi": "प्रांत या विशेषज्ञता का दायरा बढ़ाएँ: सूची हर रात ताज़ा होती है।", "uk": "Розширте провінцію або спеціалізацію: список оновлюється щоночі.", "tr": "Eyaleti veya uzmanlığı genişletin: liste her gece yenilenir.", "ur": "صوبہ یا اسپیشلٹی کا دائرہ بڑھائیں: فہرست ہر رات تازہ ہوتی ہے۔", "bn": "প্রদেশ বা বিশেষত্বের পরিসর বাড়ান: তালিকা প্রতি রাতে হালনাগাদ হয়।"},
    "opp.about": {"fr": "Ces avis sont repris des données ouvertes publiées par les organismes eux-mêmes, avec leur licence :", "en": "These notices come from open data published by the issuing bodies themselves, under their licence:", "es": "Estos avisos proceden de los datos abiertos publicados por los propios organismos, con su licencia:", "ru": "Эти объявления взяты из открытых данных, которые публикуют сами организации, с их лицензией:", "hi": "ये सूचनाएँ संस्थाओं द्वारा स्वयं प्रकाशित खुले डेटा से ली गई हैं, उनके लाइसेंस के साथ:", "uk": "Ці оголошення взято з відкритих даних, які публікують самі організації, з їхньою ліцензією:", "tr": "Bu ilanlar, kurumların kendi yayımladığı açık verilerden, lisanslarıyla birlikte alınmıştır:", "ur": "یہ نوٹس خود اداروں کے شائع کردہ کھلے ڈیٹا سے لیے گئے ہیں، ان کے لائسنس کے ساتھ:", "bn": "এই নোটিশগুলো সংস্থাগুলোর নিজেদের প্রকাশিত উন্মুক্ত তথ্য থেকে নেওয়া, তাদের লাইসেন্সসহ:"},
    "opp.about_alerts": {"fr": "AubePilot n'est pas l'organisme émetteur : chaque fiche renvoie à l'avis d'origine. Les pilotes inscrits reçoivent les nouveautés de leur pays chaque semaine, selon le réglage des alertes de leurs paramètres.", "en": "AubePilot is not the issuing body: each entry links to the original notice. Registered pilots receive their country's new notices every week, according to the alert setting in their preferences.", "es": "AubePilot no es el organismo emisor: cada ficha enlaza al aviso original. Los pilotos inscritos reciben cada semana las novedades de su país, según la opción de alertas en sus ajustes.", "ru": "AubePilot не является организацией-заказчиком: каждая карточка ведёт на исходное объявление. Зарегистрированные пилоты каждую неделю получают новые объявления своей страны согласно параметрам уведомлений в их настройках.", "hi": "AubePilot जारी करने वाली संस्था नहीं है: हर प्रविष्टि मूल सूचना से जुड़ती है। पंजीकृत पायलट अपनी सेटिंग्स में अलर्ट के विकल्प के अनुसार हर सप्ताह अपने देश की नई सूचनाएँ पाते हैं।", "uk": "AubePilot не є організацією-замовником: кожна картка веде на оригінальне оголошення. Зареєстровані пілоти щотижня отримують нові оголошення своєї країни відповідно до параметрів сповіщень у їхніх налаштуваннях.", "tr": "AubePilot ilanı yayımlayan kurum değildir: her kayıt özgün ilana yönlendirir. Kayıtlı pilotlar, ayarlarındaki bildirim tercihine göre ülkelerinin yeni ilanlarını her hafta alır.", "ur": "AubePilot جاری کرنے والا ادارہ نہیں ہے: ہر اندراج اصل نوٹس سے جڑا ہے۔ رجسٹرڈ پائلٹس اپنی سیٹنگز میں اطلاعات کی ترتیب کے مطابق ہر ہفتے اپنے ملک کے نئے نوٹس وصول کرتے ہیں۔", "bn": "AubePilot নোটিশ প্রদানকারী সংস্থা নয়: প্রতিটি এন্ট্রি মূল নোটিশের সঙ্গে যুক্ত। নিবন্ধিত পাইলটরা তাঁদের সেটিংসের সতর্কবার্তার পছন্দ অনুযায়ী প্রতি সপ্তাহে নিজের দেশের নতুন নোটিশ পান।"},
    "opp.dash_h": {"fr": "Appels d'offres près de vous", "en": "Tenders near you", "es": "Licitaciones cerca de usted", "ru": "Тендеры рядом с вами", "hi": "आपके पास की निविदाएँ", "uk": "Тендери поруч із вами", "tr": "Yakınınızdaki ihaleler", "ur": "آپ کے قریب ٹینڈرز", "bn": "আপনার কাছের দরপত্র"},
    "opp.dash_lead": {"fr": "Les avis publics de votre pays qui concernent les pros du drone, repris des portails officiels.", "en": "Public notices in your country for drone professionals, from the official portals.", "es": "Los avisos públicos de su país que conciernen a los profesionales del dron, recogidos de los portales oficiales.", "ru": "Государственные объявления вашей страны, касающиеся профессионалов дронов, с официальных порталов.", "hi": "आपके देश की सार्वजनिक सूचनाएँ जो ड्रोन पेशेवरों से संबंधित हैं, आधिकारिक पोर्टलों से ली गईं।", "uk": "Державні оголошення вашої країни, що стосуються професіоналів дронів, з офіційних порталів.", "tr": "Ülkenizde drone profesyonellerini ilgilendiren kamu ilanları, resmi portallardan alınmıştır.", "ur": "آپ کے ملک کے وہ سرکاری نوٹس جو ڈرون پیشہ ور افراد سے متعلق ہیں، سرکاری پورٹلز سے لیے گئے۔", "bn": "আপনার দেশের সরকারি নোটিশ যা ড্রোন পেশাদারদের জন্য প্রাসঙ্গিক, সরকারি পোর্টাল থেকে সংগৃহীত।"},
    "opp.dash_all": {"fr": "Voir tous les appels d'offres →", "en": "See all tenders →", "es": "Ver todas las licitaciones →", "ru": "Смотреть все тендеры →", "hi": "सभी निविदाएँ देखें →", "uk": "Переглянути всі тендери →", "tr": "Tüm ihaleleri gör →", "ur": "تمام ٹینڈرز دیکھیں ←", "bn": "সব দরপত্র দেখুন →"},
    "opp.jobs_nav": {"fr": "Emplois", "en": "Jobs", "es": "Empleos", "ru": "Вакансии", "hi": "नौकरियाँ", "uk": "Вакансії", "tr": "İş ilanları", "ur": "ملازمتیں", "bn": "চাকরি"},
    "opp.jobs_h1": {"fr": "Emplois dans le drone", "en": "Drone jobs", "es": "Empleos en el sector del dron", "ru": "Вакансии в сфере дронов", "hi": "ड्रोन क्षेत्र में नौकरियाँ", "uk": "Вакансії у сфері дронів", "tr": "Drone sektöründe iş ilanları", "ur": "ڈرون کے شعبے میں ملازمتیں", "bn": "ড্রোন খাতে চাকরি"},
    "opp.jobs_lead": {"fr": "Les offres d'emploi pour pilotes et techniciens de drone, reprises chaque nuit des services publics de l'emploi et d'API officielles, par pays et par province. Gratuit, sans inscription.", "en": "Job offers for drone pilots and technicians, collected nightly from public employment services and official APIs, by country and province. Free, no sign-up.", "es": "Las ofertas de empleo para pilotos y técnicos de dron, recogidas cada noche de los servicios públicos de empleo y de API oficiales, por país y provincia. Gratis, sin registro.", "ru": "Вакансии для пилотов и техников дронов, собираемые каждую ночь из государственных служб занятости и официальных API, по странам и регионам. Бесплатно, без регистрации.", "hi": "ड्रोन पायलटों और तकनीशियनों के लिए नौकरी के प्रस्ताव, हर रात सार्वजनिक रोज़गार सेवाओं और आधिकारिक API से लिए गए, देश और प्रांत के अनुसार। निःशुल्क, बिना पंजीकरण।", "uk": "Вакансії для пілотів і техніків дронів, які щоночі збираються з державних служб зайнятості та офіційних API, за країнами та регіонами. Безкоштовно, без реєстрації.", "tr": "Drone pilotları ve teknisyenleri için iş ilanları, her gece kamu istihdam servislerinden ve resmi API'lerden alınır, ülkeye ve eyalete göre. Ücretsiz, kayıt gerekmez.", "ur": "ڈرون پائلٹس اور ٹیکنیشنز کے لیے ملازمت کی پیشکشیں، ہر رات سرکاری روزگار سروسز اور سرکاری API سے لی گئیں، ملک اور صوبے کے مطابق۔ مفت، بغیر رجسٹریشن۔", "bn": "ড্রোন পাইলট ও টেকনিশিয়ানদের জন্য চাকরির প্রস্তাব, প্রতি রাতে সরকারি কর্মসংস্থান পরিষেবা ও অফিসিয়াল API থেকে সংগৃহীত, দেশ ও প্রদেশ অনুযায়ী। বিনামূল্যে, নিবন্ধন ছাড়াই।"},
    "opp.jobs_count": {"fr": "{n} offre(s) d'emploi", "en": "{n} job offer(s)", "es": "{n} oferta(s) de empleo", "ru": "Вакансий: {n}", "hi": "{n} नौकरी के प्रस्ताव", "uk": "Вакансій: {n}", "tr": "{n} iş ilanı", "ur": "{n} ملازمت کی پیشکشیں", "bn": "{n}টি চাকরির প্রস্তাব"},
    "opp.posted": {"fr": "Publiée le", "en": "Posted on", "es": "Publicada el", "ru": "Опубликовано", "hi": "प्रकाशित", "uk": "Опубліковано", "tr": "Yayın tarihi", "ur": "شائع ہوئی", "bn": "প্রকাশিত"},
    "opp.jobs_about": {"fr": "Ces offres sont reprises de flux et d'API officiels, avec leur licence :", "en": "These offers come from official feeds and APIs, under their licence:", "es": "Estas ofertas proceden de flujos y API oficiales, con su licencia:", "ru": "Эти вакансии взяты из официальных лент и API, с указанием лицензии:", "hi": "ये प्रस्ताव आधिकारिक फ़ीड और API से लिए गए हैं, उनके लाइसेंस के साथ:", "uk": "Ці вакансії взято з офіційних стрічок і API, із зазначенням ліцензії:", "tr": "Bu ilanlar resmi akışlardan ve API'lerden, lisanslarıyla birlikte alınır:", "ur": "یہ پیشکشیں سرکاری فیڈز اور API سے لی گئی ہیں، ان کے لائسنس کے ساتھ:", "bn": "এই প্রস্তাবগুলো অফিসিয়াল ফিড ও API থেকে নেওয়া, তাদের লাইসেন্সসহ:"},
    "opp.jobs_empty": {"fr": "Aucune offre d'emploi pour ces critères.", "en": "No job offer for these filters.", "es": "Ninguna oferta de empleo con estos criterios.", "ru": "По этим критериям нет вакансий.", "hi": "इन मानदंडों के लिए कोई नौकरी का प्रस्ताव नहीं।", "uk": "За цими критеріями вакансій немає.", "tr": "Bu ölçütlere uyan iş ilanı yok.", "ur": "ان معیارات کے لیے کوئی ملازمت کی پیشکش نہیں۔", "bn": "এই মানদণ্ডে কোনো চাকরির প্রস্তাব নেই।"},
    "opp.jobs_empty_hint": {"fr": "Élargissez le pays ou la province : la liste est rafraîchie chaque nuit.", "en": "Widen the country or province: the list is refreshed every night.", "es": "Amplíe el país o la provincia: la lista se actualiza cada noche.", "ru": "Расширьте страну или регион: список обновляется каждую ночь.", "hi": "देश या प्रांत का दायरा बढ़ाएँ: सूची हर रात ताज़ा होती है।", "uk": "Розширте країну або регіон: список оновлюється щоночі.", "tr": "Ülkeyi veya eyaleti genişletin: liste her gece yenilenir.", "ur": "ملک یا صوبے کا دائرہ بڑھائیں: فہرست ہر رات تازہ ہوتی ہے۔", "bn": "দেশ বা প্রদেশ বাড়িয়ে দেখুন: তালিকা প্রতি রাতে হালনাগাদ হয়।"},
    "opp.view_job": {"fr": "Voir l'offre →", "en": "View the posting →", "es": "Ver la oferta →", "ru": "Открыть вакансию →", "hi": "प्रस्ताव देखें →", "uk": "Переглянути вакансію →", "tr": "İlanı gör →", "ur": "پیشکش دیکھیں ←", "bn": "প্রস্তাব দেখুন →"},
    "opp.jobs_all": {"fr": "Voir toutes les offres d'emploi →", "en": "See all job offers →", "es": "Ver todas las ofertas de empleo →", "ru": "Смотреть все вакансии →", "hi": "सभी नौकरी के प्रस्ताव देखें →", "uk": "Переглянути всі вакансії →", "tr": "Tüm iş ilanlarını gör →", "ur": "تمام ملازمت کی پیشکشیں دیکھیں ←", "bn": "সব চাকরির প্রস্তাব দেখুন →"},
    "nav.made_in":      {"fr": "Fait au Canada et au Québec", "en": "Made in Canada and Québec", "es": "Hecho en Canadá y Quebec", "ru": "Сделано в Канаде и Квебеке", "hi": "कनाडा और क्यूबेक में निर्मित", "uk": "Зроблено в Канаді та Квебеку", "tr": "Kanada ve Québec\'te yapıldı", "ur": "کینیڈا اور کیوبیک میں تیار کردہ", "bn": "কানাডা ও কুইবেকে তৈরি"},
    "nav.pilots":       {"fr": "Pilotes",            "en": "Pilots",   "es": "Pilotos",      "ru": "Пилоты",               "hi": "पायलट", "uk": "Пілоти", "tr": "Pilotlar", "ur": "پائلٹ", "bn": "পাইলট"},
    "nav.missions":     {"fr": "Missions",           "en": "Missions", "es": "Misiones",     "ru": "Задания",              "hi": "मिशन", "uk": "Місії", "tr": "Görevler", "ur": "مشن", "bn": "মিশন"},
    "nav.messages": {"fr": "Messages", "en": "Messages", "es": "Mensajes", "ru": "Сообщения", "hi": "संदेश", "uk": "Повідомлення", "tr": "Mesajlar", "ur": "پیغامات", "bn": "বার্তা"},
    "messages.title": {"fr": "Messagerie", "en": "Inbox", "es": "Mensajería", "ru": "Сообщения", "hi": "संदेश बॉक्स", "uk": "Повідомлення", "tr": "Mesaj kutusu", "ur": "پیغام رسانی", "bn": "মেসেজিং"},
    "messages.lead": {"fr": "Vos conversations avec les pilotes et les clients, mission par mission.", "en": "Your conversations with pilots and clients, mission by mission.", "es": "Sus conversaciones con pilotos y clientes, misión por misión.", "ru": "Ваши переписки с пилотами и клиентами, по каждому заданию.", "hi": "पायलटों और ग्राहकों के साथ आपकी बातचीत, मिशन दर मिशन।", "uk": "Ваші розмови з пілотами та клієнтами, завдання за завданням.", "tr": "Pilotlar ve müşterilerle görev görev sohbetleriniz.", "ur": "پائلٹس اور گاہکوں کے ساتھ آپ کی گفتگو، مشن بہ مشن۔", "bn": "পাইলট ও গ্রাহকদের সঙ্গে আপনার কথোপকথন, মিশন ধরে ধরে।"},
    "messages.empty": {"fr": "Aucune conversation pour l'instant. Un fil s'ouvre depuis une mission : dès qu'un pilote dépose un devis, le client et lui peuvent s'écrire ici.", "en": "No conversation yet. A thread starts from a mission: as soon as a pilot submits a quote, the client and the pilot can write to each other here.", "es": "Ninguna conversación por ahora. Un hilo se abre desde una misión: en cuanto un piloto envía un presupuesto, el cliente y él pueden escribirse aquí.", "ru": "Пока нет переписок. Диалог начинается с задания: как только пилот подаёт предложение, он и клиент могут писать друг другу здесь.", "hi": "अभी कोई बातचीत नहीं। थ्रेड मिशन से शुरू होता है: जैसे ही कोई पायलट कोटेशन देता है, ग्राहक और वह यहाँ एक-दूसरे को लिख सकते हैं।", "uk": "Поки немає розмов. Діалог починається із завдання: щойно пілот подає пропозицію, він і клієнт можуть писати одне одному тут.", "tr": "Henüz sohbet yok. Bir görevden başlar: bir pilot teklif verir vermez müşteri ve pilot burada yazışabilir.", "ur": "ابھی کوئی گفتگو نہیں۔ سلسلہ مشن سے شروع ہوتا ہے: جیسے ہی کوئی پائلٹ کوٹیشن دیتا ہے، گاہک اور وہ یہاں ایک دوسرے کو لکھ سکتے ہیں۔", "bn": "এখনও কোনো কথোপকথন নেই। মিশন থেকে থ্রেড শুরু হয়: পাইলট কোটেশন দিলেই গ্রাহক ও তিনি এখানে লিখতে পারেন।"},
    "messages.pick": {"fr": "Choisissez une conversation à gauche.", "en": "Pick a conversation on the left.", "es": "Elija una conversación a la izquierda.", "ru": "Выберите переписку слева.", "hi": "बाईं ओर एक बातचीत चुनें।", "uk": "Оберіть розмову ліворуч.", "tr": "Soldan bir sohbet seçin.", "ur": "بائیں طرف سے ایک گفتگو منتخب کریں۔", "bn": "বাঁ দিক থেকে একটি কথোপকথন বেছে নিন।"},
    "messages.write_ph": {"fr": "Écrivez votre message…", "en": "Write your message…", "es": "Escriba su mensaje…", "ru": "Напишите сообщение…", "hi": "अपना संदेश लिखें…", "uk": "Напишіть повідомлення…", "tr": "Mesajınızı yazın…", "ur": "اپنا پیغام لکھیں…", "bn": "আপনার বার্তা লিখুন…"},
    "messages.send": {"fr": "Envoyer", "en": "Send", "es": "Enviar", "ru": "Отправить", "hi": "भेजें", "uk": "Надіслати", "tr": "Gönder", "ur": "بھیجیں", "bn": "পাঠান"},
    "messages.locked": {"fr": "Avant paiement, courriels, téléphones et réseaux sociaux sont bloqués dans la messagerie pour protéger les deux parties. Tout se débloque dès que la mission est payée.", "en": "Before payment, emails, phone numbers and social networks are blocked in messages to protect both parties. Everything unlocks as soon as the mission is paid.", "es": "Antes del pago, correos, teléfonos y redes sociales están bloqueados en la mensajería para proteger a ambas partes. Todo se desbloquea en cuanto se paga la misión.", "ru": "До оплаты почта, телефоны и соцсети в сообщениях заблокированы, чтобы защитить обе стороны. Всё открывается, как только задание оплачено.", "hi": "भुगतान से पहले, दोनों पक्षों की सुरक्षा के लिए ईमेल, फ़ोन और सोशल नेटवर्क संदेशों में अवरुद्ध रहते हैं। मिशन का भुगतान होते ही सब खुल जाता है।", "uk": "До оплати електронні адреси, телефони й соцмережі в повідомленнях заблоковано, щоб захистити обидві сторони. Усе відкривається, щойно завдання оплачено.", "tr": "Ödemeden önce her iki tarafı korumak için e-postalar, telefonlar ve sosyal ağlar mesajlarda engellenir. Görev ödenir ödenmez hepsi açılır.", "ur": "ادائیگی سے پہلے دونوں فریقوں کے تحفظ کے لیے ای میل، فون اور سوشل نیٹ ورک پیغامات میں مسدود رہتے ہیں۔ مشن کی ادائیگی ہوتے ہی سب کھل جاتا ہے۔", "bn": "পেমেন্টের আগে দুই পক্ষকে রক্ষা করতে ইমেল, ফোন ও সোশ্যাল নেটওয়ার্ক বার্তায় ব্লক থাকে। মিশনের পেমেন্ট হলেই সব খুলে যায়।"},
    "messages.open": {"fr": "Ouvrir la conversation", "en": "Open the conversation", "es": "Abrir la conversación", "ru": "Открыть переписку", "hi": "बातचीत खोलें", "uk": "Відкрити розмову", "tr": "Sohbeti aç", "ur": "گفتگو کھولیں", "bn": "কথোপকথন খুলুন"},
    "messages.view_mission": {"fr": "Voir la mission", "en": "View the mission", "es": "Ver la misión", "ru": "Открыть задание", "hi": "मिशन देखें", "uk": "Переглянути завдання", "tr": "Görevi gör", "ur": "مشن دیکھیں", "bn": "মিশন দেখুন"},
    "messages.view_booking": {"fr": "Voir la réservation", "en": "View the booking", "es": "Ver la reserva", "ru": "Открыть бронирование", "hi": "बुकिंग देखें", "uk": "Переглянути бронювання", "tr": "Rezervasyonu gör", "ur": "بکنگ دیکھیں", "bn": "বুকিং দেখুন"},
    "report.action": {"fr": "Signaler", "en": "Report", "es": "Denunciar", "ru": "Пожаловаться", "hi": "रिपोर्ट करें", "uk": "Поскаржитися", "tr": "Bildir", "ur": "رپورٹ کریں", "bn": "রিপোর্ট করুন"},
    "report.reason": {"fr": "Motif", "en": "Reason", "es": "Motivo", "ru": "Причина", "hi": "कारण", "uk": "Причина", "tr": "Neden", "ur": "وجہ", "bn": "কারণ"},
    "report.r_spam": {"fr": "Spam ou publicité", "en": "Spam or advertising", "es": "Spam o publicidad", "ru": "Спам или реклама", "hi": "स्पैम या विज्ञापन", "uk": "Спам або реклама", "tr": "Spam veya reklam", "ur": "اسپام یا اشتہار", "bn": "স্প্যাম বা বিজ্ঞাপন"},
    "report.r_scam": {"fr": "Arnaque ou fraude", "en": "Scam or fraud", "es": "Estafa o fraude", "ru": "Мошенничество", "hi": "धोखाधड़ी", "uk": "Шахрайство", "tr": "Dolandırıcılık", "ur": "دھوکہ دہی یا فراڈ", "bn": "প্রতারণা বা জালিয়াতি"},
    "report.r_harassment": {"fr": "Harcèlement ou insultes", "en": "Harassment or abuse", "es": "Acoso o insultos", "ru": "Оскорбления или домогательства", "hi": "उत्पीड़न या गाली", "uk": "Переслідування або образи", "tr": "Taciz veya hakaret", "ur": "ہراسانی یا گالی گلوچ", "bn": "হয়রানি বা গালিগালাজ"},
    "report.r_inappropriate": {"fr": "Contenu inapproprié", "en": "Inappropriate content", "es": "Contenido inapropiado", "ru": "Неприемлемый контент", "hi": "अनुचित सामग्री", "uk": "Неприйнятний вміст", "tr": "Uygunsuz içerik", "ur": "نامناسب مواد", "bn": "অনুপযুক্ত বিষয়বস্তু"},
    "report.r_fake": {"fr": "Faux profil ou usurpation", "en": "Fake profile or impersonation", "es": "Perfil falso o suplantación", "ru": "Поддельный профиль", "hi": "नकली प्रोफ़ाइल", "uk": "Фейковий профіль", "tr": "Sahte profil", "ur": "جعلی پروفائل", "bn": "ভুয়া প্রোফাইল"},
    "report.r_other": {"fr": "Autre", "en": "Other", "es": "Otro", "ru": "Другое", "hi": "अन्य", "uk": "Інше", "tr": "Diğer", "ur": "دیگر", "bn": "অন্যান্য"},
    "report.details_ph": {"fr": "Précisez si besoin (facultatif)", "en": "Add details if needed (optional)", "es": "Añada detalles si es necesario (opcional)", "ru": "Уточните при необходимости (необязательно)", "hi": "ज़रूरत हो तो विवरण दें (वैकल्पिक)", "uk": "Уточніть за потреби (необов'язково)", "tr": "Gerekirse ayrıntı ekleyin (isteğe bağlı)", "ur": "ضرورت ہو تو تفصیل لکھیں (اختیاری)", "bn": "প্রয়োজনে বিস্তারিত দিন (ঐচ্ছিক)"},
    "report.submit": {"fr": "Envoyer le signalement", "en": "Send report", "es": "Enviar la denuncia", "ru": "Отправить жалобу", "hi": "रिपोर्ट भेजें", "uk": "Надіслати скаргу", "tr": "Bildirimi gönder", "ur": "رپورٹ بھیجیں", "bn": "রিপোর্ট পাঠান"},
    "report.sent": {"fr": "Merci, votre signalement a été transmis à l'équipe, qui l'examinera.", "en": "Thank you, your report has been sent to the team for review.", "es": "Gracias, su denuncia se ha enviado al equipo, que la revisará.", "ru": "Спасибо, ваша жалоба передана команде на рассмотрение.", "hi": "धन्यवाद, आपकी रिपोर्ट टीम को समीक्षा के लिए भेज दी गई है।", "uk": "Дякуємо, вашу скаргу передано команді на розгляд.", "tr": "Teşekkürler, bildiriminiz incelenmek üzere ekibe iletildi.", "ur": "شکریہ، آپ کی رپورٹ جائزے کے لیے ٹیم کو بھیج دی گئی ہے۔", "bn": "ধন্যবাদ, আপনার রিপোর্ট পর্যালোচনার জন্য টিমকে পাঠানো হয়েছে।"},
    "report.already": {"fr": "Vous avez déjà signalé ceci récemment.", "en": "You already reported this recently.", "es": "Ya lo ha denunciado recientemente.", "ru": "Вы уже недавно жаловались на это.", "hi": "आपने हाल ही में इसकी रिपोर्ट की है।", "uk": "Ви вже нещодавно скаржилися на це.", "tr": "Bunu yakın zamanda zaten bildirdiniz.", "ur": "آپ حال ہی میں اس کی رپورٹ کر چکے ہیں۔", "bn": "আপনি সম্প্রতি এটি রিপোর্ট করেছেন।"},
    "report.login": {"fr": "Connectez-vous pour signaler.", "en": "Log in to report.", "es": "Inicie sesión para denunciar.", "ru": "Войдите, чтобы пожаловаться.", "hi": "रिपोर्ट करने के लिए लॉग इन करें।", "uk": "Увійдіть, щоб поскаржитися.", "tr": "Bildirmek için giriş yapın.", "ur": "رپورٹ کرنے کے لیے لاگ ان کریں۔", "bn": "রিপোর্ট করতে লগ ইন করুন।"},
    "block.action": {"fr": "Bloquer", "en": "Block", "es": "Bloquear", "ru": "Заблокировать", "hi": "ब्लॉक करें", "uk": "Заблокувати", "tr": "Engelle", "ur": "بلاک کریں", "bn": "ব্লক করুন"},
    "block.unblock": {"fr": "Débloquer", "en": "Unblock", "es": "Desbloquear", "ru": "Разблокировать", "hi": "अनब्लॉक करें", "uk": "Розблокувати", "tr": "Engeli kaldır", "ur": "ان بلاک کریں", "bn": "আনব্লক করুন"},
    "block.confirm": {"fr": "Bloquer cette personne ? Elle ne pourra plus vous écrire ni répondre à vos missions.", "en": "Block this person? They will no longer be able to message you or respond to your missions.", "es": "¿Bloquear a esta persona? Ya no podrá escribirle ni responder a sus misiones.", "ru": "Заблокировать этого пользователя? Он больше не сможет писать вам и откликаться на ваши задания.", "hi": "इस व्यक्ति को ब्लॉक करें? वह आपको संदेश नहीं भेज सकेगा और आपके मिशन पर जवाब नहीं दे सकेगा।", "uk": "Заблокувати цю людину? Вона більше не зможе вам писати чи відповідати на ваші завдання.", "tr": "Bu kişiyi engellemek istiyor musunuz? Artık size yazamaz ve görevlerinize yanıt veremez.", "ur": "اس شخص کو بلاک کریں؟ وہ آپ کو پیغام نہیں بھیج سکے گا اور آپ کے مشنز پر جواب نہیں دے سکے گا۔", "bn": "এই ব্যক্তিকে ব্লক করবেন? তিনি আর আপনাকে বার্তা পাঠাতে বা আপনার মিশনে সাড়া দিতে পারবেন না।"},
    "block.done": {"fr": "Personne bloquée. Vous pouvez la débloquer depuis vos paramètres.", "en": "Person blocked. You can unblock them from your settings.", "es": "Persona bloqueada. Puede desbloquearla desde sus ajustes.", "ru": "Пользователь заблокирован. Разблокировать можно в настройках.", "hi": "व्यक्ति ब्लॉक कर दिया गया। आप सेटिंग्स से अनब्लॉक कर सकते हैं।", "uk": "Людину заблоковано. Розблокувати можна в налаштуваннях.", "tr": "Kişi engellendi. Ayarlarınızdan engeli kaldırabilirsiniz.", "ur": "شخص بلاک کر دیا گیا۔ آپ سیٹنگز سے ان بلاک کر سکتے ہیں۔", "bn": "ব্যক্তিকে ব্লক করা হয়েছে। সেটিংস থেকে আনব্লক করতে পারেন।"},
    "block.undone": {"fr": "Personne débloquée.", "en": "Person unblocked.", "es": "Persona desbloqueada.", "ru": "Пользователь разблокирован.", "hi": "व्यक्ति अनब्लॉक कर दिया गया।", "uk": "Людину розблоковано.", "tr": "Kişinin engeli kaldırıldı.", "ur": "شخص ان بلاک کر دیا گیا۔", "bn": "ব্যক্তিকে আনব্লক করা হয়েছে।"},
    "block.you_blocked": {"fr": "Vous avez bloqué cette personne : elle ne peut plus vous écrire.", "en": "You blocked this person: they can no longer message you.", "es": "Ha bloqueado a esta persona: ya no puede escribirle.", "ru": "Вы заблокировали этого пользователя: он больше не может вам писать.", "hi": "आपने इस व्यक्ति को ब्लॉक किया है: वह अब आपको संदेश नहीं भेज सकता।", "uk": "Ви заблокували цю людину: вона більше не може вам писати.", "tr": "Bu kişiyi engellediniz: artık size yazamaz.", "ur": "آپ نے اس شخص کو بلاک کیا ہے: وہ اب آپ کو پیغام نہیں بھیج سکتا۔", "bn": "আপনি এই ব্যক্তিকে ব্লক করেছেন: তিনি আর আপনাকে বার্তা পাঠাতে পারবেন না।"},
    "block.closed": {"fr": "Cette conversation est fermée : vous ne pouvez plus y écrire.", "en": "This conversation is closed: you can no longer write here.", "es": "Esta conversación está cerrada: ya no puede escribir aquí.", "ru": "Эта переписка закрыта: писать здесь больше нельзя.", "hi": "यह बातचीत बंद है: आप अब यहाँ नहीं लिख सकते।", "uk": "Цю розмову закрито: писати тут більше не можна.", "tr": "Bu sohbet kapatıldı: artık buraya yazamazsınız.", "ur": "یہ گفتگو بند ہے: آپ اب یہاں نہیں لکھ سکتے۔", "bn": "এই কথোপকথন বন্ধ: আপনি আর এখানে লিখতে পারবেন না।"},
    "block.list_title": {"fr": "Personnes bloquées", "en": "Blocked people", "es": "Personas bloqueadas", "ru": "Заблокированные", "hi": "ब्लॉक किए गए लोग", "uk": "Заблоковані", "tr": "Engellenen kişiler", "ur": "بلاک کیے گئے لوگ", "bn": "ব্লক করা ব্যক্তি"},
    "block.list_empty": {"fr": "Vous n'avez bloqué personne.", "en": "You haven't blocked anyone.", "es": "No ha bloqueado a nadie.", "ru": "Вы никого не заблокировали.", "hi": "आपने किसी को ब्लॉक नहीं किया है।", "uk": "Ви нікого не заблокували.", "tr": "Kimseyi engellemediniz.", "ur": "آپ نے کسی کو بلاک نہیں کیا۔", "bn": "আপনি কাউকে ব্লক করেননি।"},
    "block.list_hint": {"fr": "Une personne bloquée ne peut plus vous écrire ni déposer de devis sur vos missions.", "en": "A blocked person can no longer message you or bid on your missions.", "es": "Una persona bloqueada ya no puede escribirle ni presentar presupuestos en sus misiones.", "ru": "Заблокированный пользователь не может писать вам и откликаться на ваши задания.", "hi": "ब्लॉक किया गया व्यक्ति आपको संदेश नहीं भेज सकता और आपके मिशन पर बोली नहीं लगा सकता।", "uk": "Заблокована людина не може вам писати чи подавати пропозиції на ваші завдання.", "tr": "Engellenen kişi size yazamaz ve görevlerinize teklif veremez.", "ur": "بلاک شدہ شخص آپ کو پیغام نہیں بھیج سکتا اور آپ کے مشنز پر کوٹیشن نہیں دے سکتا۔", "bn": "ব্লক করা ব্যক্তি আপনাকে বার্তা পাঠাতে বা আপনার মিশনে দর দিতে পারবেন না।"},
    "block.bid_refused": {"fr": "Vous ne pouvez pas répondre à cette mission.", "en": "You cannot respond to this mission.", "es": "No puede responder a esta misión.", "ru": "Вы не можете откликнуться на это задание.", "hi": "आप इस मिशन पर जवाब नहीं दे सकते।", "uk": "Ви не можете відповісти на це завдання.", "tr": "Bu göreve yanıt veremezsiniz.", "ur": "آپ اس مشن پر جواب نہیں دے سکتے۔", "bn": "আপনি এই মিশনে সাড়া দিতে পারবেন না।"},
    "messages.moderation": {"fr": "Les conversations sont filtrées automatiquement et examinées par l'équipe en cas de signalement.", "en": "Conversations are filtered automatically and reviewed by the team when reported.", "es": "Las conversaciones se filtran automáticamente y el equipo las revisa en caso de denuncia.", "ru": "Переписка фильтруется автоматически и проверяется командой при жалобе.", "hi": "बातचीत स्वचालित रूप से फ़िल्टर होती है और रिपोर्ट होने पर टीम उसकी समीक्षा करती है।", "uk": "Розмови фільтруються автоматично й перевіряються командою в разі скарги.", "tr": "Sohbetler otomatik olarak filtrelenir ve bildirim halinde ekip tarafından incelenir.", "ur": "گفتگو خودکار طور پر فلٹر ہوتی ہے اور رپورٹ ہونے پر ٹیم اس کا جائزہ لیتی ہے۔", "bn": "কথোপকথন স্বয়ংক্রিয়ভাবে ফিল্টার হয় এবং রিপোর্ট হলে টিম পর্যালোচনা করে।"},
    "messages.you": {"fr": "Vous", "en": "You", "es": "Usted", "ru": "Вы", "hi": "आप", "uk": "Ви", "tr": "Siz", "ur": "آپ", "bn": "আপনি"},
    "messages.role_client": {"fr": "client", "en": "client", "es": "cliente", "ru": "клиент", "hi": "ग्राहक", "uk": "клієнт", "tr": "müşteri", "ur": "کلائنٹ", "bn": "গ্রাহক"},
    "messages.role_pilot": {"fr": "pilote", "en": "pilot", "es": "piloto", "ru": "пилот", "hi": "पायलट", "uk": "пілот", "tr": "pilot", "ur": "پائلٹ", "bn": "পাইলট"},
    "nav.publish":      {"fr": "Publier une mission","en": "Publish a mission", "es": "Publicar una misión", "ru": "Опубликовать задание", "hi": "मिशन प्रकाशित करें", "uk": "Опублікувати місію", "tr": "Görev yayınla", "ur": "مشن شائع کریں", "bn": "মিশন প্রকাশ করুন"},
    "nav.dashboard":    {"fr": "Espace",             "en": "Dashboard","es": "Panel",        "ru": "Кабинет",              "hi": "डैशबोर्ड", "uk": "Кабінет", "tr": "Panel", "ur": "ڈیش بورڈ", "bn": "ড্যাশবোর্ড"},
    "nav.account":      {"fr": "Mon compte",         "en": "My account","es": "Mi cuenta",   "ru": "Мой аккаунт",          "hi": "मेरा खाता", "uk": "Мій акаунт", "tr": "Hesabım", "ur": "میرا اکاؤنٹ", "bn": "আমার অ্যাকাউন্ট"},
    "nav.logout":       {"fr": "Quitter",            "en": "Sign out", "es": "Salir",        "ru": "Выйти",                "hi": "साइन आउट", "uk": "Вийти", "tr": "Çıkış", "ur": "سائن آؤٹ", "bn": "সাইন আউট"},
    "nav.login":        {"fr": "Connexion",          "en": "Sign in",  "es": "Iniciar sesión","ru": "Войти",               "hi": "साइन इन", "uk": "Увійти", "tr": "Giriş", "ur": "سائن اِن", "bn": "সাইন ইন"},
    "nav.register":     {"fr": "Rejoindre",          "en": "Join",     "es": "Unirse",       "ru": "Присоединиться",       "hi": "शामिल हों", "uk": "Приєднатися", "tr": "Katıl", "ur": "شامل ہوں", "bn": "যোগ দিন"},
    "nav.brand_sub":    {"fr": "Réseau pilote · FR", "en": "Pilot network · EN", "es": "Red de pilotos · ES", "ru": "Сеть пилотов · RU", "hi": "पायलट नेटवर्क · HI", "uk": "Мережа пілотів · UK", "tr": "Pilot ağı · TR", "ur": "پائلٹ نیٹ ورک · UR", "bn": "পাইলট নেটওয়ার্ক · BN"},
    "nav.theme_dark":   {"fr": "Nuit",               "en": "Night",    "es": "Noche",        "ru": "Ночь",                 "hi": "रात", "uk": "Ніч", "tr": "Gece", "ur": "رات", "bn": "রাত"},
    "nav.theme_light":  {"fr": "Aube",               "en": "Dawn",     "es": "Amanecer",     "ru": "Рассвет",              "hi": "भोर", "uk": "Світанок", "tr": "Şafak", "ur": "سحر", "bn": "ভোর"},
    "nav.zone":         {"fr": "Ma zone",            "en": "My zone",  "es": "Mi zona",      "ru": "Моя зона",             "hi": "मेरा क्षेत्र", "uk": "Моя зона", "tr": "Bölgem", "ur": "میرا علاقہ", "bn": "আমার এলাকা"},
    "nav.skip":         {"fr": "Aller au contenu",   "en": "Skip to content", "es": "Ir al contenido", "ru": "Перейти к содержимому", "hi": "सामग्री पर जाएँ", "uk": "Перейти до вмісту", "tr": "İçeriğe geç", "ur": "مواد پر جائیں", "bn": "মূল বিষয়বস্তুতে যান"},
    "nav.lang_label":   {"fr": "Choisir la langue",  "en": "Choose language", "es": "Elegir idioma", "ru": "Выбрать язык", "hi": "भाषा चुनें", "uk": "Вибрати мову", "tr": "Dil seçin", "ur": "زبان منتخب کریں", "bn": "ভাষা বেছে নিন"},

    # ---- Bandeau « activez vos paiements » (base.html, pilotes sans Stripe)
    "nav.payouts_country":  {"fr": "Paiements AubePilot désactivés dans votre pays : nous ne pouvons verser l'argent des missions qu'aux pilotes du Canada, des États-Unis, du Royaume-Uni, de l'Europe et de la Suisse. Votre fiche reste visible, mais aucun client ne peut vous payer par AubePilot.",
                             "en": "AubePilot payments are turned off in your country: we can only pay mission earnings to pilots in Canada, the United States, the United Kingdom, Europe and Switzerland. Your profile stays visible, but no client can pay you through AubePilot.",
                             "es": "Pagos de AubePilot desactivados en su país: solo podemos pagar las misiones a pilotos de Canadá, Estados Unidos, Reino Unido, Europa y Suiza. Su ficha sigue visible, pero ningún cliente puede pagarle a través de AubePilot.",
                             "ru": "Платежи AubePilot отключены в вашей стране: мы можем выплачивать вознаграждение за задания только пилотам из Канады, США, Великобритании, Европы и Швейцарии. Ваш профиль остаётся видимым, но клиенты не могут заплатить вам через AubePilot.",
                             "hi": "आपके देश में AubePilot भुगतान बंद हैं: हम मिशन की कमाई केवल कनाडा, अमेरिका, यूनाइटेड किंगडम, यूरोप और स्विट्ज़रलैंड के पायलटों को दे सकते हैं। आपकी प्रोफ़ाइल दिखती रहेगी, लेकिन कोई भी ग्राहक AubePilot के ज़रिए आपको भुगतान नहीं कर सकता।",
                             "uk": "Платежі AubePilot вимкнено у вашій країні: ми можемо виплачувати винагороду за завдання лише пілотам із Канади, США, Великої Британії, Європи та Швейцарії. Ваш профіль залишається видимим, але клієнти не можуть заплатити вам через AubePilot.",
                             "tr": "Ülkenizde AubePilot ödemeleri kapalı: görev ücretlerini yalnızca Kanada, ABD, Birleşik Krallık, Avrupa ve İsviçre'deki pilotlara ödeyebiliyoruz. Profiliniz görünür kalır, ancak hiçbir müşteri size AubePilot üzerinden ödeme yapamaz.",
                             "ur": "آپ کے ملک میں AubePilot ادائیگیاں بند ہیں: ہم مشن کی کمائی صرف کینیڈا، امریکہ، برطانیہ، یورپ اور سوئٹزرلینڈ کے پائلٹوں کو ادا کر سکتے ہیں۔ آپ کا پروفائل نظر آتا رہے گا، لیکن کوئی گاہک AubePilot کے ذریعے آپ کو ادائیگی نہیں کر سکتا۔",
                             "bn": "আপনার দেশে AubePilot পেমেন্ট বন্ধ: আমরা মিশনের আয় কেবল কানাডা, যুক্তরাষ্ট্র, যুক্তরাজ্য, ইউরোপ ও সুইজারল্যান্ডের পাইলটদের দিতে পারি। আপনার প্রোফাইল দৃশ্যমান থাকবে, তবে কোনো গ্রাহক AubePilot-এর মাধ্যমে আপনাকে অর্থ দিতে পারবেন না।"},
    "nav.payouts_activate": {"fr": "Activez vos paiements", "en": "Activate your payments", "es": "Active sus pagos", "ru": "Активируйте выплаты", "hi": "अपने भुगतान सक्रिय करें", "uk": "Активуйте виплати", "tr": "Ödemelerinizi etkinleştirin", "ur": "اپنی ادائیگیاں فعال کریں", "bn": "আপনার পেমেন্ট চালু করুন"},
    "nav.payouts_activate_p": {"fr": "pour être payé dès qu'un client valide une mission.",
                             "en": "to get paid as soon as a client confirms a job.",
                             "es": "para cobrar en cuanto un cliente valide una misión.",
                             "ru": "и получайте деньги, как только клиент подтвердит задание.",
                             "hi": "ताकि ग्राहक द्वारा मिशन की पुष्टि होते ही आपको भुगतान मिले।",
                             "uk": "й отримуйте оплату, щойно клієнт підтвердить місію.",
                             "tr": "ve bir müşteri görevi onayladığı anda ödemenizi alın.",
                             "ur": "تاکہ کلائنٹ کے مشن کی تصدیق کرتے ہی آپ کو ادائیگی مل جائے۔",
                             "bn": "যাতে ক্লায়েন্ট মিশন নিশ্চিত করার সঙ্গে সঙ্গেই আপনি অর্থ পান।"},
    "nav.payouts_cta":      {"fr": "Configurer Stripe →", "en": "Set up Stripe →", "es": "Configurar Stripe →", "ru": "Настроить Stripe →", "hi": "Stripe सेट करें →", "uk": "Налаштувати Stripe →", "tr": "Stripe'ı ayarla →", "ur": "Stripe ترتیب دیں →", "bn": "Stripe সেট আপ করুন →"},

    # ---- Footer
    "footer.tagline":     {"fr": "Une marque de L'Aube Étoilée · Auth partagée @aubemail.com",
                           "en": "A brand of L'Aube Étoilée · Shared @aubemail.com auth",
                           "es": "Una marca de L'Aube Étoilée · Autenticación compartida @aubemail.com",
                           "ru": "Бренд L'Aube Étoilée · Общий вход @aubemail.com",
                           "hi": "L'Aube Étoilée का एक ब्रांड · साझा @aubemail.com प्रमाणीकरण",
                           "uk": "Бренд L'Aube Étoilée · Спільний вхід @aubemail.com",
                           "tr": "L'Aube Étoilée markası · Ortak @aubemail.com kimlik doğrulaması",
                           "ur": "L'Aube Étoilée کا ایک برانڈ · مشترکہ @aubemail.com لاگ اِن",
                           "bn": "L'Aube Étoilée-এর একটি ব্র্যান্ড · যৌথ @aubemail.com লগইন"},
    "footer.cities":      {"fr": "Édité depuis Montréal",
                           "en": "Crafted in Montréal",
                           "es": "Creado desde Montréal",
                           "ru": "Создано в Монреале",
                           "hi": "मॉन्ट्रियल में निर्मित",
                           "uk": "Створено в Монреалі",
                           "tr": "Montréal'de hazırlandı",
                           "ur": "مونٹریال میں تیار کیا گیا",
                           "bn": "মন্ট্রিয়লে তৈরি"},

    # ---- Landing
    "home.lead_short":  {"fr": "Voir les pilotes de drone →", "en": "See drone pilots →", "es": "Ver los pilotos de drones →", "ru": "Смотреть пилотов дронов →", "hi": "ड्रोन पायलट देखें →", "uk": "Переглянути пілотів дронів →", "tr": "Drone pilotlarını gör →", "ur": "ڈرون پائلٹ دیکھیں ←", "bn": "ড্রোন পাইলট দেখুন →"},
    "home.eyebrow":     {"fr": "Le réseau mondial des pilotes de drone, depuis 2026", "en": "The worldwide drone pilot network, since 2026", "es": "La red mundial de pilotos de drones, desde 2026", "ru": "Всемирная сеть пилотов дронов, с 2026 года", "hi": "ड्रोन पायलटों का वैश्विक नेटवर्क, 2026 से", "uk": "Всесвітня мережа пілотів дронів, з 2026 року", "tr": "Dünya çapında drone pilotu ağı, 2026'dan beri", "ur": "ڈرون پائلٹس کا عالمی نیٹ ورک، 2026 سے", "bn": "ড্রোন পাইলটদের বিশ্বব্যাপী নেটওয়ার্ক, 2026 সাল থেকে"},
    "home.h1_a":        {"fr": "Le ciel n'a pas de frontière.",
                         "en": "The sky knows no border.",
                         "es": "El cielo no tiene fronteras.",
                         "ru": "У неба нет границ.",
                         "hi": "आसमान की कोई सीमा नहीं होती।",
                         "uk": "Небо не має кордонів.",
                         "tr": "Gökyüzünün sınırı yoktur.",
                         "ur": "آسمان کی کوئی سرحد نہیں۔",
                         "bn": "আকাশের কোনো সীমান্ত নেই।"},
    "home.h1_b": {"fr": "Découvrez les", "en": "Discover", "es": "Descubra a los", "ru": "Откройте для себя", "hi": "खोजें", "uk": "Відкрийте для себе", "tr": "Keşfedin:", "ur": "دریافت کریں", "bn": "আবিষ্কার করুন"},
    "home.h1_b_em": {"fr": "pilotes de drone.", "en": "drone pilots.", "es": "pilotos de dron.", "ru": "пилотов дронов.", "hi": "ड्रोन पायलट।", "uk": "пілотів дронів.", "tr": "drone pilotları.", "ur": "ڈرون پائلٹ۔", "bn": "ড্রোন পাইলটদের।"},
    "home.lead":        {"fr": "AubePilot connecte des pilotes certifiés (DGAC, EASA, Transport Canada, FAA, ASECNA, CAA UK, Rosaviatsia, CAAC, JCAB, CASA et les autres) avec les commanditaires qui en ont besoin. Tournage de mariage, cartographie RTK d'un chantier minier, inspection thermique d'une éolienne. Sans intermédiaire, partout dans le monde.",
                         "en": "AubePilot connects certified drone pilots (DGAC, EASA, Transport Canada, FAA, CAA UK, Rosaviatsia, CAAC, JCAB, CASA, ASECNA and others) with the people who need them. Wedding shoots, RTK mapping of a mining site, thermal inspection of a wind turbine. No middlemen, anywhere in the world.",
                         "es": "AubePilot conecta a pilotos de drones certificados (DGAC, EASA, Transport Canada, FAA, CAA UK, Rosaviatsia, CAAC, JCAB, CASA, ASECNA y otros) con quienes los necesitan. Grabaciones de bodas, cartografía RTK de una mina, inspección térmica de un aerogenerador. Sin intermediarios, en todo el mundo.",
                         "ru": "AubePilot связывает сертифицированных пилотов дронов (DGAC, EASA, Transport Canada, FAA, CAA UK, Росавиация, CAAC, JCAB, CASA, ASECNA и другие) с теми, кому они нужны. Свадебная съёмка, RTK-картография горного объекта, тепловизионная инспекция ветрогенератора. Без посредников, по всему миру.",
                         "hi": "AubePilot प्रमाणित ड्रोन पायलटों (DGAC, EASA, Transport Canada, FAA, CAA UK, Rosaviatsia, CAAC, JCAB, CASA, ASECNA और अन्य) को उन लोगों से जोड़ता है जिन्हें उनकी ज़रूरत है। शादी की शूटिंग, खनन स्थल की RTK मैपिंग, पवन टरबाइन का थर्मल निरीक्षण। बिना बिचौलिए के, दुनिया भर में।",
                         "uk": "AubePilot з'єднує сертифікованих пілотів дронів (DGAC, EASA, Transport Canada, FAA, CAA UK, Росавіація, CAAC, JCAB, CASA, ASECNA та інші) з тими, кому вони потрібні. Весільна зйомка, RTK-картографування гірничого об'єкта, тепловізійна інспекція вітрогенератора. Без посередників, у будь-якій точці світу.",
                         "tr": "AubePilot, sertifikalı drone pilotlarını (DGAC, EASA, Transport Canada, FAA, CAA UK, Rosaviatsia, CAAC, JCAB, CASA, ASECNA ve diğerleri) onlara ihtiyaç duyanlarla buluşturur. Düğün çekimi, bir maden sahasının RTK haritalaması, bir rüzgâr türbininin termal muayenesi. Aracısız, dünyanın her yerinde.",
                         "ur": "AubePilot سند یافتہ ڈرون پائلٹس (DGAC، EASA، Transport Canada، FAA، CAA UK، Rosaviatsia، CAAC، JCAB، CASA، ASECNA اور دیگر) کو اُن لوگوں سے جوڑتا ہے جنہیں اُن کی ضرورت ہے۔ شادی کی عکس بندی، کان کنی کے مقام کی RTK نقشہ سازی، ونڈ ٹربائن کا تھرمل معائنہ۔ بغیر کسی بچولیے کے، پوری دنیا میں۔",
                         "bn": "AubePilot সার্টিফায়েড ড্রোন পাইলটদের (DGAC, EASA, Transport Canada, FAA, CAA UK, Rosaviatsia, CAAC, JCAB, CASA, ASECNA ও অন্যান্য) যুক্ত করে তাঁদের সঙ্গে, যাঁদের তাঁদের প্রয়োজন। বিয়ের শুটিং, খনি এলাকার RTK ম্যাপিং, বায়ুকলের তাপীয় পরিদর্শন। কোনো মধ্যস্বত্বভোগী ছাড়াই, বিশ্বজুড়ে।"},
    "home.cta_publish": {"fr": "Publier une mission",   "en": "Publish a mission", "es": "Publicar una misión", "ru": "Опубликовать задание", "hi": "मिशन प्रकाशित करें", "uk": "Опублікувати місію", "tr": "Görev yayınla", "ur": "مشن شائع کریں", "bn": "মিশন প্রকাশ করুন"},
    "home.cta_pilot":   {"fr": "Inscrire mon brevet de pilote →",
                         "en": "Register my pilot license →",
                         "es": "Registrar mi licencia de piloto →",
                         "ru": "Зарегистрировать удостоверение пилота →",
                         "hi": "मेरा पायलट लाइसेंस पंजीकृत करें →",
                         "uk": "Зареєструвати моє посвідчення пілота →",
                         "tr": "Pilot lisansımı kaydet →",
                         "ur": "اپنا پائلٹ لائسنس درج کریں →",
                         "bn": "আমার পাইলট লাইসেন্স নিবন্ধন করুন →"},
    "home.search_title":  {"fr": "Trouver un pilote",   "en": "Find a pilot", "es": "Encontrar un piloto", "ru": "Найти пилота", "hi": "पायलट खोजें", "uk": "Знайти пілота", "tr": "Pilot bul", "ur": "پائلٹ تلاش کریں", "bn": "পাইলট খুঁজুন"},
    "search.missions_intro": {"fr": "Les besoins publiés par des clients qui cherchent un pilote. Indiquez où vous êtes : les plus proches s'affichent en premier.", "en": "Needs posted by clients looking for a pilot. Tell us where you are: the nearest show first.", "es": "Necesidades publicadas por clientes que buscan un piloto. Indique dónde está: las más cercanas aparecen primero.", "ru": "Заявки клиентов, которым нужен пилот. Укажите, где вы: ближайшие покажем первыми.", "hi": "पायलट खोज रहे ग्राहकों द्वारा प्रकाशित ज़रूरतें। बताएँ आप कहाँ हैं: सबसे नज़दीकी पहले दिखेंगी।", "uk": "Потреби, опубліковані клієнтами, які шукають пілота. Вкажіть, де ви: найближчі покажемо першими.", "tr": "Pilot arayan müşterilerin yayınladığı ihtiyaçlar. Nerede olduğunuzu söyleyin: en yakınlar önce gösterilir.", "ur": "پائلٹ ڈھونڈنے والے گاہکوں کی شائع کردہ ضروریات۔ بتائیں آپ کہاں ہیں: قریب ترین پہلے دکھائی جائیں گی۔", "bn": "পাইলট খুঁজছেন এমন গ্রাহকদের প্রকাশিত চাহিদা। আপনি কোথায় জানান: নিকটতমগুলো আগে দেখাবে।"},
    "search.pilots_intro": {"fr": "Tous les pilotes du réseau, avec leurs brevets, leur flotte et leurs avis. Indiquez où vous êtes : les plus proches s'affichent en premier.", "en": "Every pilot in the network, with licences, fleet and reviews. Tell us where you are: the nearest show first.", "es": "Todos los pilotos de la red, con sus licencias, su flota y sus reseñas. Indique dónde está: los más cercanos aparecen primero.", "ru": "Все пилоты сети с лицензиями, парком дронов и отзывами. Укажите, где вы: ближайшие покажем первыми.", "hi": "नेटवर्क के सभी पायलट, उनके लाइसेंस, बेड़े और समीक्षाओं के साथ। बताएँ आप कहाँ हैं: सबसे नज़दीकी पहले दिखेंगे।", "uk": "Усі пілоти мережі з ліцензіями, парком і відгуками. Вкажіть, де ви: найближчі покажемо першими.", "tr": "Ağdaki tüm pilotlar; lisansları, filoları ve yorumlarıyla. Nerede olduğunuzu söyleyin: en yakınlar önce gösterilir.", "ur": "نیٹ ورک کے تمام پائلٹس، ان کے لائسنس، بیڑے اور جائزوں کے ساتھ۔ بتائیں آپ کہاں ہیں: قریب ترین پہلے دکھائے جائیں گے۔", "bn": "নেটওয়ার্কের সব পাইলট, তাঁদের লাইসেন্স, বহর ও রিভিউসহ। আপনি কোথায় জানান: নিকটতমরা আগে দেখাবেন।"},
    "search.where": {"fr": "Où ?", "en": "Where?", "es": "¿Dónde?", "ru": "Где?", "hi": "कहाँ?", "uk": "Де?", "tr": "Nerede?", "ur": "کہاں؟", "bn": "কোথায়?"},
    "search.where_ph": {"fr": "Code postal, ville ou adresse", "en": "Postal code, city or address", "es": "Código postal, ciudad o dirección", "ru": "Индекс, город или адрес", "hi": "पिन कोड, शहर या पता", "uk": "Індекс, місто або адреса", "tr": "Posta kodu, şehir veya adres", "ur": "پوسٹل کوڈ، شہر یا پتہ", "bn": "পোস্টাল কোড, শহর বা ঠিকানা"},
    "search.max_distance": {"fr": "Distance max.", "en": "Max. distance", "es": "Distancia máx.", "ru": "Макс. расстояние", "hi": "अधिकतम दूरी", "uk": "Макс. відстань", "tr": "Azami mesafe", "ur": "زیادہ سے زیادہ فاصلہ", "bn": "সর্বোচ্চ দূরত্ব"},
    "search.mission_type": {"fr": "Type de mission", "en": "Type of mission", "es": "Tipo de misión", "ru": "Тип задания", "hi": "मिशन का प्रकार", "uk": "Тип завдання", "tr": "Görev türü", "ur": "مشن کی قسم", "bn": "মিশনের ধরন"},
    "search.pilot_specialty": {"fr": "Spécialité du pilote", "en": "Pilot specialty", "es": "Especialidad del piloto", "ru": "Специализация пилота", "hi": "पायलट की विशेषज्ञता", "uk": "Спеціалізація пілота", "tr": "Pilot uzmanlığı", "ur": "پائلٹ کی مہارت", "bn": "পাইলটের বিশেষত্ব"},
    "search.more_missions": {"fr": "Plus de filtres : pays, ville", "en": "More filters: country, city", "es": "Más filtros: país, ciudad", "ru": "Больше фильтров: страна, город", "hi": "और फ़िल्टर: देश, शहर", "uk": "Більше фільтрів: країна, місто", "tr": "Daha fazla filtre: ülke, şehir", "ur": "مزید فلٹر: ملک، شہر", "bn": "আরও ফিল্টার: দেশ, শহর"},
    "search.more_pilots": {"fr": "Plus de filtres : nom, pays, ville, drone, brevet, note", "en": "More filters: name, country, city, drone, licence, rating", "es": "Más filtros: nombre, país, ciudad, dron, licencia, nota", "ru": "Больше фильтров: имя, страна, город, дрон, лицензия, рейтинг", "hi": "और फ़िल्टर: नाम, देश, शहर, ड्रोन, लाइसेंस, रेटिंग", "uk": "Більше фільтрів: ім'я, країна, місто, дрон, ліцензія, рейтинг", "tr": "Daha fazla filtre: ad, ülke, şehir, drone, lisans, puan", "ur": "مزید فلٹر: نام، ملک، شہر، ڈرون، لائسنس، ریٹنگ", "bn": "আরও ফিল্টার: নাম, দেশ, শহর, ড্রোন, লাইসেন্স, রেটিং"},
    "search.btn": {"fr": "Chercher", "en": "Search", "es": "Buscar", "ru": "Найти", "hi": "खोजें", "uk": "Шукати", "tr": "Ara", "ur": "تلاش کریں", "bn": "খুঁজুন"},
    "search.more": {"fr": "Plus de filtres", "en": "More filters", "es": "Más filtros", "ru": "Больше фильтров", "hi": "और फ़िल्टर", "uk": "Більше фільтрів", "tr": "Daha fazla filtre", "ur": "مزید فلٹر", "bn": "আরও ফিল্টার"},
    "search.reset": {"fr": "Tout effacer", "en": "Clear all", "es": "Borrar todo", "ru": "Сбросить всё", "hi": "सब साफ़ करें", "uk": "Скинути все", "tr": "Tümünü temizle", "ur": "سب صاف کریں", "bn": "সব মুছুন"},
    "search.radius": {"fr": "Rayon", "en": "Radius", "es": "Radio", "ru": "Радиус", "hi": "दायरा", "uk": "Радіус", "tr": "Yarıçap", "ur": "دائرہ", "bn": "ব্যাসার্ধ"},
    "search.near_only": {"fr": "Cacher ce qui est plus loin que la distance max.", "en": "Hide anything farther than the max. distance", "es": "Ocultar lo que esté más lejos que la distancia máx.", "ru": "Скрыть всё дальше макс. расстояния", "hi": "अधिकतम दूरी से आगे की चीज़ें छिपाएँ", "uk": "Приховати все далі за макс. відстань", "tr": "Azami mesafeden uzak olanları gizle", "ur": "زیادہ سے زیادہ فاصلے سے آگے کی چیزیں چھپائیں", "bn": "সর্বোচ্চ দূরত্বের বাইরের সব লুকান"},
    "search.urgent_only": {"fr": "Seulement les missions marquées urgentes", "en": "Only missions flagged urgent", "es": "Solo las misiones marcadas urgentes", "ru": "Только задания с пометкой «срочно»", "hi": "केवल अत्यावश्यक चिह्नित मिशन", "uk": "Лише завдання з позначкою «терміново»", "tr": "Yalnızca acil işaretli görevler", "ur": "صرف فوری نشان زدہ مشن", "bn": "শুধু জরুরি চিহ্নিত মিশন"},
    "search.missions_none": {"fr": "Aucune mission ouverte pour l'instant.", "en": "No open mission right now.", "es": "Ninguna misión abierta por ahora.", "ru": "Открытых заданий пока нет.", "hi": "फ़िलहाल कोई खुला मिशन नहीं।", "uk": "Наразі немає відкритих завдань.", "tr": "Şu anda açık görev yok.", "ur": "فی الحال کوئی کھلا مشن نہیں۔", "bn": "এই মুহূর্তে কোনো খোলা মিশন নেই।"},
    "search.missions_one": {"fr": "Une mission attend un pilote", "en": "One mission is waiting for a pilot", "es": "Una misión espera un piloto", "ru": "Одно задание ждёт пилота", "hi": "एक मिशन पायलट की प्रतीक्षा में है", "uk": "Одне завдання чекає на пілота", "tr": "Bir görev pilot bekliyor", "ur": "ایک مشن پائلٹ کا منتظر ہے", "bn": "একটি মিশন পাইলটের অপেক্ষায়"},
    "search.missions_many": {"fr": "{n} missions attendent un pilote", "en": "{n} missions are waiting for a pilot", "es": "{n} misiones esperan un piloto", "ru": "Заданий, ожидающих пилота: {n}", "hi": "{n} मिशन पायलट की प्रतीक्षा में हैं", "uk": "{n} завдань чекають на пілота", "tr": "{n} görev pilot bekliyor", "ur": "{n} مشن پائلٹ کے منتظر ہیں", "bn": "{n}টি মিশন পাইলটের অপেক্ষায়"},
    "search.pilots_none": {"fr": "Aucun pilote ne correspond.", "en": "No pilot matches.", "es": "Ningún piloto coincide.", "ru": "Ни один пилот не подходит.", "hi": "कोई पायलट मेल नहीं खाता।", "uk": "Жоден пілот не відповідає.", "tr": "Eşleşen pilot yok.", "ur": "کوئی پائلٹ مطابقت نہیں رکھتا۔", "bn": "কোনো পাইলট মেলেনি।"},
    "search.pilots_one": {"fr": "Un pilote correspond", "en": "One pilot matches", "es": "Un piloto coincide", "ru": "Подходит один пилот", "hi": "एक पायलट मेल खाता है", "uk": "Відповідає один пілот", "tr": "Bir pilot eşleşiyor", "ur": "ایک پائلٹ مطابقت رکھتا ہے", "bn": "একজন পাইলট মিলেছে"},
    "search.pilots_many": {"fr": "{n} pilotes correspondent", "en": "{n} pilots match", "es": "{n} pilotos coinciden", "ru": "Подходящих пилотов: {n}", "hi": "{n} पायलट मेल खाते हैं", "uk": "Відповідають {n} пілотів", "tr": "{n} pilot eşleşiyor", "ur": "{n} پائلٹ مطابقت رکھتے ہیں", "bn": "{n} জন পাইলট মিলেছে"},
    "search.nearest_around": {"fr": "du plus proche de {place}", "en": "nearest first around {place}", "es": "del más cercano a {place}", "ru": "сначала ближайшие к {place}", "hi": "{place} के सबसे नज़दीक से", "uk": "від найближчого до {place}", "tr": "{place} yakınından başlayarak", "ur": "{place} کے قریب ترین سے", "bn": "{place}-এর নিকটতম থেকে"},
    "home.search_country":{"fr": "Pays",                "en": "Country",  "es": "País",         "ru": "Страна",       "hi": "देश", "uk": "Країна", "tr": "Ülke", "ur": "ملک", "bn": "দেশ"},
    "home.search_country_any": {"fr": "Toutes destinations", "en": "All destinations", "es": "Todos los destinos", "ru": "Все направления", "hi": "सभी गंतव्य", "uk": "Усі напрямки", "tr": "Tüm destinasyonlar", "ur": "تمام مقامات", "bn": "সব গন্তব্য"},
    "home.search_near":   {"fr": "Code postal, adresse ou ville",
                           "en": "Postal code, address or city",
                           "es": "Código postal, dirección o ciudad",
                           "ru": "Почтовый индекс, адрес или город",
                           "hi": "पिन कोड, पता या शहर",
                           "uk": "Поштовий індекс, адреса або місто",
                           "tr": "Posta kodu, adres veya şehir",
                           "ur": "پوسٹل کوڈ، پتہ یا شہر",
                           "bn": "পোস্টাল কোড, ঠিকানা বা শহর"},
    "home.search_near_ph":{"fr": "H2X 1Y4 · 75011 · G5Y · Montréal",
                           "en": "90210 · H2X 1Y4 · SW1A 1AA · Austin",
                           "es": "90210 · 28013 · H2X 1Y4 · Miami",
                           "ru": "H2X 1Y4 · 75011 · SW1A 1AA · Toronto",
                           "hi": "H2X 1Y4 · 75011 · SW1A 1AA · Toronto",
                           "uk": "H2X 1Y4 · 75011 · SW1A 1AA · Toronto",
                           "tr": "H2X 1Y4 · 75011 · SW1A 1AA · Toronto",
                           "ur": "H2X 1Y4 · 75011 · SW1A 1AA · Toronto",
                           "bn": "H2X 1Y4 · 75011 · SW1A 1AA · Toronto"},
    "home.search_city":   {"fr": "Ville ou repère",     "en": "City or landmark", "es": "Ciudad o punto de referencia", "ru": "Город или ориентир", "hi": "शहर या स्थल", "uk": "Місто або орієнтир", "tr": "Şehir veya simge yapı", "ur": "شہر یا نشانی", "bn": "শহর বা ল্যান্ডমার্ক"},
    "home.search_city_ph":{"fr": "Montréal · Lyon · Québec",
                           "en": "Austin · Toronto · London",
                           "es": "Miami · Madrid · Bogotá",
                           "ru": "Montréal · Lyon · Québec",
                           "hi": "Montréal · Lyon · Québec",
                           "uk": "Montréal · Lyon · Québec",
                           "tr": "Montréal · Lyon · Québec",
                           "ur": "Montréal · Lyon · Québec",
                           "bn": "Montréal · Lyon · Québec"},
    "home.search_type":   {"fr": "Spécialité",           "en": "Specialty", "es": "Especialidad", "ru": "Специализация", "hi": "विशेषज्ञता", "uk": "Спеціалізація", "tr": "Uzmanlık", "ur": "مہارت", "bn": "বিশেষত্ব"},
    "home.search_type_any":{"fr": "Toutes spécialités",  "en": "All specialties", "es": "Todas las especialidades", "ru": "Все специализации", "hi": "सभी विशेषज्ञताएँ", "uk": "Усі спеціалізації", "tr": "Tüm uzmanlıklar", "ur": "تمام مہارتیں", "bn": "সব বিশেষত্ব"},
    "home.search_btn":    {"fr": "Lancer la recherche",  "en": "Search",   "es": "Buscar",       "ru": "Искать",       "hi": "खोजें", "uk": "Шукати", "tr": "Ara", "ur": "تلاش", "bn": "খুঁজুন"},

    "home.notam.pilots":   {"fr": "Pilotes en piste",     "en": "Pilots on tarmac", "es": "Pilotos en pista", "ru": "Пилоты на старте", "hi": "रनवे पर पायलट", "uk": "Пілоти на старті", "tr": "Pistteki pilotlar", "ur": "رن وے پر پائلٹ", "bn": "রানওয়েতে পাইলট"},
    "home.notam.missions": {"fr": "Missions ouvertes",    "en": "Open missions", "es": "Misiones abiertas", "ru": "Открытые задания", "hi": "खुले मिशन", "uk": "Відкриті місії", "tr": "Açık görevler", "ur": "کھلے مشن", "bn": "খোলা মিশন"},
    "home.notam.countries":{"fr": "Pays couverts",         "en": "Countries served", "es": "Países cubiertos", "ru": "Охваченные страны", "hi": "कवर किए गए देश", "uk": "Охоплені країни", "tr": "Hizmet verilen ülkeler", "ur": "زیرِ خدمت ممالک", "bn": "সেবা পাওয়া দেশ"},
    "home.notam.completed":{"fr": "Vols livrés",           "en": "Flights delivered", "es": "Vuelos entregados", "ru": "Выполненные полёты", "hi": "पूर्ण की गई उड़ानें", "uk": "Виконані польоти", "tr": "Tamamlanan uçuşlar", "ur": "مکمل شدہ پروازیں", "bn": "সম্পন্ন ফ্লাইট"},

    "home.nearby.title":   {"fr": "Trouvez ce qui vole près de vous.",
                             "en": "Find what's flying near you.",
                             "es": "Encuentre lo que vuela cerca de usted.",
                             "ru": "Найдите тех, кто летает рядом с вами.",
                             "hi": "अपने आस-पास उड़ान भरने वालों को खोजें।",
                             "uk": "Знайдіть тих, хто літає поруч із вами.",
                             "tr": "Yakınınızda uçanları keşfedin.",
                             "ur": "دیکھیں آپ کے قریب کیا اُڑ رہا ہے۔",
                             "bn": "আপনার কাছাকাছি কী উড়ছে দেখুন।"},
    "home.nearby.lead":    {"fr": "Avec votre permission, on identifie les pilotes et les missions dans un rayon de 100 km. Aucune donnée stockée côté plateforme, tout reste dans votre navigateur.",
                             "en": "With your permission, we identify pilots and missions within a 100 km radius. Nothing stored server-side, everything stays in your browser.",
                             "es": "Con su permiso, identificamos pilotos y misiones en un radio de 100 km. No se almacena ningún dato en el servidor, todo permanece en su navegador.",
                             "ru": "С вашего разрешения мы находим пилотов и задания в радиусе 100 км. Никакие данные не хранятся на сервере — всё остаётся в вашем браузере.",
                             "hi": "आपकी अनुमति से, हम 100 किमी के दायरे में पायलट और मिशन खोजते हैं। सर्वर पर कोई डेटा संग्रहीत नहीं होता, सब कुछ आपके ब्राउज़र में रहता है।",
                             "uk": "З вашого дозволу ми знаходимо пілотів і місії в радіусі 100 км. Жодні дані не зберігаються на сервері — усе залишається у вашому браузері.",
                             "tr": "İzin verirseniz 100 km yarıçapındaki pilotları ve görevleri buluruz. Sunucuda hiçbir veri saklanmaz, her şey tarayıcınızda kalır.",
                             "ur": "آپ کی اجازت سے ہم 100 کلومیٹر کے دائرے میں پائلٹ اور مشن ڈھونڈتے ہیں۔ سرور پر کچھ محفوظ نہیں ہوتا، سب کچھ آپ کے براؤزر میں رہتا ہے۔",
                             "bn": "আপনার অনুমতি নিয়ে আমরা 100 কিমি ব্যাসার্ধের মধ্যে পাইলট ও মিশন খুঁজে দিই। সার্ভারে কিছুই জমা থাকে না, সবকিছু আপনার ব্রাউজারেই থাকে।"},
    "home.nearby.cta":     {"fr": "⌖ Activer ma zone",      "en": "⌖ Enable my zone", "es": "⌖ Activar mi zona", "ru": "⌖ Включить мою зону", "hi": "⌖ मेरा क्षेत्र सक्रिय करें", "uk": "⌖ Увімкнути мою зону", "tr": "⌖ Bölgemi etkinleştir", "ur": "⌖ میرا علاقہ فعال کریں", "bn": "⌖ আমার এলাকা চালু করুন"},
    "home.nearby.alt":     {"fr": "Voir tous les pilotes", "en": "Browse all pilots", "es": "Ver todos los pilotos", "ru": "Смотреть всех пилотов", "hi": "सभी पायलट देखें", "uk": "Переглянути всіх пілотів", "tr": "Tüm pilotlara göz at", "ur": "تمام پائلٹ دیکھیں", "bn": "সব পাইলট দেখুন"},

    "home.steps.eyebrow":  {"fr": "Comment on opère",       "en": "How it flies", "es": "Cómo operamos", "ru": "Как это работает", "hi": "यह कैसे काम करता है", "uk": "Як це працює", "tr": "Nasıl işliyor", "ur": "یہ کیسے اُڑتا ہے", "bn": "এটি কীভাবে ওড়ে"},
    "home.steps.h":        {"fr": "Un canevas, quatre escales.",
                             "en": "One process, four steps.",
                             "es": "Un proceso, cuatro escalas.",
                             "ru": "Один процесс, четыре шага.",
                             "hi": "एक प्रक्रिया, चार पड़ाव।",
                             "uk": "Один процес, чотири етапи.",
                             "tr": "Tek süreç, dört durak.",
                             "ur": "ایک عمل، چار مرحلے۔",
                             "bn": "একটি প্রক্রিয়া, চারটি ধাপ।"},
    "home.steps.lead":     {"fr": "De la dépose d'une mission à la livraison du média, le parcours est cousu pour que vous gardiez la main, qu'on soit client pressé ou pilote en escale.",
                             "en": "From posting a mission to delivering the footage, the journey is built so you stay in control, whether you're a client in a hurry or a pilot between flights.",
                             "es": "Desde la publicación de una misión hasta la entrega del material, el recorrido está diseñado para que usted mantenga el control, ya sea un cliente con prisa o un piloto entre vuelos.",
                             "ru": "От публикации задания до сдачи материала весь путь выстроен так, чтобы вы сохраняли контроль — будь вы спешащий клиент или пилот между полётами.",
                             "hi": "मिशन पोस्ट करने से लेकर सामग्री की डिलीवरी तक, पूरी यात्रा इस तरह बनाई गई है कि नियंत्रण आपके हाथ में रहे, चाहे आप जल्दी में ग्राहक हों या दो उड़ानों के बीच पायलट।",
                             "uk": "Від публікації місії до передавання матеріалу весь шлях побудований так, щоб контроль лишався за вами — байдуже, чи ви клієнт, який поспішає, чи пілот між двома польотами.",
                             "tr": "Görevi yayınlamaktan görüntüleri teslim etmeye kadar süreç, ister acelesi olan bir müşteri ister iki uçuş arasındaki bir pilot olun, kontrolün sizde kalması için kurgulandı.",
                             "ur": "مشن شائع کرنے سے لے کر فوٹیج کی ترسیل تک، یہ سفر اِس طرح بنایا گیا ہے کہ اختیار آپ کے ہاتھ میں رہے، چاہے آپ جلدی میں کلائنٹ ہوں یا دو پروازوں کے درمیان پائلٹ۔",
                             "bn": "মিশন প্রকাশ থেকে ফুটেজ হস্তান্তর পর্যন্ত পুরো পথটি এমনভাবে সাজানো, যাতে নিয়ন্ত্রণ আপনার হাতেই থাকে, তাড়াহুড়োয় থাকা ক্লায়েন্ট হোন বা দুই ফ্লাইটের ফাঁকে থাকা পাইলট।"},

    "home.step1.h": {"fr": "Vous décrivez le besoin.",
                     "en": "You describe what you need.",
                     "es": "Usted describe lo que necesita.",
                     "ru": "Вы описываете, что вам нужно.",
                     "hi": "आप अपनी ज़रूरत बताते हैं।",
                     "uk": "Ви описуєте свою потребу.",
                     "tr": "İhtiyacınızı siz anlatırsınız.",
                     "ur": "آپ بتاتے ہیں کہ آپ کو کیا چاہیے۔",
                     "bn": "আপনি জানান আপনার কী দরকার।"},
    "home.step1.p": {"fr": "Type, lieu, fenêtre de tir, contraintes (RTK, thermique, RC pro). Cinq champs, deux minutes.",
                     "en": "Type, location, window, constraints (RTK, thermal, liability). Five fields, two minutes.",
                     "es": "Tipo, lugar, ventana de rodaje, requisitos (RTK, térmico, seguro de responsabilidad). Cinco campos, dos minutos.",
                     "ru": "Тип, место, временное окно, требования (RTK, тепловизор, страховка). Пять полей, две минуты.",
                     "hi": "प्रकार, स्थान, शूटिंग की अवधि, आवश्यकताएँ (RTK, थर्मल, देयता बीमा)। पाँच फ़ील्ड, दो मिनट।",
                     "uk": "Тип, місце, часове вікно, вимоги (RTK, тепловізор, страхування відповідальності). П'ять полів, дві хвилини.",
                     "tr": "Tür, konum, zaman aralığı, koşullar (RTK, termal, sorumluluk sigortası). Beş alan, iki dakika.",
                     "ur": "قسم، مقام، وقت، شرائط (RTK، تھرمل، ذمہ داری کا بیمہ)۔ پانچ خانے، دو منٹ۔",
                     "bn": "ধরন, স্থান, সময়সীমা, শর্ত (RTK, থার্মাল, দায়বিমা)। পাঁচটি ঘর, দুই মিনিট।"},
    "home.step2.h": {"fr": "Les pilotes locaux soumettent.",
                     "en": "Local pilots submit offers.",
                     "es": "Los pilotos locales envían ofertas.",
                     "ru": "Местные пилоты присылают предложения.",
                     "hi": "स्थानीय पायलट प्रस्ताव भेजते हैं।",
                     "uk": "Місцеві пілоти надсилають пропозиції.",
                     "tr": "Yerel pilotlar teklif verir.",
                     "ur": "مقامی پائلٹ پیشکش بھیجتے ہیں۔",
                     "bn": "স্থানীয় পাইলটরা প্রস্তাব পাঠান।"},
    "home.step2.p": {"fr": "Tarif chiffré, délai, message personnalisé. Vous comparez à la lumière de leurs avis et brevets.",
                     "en": "Quoted price, lead time, personal message. You compare against ratings and licenses.",
                     "es": "Precio cotizado, plazo, mensaje personalizado. Usted compara según sus valoraciones y licencias.",
                     "ru": "Точная цена, срок, персональное сообщение. Вы сравниваете по отзывам и удостоверениям.",
                     "hi": "निर्धारित मूल्य, समय-सीमा, व्यक्तिगत संदेश। आप उनकी रेटिंग और लाइसेंस के आधार पर तुलना करते हैं।",
                     "uk": "Указана ціна, термін виконання, персональне повідомлення. Ви порівнюєте їх за оцінками та посвідченнями.",
                     "tr": "Fiyat teklifi, teslim süresi, kişisel mesaj. Puanlara ve lisanslara bakarak karşılaştırırsınız.",
                     "ur": "قیمت، مدت، ذاتی پیغام۔ آپ درجہ بندی اور لائسنس کے ساتھ موازنہ کرتے ہیں۔",
                     "bn": "উদ্ধৃত দাম, সময়, ব্যক্তিগত বার্তা। আপনি রেটিং ও লাইসেন্স মিলিয়ে তুলনা করেন।"},
    "home.step3.h": {"fr": "Vous validez. La mission décolle.",
                     "en": "You confirm. The mission takes off.",
                     "es": "Usted confirma. La misión despega.",
                     "ru": "Вы подтверждаете. Задание стартует.",
                     "hi": "आप पुष्टि करते हैं। मिशन उड़ान भरता है।",
                     "uk": "Ви підтверджуєте. Місія злітає.",
                     "tr": "Onaylarsınız. Görev havalanır.",
                     "ur": "آپ تصدیق کرتے ہیں۔ مشن پرواز بھرتا ہے۔",
                     "bn": "আপনি নিশ্চিত করেন। মিশন উড়াল দেয়।"},
    "home.step3.p": {"fr": "Acceptation = réservation. Messagerie privée pour caler logistique, NOTAM et accès au site.",
                     "en": "Accept = booked. Private messaging to handle logistics, NOTAMs and site access.",
                     "es": "Aceptar = reservado. Mensajería privada para coordinar logística, NOTAM y acceso al lugar.",
                     "ru": "Принятие = бронирование. Личные сообщения для согласования логистики, NOTAM и доступа на объект.",
                     "hi": "स्वीकृति = बुकिंग। लॉजिस्टिक्स, NOTAM और साइट तक पहुँच तय करने के लिए निजी संदेश।",
                     "uk": "Прийняття = бронювання. Приватні повідомлення для узгодження логістики, NOTAM і доступу на майданчик.",
                     "tr": "Kabul = rezervasyon. Lojistiği, NOTAM'ları ve saha erişimini ayarlamak için özel mesajlaşma.",
                     "ur": "قبول کیا یعنی بُک ہو گیا۔ لاجسٹکس، NOTAM اور سائٹ تک رسائی کے لیے نجی پیغام رسانی۔",
                     "bn": "গ্রহণ মানেই বুকিং। লজিস্টিকস, NOTAM ও সাইটে প্রবেশ সামলাতে ব্যক্তিগত মেসেজিং।"},
    "home.step4.h": {"fr": "Livraison, paiement, avis.",
                     "en": "Delivery, payment, review.",
                     "es": "Entrega, pago, valoración.",
                     "ru": "Сдача, оплата, отзыв.",
                     "hi": "डिलीवरी, भुगतान, समीक्षा।",
                     "uk": "Передача, оплата, відгук.",
                     "tr": "Teslimat, ödeme, değerlendirme.",
                     "ur": "ترسیل، ادائیگی، رائے۔",
                     "bn": "হস্তান্তর, অর্থপ্রদান, রিভিউ।"},
    "home.step4.p": {"fr": "Le pilote livre les rushs. Vous validez, l'argent file, chacun laisse une note. Commission plateforme : {fee} %.",
                     "en": "The pilot delivers the footage. You confirm, the funds clear, both leave a review. Platform fee: {fee}%.",
                     "es": "El piloto entrega el material. Usted confirma, los fondos se liberan y cada uno deja una valoración. Comisión de la plataforma: {fee} %.",
                     "ru": "Пилот сдаёт отснятый материал. Вы подтверждаете, средства перечисляются, обе стороны оставляют отзыв. Комиссия платформы: {fee} %.",
                     "hi": "पायलट फुटेज सौंपता है। आप पुष्टि करते हैं, राशि जारी होती है, दोनों समीक्षा छोड़ते हैं। प्लेटफ़ॉर्म शुल्क: {fee} %।",
                     "uk": "Пілот передає відзнятий матеріал. Ви підтверджуєте, кошти надходять, обидві сторони залишають відгук. Комісія платформи: {fee} %.",
                     "tr": "Pilot çekimleri teslim eder. Siz onaylarsınız, para aktarılır, iki taraf da değerlendirme bırakır. Platform komisyonu: %{fee}.",
                     "ur": "پائلٹ فوٹیج پہنچاتا ہے۔ آپ تصدیق کرتے ہیں، رقم جاری ہوتی ہے، دونوں فریق رائے دیتے ہیں۔ پلیٹ فارم فیس: {fee}%۔",
                     "bn": "পাইলট ফুটেজ পৌঁছে দেন। আপনি নিশ্চিত করলে টাকা ছাড় পায়, দুই পক্ষই রিভিউ দেয়। প্ল্যাটফর্ম ফি: {fee}%।"},

    "home.featured.eyebrow": {"fr": "En piste cette semaine", "en": "On tarmac this week", "es": "En pista esta semana", "ru": "На старте на этой неделе", "hi": "इस सप्ताह रनवे पर", "uk": "Цього тижня на злітній смузі", "tr": "Bu hafta pistte", "ur": "اِس ہفتے رن وے پر", "bn": "এই সপ্তাহে রানওয়েতে"},
    "home.featured.h":       {"fr": "Pilotes que l'on suit.",  "en": "Pilots we follow.", "es": "Pilotos que seguimos.", "ru": "Пилоты, за которыми мы следим.", "hi": "पायलट जिन्हें हम फॉलो करते हैं।", "uk": "Пілоти, за якими ми стежимо.", "tr": "Takip ettiğimiz pilotlar.", "ur": "وہ پائلٹ جن پر ہماری نظر ہے۔", "bn": "আমাদের নজরে থাকা পাইলট।"},
    "home.featured.all":     {"fr": "Voir tous les pilotes →", "en": "Browse all pilots →", "es": "Ver todos los pilotos →", "ru": "Смотреть всех пилотов →", "hi": "सभी पायलट देखें →", "uk": "Переглянути всіх пілотів →", "tr": "Tüm pilotlara göz at →", "ur": "تمام پائلٹ دیکھیں →", "bn": "সব পাইলট দেখুন →"},

    "home.map.eyebrow":      {"fr": "Carte interactive", "en": "Interactive map", "es": "Mapa interactivo", "ru": "Интерактивная карта", "hi": "इंटरैक्टिव मानचित्र", "uk": "Інтерактивна карта", "tr": "Etkileşimli harita", "ur": "متعامل نقشہ", "bn": "ইন্টারঅ্যাকটিভ মানচিত্র"},
    "home.map.h":            {"fr": "Les pilotes et les missions, sur la carte.", "en": "Pilots and missions, on the map.", "es": "Los pilotos y las misiones, en el mapa.", "ru": "Пилоты и задания на карте.", "hi": "पायलट और मिशन, मानचित्र पर।", "uk": "Пілоти та місії на карті.", "tr": "Pilotlar ve görevler haritada.", "ur": "پائلٹ اور مشن، نقشے پر۔", "bn": "পাইলট ও মিশন, মানচিত্রে।"},
    "home.map.all":          {"fr": "Annuaire complet →",  "en": "Full directory →", "es": "Directorio completo →", "ru": "Полный каталог →", "hi": "पूरी निर्देशिका →", "uk": "Повний каталог →", "tr": "Tam rehber →", "ur": "مکمل ڈائریکٹری →", "bn": "সম্পূর্ণ তালিকা →"},

    "home.manifesto.eyebrow":{"fr": "Manifeste", "en": "Manifesto", "es": "Manifiesto", "ru": "Манифест", "hi": "घोषणापत्र", "uk": "Маніфест", "tr": "Manifesto", "ur": "منشور", "bn": "ইশতেহার"},
    "home.manifesto.h":      {"fr": "Un pilote n'est pas un freelance jetable.",
                               "en": "A pilot is not a disposable freelancer.",
                               "es": "Un piloto no es un autónomo desechable.",
                               "ru": "Пилот — не одноразовый фрилансер.",
                               "hi": "पायलट कोई इस्तेमाल करके फेंकने वाला फ्रीलांसर नहीं है।",
                               "uk": "Пілот — не одноразовий фрилансер.",
                               "tr": "Pilot, kullanıp atılacak bir serbest çalışan değildir.",
                               "ur": "پائلٹ کوئی استعمال کر کے پھینک دینے والا فری لانسر نہیں۔",
                               "bn": "পাইলট ব্যবহার করে ফেলে দেওয়ার মতো ফ্রিল্যান্সার নন।"},
    "home.manifesto.p1":     {"fr": "Sur AubePilot, votre brevet, votre flotte et vos heures de vol comptent autant que votre tarif. Les autorités (DGAC, EASA, TC, FAA, ASECNA) sont mises en avant ; les amateurs aussi, à leur juste place.",
                               "en": "On AubePilot, your license, your fleet and your flight hours count as much as your price. Authorities (DGAC, EASA, TC, FAA, ASECNA) are highlighted; amateurs too, in their right place.",
                               "es": "En AubePilot, su licencia, su flota y sus horas de vuelo cuentan tanto como su precio. Las autoridades (DGAC, EASA, TC, FAA, ASECNA) se destacan; los aficionados también, en su justo lugar.",
                               "ru": "На AubePilot ваше удостоверение, ваш парк и налёт значат столько же, сколько и цена. Регуляторы (DGAC, EASA, TC, FAA, ASECNA) выделены; любители тоже, на своём законном месте.",
                               "hi": "AubePilot पर, आपका लाइसेंस, आपका बेड़ा और आपके उड़ान घंटे आपके मूल्य जितने ही मायने रखते हैं। नियामक (DGAC, EASA, TC, FAA, ASECNA) प्रमुखता से दिखाए जाते हैं; शौकिया भी, अपने उचित स्थान पर।",
                               "uk": "На AubePilot ваше посвідчення, ваш парк дронів і ваші години нальоту важать не менше, ніж ваша ціна. Ми виділяємо органи сертифікації (DGAC, EASA, TC, FAA, ASECNA); аматори теж мають своє законне місце.",
                               "tr": "AubePilot'ta lisansınız, filonuz ve uçuş saatleriniz fiyatınız kadar önemlidir. Yetkili kurumlar (DGAC, EASA, TC, FAA, ASECNA) öne çıkarılır; hobi pilotları da hak ettikleri yerde durur.",
                               "ur": "AubePilot پر آپ کا لائسنس، آپ کا بیڑا اور آپ کے پرواز کے گھنٹے اُتنے ہی اہم ہیں جتنی آپ کی قیمت۔ ادارے (DGAC، EASA، TC، FAA، ASECNA) نمایاں کیے جاتے ہیں؛ شوقیہ پائلٹ بھی، اپنی جگہ پر۔",
                               "bn": "AubePilot-এ আপনার লাইসেন্স, আপনার বহর আর আপনার উড্ডয়ন ঘণ্টা দামের মতোই গুরুত্বপূর্ণ। কর্তৃপক্ষ (DGAC, EASA, TC, FAA, ASECNA) সামনে তুলে ধরা হয়; শখের পাইলটরাও, নিজেদের জায়গায়।"},
    "home.manifesto.p2":     {"fr": "Et nous ne facturons que sur les missions livrées. Pas d'abonnement, pas de pop-up.",
                               "en": "And we only bill on delivered missions. No subscription, no pop-ups.",
                               "es": "Y solo cobramos por las misiones entregadas. Sin suscripción, sin ventanas emergentes.",
                               "ru": "И мы берём плату только за выполненные задания. Без подписки, без всплывающих окон.",
                               "hi": "और हम केवल पूर्ण किए गए मिशनों पर शुल्क लेते हैं। कोई सदस्यता नहीं, कोई पॉप-अप नहीं।",
                               "uk": "І ми беремо комісію лише за виконані місії. Без підписки, без спливних вікон.",
                               "tr": "Ve yalnızca teslim edilen görevlerden komisyon alırız. Abonelik yok, açılır pencere yok.",
                               "ur": "اور ہم صرف مکمل شدہ مشن پر فیس لیتے ہیں۔ نہ کوئی سبسکرپشن، نہ کوئی پاپ اپ۔",
                               "bn": "আর আমরা কেবল সম্পন্ন মিশনেই ফি নিই। কোনো সাবস্ক্রিপশন নেই, কোনো পপআপ নেই।"},

    "home.dep.eyebrow": {"fr": "Missions ouvertes", "en": "Open missions", "es": "Misiones abiertas", "ru": "Открытые задания", "hi": "खुले मिशन", "uk": "Відкриті завдання", "tr": "Açık görevler", "ur": "کھلے مشن", "bn": "খোলা মিশন"},
    "home.dep.h": {"fr": "Les dernières missions publiées", "en": "The latest missions posted", "es": "Las últimas misiones publicadas", "ru": "Последние опубликованные задания", "hi": "हाल ही में प्रकाशित मिशन", "uk": "Останні опубліковані завдання", "tr": "Son yayınlanan görevler", "ur": "تازہ ترین شائع شدہ مشن", "bn": "সর্বশেষ প্রকাশিত মিশন"},
    "home.dep.lead": {"fr": "Des clients ont un besoin et attendent un devis. Pilote, choisissez une mission près de chez vous et proposez votre prix.", "en": "Clients have a need and are waiting for a quote. Pilot, pick a mission near you and offer your price.", "es": "Clientes con una necesidad esperan un presupuesto. Piloto, elija una misión cerca de usted y proponga su precio.", "ru": "Клиентам нужен пилот, они ждут предложение. Пилот, выберите задание рядом и назовите цену.", "hi": "ग्राहकों को ज़रूरत है और वे कोटेशन का इंतज़ार कर रहे हैं। पायलट, अपने पास का मिशन चुनें और अपनी कीमत बताएँ।", "uk": "Клієнти мають потребу й чекають на пропозицію. Пілоте, оберіть завдання поруч і запропонуйте ціну.", "tr": "Müşterilerin bir ihtiyacı var ve teklif bekliyorlar. Pilot, yakınınızdaki bir görevi seçin ve fiyatınızı önerin.", "ur": "گاہکوں کو ضرورت ہے اور وہ کوٹیشن کے منتظر ہیں۔ پائلٹ، اپنے قریب کا مشن چنیں اور اپنی قیمت پیش کریں۔", "bn": "গ্রাহকদের প্রয়োজন আছে, তাঁরা কোটেশনের অপেক্ষায়। পাইলট, কাছের একটি মিশন বেছে নিয়ে আপনার দাম দিন।"},
    "home.dep.all":     {"fr": "Voir toutes les missions →",
                         "en": "Browse all missions →",
                         "es": "Ver todas las misiones →",
                         "ru": "Смотреть все задания →",
                         "hi": "सभी मिशन देखें →",
                         "uk": "Переглянути всі місії →",
                         "tr": "Tüm görevlere göz at →",
                         "ur": "تمام مشن دیکھیں →",
                         "bn": "সব মিশন দেখুন →"},

    # ---- Landing : pourquoi AubePilot (ce qu'un simple annuaire n'a pas)
    "home.world.eyebrow": {"fr": "Référence mondiale", "en": "A worldwide reference", "es": "Referencia mundial", "ru": "Мировой ориентир", "hi": "वैश्विक संदर्भ", "uk": "Світовий орієнтир", "tr": "Dünya çapında referans", "ur": "عالمی حوالہ", "bn": "বিশ্বব্যাপী রেফারেন্স"},
    "home.world.h": {"fr": "Une seule plateforme pour tous les pilotes du monde.", "en": "One platform for every pilot in the world.", "es": "Una sola plataforma para todos los pilotos del mundo.", "ru": "Одна платформа для всех пилотов мира.", "hi": "दुनिया के सभी पायलटों के लिए एक ही प्लेटफ़ॉर्म।", "uk": "Одна платформа для всіх пілотів світу.", "tr": "Dünyadaki tüm pilotlar için tek platform.", "ur": "دنیا بھر کے تمام پائلٹس کے لیے ایک ہی پلیٹ فارم۔", "bn": "বিশ্বের সব পাইলটের জন্য একটাই প্ল্যাটফর্ম।"},
    "home.world.lead": {"fr": "Où que vous soyez, les pilotes sont visibles ici. Contactez-les, étendez votre réseau, développez vos compétences.", "en": "Wherever you are, pilots are visible here. Contact them, grow your network, build your skills.", "es": "Esté donde esté, los pilotos son visibles aquí. Contáctelos, amplíe su red, desarrolle sus competencias.", "ru": "Где бы вы ни были, пилоты видны здесь. Свяжитесь с ними, расширяйте сеть, развивайте навыки.", "hi": "आप कहीं भी हों, पायलट यहाँ दिखते हैं। उनसे संपर्क करें, अपना नेटवर्क बढ़ाएँ, अपने कौशल निखारें।", "uk": "Де б ви не були, пілоти видимі тут. Зв'яжіться з ними, розширюйте мережу, розвивайте навички.", "tr": "Nerede olursanız olun, pilotlar burada görünür. Onlarla iletişime geçin, ağınızı genişletin, becerilerinizi geliştirin.", "ur": "آپ جہاں بھی ہوں، پائلٹس یہاں نظر آتے ہیں۔ ان سے رابطہ کریں، اپنا نیٹ ورک بڑھائیں، اپنی مہارتیں نکھاریں۔", "bn": "আপনি যেখানেই থাকুন, পাইলটরা এখানে দৃশ্যমান। তাদের সাথে যোগাযোগ করুন, নেটওয়ার্ক বাড়ান, দক্ষতা গড়ুন।"},
    "home.world.1.h": {"fr": "Visibles ici, partout", "en": "Visible here, everywhere", "es": "Visibles aquí, en todas partes", "ru": "Видны здесь, отовсюду", "hi": "यहाँ दिखें, हर जगह से", "uk": "Видимі тут, звідусіль", "tr": "Burada görünür, her yerde", "ur": "یہاں نظر آئیں، ہر جگہ", "bn": "এখানে দৃশ্যমান, সর্বত্র"},
    "home.world.1.p": {"fr": "Un pilote inscrit à Montréal, Austin, Lyon ou Casablanca apparaît dans le même annuaire, sur la même carte, avec le même badge de brevet vérifié.", "en": "A pilot registered in Montréal, Austin, Lyon or Casablanca appears in the same directory, on the same map, with the same verified-licence badge.", "es": "Un piloto inscrito en Montreal, Austin, Lyon o Casablanca aparece en el mismo directorio, en el mismo mapa, con la misma insignia de licencia verificada.", "ru": "Пилот из Монреаля, Остина, Лиона или Касабланки появляется в одном каталоге, на одной карте, с одним и тем же значком проверенной лицензии.", "hi": "मॉन्ट्रियल, ऑस्टिन, ल्यों या कासाब्लांका में पंजीकृत पायलट उसी निर्देशिका में, उसी नक्शे पर, उसी सत्यापित लाइसेंस बैज के साथ दिखता है।", "uk": "Пілот із Монреаля, Остіна, Ліона чи Касабланки з'являється в тому самому каталозі, на тій самій карті, з тим самим значком перевіреної ліцензії.", "tr": "Montréal, Austin, Lyon veya Kazablanka'da kayıtlı bir pilot aynı rehberde, aynı haritada, aynı doğrulanmış lisans rozetiyle görünür.", "ur": "مونٹریال، آسٹن، لیون یا کاسابلانکا میں رجسٹرڈ پائلٹ اسی ڈائریکٹری میں، اسی نقشے پر، اسی تصدیق شدہ لائسنس بیج کے ساتھ نظر آتا ہے۔", "bn": "মন্ট্রিয়ল, অস্টিন, লিয়ন বা কাসাব্লাঙ্কায় নিবন্ধিত পাইলট একই ডিরেক্টরিতে, একই মানচিত্রে, একই যাচাইকৃত লাইসেন্স ব্যাজ নিয়ে দেখা যায়।"},
    "home.world.2.h": {"fr": "Contactez-les", "en": "Contact them", "es": "Contáctelos", "ru": "Свяжитесь с ними", "hi": "उनसे संपर्क करें", "uk": "Зв'яжіться з ними", "tr": "Onlarla iletişime geçin", "ur": "ان سے رابطہ کریں", "bn": "তাদের সাথে যোগাযোগ করুন"},
    "home.world.2.p": {"fr": "Un message, un devis, une mission : tout passe par la plateforme, dans votre langue, sans intermédiaire.", "en": "A message, a quote, a mission: everything goes through the platform, in your language, with no middleman.", "es": "Un mensaje, un presupuesto, una misión: todo pasa por la plataforma, en su idioma, sin intermediarios.", "ru": "Сообщение, расчёт, задание: всё проходит через платформу, на вашем языке, без посредников.", "hi": "एक संदेश, एक कोटेशन, एक मिशन: सब कुछ प्लेटफ़ॉर्म से, आपकी भाषा में, बिना बिचौलिए के।", "uk": "Повідомлення, кошторис, місія: усе проходить через платформу, вашою мовою, без посередників.", "tr": "Bir mesaj, bir teklif, bir görev: her şey platform üzerinden, kendi dilinizde, aracısız.", "ur": "ایک پیغام، ایک کوٹیشن، ایک مشن: سب کچھ پلیٹ فارم کے ذریعے، آپ کی زبان میں، بغیر کسی درمیانی کے۔", "bn": "একটি বার্তা, একটি কোটেশন, একটি মিশন: সবই প্ল্যাটফর্মের মাধ্যমে, আপনার ভাষায়, মধ্যস্থ ছাড়া।"},
    "home.world.3.h": {"fr": "Étendez votre réseau", "en": "Grow your network", "es": "Amplíe su red", "ru": "Расширяйте сеть", "hi": "अपना नेटवर्क बढ़ाएँ", "uk": "Розширюйте мережу", "tr": "Ağınızı genişletin", "ur": "اپنا نیٹ ورک بڑھائیں", "bn": "নেটওয়ার্ক বাড়ান"},
    "home.world.3.p": {"fr": "Pilotes, écoles, entreprises de services et boutiques se retrouvent au même endroit, de part et d'autre des frontières.", "en": "Pilots, schools, service companies and shops meet in one place, on both sides of every border.", "es": "Pilotos, escuelas, empresas de servicios y tiendas se encuentran en un mismo lugar, a ambos lados de las fronteras.", "ru": "Пилоты, школы, сервисные компании и магазины встречаются в одном месте, по обе стороны границ.", "hi": "पायलट, स्कूल, सेवा कंपनियाँ और दुकानें एक ही जगह मिलती हैं, सीमाओं के दोनों ओर।", "uk": "Пілоти, школи, сервісні компанії та магазини зустрічаються в одному місці, по обидва боки кордонів.", "tr": "Pilotlar, okullar, hizmet şirketleri ve mağazalar sınırların iki yanında aynı yerde buluşur.", "ur": "پائلٹس، اسکول، سروس کمپنیاں اور دکانیں ایک ہی جگہ ملتے ہیں، سرحدوں کے دونوں طرف۔", "bn": "পাইলট, স্কুল, সার্ভিস কোম্পানি ও দোকান এক জায়গায় মেলে, সীমান্তের দুই পাশেই।"},
    "home.world.4.h": {"fr": "Développez vos compétences", "en": "Build your skills", "es": "Desarrolle sus competencias", "ru": "Развивайте навыки", "hi": "अपने कौशल निखारें", "uk": "Розвивайте навички", "tr": "Becerilerinizi geliştirin", "ur": "اپنی مہارتیں نکھاریں", "bn": "দক্ষতা গড়ুন"},
    "home.world.4.p": {"fr": "Trouvez une école ou une formation près de chez vous ; ajoutez vos nouveaux brevets, ils sont vérifiés puis affichés sur votre fiche.", "en": "Find a school or a course near you; add your new licences, they get checked and shown on your page.", "es": "Encuentre una escuela o una formación cerca de usted; añada sus nuevas licencias, se verifican y se muestran en su ficha.", "ru": "Найдите школу или курс рядом с вами; добавляйте новые лицензии, их проверят и покажут в профиле.", "hi": "अपने पास कोई स्कूल या कोर्स खोजें; नए लाइसेंस जोड़ें, वे जाँचे जाकर आपकी प्रोफ़ाइल पर दिखते हैं।", "uk": "Знайдіть школу чи курс поруч; додавайте нові ліцензії, їх перевірять і покажуть у профілі.", "tr": "Yakınınızda bir okul veya eğitim bulun; yeni lisanslarınızı ekleyin, doğrulanır ve profilinizde gösterilir.", "ur": "اپنے قریب اسکول یا کورس تلاش کریں؛ نئے لائسنس شامل کریں، ان کی تصدیق ہو کر آپ کے پروفائل پر دکھائے جاتے ہیں۔", "bn": "কাছাকাছি স্কুল বা কোর্স খুঁজুন; নতুন লাইসেন্স যোগ করুন, যাচাই হয়ে আপনার প্রোফাইলে দেখানো হয়।"},
    "home.world.auth_label": {"fr": "Brevets reconnus", "en": "Recognised licences", "es": "Licencias reconocidas", "ru": "Признаваемые лицензии", "hi": "मान्य लाइसेंस", "uk": "Визнані ліцензії", "tr": "Tanınan lisanslar", "ur": "تسلیم شدہ لائسنس", "bn": "স্বীকৃত লাইসেন্স"},
    "home.world.auth_more": {"fr": "+ {n} autres autorités", "en": "+ {n} more authorities", "es": "+ {n} autoridades más", "ru": "+ ещё {n} ведомств", "hi": "+ {n} अन्य प्राधिकरण", "uk": "+ ще {n} відомств", "tr": "+ {n} kurum daha", "ur": "+ {n} مزید ادارے", "bn": "+ আরও {n} কর্তৃপক্ষ"},
    "home.world.all": {"fr": "Voir les pilotes du monde entier →", "en": "See pilots from all over the world →", "es": "Ver los pilotos de todo el mundo →", "ru": "Смотреть пилотов со всего мира →", "hi": "दुनिया भर के पायलट देखें →", "uk": "Переглянути пілотів з усього світу →", "tr": "Dünyanın her yerinden pilotları görün →", "ur": "دنیا بھر کے پائلٹس دیکھیں →", "bn": "সারা বিশ্বের পাইলট দেখুন →"},
    "home.why.eyebrow": {"fr": "Pourquoi AubePilot", "en": "Why AubePilot", "es": "Por qué AubePilot", "ru": "Почему AubePilot", "hi": "AubePilot क्यों", "uk": "Чому AubePilot", "tr": "Neden AubePilot", "ur": "AubePilot کیوں", "bn": "কেন AubePilot"},
    "home.why.h":       {"fr": "Plus qu'un annuaire : la mission de bout en bout.",
                         "en": "More than a directory: the whole mission, end to end.",
                         "es": "Más que un directorio: la misión de principio a fin.",
                         "ru": "Больше, чем каталог: задание от начала до конца.",
                         "hi": "एक निर्देशिका से बढ़कर: शुरू से अंत तक पूरा मिशन।",
                         "uk": "Більше, ніж каталог: місія від початку до кінця.",
                         "tr": "Bir rehberden fazlası: görevin baştan sona tamamı.",
                         "ur": "محض ایک ڈائریکٹری سے بڑھ کر: پورا مشن، شروع سے آخر تک۔",
                         "bn": "নিছক তালিকা নয়: পুরো মিশন, শুরু থেকে শেষ পর্যন্ত।"},
    "home.why.lead":    {"fr": "Trouver un pilote sur une carte, c'est le début. Ici vous comparez des devis, payez sous séquestre, recevez les fichiers et laissez un avis — au même endroit, dans votre langue, partout dans le monde.",
                         "en": "Finding a pilot on a map is just the start. Here you compare quotes, pay into escrow, receive the files and leave a review — in one place, in your language, anywhere in the world.",
                         "es": "Encontrar un piloto en un mapa es solo el comienzo. Aquí compara presupuestos, paga en depósito de garantía, recibe los archivos y deja una valoración, todo en un mismo lugar, en su idioma, en todo el mundo.",
                         "ru": "Найти пилота на карте — это только начало. Здесь вы сравниваете сметы, оплачиваете через эскроу, получаете файлы и оставляете отзыв — в одном месте, на вашем языке, по всему миру.",
                         "hi": "मानचित्र पर पायलट ढूँढना तो बस शुरुआत है। यहाँ आप कोटेशन की तुलना करते हैं, एस्क्रो में भुगतान करते हैं, फ़ाइलें प्राप्त करते हैं और समीक्षा छोड़ते हैं — सब एक ही जगह, आपकी भाषा में, दुनिया भर में।",
                         "uk": "Знайти пілота на карті — це лише початок. Тут ви порівнюєте кошториси, платите через депонування, отримуєте файли й залишаєте відгук — в одному місці, вашою мовою, у будь-якій точці світу.",
                         "tr": "Haritada bir pilot bulmak yalnızca başlangıç. Burada teklifleri karşılaştırır, emanet hesabına ödeme yapar, dosyaları alır ve değerlendirme bırakırsınız — hepsi tek bir yerde, kendi dilinizde, dünyanın her yerinde.",
                         "ur": "نقشے پر پائلٹ ڈھونڈنا تو صرف آغاز ہے۔ یہاں آپ قیمتوں کا موازنہ کرتے ہیں، امانتی کھاتے میں ادائیگی کرتے ہیں، فائلیں وصول کرتے ہیں اور رائے دیتے ہیں: سب ایک ہی جگہ، آپ کی زبان میں، دنیا کے ہر کونے میں۔",
                         "bn": "মানচিত্রে পাইলট খুঁজে পাওয়া কেবল শুরু। এখানে আপনি দর তুলনা করেন, এসক্রোতে অর্থ জমা দেন, ফাইল বুঝে নেন এবং রিভিউ দেন: সবই এক জায়গায়, আপনার ভাষায়, বিশ্বের যেকোনো প্রান্তে।"},
    "home.why.1.h": {"fr": "Brevets vérifiés, pas seulement déclarés.",
                     "en": "Licences verified, not just declared.",
                     "es": "Licencias verificadas, no solo declaradas.",
                     "ru": "Удостоверения проверены, а не просто заявлены.",
                     "hi": "लाइसेंस सत्यापित, केवल घोषित नहीं।",
                     "uk": "Посвідчення перевірені, а не просто заявлені.",
                     "tr": "Lisanslar beyan değil, doğrulanmıştır.",
                     "ur": "لائسنس صرف بیان نہیں، تصدیق شدہ۔",
                     "bn": "লাইসেন্স কেবল ঘোষিত নয়, যাচাই করা।"},
    "home.why.1.p": {"fr": "Le pilote téléverse son justificatif (DGAC, EASA, Transport Canada, FAA, ASECNA…), notre équipe le contrôle. Filtrez pour ne voir que les profils vérifiés et assurés.",
                     "en": "The pilot uploads proof (DGAC, EASA, Transport Canada, FAA, ASECNA…) and our team checks it. Filter to see only verified, insured profiles.",
                     "es": "El piloto sube su justificante (DGAC, EASA, Transport Canada, FAA, ASECNA…) y nuestro equipo lo verifica. Filtre para ver solo perfiles verificados y asegurados.",
                     "ru": "Пилот загружает подтверждение (DGAC, EASA, Transport Canada, FAA, ASECNA…), а наша команда его проверяет. Фильтруйте, чтобы видеть только проверенных и застрахованных.",
                     "hi": "पायलट अपना प्रमाण (DGAC, EASA, Transport Canada, FAA, ASECNA…) अपलोड करता है और हमारी टीम उसकी जाँच करती है। केवल सत्यापित और बीमित प्रोफ़ाइल देखने के लिए फ़िल्टर करें।",
                     "uk": "Пілот завантажує підтвердний документ (DGAC, EASA, Transport Canada, FAA, ASECNA…), а наша команда його перевіряє. Фільтруйте, щоб бачити лише перевірені та застраховані профілі.",
                     "tr": "Pilot belgesini yükler (DGAC, EASA, Transport Canada, FAA, ASECNA…), ekibimiz de denetler. Yalnızca doğrulanmış ve sigortalı profilleri görmek için filtreleyin.",
                     "ur": "پائلٹ ثبوت اپ لوڈ کرتا ہے (DGAC، EASA، Transport Canada، FAA، ASECNA وغیرہ) اور ہماری ٹیم اُس کی جانچ کرتی ہے۔ چھانٹ کر صرف تصدیق شدہ اور بیمہ شدہ پروفائل دیکھیں۔",
                     "bn": "পাইলট প্রমাণ আপলোড করেন (DGAC, EASA, Transport Canada, FAA, ASECNA ইত্যাদি) আর আমাদের দল তা যাচাই করে। ফিল্টার করে কেবল যাচাই করা ও বিমাকৃত প্রোফাইল দেখুন।"},
    "home.why.2.h": {"fr": "Recherche par code postal, partout.",
                     "en": "Postal code search, everywhere.",
                     "es": "Búsqueda por código postal, en todas partes.",
                     "ru": "Поиск по почтовому индексу, где угодно.",
                     "hi": "पिन कोड से खोज, हर जगह।",
                     "uk": "Пошук за поштовим індексом, будь-де.",
                     "tr": "Her yerde posta koduyla arama.",
                     "ur": "پوسٹل کوڈ سے تلاش، ہر جگہ۔",
                     "bn": "পোস্টাল কোড দিয়ে খোঁজা, সর্বত্র।"},
    "home.why.2.p": {"fr": "Un code postal, une adresse ou une ville : les pilotes et missions s'affichent du plus proche au plus loin, sur la carte et dans la liste, avec le rayon de votre choix.",
                     "en": "A postal code, an address or a city: pilots and missions show nearest first, on the map and in the list, within the radius you choose.",
                     "es": "Un código postal, una dirección o una ciudad: los pilotos y las misiones aparecen del más cercano al más lejano, en el mapa y en la lista, con el radio que usted elija.",
                     "ru": "Почтовый индекс, адрес или город: пилоты и задания показываются от ближайших к дальним, на карте и в списке, в выбранном вами радиусе.",
                     "hi": "एक पिन कोड, एक पता या एक शहर: पायलट और मिशन निकटतम से सबसे दूर के क्रम में दिखते हैं, मानचित्र और सूची में, आपके चुने हुए दायरे के भीतर।",
                     "uk": "Поштовий індекс, адреса або місто: пілоти й місії показуються від найближчих до найдальших, на карті та в списку, у радіусі на ваш вибір.",
                     "tr": "Bir posta kodu, bir adres ya da bir şehir: pilotlar ve görevler en yakından başlayarak haritada ve listede, seçtiğiniz yarıçap içinde görünür.",
                     "ur": "ایک پوسٹل کوڈ، ایک پتہ یا ایک شہر: پائلٹ اور مشن نقشے پر اور فہرست میں قریب ترین سے ترتیب میں آتے ہیں، اُس دائرے کے اندر جو آپ چنیں۔",
                     "bn": "একটি পোস্টাল কোড, একটি ঠিকানা বা একটি শহর: পাইলট ও মিশন মানচিত্রে ও তালিকায় কাছেরটি আগে দেখায়, আপনার বেছে নেওয়া ব্যাসার্ধের মধ্যে।"},
    "home.why.3.h": {"fr": "Paiement sous séquestre.",
                     "en": "Escrow payment.",
                     "es": "Pago en depósito de garantía.",
                     "ru": "Оплата через эскроу.",
                     "hi": "एस्क्रो भुगतान।",
                     "uk": "Оплата через депонування.",
                     "tr": "Emanet hesabıyla ödeme.",
                     "ur": "امانتی کھاتے میں ادائیگی۔",
                     "bn": "এসক্রোতে অর্থপ্রদান।"},
    "home.why.3.p": {"fr": "Vous payez à la réservation, les fonds restent bloqués jusqu'à votre validation de la livraison. Litige, médiation et remboursement gérés sur la plateforme.",
                     "en": "You pay at booking; funds stay locked until you validate the delivery. Disputes, mediation and refunds are handled on the platform.",
                     "es": "Usted paga al reservar; los fondos quedan retenidos hasta que valide la entrega. Los conflictos, la mediación y los reembolsos se gestionan en la plataforma.",
                     "ru": "Вы платите при бронировании; средства заморожены до подтверждения сдачи. Споры, медиация и возвраты решаются на платформе.",
                     "hi": "आप बुकिंग के समय भुगतान करते हैं; डिलीवरी की पुष्टि होने तक राशि रोक कर रखी जाती है। विवाद, मध्यस्थता और रिफ़ंड प्लेटफ़ॉर्म पर ही संभाले जाते हैं।",
                     "uk": "Ви платите під час бронювання, і кошти лишаються заблокованими, доки ви не підтвердите передачу. Спори, посередництво та повернення коштів вирішуються на платформі.",
                     "tr": "Rezervasyonda ödersiniz; para, teslimatı onaylayana kadar bloke kalır. Anlaşmazlıklar, arabuluculuk ve iadeler platform üzerinden yürütülür.",
                     "ur": "آپ بکنگ کے وقت ادائیگی کرتے ہیں؛ رقم اُس وقت تک محفوظ رہتی ہے جب تک آپ ترسیل کی تصدیق نہ کر دیں۔ تنازعات، ثالثی اور رقم کی واپسی پلیٹ فارم پر ہی طے ہوتی ہے۔",
                     "bn": "আপনি বুকিংয়ের সময় অর্থ দেন; আপনি হস্তান্তর নিশ্চিত না করা পর্যন্ত টাকা আটকে থাকে। বিরোধ, মধ্যস্থতা ও ফেরত সবই প্ল্যাটফর্মেই সামলানো হয়।"},
    "home.why.4.h": {"fr": "Des devis comparables, exportables en PDF.",
                     "en": "Comparable quotes, exportable as PDF.",
                     "es": "Presupuestos comparables, exportables en PDF.",
                     "ru": "Сопоставимые сметы, экспорт в PDF.",
                     "hi": "तुलनीय कोटेशन, PDF में निर्यात योग्य।",
                     "uk": "Порівнянні кошториси, які експортуються в PDF.",
                     "tr": "Karşılaştırılabilir teklifler, PDF olarak dışa aktarılabilir.",
                     "ur": "قابلِ موازنہ تخمینے، PDF میں برآمد۔",
                     "bn": "তুলনাযোগ্য দরপত্র, PDF-এ রপ্তানিযোগ্য।"},
    "home.why.4.p": {"fr": "Chaque pilote détaille prestation, livrables, délai et conditions. Vous refusez, il révise ; vous acceptez, le devis devient un PDF à sa marque.",
                     "en": "Each pilot details the service, deliverables, lead time and terms. Decline and they revise; accept and the quote becomes a branded PDF.",
                     "es": "Cada piloto detalla el servicio, los entregables, el plazo y las condiciones. Si rechaza, lo revisa; si acepta, el presupuesto se convierte en un PDF con su marca.",
                     "ru": "Каждый пилот подробно описывает услугу, результаты, сроки и условия. Отклоните — он пересмотрит; примите — смета станет фирменным PDF.",
                     "hi": "प्रत्येक पायलट सेवा, डिलीवरेबल्स, समय-सीमा और शर्तों का विवरण देता है। आप अस्वीकार करें, वह संशोधित करता है; आप स्वीकार करें, कोटेशन उसके ब्रांड वाला PDF बन जाता है।",
                     "uk": "Кожен пілот докладно описує послугу, результати, терміни та умови. Ви відмовляєте — він переглядає; ви приймаєте — кошторис стає PDF-документом із його логотипом.",
                     "tr": "Her pilot hizmeti, teslim edilecekleri, süreyi ve koşulları ayrıntılandırır. Reddederseniz revize eder; kabul ederseniz teklif kendi markasıyla bir PDF'e dönüşür.",
                     "ur": "ہر پائلٹ خدمت، ترسیل، مدت اور شرائط تفصیل سے لکھتا ہے۔ آپ مسترد کریں تو وہ نظرِ ثانی کرتا ہے؛ قبول کریں تو تخمینہ برانڈ والا PDF بن جاتا ہے۔",
                     "bn": "প্রতিটি পাইলট সেবা, প্রাপ্য ফাইল, সময় ও শর্ত বিস্তারিত লেখেন। আপনি নাকচ করলে তিনি সংশোধন করেন; গ্রহণ করলে দরপত্রটি ব্র্যান্ডেড PDF হয়ে যায়।"},
    "home.why.5.h": {"fr": "Livrables et avis au même endroit.",
                     "en": "Deliverables and reviews in one place.",
                     "es": "Entregables y valoraciones en un mismo lugar.",
                     "ru": "Материалы и отзывы в одном месте.",
                     "hi": "डिलीवरेबल्स और समीक्षाएँ एक ही जगह।",
                     "uk": "Файли й відгуки в одному місці.",
                     "tr": "Teslimatlar ve değerlendirmeler tek yerde.",
                     "ur": "ترسیل اور آراء، ایک ہی جگہ۔",
                     "bn": "ফাইল ও রিভিউ, এক জায়গায়।"},
    "home.why.5.p": {"fr": "Photos, vidéo 4K, RAW, orthophotos, nuages de points : jusqu'à 1 Go par fichier, directement sur la réservation. Les avis ne viennent que de missions réellement payées.",
                     "en": "Photos, 4K video, RAW, orthophotos, point clouds: up to 1 GB per file, straight on the booking. Reviews only come from missions that were actually paid.",
                     "es": "Fotos, vídeo 4K, RAW, ortofotos, nubes de puntos: hasta 1 GB por archivo, directamente en la reserva. Las valoraciones solo provienen de misiones realmente pagadas.",
                     "ru": "Фото, видео 4K, RAW, ортофото, облака точек: до 1 ГБ на файл, прямо в брони. Отзывы поступают только от реально оплаченных заданий.",
                     "hi": "फ़ोटो, 4K वीडियो, RAW, ऑर्थोफ़ोटो, पॉइंट क्लाउड: प्रति फ़ाइल 1 GB तक, सीधे बुकिंग पर। समीक्षाएँ केवल वास्तव में भुगतान किए गए मिशनों से आती हैं।",
                     "uk": "Фотографії, відео 4K, RAW, ортофотоплани, хмари точок: до 1 ГБ на файл, просто в бронюванні. Відгуки з'являються лише після реально оплачених місій.",
                     "tr": "Fotoğraflar, 4K video, RAW, ortofoto, nokta bulutları: dosya başına 1 GB'a kadar, doğrudan rezervasyon üzerinde. Değerlendirmeler yalnızca gerçekten ödenmiş görevlerden gelir.",
                     "ur": "تصاویر، 4K ویڈیو، RAW، آرتھو فوٹو، پوائنٹ کلاؤڈ: فی فائل 1 GB تک، سیدھے بکنگ پر۔ آراء صرف اُن مشن سے آتی ہیں جن کی واقعی ادائیگی ہوئی۔",
                     "bn": "ছবি, 4K ভিডিও, RAW, অর্থোফটো, পয়েন্ট ক্লাউড: ফাইলপ্রতি 1 GB পর্যন্ত, সরাসরি বুকিংয়েই। রিভিউ আসে কেবল সেসব মিশন থেকে যেগুলোর অর্থ সত্যিই দেওয়া হয়েছে।"},
    "home.why.6.h": {"fr": "Multilingue, mobile, sans traceur.",
                     "en": "Multilingual, mobile, tracker-free.",
                     "es": "Multilingüe, móvil, sin rastreadores.",
                     "ru": "Многоязычно, для мобильных, без трекеров.",
                     "hi": "बहुभाषी, मोबाइल, बिना ट्रैकर।",
                     "uk": "Багатомовний, мобільний, без трекерів.",
                     "tr": "Çok dilli, mobil, izleyicisiz.",
                     "ur": "کثیر لسانی، موبائل، بغیر ٹریکر۔",
                     "bn": "বহুভাষিক, মোবাইল, ট্র্যাকারমুক্ত।"},

    # ---- Landing : rejoindre le reseau
    "home.join.eyebrow":    {"fr": "Rejoindre le réseau", "en": "Join the network", "es": "Unirse a la red", "ru": "Присоединиться к сети", "hi": "नेटवर्क से जुड़ें", "uk": "Приєднатися до мережі", "tr": "Ağa katılın", "ur": "نیٹ ورک میں شامل ہوں", "bn": "নেটওয়ার্কে যোগ দিন"},
    "home.join.h":          {"fr": "Vous êtes client, pilote ou les deux ?",
                             "en": "Are you a client, a pilot or both?",
                             "es": "¿Es cliente, piloto o ambos?",
                             "ru": "Вы клиент, пилот или и то и другое?",
                             "hi": "आप ग्राहक हैं, पायलट या दोनों?",
                             "uk": "Ви клієнт, пілот чи і те, і те?",
                             "tr": "Müşteri misiniz, pilot mu, yoksa ikisi de mi?",
                             "ur": "آپ کلائنٹ ہیں، پائلٹ ہیں، یا دونوں؟",
                             "bn": "আপনি ক্লায়েন্ট, পাইলট, নাকি দুই-ই?"},
    "home.join.lead":       {"fr": "Un seul compte, sans abonnement. Vous apparaissez dans les recherches et sur la carte dès que votre profil est complet ; le badge « vérifié » arrive après contrôle de votre brevet.",
                             "en": "One account, no subscription. You appear in searches and on the map as soon as your profile is complete; the “verified” badge comes once your licence is checked.",
                             "es": "Una sola cuenta, sin suscripción. Aparece en las búsquedas y en el mapa en cuanto su perfil esté completo; la insignia « verificado » llega tras la comprobación de su licencia.",
                             "ru": "Один аккаунт, без подписки. Вы появляетесь в поиске и на карте, как только профиль заполнен; значок «проверено» приходит после проверки удостоверения.",
                             "hi": "एक ही खाता, बिना सदस्यता। प्रोफ़ाइल पूरा होते ही आप खोज और मानचित्र में दिखते हैं; लाइसेंस की जाँच के बाद “सत्यापित” बैज मिलता है।",
                             "uk": "Один акаунт, без підписки. Ви з'являєтеся в пошуку та на карті, щойно ваш профіль заповнено; значок «перевірено» додається після перевірки вашого посвідчення.",
                             "tr": "Tek hesap, abonelik yok. Profiliniz tamamlanır tamamlanmaz aramalarda ve haritada görünürsünüz; “doğrulanmış” rozeti lisansınız kontrol edildikten sonra gelir.",
                             "ur": "ایک اکاؤنٹ، بغیر کسی سبسکرپشن کے۔ پروفائل مکمل ہوتے ہی آپ تلاش کے نتائج اور نقشے پر نظر آنے لگتے ہیں؛ «تصدیق شدہ» کا نشان آپ کے لائسنس کی جانچ کے بعد ملتا ہے۔",
                             "bn": "একটি অ্যাকাউন্ট, কোনো সাবস্ক্রিপশন নেই। প্রোফাইল সম্পূর্ণ হলেই আপনি সার্চে ও মানচিত্রে দেখা যেতে শুরু করেন; «যাচাই করা» ব্যাজটি আসে লাইসেন্স পরীক্ষার পরে।"},
    "home.join.client.tag": {"fr": "Client · entreprise", "en": "Client · business", "es": "Cliente · empresa", "ru": "Клиент · компания", "hi": "ग्राहक · व्यवसाय", "uk": "Клієнт · компанія", "tr": "Müşteri · şirket", "ur": "کلائنٹ · کاروبار", "bn": "ক্লায়েন্ট · ব্যবসা"},
    "home.join.client.h":   {"fr": "Je cherche un pilote", "en": "I'm looking for a pilot", "es": "Busco un piloto", "ru": "Я ищу пилота", "hi": "मुझे एक पायलट चाहिए", "uk": "Я шукаю пілота", "tr": "Pilot arıyorum", "ur": "مجھے پائلٹ چاہیے", "bn": "আমি পাইলট খুঁজছি"},
    "home.join.client.p":   {"fr": "Publiez une mission ou réservez un forfait, comparez les devis, payez sous séquestre, récupérez vos fichiers.",
                             "en": "Post a mission or book a package, compare quotes, pay into escrow, collect your files.",
                             "es": "Publique una misión o reserve un paquete, compare presupuestos, pague en depósito de garantía y recoja sus archivos.",
                             "ru": "Опубликуйте задание или закажите пакет, сравните сметы, оплатите через эскроу, заберите файлы.",
                             "hi": "मिशन पोस्ट करें या पैकेज बुक करें, कोटेशन की तुलना करें, एस्क्रो में भुगतान करें, अपनी फ़ाइलें प्राप्त करें।",
                             "uk": "Опублікуйте місію або забронюйте пакет, порівняйте кошториси, заплатіть через депонування, заберіть свої файли.",
                             "tr": "Bir görev yayınlayın ya da bir paket rezerve edin, teklifleri karşılaştırın, emanet hesabına ödeyin, dosyalarınızı alın.",
                             "ur": "مشن شائع کریں یا کوئی پیکج بُک کریں، تخمینوں کا موازنہ کریں، امانتی کھاتے میں ادائیگی کریں، اپنی فائلیں وصول کریں۔",
                             "bn": "মিশন প্রকাশ করুন বা প্যাকেজ বুক করুন, দর তুলনা করুন, এসক্রোতে টাকা দিন, আপনার ফাইল বুঝে নিন।"},
    "home.join.pilot.tag":  {"fr": "Pilote certifié", "en": "Certified pilot", "es": "Piloto certificado", "ru": "Сертифицированный пилот", "hi": "प्रमाणित पायलट", "uk": "Сертифікований пілот", "tr": "Sertifikalı pilot", "ur": "سند یافتہ پائلٹ", "bn": "সার্টিফায়েড পাইলট"},
    "home.join.pilot.h":    {"fr": "Je suis pilote", "en": "I'm a pilot", "es": "Soy piloto", "ru": "Я пилот", "hi": "मैं पायलट हूँ", "uk": "Я пілот", "tr": "Ben pilotum", "ur": "میں پائلٹ ہوں", "bn": "আমি পাইলট"},
    "home.join.pilot.p":    {"fr": "Brevets, flotte, portfolio, forfaits à prix fixe, alertes missions dans votre rayon, paiements automatiques.",
                             "en": "Licences, fleet, portfolio, fixed-price packages, mission alerts within your range, automatic payouts.",
                             "es": "Licencias, flota, portafolio, paquetes a precio fijo, alertas de misiones en su radio, pagos automáticos.",
                             "ru": "Удостоверения, парк, портфолио, пакеты по фиксированной цене, оповещения о заданиях в вашем радиусе, автоматические выплаты.",
                             "hi": "लाइसेंस, बेड़ा, पोर्टफ़ोलियो, निश्चित-मूल्य पैकेज, आपके दायरे में मिशन अलर्ट, स्वचालित भुगतान।",
                             "uk": "Посвідчення, парк дронів, портфоліо, пакети за фіксованою ціною, сповіщення про місії у вашому радіусі, автоматичні виплати.",
                             "tr": "Lisanslar, filo, portföy, sabit fiyatlı paketler, menzilinizdeki görev bildirimleri, otomatik ödemeler.",
                             "ur": "لائسنس، بیڑا، پورٹ فولیو، مقررہ قیمت کے پیکج، اپنے دائرے کے اندر مشن کی اطلاعات، خودکار ادائیگیاں۔",
                             "bn": "লাইসেন্স, বহর, পোর্টফোলিও, নির্দিষ্ট দামের প্যাকেজ, নিজের এলাকার মিশন সতর্কতা, স্বয়ংক্রিয় পেমেন্ট।"},
    "home.join.both.tag":   {"fr": "Mixte", "en": "Both", "es": "Ambos", "ru": "Оба", "hi": "दोनों", "uk": "Обидві ролі", "tr": "İkisi de", "ur": "دونوں", "bn": "দুই-ই"},
    "home.join.both.h":     {"fr": "Je commande et j'opère", "en": "I order and I operate", "es": "Encargo y opero", "ru": "Заказываю и выполняю", "hi": "मैं ऑर्डर करता हूँ और संचालन भी", "uk": "Я замовляю і я літаю", "tr": "Hem sipariş veririm hem uçarım", "ur": "میں کام دیتا بھی ہوں اور کرتا بھی ہوں", "bn": "আমি কাজ দিই এবং কাজ করিও"},
    "home.join.both.p":     {"fr": "Opérateur qui sous-traite les pics d'activité, école qui forme et place ses pilotes : un compte, deux rôles.",
                             "en": "An operator subcontracting peak periods, a school training and placing its pilots: one account, two roles.",
                             "es": "Un operador que subcontrata los picos de actividad, una escuela que forma y coloca a sus pilotos: una cuenta, dos roles.",
                             "ru": "Оператор, передающий пиковые нагрузки на субподряд, школа, обучающая и трудоустраивающая пилотов: один аккаунт, две роли.",
                             "hi": "व्यस्त अवधि को सबकॉन्ट्रैक्ट करने वाला ऑपरेटर, अपने पायलटों को प्रशिक्षित और नियुक्त करने वाला स्कूल: एक खाता, दो भूमिकाएँ।",
                             "uk": "Оператор, який передає пікові навантаження субпідрядникам, школа, яка навчає й працевлаштовує своїх пілотів: один акаунт, дві ролі.",
                             "tr": "Yoğun dönemleri taşerona veren bir operatör, pilot yetiştirip yerleştiren bir okul: tek hesap, iki rol.",
                             "ur": "مصروف موسم میں کام آگے دینے والا آپریٹر، اپنے پائلٹوں کو تربیت دے کر کام دلانے والا اسکول: ایک اکاؤنٹ، دو کردار۔",
                             "bn": "ব্যস্ত মৌসুমে কাজ সাবকন্ট্র্যাক্ট করা অপারেটর, নিজের পাইলটদের প্রশিক্ষণ দিয়ে কাজে বসানো স্কুল: একটি অ্যাকাউন্ট, দুটি ভূমিকা।"},
    "home.join.cta":        {"fr": "Créer mon compte", "en": "Create my account", "es": "Crear mi cuenta", "ru": "Создать аккаунт", "hi": "मेरा खाता बनाएँ", "uk": "Створити акаунт", "tr": "Hesabımı oluştur", "ur": "میرا اکاؤنٹ بنائیں", "bn": "আমার অ্যাকাউন্ট তৈরি করুন"},
    "home.join.how":        {"fr": "Comment ça marche ↑", "en": "How it works ↑", "es": "Cómo funciona ↑", "ru": "Как это работает ↑", "hi": "यह कैसे काम करता है ↑", "uk": "Як це працює ↑", "tr": "Nasıl çalışır ↑", "ur": "یہ کیسے کام کرتا ہے ↑", "bn": "এটি কীভাবে কাজ করে ↑"},
    "home.join.partner":    {"fr": "École, boutique, loueur ? Parlons partenariat →",
                             "en": "School, shop, rental company? Let's talk partnership →",
                             "es": "¿Escuela, tienda, empresa de alquiler? Hablemos de colaboración →",
                             "ru": "Школа, магазин, прокат? Обсудим партнёрство →",
                             "hi": "स्कूल, दुकान, किराया कंपनी? आइए साझेदारी की बात करें →",
                             "uk": "Школа, магазин, орендодавець? Поговорімо про партнерство →",
                             "tr": "Okul, mağaza, kiralama şirketi? Ortaklığı konuşalım →",
                             "ur": "اسکول، دکان، کرائے پر دینے والے؟ آئیے شراکت داری کی بات کریں →",
                             "bn": "স্কুল, দোকান, ভাড়া সংস্থা? আসুন অংশীদারিত্ব নিয়ে কথা বলি →"},

    # ---- Landing : FAQ + contact
    "home.faq.eyebrow":   {"fr": "Questions fréquentes", "en": "Frequently asked questions", "es": "Preguntas frecuentes", "ru": "Частые вопросы", "hi": "अक्सर पूछे जाने वाले प्रश्न", "uk": "Поширені запитання", "tr": "Sık sorulan sorular", "ur": "اکثر پوچھے جانے والے سوالات", "bn": "প্রায়শই জিজ্ঞাসিত প্রশ্ন"},
    "home.faq.h":         {"fr": "On répond à vos questions.", "en": "We answer your questions.", "es": "Respondemos a sus preguntas.", "ru": "Мы отвечаем на ваши вопросы.", "hi": "हम आपके सवालों के जवाब देते हैं।", "uk": "Ми відповідаємо на ваші запитання.", "tr": "Sorularınızı yanıtlıyoruz.", "ur": "ہم آپ کے سوالوں کے جواب دیتے ہیں۔", "bn": "আমরা আপনার প্রশ্নের উত্তর দিই।"},
    "home.faq.all":       {"fr": "Voir toutes les questions →", "en": "See all questions →", "es": "Ver todas las preguntas →", "ru": "Смотреть все вопросы →", "hi": "सभी प्रश्न देखें →", "uk": "Переглянути всі запитання →", "tr": "Tüm soruları görün →", "ur": "تمام سوالات دیکھیں →", "bn": "সব প্রশ্ন দেখুন →"},
    "home.contact.eyebrow": {"fr": "Nous joindre", "en": "Contact us", "es": "Contáctenos", "ru": "Связаться с нами", "hi": "संपर्क करें", "uk": "Зв'язатися з нами", "tr": "Bize ulaşın", "ur": "ہم سے رابطہ کریں", "bn": "যোগাযোগ করুন"},
    "home.contact.h":     {"fr": "Une question ? On répond vite.", "en": "A question? We answer fast.", "es": "¿Una pregunta? Respondemos rápido.", "ru": "Есть вопрос? Мы отвечаем быстро.", "hi": "कोई सवाल? हम जल्दी जवाब देते हैं।", "uk": "Є запитання? Відповідаємо швидко.", "tr": "Sorunuz mu var? Hızlı yanıtlıyoruz.", "ur": "کوئی سوال؟ ہم جلد جواب دیتے ہیں۔", "bn": "কোনো প্রশ্ন? আমরা দ্রুত উত্তর দিই।"},
    "home.contact.p":     {"fr": "Clients, pilotes, écoles, boutiques : écrivez-nous, on est du métier. Réponse sous {hours} h ouvrables, en français ou en anglais.",
                           "en": "Clients, pilots, schools, shops: write to us, we know the trade. Reply within {hours} business hours, in French or English.",
                           "es": "Clientes, pilotos, escuelas, tiendas: escríbanos, conocemos el oficio. Respuesta en {hours} h hábiles, en francés o en inglés.",
                           "ru": "Клиенты, пилоты, школы, магазины: пишите нам, мы знаем это дело. Ответ в течение {hours} рабочих часов, на французском или английском.",
                           "hi": "ग्राहक, पायलट, स्कूल, दुकानें: हमें लिखें, हम इस पेशे को जानते हैं। {hours} कार्य-घंटों के भीतर उत्तर, फ़्रेंच या अंग्रेज़ी में।",
                           "uk": "Клієнти, пілоти, школи, магазини: пишіть нам, ми з цієї галузі. Відповідь протягом {hours} робочих годин, французькою або англійською.",
                           "tr": "Müşteriler, pilotlar, okullar, mağazalar: bize yazın, bu işin içindeyiz. {hours} iş saati içinde Fransızca veya İngilizce yanıt.",
                           "ur": "کلائنٹ، پائلٹ، اسکول، دکانیں: ہمیں لکھیں، ہم اِسی پیشے سے ہیں۔ {hours} کاروباری گھنٹوں میں جواب، فرانسیسی یا انگریزی میں۔",
                           "bn": "ক্লায়েন্ট, পাইলট, স্কুল, দোকান: আমাদের লিখুন, আমরা এই পেশারই লোক। {hours} কর্মঘণ্টার মধ্যে উত্তর, ফরাসি বা ইংরেজিতে।"},
    "home.contact.cta":   {"fr": "Écrire à l'équipe", "en": "Write to the team", "es": "Escribir al equipo", "ru": "Написать команде", "hi": "टीम को लिखें", "uk": "Написати команді", "tr": "Ekibe yazın", "ur": "ٹیم کو لکھیں", "bn": "টিমকে লিখুন"},

    # ---- Types de profil (onglets annuaire)
    "kind.pro":          {"fr": "Pilote pro",        "en": "Pro pilot", "es": "Piloto profesional", "ru": "Профессиональный пилот", "hi": "पेशेवर पायलट", "uk": "Професійний пілот", "tr": "Profesyonel pilot", "ur": "پیشہ ور پائلٹ", "bn": "পেশাদার পাইলট"},
    "kind.recreational": {"fr": "Pilote récréatif", "en": "Recreational pilot", "es": "Piloto recreativo", "ru": "Пилот-любитель", "hi": "शौकिया पायलट", "uk": "Пілот-аматор", "tr": "Hobi pilotu", "ur": "شوقیہ پائلٹ", "bn": "শখের পাইলট"},
    "kind.school":       {"fr": "École de formation", "en": "Training school", "es": "Escuela de formación", "ru": "Учебный центр", "hi": "प्रशिक्षण स्कूल", "uk": "Навчальна школа", "tr": "Eğitim okulu", "ur": "تربیتی ادارہ", "bn": "প্রশিক্ষণ স্কুল"},
    "register.shop_website": {"fr": "Site web de la boutique", "en": "Shop website", "es": "Sitio web de la tienda", "ru": "Сайт магазина", "hi": "दुकान की वेबसाइट", "uk": "Сайт магазину", "tr": "Mağaza web sitesi", "ur": "دکان کی ویب سائٹ", "bn": "দোকানের ওয়েবসাইট"},
    "register.shop_products": {"fr": "Produits & services (vente, réparation, pièces)", "en": "Products & services (sales, repair, parts)", "es": "Productos y servicios (venta, reparación, piezas)", "ru": "Товары и услуги (продажа, ремонт, запчасти)", "hi": "उत्पाद और सेवाएँ (बिक्री, मरम्मत, पुर्जे)", "uk": "Товари та послуги (продаж, ремонт, запчастини)", "tr": "Ürünler ve hizmetler (satış, onarım, parça)", "ur": "مصنوعات و خدمات (فروخت، مرمت، پرزے)", "bn": "পণ্য ও সেবা (বিক্রি, মেরামত, যন্ত্রাংশ)"},
    "register.kind_company_desc": {"fr": "Une société avec une équipe : contrats, assurances, facturation.", "en": "A company with a team: contracts, insurance, invoicing.", "es": "Una empresa con equipo: contratos, seguros, facturación.", "ru": "Компания с командой: контракты, страхование, счета.", "hi": "टीम वाली कंपनी: अनुबंध, बीमा, चालान।", "uk": "Компанія з командою: контракти, страхування, рахунки.", "tr": "Ekibi olan şirket: sözleşmeler, sigorta, faturalama.", "ur": "ٹیم کے ساتھ ایک کمپنی: معاہدے، بیمہ، بلنگ۔", "bn": "দল নিয়ে একটি কোম্পানি: চুক্তি, বিমা, চালান।"},
    "register.kind_shop_desc": {"fr": "Vente, réparation, pièces — vous n'effectuez pas de missions.", "en": "Sales, repair, parts — you do not fly jobs.", "es": "Venta, reparación, piezas — no realiza misiones.", "ru": "Продажа, ремонт, запчасти — вы не выполняете съёмки.", "hi": "बिक्री, मरम्मत, पुर्जे — आप मिशन नहीं करते।", "uk": "Продаж, ремонт, запчастини — ви не виконуєте місій.", "tr": "Satış, onarım, parça — görev uçuşu yapmazsınız.", "ur": "فروخت، مرمت، پرزے: آپ خود مشن نہیں اُڑاتے۔", "bn": "বিক্রি, মেরামত, যন্ত্রাংশ: আপনি নিজে মিশন ওড়ান না।"},
    "kind.company":      {"fr": "Entreprise de services", "en": "Service company", "es": "Empresa de servicios", "ru": "Сервисная компания", "hi": "सेवा कंपनी", "uk": "Сервісна компанія", "tr": "Hizmet şirketi", "ur": "خدمات فراہم کرنے والی کمپنی", "bn": "সেবা প্রতিষ্ঠান"},
    "kind.shop":         {"fr": "Boutique / réparation", "en": "Shop / repair", "es": "Tienda / reparación", "ru": "Магазин / ремонт", "hi": "दुकान / मरम्मत", "uk": "Магазин / ремонт", "tr": "Mağaza / onarım", "ur": "دکان / مرمت", "bn": "দোকান / মেরামত"},
    "kind.company.short":      {"fr": "Entreprise", "en": "Company", "es": "Empresa", "ru": "Компания", "hi": "कंपनी", "uk": "Компанія", "tr": "Şirket", "ur": "کمپنی", "bn": "কোম্পানি"},
    "kind.shop.short":         {"fr": "Boutique",   "en": "Shop", "es": "Tienda", "ru": "Магазин", "hi": "दुकान", "uk": "Магазин", "tr": "Mağaza", "ur": "دکان", "bn": "দোকান"},
    "kind.pro.short":          {"fr": "Pro",        "en": "Pro", "es": "Pro", "ru": "Проф.", "hi": "पेशेवर", "uk": "Профі", "tr": "Pro", "ur": "پیشہ ور", "bn": "পেশাদার"},
    "kind.recreational.short": {"fr": "Récréatif", "en": "Recreational", "es": "Recreativo", "ru": "Любитель", "hi": "शौकिया", "uk": "Аматор", "tr": "Hobi", "ur": "شوقیہ", "bn": "শখের"},
    "kind.school.short":       {"fr": "École",     "en": "School", "es": "Escuela", "ru": "Школа", "hi": "स्कूल", "uk": "Школа", "tr": "Okul", "ur": "اسکول", "bn": "স্কুল"},

    # ---- Landing : rejoindre — ecole
    "home.join.school.tag": {"fr": "École de formation", "en": "Training school", "es": "Escuela de formación", "ru": "Учебный центр", "hi": "प्रशिक्षण स्कूल", "uk": "Навчальна школа", "tr": "Eğitim okulu", "ur": "تربیتی ادارہ", "bn": "প্রশিক্ষণ স্কুল"},
    "home.join.school.h":   {"fr": "Je forme des pilotes", "en": "I train pilots", "es": "Formo pilotos", "ru": "Я обучаю пилотов", "hi": "मैं पायलटों को प्रशिक्षित करता हूँ", "uk": "Я навчаю пілотів", "tr": "Pilot yetiştiriyorum", "ur": "میں پائلٹ تربیت دیتا ہوں", "bn": "আমি পাইলট প্রশিক্ষণ দিই"},
    "home.join.school.p":   {"fr": "Votre école sur la carte : formations proposées (opérations de base, avancées, A2, STS…), coordonnées, avis des élèves devenus pilotes.",
                             "en": "Your school on the map: programmes offered (basic, advanced, A2, STS…), contact details, reviews from students who became pilots.",
                             "es": "Su escuela en el mapa: formaciones ofrecidas (operaciones básicas, avanzadas, A2, STS…), datos de contacto, valoraciones de los alumnos que se hicieron pilotos.",
                             "ru": "Ваша школа на карте: программы обучения (базовые, продвинутые операции, A2, STS…), контакты, отзывы учеников, ставших пилотами.",
                             "hi": "मानचित्र पर आपका स्कूल: प्रस्तावित पाठ्यक्रम (बुनियादी, उन्नत संचालन, A2, STS…), संपर्क विवरण, पायलट बने छात्रों की समीक्षाएँ।",
                             "uk": "Ваша школа на карті: пропоновані курси (базові операції, розширені, A2, STS…), контакти, відгуки учнів, які стали пілотами.",
                             "tr": "Okulunuz haritada: sunduğunuz eğitimler (temel operasyonlar, ileri düzey, A2, STS…), iletişim bilgileri, pilot olan öğrencilerin değerlendirmeleri.",
                             "ur": "آپ کا اسکول نقشے پر: پیش کردہ کورس (بنیادی، اعلیٰ، A2، STS وغیرہ)، رابطے کی تفصیل، اُن طلبہ کی آراء جو پائلٹ بن گئے۔",
                             "bn": "আপনার স্কুল মানচিত্রে: দেওয়া কোর্স (বেসিক, অ্যাডভান্সড, A2, STS ইত্যাদি), যোগাযোগের তথ্য, পাইলট হয়ে ওঠা শিক্ষার্থীদের রিভিউ।"},

    # ---- Common
    "country.common":      {"fr": "Fréquents", "en": "Common", "es": "Frecuentes", "ru": "Частые", "hi": "सामान्य", "uk": "Часті", "tr": "Sık kullanılanlar", "ur": "عام", "bn": "প্রায়শই"},
    "country.all":         {"fr": "Tous les pays", "en": "All countries", "es": "Todos los países", "ru": "Все страны", "hi": "सभी देश", "uk": "Усі країни", "tr": "Tüm ülkeler", "ur": "تمام ممالک", "bn": "সব দেশ"},
    "common.verified":     {"fr": "vérifié", "en": "verified", "es": "verificado", "ru": "проверено", "hi": "सत्यापित", "uk": "перевірено", "tr": "doğrulanmış", "ur": "تصدیق شدہ", "bn": "যাচাই করা"},
    "common.urgent":       {"fr": "urgent",  "en": "urgent", "es": "urgente", "ru": "срочно", "hi": "अत्यावश्यक", "uk": "терміново", "tr": "acil", "ur": "فوری", "bn": "জরুরি"},
    "common.new_pilot":    {"fr": "nouveau", "en": "new", "es": "nuevo", "ru": "новый", "hi": "नया", "uk": "новий", "tr": "yeni", "ur": "نیا", "bn": "নতুন"},
    "common.reviews":      {"fr": "{n} avis", "en": "{n} review(s)", "es": "{n} valoración(es)", "ru": "{n} отзыв(ов)", "hi": "{n} समीक्षा(एँ)", "uk": "{n} відгук(ів)", "tr": "{n} değerlendirme", "ur": "{n} آراء", "bn": "{n} রিভিউ"},
    "common.no_quote":     {"fr": "sur devis", "en": "on quote", "es": "según presupuesto", "ru": "по запросу", "hi": "कोटेशन पर", "uk": "за кошторисом", "tr": "teklif üzerine", "ur": "تخمینے پر", "bn": "দরপত্র অনুযায়ী"},
    "common.per_hour":     {"fr": "{amount} {currency}/h", "en": "{amount} {currency}/h", "es": "{amount} {currency}/h", "ru": "{amount} {currency}/h", "hi": "{amount} {currency}/h", "uk": "{amount} {currency}/год", "tr": "{amount} {currency}/sa", "ur": "{amount} {currency}/گھنٹہ", "bn": "{amount} {currency}/ঘণ্টা"},
    "common.km_away":      {"fr": "≈ {n} km", "en": "≈ {n} km", "es": "≈ {n} km", "ru": "≈ {n} km", "hi": "≈ {n} km", "uk": "≈ {n} км", "tr": "≈ {n} km", "ur": "≈ {n} کلومیٹر", "bn": "≈ {n} কিমি"},
    "common.see_all":      {"fr": "Voir tout →", "en": "See all →", "es": "Ver todo →", "ru": "Смотреть всё →", "hi": "सभी देखें →", "uk": "Переглянути все →", "tr": "Tümünü gör →", "ur": "سب دیکھیں →", "bn": "সব দেখুন →"},
    "common.required":     {"fr": "requis",   "en": "required", "es": "obligatorio", "ru": "обязательно", "hi": "आवश्यक", "uk": "обов'язково", "tr": "zorunlu", "ur": "لازمی", "bn": "আবশ্যক"},
    "common.optional":     {"fr": "optionnel","en": "optional", "es": "opcional", "ru": "необязательно", "hi": "वैकल्पिक", "uk": "необов'язково", "tr": "isteğe bağlı", "ur": "اختیاری", "bn": "ঐচ্ছিক"},
    "common.save":         {"fr": "Enregistrer", "en": "Save", "es": "Guardar", "ru": "Сохранить", "hi": "सहेजें", "uk": "Зберегти", "tr": "Kaydet", "ur": "محفوظ کریں", "bn": "সংরক্ষণ করুন"},
    "common.cancel":       {"fr": "Annuler",     "en": "Cancel", "es": "Cancelar", "ru": "Отмена", "hi": "रद्द करें", "uk": "Скасувати", "tr": "İptal", "ur": "منسوخ کریں", "bn": "বাতিল করুন"},
    "common.delete":       {"fr": "supprimer",   "en": "delete", "es": "eliminar", "ru": "удалить", "hi": "हटाएँ", "uk": "видалити", "tr": "sil", "ur": "حذف کریں", "bn": "মুছুন"},
    "common.country":      {"fr": "Pays", "en": "Country", "es": "País", "ru": "Страна", "hi": "देश", "uk": "Країна", "tr": "Ülke", "ur": "ملک", "bn": "দেশ"},
    "common.city":         {"fr": "Ville","en": "City", "es": "Ciudad", "ru": "Город", "hi": "शहर", "uk": "Місто", "tr": "Şehir", "ur": "شہر", "bn": "শহর"},
    "common.password":     {"fr": "Mot de passe", "en": "Password", "es": "Contraseña", "ru": "Пароль", "hi": "पासवर्ड", "uk": "Пароль", "tr": "Parola", "ur": "پاس ورڈ", "bn": "পাসওয়ার্ড"},
    "common.username":     {"fr": "Identifiant", "en": "Username", "es": "Usuario", "ru": "Имя пользователя", "hi": "उपयोगकर्ता नाम", "uk": "Ім'я користувача", "tr": "Kullanıcı adı", "ur": "صارف نام", "bn": "ইউজারনেম"},

    # ---- Login (page /connexion : templates/login.html)
    "login.title":      {"fr": "Connexion", "en": "Log in", "es": "Iniciar sesión", "ru": "Вход", "hi": "लॉग इन", "uk": "Вхід", "tr": "Giriş", "ur": "لاگ اِن", "bn": "লগ ইন"},
    "login.eyebrow": {"fr": "Connexion", "en": "Sign in", "es": "Iniciar sesión", "ru": "Вход", "hi": "साइन इन", "uk": "Вхід", "tr": "Giriş", "ur": "سائن اِن", "bn": "সাইন ইন"},
    # Titre coupe par un <em> : pre + em + post, aucun segment vide.
    "login.h1_pre": {"fr": "Content de vous ", "en": "Good to see you ", "es": "Nos alegra verle ", "ru": "Рады видеть вас ", "hi": "आपको फिर देखकर ", "uk": "Раді бачити вас ", "tr": "Sizi yeniden görmek ", "ur": "آپ کو دوبارہ دیکھ کر ", "bn": "আপনাকে আবার দেখে "},
    "login.h1_em": {"fr": "revoir", "en": "again", "es": "de nuevo", "ru": "снова", "hi": "खुशी हुई", "uk": "знову", "tr": "güzel", "ur": "خوشی ہوئی", "bn": "ভালো লাগল"},
    "login.h1_post":    {"fr": ".", "en": ".", "es": ".", "ru": ".", "hi": "।", "uk": ".", "tr": ".", "ur": "۔", "bn": "।"},
    # Chapeau coupe par le lien « L'Aube Étoilée » : pre + <a> + post.
    "login.lead_pre": {"fr": "Un seul identifiant pour AubePilot et tous les services", "en": "One login for AubePilot and every service of", "es": "Un solo identificador para AubePilot y todos los servicios de", "ru": "Один логин для AubePilot и всех сервисов", "hi": "AubePilot और सभी सेवाओं के लिए एक ही लॉगिन", "uk": "Один логін для AubePilot і всіх сервісів", "tr": "AubePilot ve tüm hizmetler için tek giriş:", "ur": "AubePilot اور تمام خدمات کے لیے ایک ہی لاگ اِن", "bn": "AubePilot ও সব পরিষেবার জন্য একটিই লগইন"},
    "login.lead_post": {"fr": ".", "en": ".", "es": ".", "ru": ".", "hi": "।", "uk": ".", "tr": ".", "ur": "۔", "bn": "।"},
    "login.bullet1": {"fr": "Votre identifiant est aussi votre adresse @aubemail.com.", "en": "Your username is also your @aubemail.com address.", "es": "Su identificador es también su dirección @aubemail.com.", "ru": "Ваш логин — это и ваш адрес @aubemail.com.", "hi": "आपका उपयोगकर्ता नाम ही आपका @aubemail.com पता है।", "uk": "Ваш логін — це і ваша адреса @aubemail.com.", "tr": "Kullanıcı adınız aynı zamanda @aubemail.com adresinizdir.", "ur": "آپ کا شناختی نام ہی آپ کا @aubemail.com پتہ ہے۔", "bn": "আপনার ইউজারনেমই আপনার @aubemail.com ঠিকানা।"},
    "login.bullet2": {"fr": "Mot de passe jamais stocké en clair ; vous restez connecté sur cet appareil.", "en": "Your password is never stored in clear text; you stay signed in on this device.", "es": "La contraseña nunca se guarda en claro; permanece conectado en este dispositivo.", "ru": "Пароль никогда не хранится в открытом виде; вы остаётесь в системе на этом устройстве.", "hi": "पासवर्ड कभी साफ़ पाठ में नहीं रखा जाता; आप इस डिवाइस पर लॉग इन रहते हैं।", "uk": "Пароль ніколи не зберігається у відкритому вигляді; ви лишаєтеся в системі на цьому пристрої.", "tr": "Parolanız asla düz metin olarak saklanmaz; bu cihazda oturumunuz açık kalır.", "ur": "پاس ورڈ کبھی صاف متن میں محفوظ نہیں ہوتا؛ آپ اس آلے پر لاگ اِن رہتے ہیں۔", "bn": "পাসওয়ার্ড কখনও প্লেইন টেক্সটে রাখা হয় না; এই ডিভাইসে আপনি লগইন থাকেন।"},
    "login.bullet3": {"fr": "Client, pilote ou les deux : vous changez de rôle depuis votre espace.", "en": "Client, pilot or both: switch roles from your dashboard.", "es": "Cliente, piloto o ambos: cambie de rol desde su espacio.", "ru": "Клиент, пилот или оба: роль меняется в личном кабинете.", "hi": "ग्राहक, पायलट या दोनों: अपने स्पेस से भूमिका बदलें।", "uk": "Клієнт, пілот або обидва: змінюйте роль у своєму кабінеті.", "tr": "Müşteri, pilot ya da her ikisi: rolünüzü alanınızdan değiştirin.", "ur": "کلائنٹ، پائلٹ یا دونوں: اپنی جگہ سے کردار بدلیں۔", "bn": "গ্রাহক, পাইলট বা দুটোই: আপনার স্পেস থেকে ভূমিকা বদলান।"},
    "login.h2":         {"fr": "Connexion", "en": "Log in", "es": "Iniciar sesión", "ru": "Вход", "hi": "लॉग इन", "uk": "Вхід", "tr": "Giriş", "ur": "لاگ اِن", "bn": "লগ ইন"},
    "login.section":    {"fr": "Identifiants", "en": "Credentials", "es": "Credenciales", "ru": "Учётные данные", "hi": "क्रेडेंशियल्स", "uk": "Облікові дані", "tr": "Kimlik bilgileri", "ur": "شناختی معلومات", "bn": "পরিচয়ের তথ্য"},
    "login.id_lbl":     {"fr": "Identifiant ou compte AubeMail",
                         "en": "Username or AubeMail account",
                         "es": "Usuario o cuenta AubeMail",
                         "ru": "Имя пользователя или аккаунт AubeMail",
                         "hi": "उपयोगकर्ता नाम या AubeMail खाता",
                         "uk": "Ім'я користувача або акаунт AubeMail",
                         "tr": "Kullanıcı adı veya AubeMail hesabı",
                         "ur": "صارف نام یا AubeMail اکاؤنٹ",
                         "bn": "ইউজারনেম বা AubeMail অ্যাকাউন্ট"},
    "login.pwd_lbl":    {"fr": "Mot de passe", "en": "Password", "es": "Contraseña", "ru": "Пароль", "hi": "पासवर्ड", "uk": "Пароль", "tr": "Parola", "ur": "پاس ورڈ", "bn": "পাসওয়ার্ড"},
    # Le « ? » (precede d'une espace insecable) reste dans le gabarit.
    "login.forgot":     {"fr": "Mot de passe oublié", "en": "Forgot password", "es": "Contraseña olvidada", "ru": "Забыли пароль", "hi": "पासवर्ड भूल गए", "uk": "Забули пароль", "tr": "Parolanızı mı unuttunuz", "ur": "پاس ورڈ بھول گئے", "bn": "পাসওয়ার্ড ভুলে গেছেন"},
    "login.btn": {"fr": "Se connecter", "en": "Sign in", "es": "Iniciar sesión", "ru": "Войти", "hi": "साइन इन करें", "uk": "Увійти", "tr": "Giriş yap", "ur": "سائن اِن کریں", "bn": "সাইন ইন করুন"},
    "login.alt":        {"fr": "Pas encore inscrit ?", "en": "Not signed up yet?", "es": "¿Aún no está registrado?", "ru": "Ещё не зарегистрированы?", "hi": "अभी तक साइन अप नहीं किया?", "uk": "Ще не зареєстровані?", "tr": "Henüz kayıt olmadınız mı?", "ur": "ابھی تک رجسٹرڈ نہیں؟", "bn": "এখনও নিবন্ধন করেননি?"},
    "login.alt_link": {"fr": "Créer un compte", "en": "Create an account", "es": "Crear una cuenta", "ru": "Создать аккаунт", "hi": "खाता बनाएँ", "uk": "Створити обліковий запис", "tr": "Hesap oluştur", "ur": "اکاؤنٹ بنائیں", "bn": "অ্যাকাউন্ট তৈরি করুন"},
    "login.pwd_hint":   {"fr": "Mot de passe géré par votre compte AubeMail.",
                         "en": "Password managed by your AubeMail account.",
                         "es": "Contraseña gestionada por su cuenta AubeMail.",
                         "ru": "Пароль управляется вашим аккаунтом AubeMail.",
                         "hi": "पासवर्ड आपके AubeMail खाते द्वारा प्रबंधित होता है।",
                         "uk": "Пароль керується вашим акаунтом AubeMail.",
                         "tr": "Parola AubeMail hesabınız tarafından yönetilir.",
                         "ur": "پاس ورڈ آپ کے AubeMail اکاؤنٹ سے چلتا ہے۔",
                         "bn": "পাসওয়ার্ড আপনার AubeMail অ্যাকাউন্ট থেকেই নিয়ন্ত্রিত।"},

    # ---- Contact (page /contact : templates/contact.html)
    "contact.h1_pre":   {"fr": "Une question ?", "en": "A question?", "es": "¿Una pregunta?", "ru": "Есть вопрос?", "hi": "कोई सवाल?", "uk": "Є запитання?", "tr": "Sorunuz mu var?", "ur": "کوئی سوال؟", "bn": "কোনো প্রশ্ন?"},
    "contact.h1_em":    {"fr": "On répond vite.", "en": "We answer fast.", "es": "Respondemos rápido.", "ru": "Мы отвечаем быстро.", "hi": "हम जल्दी जवाब देते हैं।", "uk": "Відповідаємо швидко.", "tr": "Hızlı yanıtlıyoruz.", "ur": "ہم جلد جواب دیتے ہیں۔", "bn": "আমরা দ্রুত উত্তর দিই।"},
    "contact.lead":     {"fr": "Clients, pilotes, écoles, boutiques, partenaires de location : écrivez-nous, on est du métier et on vous répond en français ou en anglais.",
                         "en": "Clients, pilots, schools, shops, rental partners: write to us — we know the trade and we reply in French or English.",
                         "es": "Clientes, pilotos, escuelas, tiendas, socios de alquiler: escríbanos, somos del oficio y le respondemos en francés o en inglés.",
                         "ru": "Клиенты, пилоты, школы, магазины, партнёры по аренде: напишите нам — мы в этой профессии и отвечаем на французском или английском.",
                         "hi": "ग्राहक, पायलट, स्कूल, दुकानें, किराया साझेदार: हमें लिखें — हम इस पेशे से हैं और फ़्रेंच या अंग्रेज़ी में जवाब देते हैं।",
                         "uk": "Клієнти, пілоти, школи, магазини, партнери з оренди: напишіть нам — ми з цієї галузі й відповідаємо французькою або англійською.",
                         "tr": "Müşteriler, pilotlar, okullar, mağazalar, kiralama ortakları: bize yazın — bu işin içindeyiz ve Fransızca ya da İngilizce yanıtlıyoruz.",
                         "ur": "کلائنٹ، پائلٹ، اسکول، دکانیں، کرائے کے شراکت دار: ہمیں لکھیں، ہم اِسی پیشے سے ہیں اور فرانسیسی یا انگریزی میں جواب دیتے ہیں۔",
                         "bn": "ক্লায়েন্ট, পাইলট, স্কুল, দোকান, ভাড়ার অংশীদার: আমাদের লিখুন, আমরা এই পেশারই লোক এবং ফরাসি বা ইংরেজিতে উত্তর দিই।"},
    "contact.bullet1":  {"fr": "Réponse sous {hours} h ouvrables.",
                         "en": "Reply within {hours} business hours.",
                         "es": "Respuesta en {hours} h hábiles.",
                         "ru": "Ответ в течение {hours} рабочих часов.",
                         "hi": "{hours} कार्य घंटों में उत्तर।",
                         "uk": "Відповідь протягом {hours} робочих годин.",
                         "tr": "{hours} iş saati içinde yanıt.",
                         "ur": "{hours} کاروباری گھنٹوں میں جواب۔",
                         "bn": "{hours} কর্মঘণ্টার মধ্যে উত্তর।"},
    "contact.bullet2":  {"fr": "Votre message est enregistré immédiatement et lu par une vraie personne ; la réponse arrive par courriel.",
                         "en": "Your message is recorded immediately and read by a real person; the answer comes by email.",
                         "es": "Su mensaje se registra de inmediato y lo lee una persona real; la respuesta llega por correo electrónico.",
                         "ru": "Ваше сообщение сохраняется сразу, и его читает живой человек; ответ придёт по электронной почте.",
                         "hi": "आपका संदेश तुरंत दर्ज होता है और उसे एक वास्तविक व्यक्ति पढ़ता है; उत्तर ईमेल से आता है।",
                         "uk": "Ваше повідомлення зберігається одразу, і його читає жива людина; відповідь надійде електронною поштою.",
                         "tr": "Mesajınız anında kaydedilir ve gerçek bir kişi tarafından okunur; yanıt e-postayla gelir.",
                         "ur": "آپ کا پیغام فوراً درج ہو جاتا ہے اور اُسے ایک حقیقی شخص پڑھتا ہے؛ جواب ای میل پر آتا ہے۔",
                         "bn": "আপনার বার্তা তখনই নথিভুক্ত হয় এবং একজন প্রকৃত মানুষ তা পড়েন; উত্তর আসে ইমেইলে।"},
    "contact.bullet3":  {"fr": "Litige sur une mission en cours ? Ouvrez-le directement depuis la réservation : il est traité en priorité.",
                         "en": "Dispute on an ongoing mission? Open it straight from the booking: it is handled first.",
                         "es": "¿Una disputa en una misión en curso? Ábrala directamente desde la reserva: se trata con prioridad.",
                         "ru": "Спор по текущему заданию? Откройте его прямо из брони — он рассматривается в первую очередь.",
                         "hi": "चल रहे मिशन पर विवाद? इसे सीधे बुकिंग से खोलें: इसे प्राथमिकता से निपटाया जाता है।",
                         "uk": "Спір щодо поточної місії? Відкрийте його просто з бронювання — його розглядають першочергово.",
                         "tr": "Devam eden bir görevde anlaşmazlık mı var? Doğrudan rezervasyondan açın: öncelikli olarak ele alınır.",
                         "ur": "کسی جاری مشن پر تنازع؟ اُسے سیدھا بکنگ سے کھولیں: وہ پہلے دیکھا جاتا ہے۔",
                         "bn": "চলমান কোনো মিশনে বিরোধ? সরাসরি বুকিং থেকেই খুলুন: সেটি আগে দেখা হয়।"},
    "contact.faq_link": {"fr": "Consultez d’abord la FAQ →", "en": "Check the FAQ first →", "es": "Consulte primero las preguntas frecuentes →", "ru": "Сначала загляните в FAQ →", "hi": "पहले FAQ देखें →", "uk": "Спершу перегляньте FAQ →", "tr": "Önce SSS bölümüne bakın →", "ur": "پہلے FAQ دیکھیں →", "bn": "আগে FAQ দেখুন →"},
    "contact.h2":       {"fr": "Écrire à l’équipe", "en": "Write to the team", "es": "Escribir al equipo", "ru": "Написать команде", "hi": "टीम को लिखें", "uk": "Написати команді", "tr": "Ekibe yazın", "ur": "ٹیم کو لکھیں", "bn": "টিমকে লিখুন"},
    "contact.name":     {"fr": "Votre nom", "en": "Your name", "es": "Su nombre", "ru": "Ваше имя", "hi": "आपका नाम", "uk": "Ваше ім'я", "tr": "Adınız", "ur": "آپ کا نام", "bn": "আপনার নাম"},
    "contact.email":    {"fr": "Votre courriel", "en": "Your email", "es": "Su correo electrónico", "ru": "Ваш адрес эл. почты", "hi": "आपका ईमेल", "uk": "Ваша електронна пошта", "tr": "E-postanız", "ur": "آپ کا ای میل", "bn": "আপনার ইমেইল"},
    "contact.topic":    {"fr": "Sujet", "en": "Topic", "es": "Asunto", "ru": "Тема", "hi": "विषय", "uk": "Тема", "tr": "Konu", "ur": "موضوع", "bn": "বিষয়"},
    "contact.topic_none": {"fr": "— choisir —", "en": "— pick one —", "es": "— elegir —", "ru": "— выберите —", "hi": "— चुनें —", "uk": "— оберіть —", "tr": "— seçin —", "ur": "— منتخب کریں —", "bn": "— বেছে নিন —"},
    "contact.message":  {"fr": "Votre message", "en": "Your message", "es": "Su mensaje", "ru": "Ваше сообщение", "hi": "आपका संदेश", "uk": "Ваше повідомлення", "tr": "Mesajınız", "ur": "آپ کا پیغام", "bn": "আপনার বার্তা"},
    "contact.message_ph": {"fr": "Décrivez votre besoin, la mission ou le souci rencontré. Un lien vers la mission ou le profil concerné aide beaucoup.",
                         "en": "Describe your need, the mission or the issue. A link to the mission or profile involved helps a lot.",
                         "es": "Describa su necesidad, la misión o el problema encontrado. Un enlace a la misión o al perfil implicado ayuda mucho.",
                         "ru": "Опишите вашу задачу, задание или возникшую проблему. Ссылка на задание или профиль очень помогает.",
                         "hi": "अपनी ज़रूरत, मिशन या आई हुई समस्या बताएँ। संबंधित मिशन या प्रोफ़ाइल का लिंक बहुत मदद करता है।",
                         "uk": "Опишіть вашу потребу, місію або проблему. Посилання на місію чи профіль дуже допомагає.",
                         "tr": "İhtiyacınızı, görevi veya karşılaştığınız sorunu anlatın. İlgili görev ya da profilin bağlantısı çok yardımcı olur.",
                         "ur": "اپنی ضرورت، مشن یا مسئلہ بیان کریں۔ متعلقہ مشن یا پروفائل کا لنک بہت مددگار ہوتا ہے۔",
                         "bn": "আপনার প্রয়োজন, মিশন বা সমস্যাটি লিখুন। সংশ্লিষ্ট মিশন বা প্রোফাইলের লিংক দিলে খুব সুবিধা হয়।"},
    "contact.submit":   {"fr": "Envoyer le message", "en": "Send message", "es": "Enviar el mensaje", "ru": "Отправить сообщение", "hi": "संदेश भेजें", "uk": "Надіслати повідомлення", "tr": "Mesajı gönder", "ur": "پیغام بھیجیں", "bn": "বার্তা পাঠান"},
    "contact.privacy_note": {"fr": "Vos coordonnées ne servent qu’à vous répondre (Loi 25 / RGPD).",
                         "en": "Your details are only used to reply to you (Law 25 / GDPR).",
                         "es": "Sus datos solo se utilizan para responderle (Ley 25 / RGPD).",
                         "ru": "Ваши контактные данные используются только для ответа вам (Закон 25 / GDPR).",
                         "hi": "आपकी जानकारी केवल आपको उत्तर देने के लिए उपयोग होती है (कानून 25 / GDPR)।",
                         "uk": "Ваші контактні дані використовуються лише для відповіді вам (Закон 25 / GDPR).",
                         "tr": "Bilgileriniz yalnızca size yanıt vermek için kullanılır (25 sayılı Yasa / GDPR).",
                         "ur": "آپ کی معلومات صرف آپ کو جواب دینے کے لیے استعمال ہوتی ہیں (قانون 25 / GDPR)۔",
                         "bn": "আপনার তথ্য কেবল আপনাকে উত্তর দিতেই ব্যবহৃত হয় (আইন 25 / GDPR)।"},

    # ---- FAQ (page /faq : templates/faq.html)
    "faq.lead":         {"fr": "Clients, pilotes, paiement, plateforme : tout ce qu’il faut savoir avant de décoller. Vous ne trouvez pas votre réponse ?",
                         "en": "Clients, pilots, payment, platform: everything you need to know before takeoff. Can’t find your answer?",
                         "es": "Clientes, pilotos, pago, plataforma: todo lo que hay que saber antes de despegar. ¿No encuentra su respuesta?",
                         "ru": "Клиенты, пилоты, оплата, платформа: всё, что нужно знать перед взлётом. Не нашли ответ?",
                         "hi": "ग्राहक, पायलट, भुगतान, प्लेटफ़ॉर्म: उड़ान भरने से पहले जानने योग्य सब कुछ। अपना उत्तर नहीं मिला?",
                         "uk": "Клієнти, пілоти, оплата, платформа: усе, що варто знати перед злетом. Не знайшли відповіді?",
                         "tr": "Müşteriler, pilotlar, ödeme, platform: kalkıştan önce bilmeniz gereken her şey. Yanıtınızı bulamadınız mı?",
                         "ur": "کلائنٹ، پائلٹ، ادائیگی، پلیٹ فارم: پرواز سے پہلے جو کچھ جاننا ضروری ہے۔ اپنا جواب نہیں مل رہا؟",
                         "bn": "ক্লায়েন্ট, পাইলট, অর্থপ্রদান, প্ল্যাটফর্ম: ওড়ার আগে যা জানা দরকার সব। উত্তর পাচ্ছেন না?"},
    "faq.lead_link":    {"fr": "Écrivez-nous →", "en": "Write to us →", "es": "Escríbanos →", "ru": "Напишите нам →", "hi": "हमें लिखें →", "uk": "Напишіть нам →", "tr": "Bize yazın →", "ur": "ہمیں لکھیں →", "bn": "আমাদের লিখুন →"},
    "faq.categories":   {"fr": "Catégories", "en": "Categories", "es": "Categorías", "ru": "Категории", "hi": "श्रेणियाँ", "uk": "Категорії", "tr": "Kategoriler", "ur": "زمرے", "bn": "বিভাগ"},
    "faq.contact_p":    {"fr": "Réponse sous {hours} h ouvrables, en français ou en anglais.",
                         "en": "Reply within {hours} business hours, in French or English.",
                         "es": "Respuesta en {hours} h hábiles, en francés o en inglés.",
                         "ru": "Ответ в течение {hours} рабочих часов, на французском или английском.",
                         "hi": "{hours} कार्य घंटों में उत्तर, फ़्रेंच या अंग्रेज़ी में।",
                         "uk": "Відповідь протягом {hours} робочих годин, французькою або англійською.",
                         "tr": "{hours} iş saati içinde, Fransızca veya İngilizce yanıt.",
                         "ur": "{hours} کاروباری گھنٹوں میں جواب، فرانسیسی یا انگریزی میں۔",
                         "bn": "{hours} কর্মঘণ্টার মধ্যে উত্তর, ফরাসি বা ইংরেজিতে।"},

    # ---- Écoles & organismes (page /ecoles : templates/schools.html)
    "schools.eyebrow":  {"fr": "Écoles & organismes de formation", "en": "Training schools & organisations", "es": "Escuelas y organismos de formación", "ru": "Школы и учебные организации", "hi": "प्रशिक्षण स्कूल और संस्थान", "uk": "Школи та навчальні організації", "tr": "Eğitim okulları ve kuruluşları", "ur": "تربیتی اسکول اور ادارے", "bn": "প্রশিক্ষণ স্কুল ও প্রতিষ্ঠান"},
    "schools.h1_pre":   {"fr": "Votre école,", "en": "Your school,", "es": "Su escuela,", "ru": "Ваша школа —", "hi": "आपका स्कूल,", "uk": "Ваша школа —", "tr": "Okulunuz,", "ur": "آپ کا اسکول،", "bn": "আপনার স্কুল,"},
    "schools.h1_em":    {"fr": "sur la carte.", "en": "on the map.", "es": "en el mapa.", "ru": "на карте.", "hi": "नक़्शे पर।", "uk": "на карті.", "tr": "haritada.", "ur": "نقشے پر۔", "bn": "মানচিত্রে।"},
    "schools.lead":     {"fr": "Écoles de pilotage, organismes de formation, centres d’examen : inscrivez votre organisme gratuitement. Votre fiche publique affiche vos formations, votre zone et vos coordonnées — et les futurs pilotes vous trouvent par code postal, comme ils trouvent un pilote.",
                         "en": "Flight schools, training organisations, exam centres: list your organisation for free. Your public page shows your programmes, area and contact details — and future pilots find you by postal code, just like they find a pilot.",
                         "es": "Escuelas de pilotaje, organismos de formación, centros de examen: inscriba su organismo gratis. Su ficha pública muestra sus formaciones, su zona y sus datos de contacto, y los futuros pilotos le encuentran por código postal, igual que encuentran a un piloto.",
                         "ru": "Лётные школы, учебные организации, экзаменационные центры: зарегистрируйте организацию бесплатно. Ваша публичная страница показывает программы, зону работы и контакты — и будущие пилоты находят вас по почтовому индексу, как находят пилота.",
                         "hi": "उड़ान स्कूल, प्रशिक्षण संस्थान, परीक्षा केंद्र: अपने संगठन को मुफ़्त में सूचीबद्ध करें। आपका सार्वजनिक पृष्ठ आपके पाठ्यक्रम, क्षेत्र और संपर्क दिखाता है — और भावी पायलट आपको पिन कोड से ढूँढ़ते हैं, ठीक वैसे ही जैसे वे पायलट ढूँढ़ते हैं।",
                         "uk": "Льотні школи, навчальні організації, екзаменаційні центри: зареєструйте свою організацію безкоштовно. Ваша публічна сторінка показує програми, зону роботи та контакти — і майбутні пілоти знаходять вас за поштовим індексом, як знаходять пілота.",
                         "tr": "Uçuş okulları, eğitim kuruluşları, sınav merkezleri: kuruluşunuzu ücretsiz kaydedin. Herkese açık sayfanız programlarınızı, bölgenizi ve iletişim bilgilerinizi gösterir — ve geleceğin pilotları sizi tıpkı bir pilotu bulur gibi posta koduyla bulur.",
                         "ur": "فلائٹ اسکول، تربیتی ادارے، امتحانی مراکز: اپنا ادارہ مفت درج کریں۔ آپ کے عوامی صفحے پر آپ کے کورس، علاقہ اور رابطے کی تفصیل نظر آتی ہے، اور آنے والے پائلٹ آپ کو پوسٹل کوڈ سے ویسے ہی ڈھونڈ لیتے ہیں جیسے کسی پائلٹ کو۔",
                         "bn": "ফ্লাইট স্কুল, প্রশিক্ষণ প্রতিষ্ঠান, পরীক্ষা কেন্দ্র: আপনার প্রতিষ্ঠান বিনামূল্যে তালিকাভুক্ত করুন। আপনার পাবলিক পাতায় থাকে আপনার কোর্স, এলাকা ও যোগাযোগের তথ্য, আর ভবিষ্যতের পাইলটরা আপনাকে পোস্টাল কোড দিয়েই খুঁজে নেন, ঠিক যেভাবে একজন পাইলটকে খোঁজেন।"},
    "schools.cta_register": {"fr": "Inscrire mon école", "en": "List my school", "es": "Inscribir mi escuela", "ru": "Зарегистрировать мою школу", "hi": "मेरा स्कूल सूचीबद्ध करें", "uk": "Зареєструвати мою школу", "tr": "Okulumu kaydet", "ur": "میرا اسکول درج کریں", "bn": "আমার স্কুল তালিকাভুক্ত করুন"},
    "schools.cta_map":  {"fr": "Voir les écoles sur la carte", "en": "See schools on the map", "es": "Ver las escuelas en el mapa", "ru": "Смотреть школы на карте", "hi": "नक़्शे पर स्कूल देखें", "uk": "Переглянути школи на карті", "tr": "Okulları haritada gör", "ur": "نقشے پر اسکول دیکھیں", "bn": "মানচিত্রে স্কুল দেখুন"},
    "schools.already_pilot": {"fr": "Déjà inscrit comme pilote ? Changez le « type de profil » en « École de formation » dans Mon profil pilote.",
                         "en": "Already listed as a pilot? Switch “profile type” to “Training school” in your pilot profile.",
                         "es": "¿Ya está inscrito como piloto? Cambie el «tipo de perfil» a «Escuela de formación» en su perfil de piloto.",
                         "ru": "Уже зарегистрированы как пилот? Смените «тип профиля» на «Учебная школа» в профиле пилота.",
                         "hi": "पहले से पायलट के रूप में पंजीकृत हैं? अपने पायलट प्रोफ़ाइल में «प्रोफ़ाइल प्रकार» को «प्रशिक्षण स्कूल» में बदलें।",
                         "uk": "Уже зареєстровані як пілот? Змініть «тип профілю» на «Навчальна школа» у профілі пілота.",
                         "tr": "Zaten pilot olarak kayıtlı mısınız? Pilot profilinizde “profil türü” alanını “Eğitim okulu” yapın.",
                         "ur": "پہلے سے پائلٹ کے طور پر درج ہیں؟ اپنے پائلٹ پروفائل میں «پروفائل کی قسم» بدل کر «تربیتی ادارہ» کر دیں۔",
                         "bn": "আগে থেকেই পাইলট হিসেবে তালিকাভুক্ত? আপনার পাইলট প্রোফাইলে «প্রোফাইলের ধরন» বদলে «প্রশিক্ষণ স্কুল» করুন।"},
    "schools.tile_title": {"fr": "CE QUE VOTRE FICHE AFFICHE", "en": "WHAT YOUR PAGE SHOWS", "es": "LO QUE MUESTRA SU FICHA", "ru": "ЧТО ПОКАЗЫВАЕТ ВАША СТРАНИЦА", "hi": "आपका पृष्ठ क्या दिखाता है", "uk": "ЩО ПОКАЗУЄ ВАША СТОРІНКА", "tr": "SAYFANIZ NELERİ GÖSTERİR", "ur": "آپ کے صفحے پر کیا نظر آتا ہے", "bn": "আপনার পাতায় যা দেখা যায়"},
    "schools.tile_1":   {"fr": "Nom de l’école en clair + badge « École »",
                         "en": "School name in full + “School” badge",
                         "es": "Nombre completo de la escuela + distintivo «Escuela»",
                         "ru": "Полное название школы + значок «Школа»",
                         "hi": "स्कूल का पूरा नाम + «स्कूल» बैज",
                         "uk": "Повна назва школи + значок «Школа»",
                         "tr": "Okulun tam adı + “Okul” rozeti",
                         "ur": "اسکول کا پورا نام + «اسکول» کا نشان",
                         "bn": "স্কুলের পুরো নাম + «স্কুল» ব্যাজ"},
    "schools.tile_2":   {"fr": "Formations proposées (opérations de base, avancées, A2, STS…)",
                         "en": "Programmes offered (basic, advanced, A2, STS…)",
                         "es": "Formaciones ofrecidas (operaciones básicas, avanzadas, A2, STS…)",
                         "ru": "Предлагаемые программы (базовые и продвинутые операции, A2, STS…)",
                         "hi": "प्रस्तावित पाठ्यक्रम (बुनियादी, उन्नत संचालन, A2, STS…)",
                         "uk": "Пропоновані програми (базові та просунуті операції, A2, STS…)",
                         "tr": "Sunulan programlar (temel, ileri operasyonlar, A2, STS…)",
                         "ur": "پیش کردہ کورس (بنیادی، اعلیٰ، A2، STS وغیرہ)",
                         "bn": "দেওয়া কোর্স (বেসিক, অ্যাডভান্সড, A2, STS ইত্যাদি)"},
    "schools.tile_3":   {"fr": "Marqueur vert sur la carte interactive", "en": "Green marker on the interactive map", "es": "Marcador verde en el mapa interactivo", "ru": "Зелёный маркер на интерактивной карте", "hi": "इंटरैक्टिव नक़्शे पर हरा मार्कर", "uk": "Зелений маркер на інтерактивній карті", "tr": "Etkileşimli haritada yeşil işaretçi", "ur": "متعامل نقشے پر سبز نشان", "bn": "ইন্টারঅ্যাকটিভ মানচিত্রে সবুজ মার্কার"},
    "schools.tile_4":   {"fr": "Site web, ville, langues, photos", "en": "Website, city, languages, photos", "es": "Sitio web, ciudad, idiomas, fotos", "ru": "Сайт, город, языки, фото", "hi": "वेबसाइट, शहर, भाषाएँ, तस्वीरें", "uk": "Сайт, місто, мови, фото", "tr": "Web sitesi, şehir, diller, fotoğraflar", "ur": "ویب سائٹ، شہر، زبانیں، تصاویر", "bn": "ওয়েবসাইট, শহর, ভাষা, ছবি"},
    "schools.tile_5":   {"fr": "Demandes reçues directement sur la plateforme", "en": "Requests received right on the platform", "es": "Solicitudes recibidas directamente en la plataforma", "ru": "Заявки приходят прямо на платформу", "hi": "अनुरोध सीधे प्लेटफ़ॉर्म पर प्राप्त", "uk": "Запити надходять прямо на платформу", "tr": "Talepler doğrudan platform üzerinden gelir", "ur": "درخواستیں سیدھی پلیٹ فارم پر موصول", "bn": "অনুরোধ সরাসরি প্ল্যাটফর্মেই আসে"},
    "schools.tile_6":   {"fr": "Avis des élèves après prestation", "en": "Student reviews after a booking", "es": "Opiniones de los alumnos tras la prestación", "ru": "Отзывы учеников после занятия", "hi": "सेवा के बाद छात्रों की समीक्षाएँ", "uk": "Відгуки учнів після заняття", "tr": "Hizmet sonrası öğrenci değerlendirmeleri", "ur": "بکنگ کے بعد طلبہ کی آراء", "bn": "বুকিংয়ের পরে শিক্ষার্থীদের রিভিউ"},
    "schools.steps_h":  {"fr": "Trois étapes, gratuit.", "en": "Three steps, free.", "es": "Tres pasos, gratis.", "ru": "Три шага, бесплатно.", "hi": "तीन चरण, मुफ़्त।", "uk": "Три кроки, безкоштовно.", "tr": "Üç adım, ücretsiz.", "ur": "تین مرحلے، مفت۔", "bn": "তিনটি ধাপ, বিনামূল্যে।"},
    "schools.step1_h":  {"fr": "Créez le compte de l’organisme", "en": "Create the organisation account", "es": "Cree la cuenta del organismo", "ru": "Создайте аккаунт организации", "hi": "संगठन का खाता बनाएँ", "uk": "Створіть акаунт організації", "tr": "Kuruluş hesabını oluşturun", "ur": "ادارے کا اکاؤنٹ بنائیں", "bn": "প্রতিষ্ঠানের অ্যাকাউন্ট তৈরি করুন"},
    "schools.step1_p":  {"fr": "Choisissez « École de formation » à l’inscription : nom de l’école, site web et formations proposées dès le départ.",
                         "en": "Pick “Training school” at signup: school name, website and programmes right away.",
                         "es": "Elija «Escuela de formación» al inscribirse: nombre de la escuela, sitio web y formaciones desde el principio.",
                         "ru": "Выберите «Учебная школа» при регистрации: название школы, сайт и программы сразу же.",
                         "hi": "पंजीकरण के समय «प्रशिक्षण स्कूल» चुनें: स्कूल का नाम, वेबसाइट और पाठ्यक्रम शुरू से ही।",
                         "uk": "Оберіть «Навчальна школа» під час реєстрації: назва школи, сайт і програми одразу.",
                         "tr": "Kayıtta “Eğitim okulu” seçin: okul adı, web sitesi ve programlar en baştan.",
                         "ur": "رجسٹریشن کے وقت «تربیتی ادارہ» چنیں: اسکول کا نام، ویب سائٹ اور کورس فوراً درج کریں۔",
                         "bn": "নিবন্ধনের সময় «প্রশিক্ষণ স্কুল» বেছে নিন: স্কুলের নাম, ওয়েবসাইট ও কোর্স সঙ্গে সঙ্গেই দিন।"},
    "schools.step2_h":  {"fr": "Complétez la fiche", "en": "Complete the page", "es": "Complete la ficha", "ru": "Заполните страницу", "hi": "पृष्ठ पूरा करें", "uk": "Заповніть сторінку", "tr": "Sayfayı tamamlayın", "ur": "صفحہ مکمل کریں", "bn": "পাতাটি সম্পূর্ণ করুন"},
    "schools.step2_p":  {"fr": "Base d’opération (pour la carte et la recherche par code postal), accroche, photos, langues, accréditations de vos formateurs.",
                         "en": "Home base (for the map and postal-code search), tagline, photos, languages, your instructors’ credentials.",
                         "es": "Base de operaciones (para el mapa y la búsqueda por código postal), lema, fotos, idiomas, acreditaciones de sus formadores.",
                         "ru": "База (для карты и поиска по почтовому индексу), слоган, фото, языки, квалификации ваших инструкторов.",
                         "hi": "संचालन का आधार (नक़्शे और पिन कोड खोज के लिए), टैगलाइन, तस्वीरें, भाषाएँ, आपके प्रशिक्षकों की योग्यताएँ।",
                         "uk": "База (для карти й пошуку за поштовим індексом), слоган, фото, мови, кваліфікації ваших інструкторів.",
                         "tr": "Ana üs (harita ve posta kodu araması için), slogan, fotoğraflar, diller, eğitmenlerinizin yeterlilikleri.",
                         "ur": "مرکزی مقام (نقشے اور پوسٹل کوڈ سے تلاش کے لیے)، تعارفی جملہ، تصاویر، زبانیں، آپ کے استادوں کی اسناد۔",
                         "bn": "মূল ঘাঁটি (মানচিত্র ও পোস্টাল কোড অনুসন্ধানের জন্য), পরিচয়বাক্য, ছবি, ভাষা, আপনার প্রশিক্ষকদের সনদ।"},
    "schools.step3_h":  {"fr": "Recevez les demandes", "en": "Receive requests", "es": "Reciba las solicitudes", "ru": "Получайте заявки", "hi": "अनुरोध प्राप्त करें", "uk": "Отримуйте запити", "tr": "Talepleri alın", "ur": "درخواستیں وصول کریں", "bn": "অনুরোধ গ্রহণ করুন"},
    "schools.step3_p":  {"fr": "Les futurs pilotes vous contactent depuis votre fiche ; devis, échanges et paiement sécurisé se font sur la plateforme si vous le souhaitez.",
                         "en": "Future pilots contact you from your page; quotes, messaging and secure payment happen on the platform if you wish.",
                         "es": "Los futuros pilotos le contactan desde su ficha; presupuestos, mensajes y pago seguro se hacen en la plataforma si lo desea.",
                         "ru": "Будущие пилоты связываются с вами со страницы; сметы, переписка и безопасная оплата проходят на платформе, если хотите.",
                         "hi": "भावी पायलट आपके पृष्ठ से आपसे संपर्क करते हैं; चाहें तो कोटेशन, बातचीत और सुरक्षित भुगतान प्लेटफ़ॉर्म पर होते हैं।",
                         "uk": "Майбутні пілоти зв'язуються з вами зі сторінки; кошториси, листування та безпечна оплата — на платформі, якщо бажаєте.",
                         "tr": "Geleceğin pilotları sayfanızdan sizinle iletişime geçer; isterseniz teklifler, yazışmalar ve güvenli ödeme platformda gerçekleşir.",
                         "ur": "آنے والے پائلٹ آپ کے صفحے سے رابطہ کرتے ہیں؛ اگر آپ چاہیں تو تخمینے، پیغام رسانی اور محفوظ ادائیگی پلیٹ فارم پر ہی ہوتی ہے۔",
                         "bn": "ভবিষ্যতের পাইলটরা আপনার পাতা থেকেই যোগাযোগ করেন; আপনি চাইলে দরপত্র, মেসেজিং ও নিরাপদ অর্থপ্রদান প্ল্যাটফর্মেই হয়।"},
    "schools.listed_eyebrow": {"fr": "Déjà dans le réseau", "en": "Already in the network", "es": "Ya en la red", "ru": "Уже в сети", "hi": "पहले से नेटवर्क में", "uk": "Уже в мережі", "tr": "Zaten ağda", "ur": "پہلے سے نیٹ ورک میں", "bn": "ইতিমধ্যেই নেটওয়ার্কে"},
    "schools.listed_h": {"fr": "Les écoles inscrites.", "en": "Listed schools.", "es": "Las escuelas inscritas.", "ru": "Зарегистрированные школы.", "hi": "सूचीबद्ध स्कूल।", "uk": "Зареєстровані школи.", "tr": "Kayıtlı okullar.", "ur": "درج شدہ اسکول۔", "bn": "তালিকাভুক্ত স্কুল।"},
    "schools.listed_all": {"fr": "Toutes les écoles →", "en": "All schools →", "es": "Todas las escuelas →", "ru": "Все школы →", "hi": "सभी स्कूल →", "uk": "Усі школи →", "tr": "Tüm okullar →", "ur": "تمام اسکول →", "bn": "সব স্কুল →"},
    "schools.card_badge": {"fr": "ÉCOLE", "en": "SCHOOL", "es": "ESCUELA", "ru": "ШКОЛА", "hi": "स्कूल", "uk": "ШКОЛА", "tr": "OKUL", "ur": "اسکول", "bn": "স্কুল"},
    "schools.card_reviews": {"fr": "{n} avis", "en": "{n} reviews", "es": "{n} opiniones", "ru": "{n} отзывов", "hi": "{n} समीक्षाएँ", "uk": "{n} відгуків", "tr": "{n} değerlendirme", "ur": "{n} آراء", "bn": "{n} রিভিউ"},
    "schools.card_new": {"fr": "nouvelle", "en": "new", "es": "nueva", "ru": "новая", "hi": "नई", "uk": "нова", "tr": "yeni", "ur": "نیا", "bn": "নতুন"},
    "schools.card_training": {"fr": "formations", "en": "training", "es": "formaciones", "ru": "обучение", "hi": "प्रशिक्षण", "uk": "навчання", "tr": "eğitim", "ur": "کورس", "bn": "কোর্স"},
    "schools.empty_h":  {"fr": "Aucune école inscrite pour le moment.", "en": "No school listed yet.", "es": "Ninguna escuela inscrita por el momento.", "ru": "Пока нет зарегистрированных школ.", "hi": "अभी तक कोई स्कूल सूचीबद्ध नहीं।", "uk": "Поки що жодної зареєстрованої школи.", "tr": "Henüz kayıtlı okul yok.", "ur": "ابھی کوئی اسکول درج نہیں۔", "bn": "এখনও কোনো স্কুল তালিকাভুক্ত নয়।"},
    "schools.empty_p":  {"fr": "Soyez le premier organisme de formation du réseau — l’inscription prend deux minutes.",
                         "en": "Be the network’s first training organisation — signing up takes two minutes.",
                         "es": "Sea el primer organismo de formación de la red: la inscripción lleva dos minutos.",
                         "ru": "Станьте первой учебной организацией сети — регистрация занимает две минуты.",
                         "hi": "नेटवर्क का पहला प्रशिक्षण संस्थान बनें — पंजीकरण में दो मिनट लगते हैं।",
                         "uk": "Станьте першою навчальною організацією мережі — реєстрація займає дві хвилини.",
                         "tr": "Ağın ilk eğitim kuruluşu olun — kayıt iki dakika sürer.",
                         "ur": "نیٹ ورک کا پہلا تربیتی ادارہ بنیں، رجسٹریشن میں دو منٹ لگتے ہیں۔",
                         "bn": "নেটওয়ার্কের প্রথম প্রশিক্ষণ প্রতিষ্ঠান হোন, নিবন্ধনে দুই মিনিট লাগে।"},
    "schools.contact_h": {"fr": "Parlez-nous de votre organisme.", "en": "Tell us about your organisation.", "es": "Háblenos de su organismo.", "ru": "Расскажите нам о вашей организации.", "hi": "हमें अपने संगठन के बारे में बताएँ।", "uk": "Розкажіть нам про вашу організацію.", "tr": "Bize kuruluşunuzdan söz edin.", "ur": "اپنے ادارے کے بارے میں ہمیں بتائیں۔", "bn": "আপনার প্রতিষ্ঠানের কথা আমাদের জানান।"},
    "schools.contact_p": {"fr": "Plusieurs campus, un besoin particulier, un partenariat ? Écrivez-nous, on répond sous {hours} h ouvrables.",
                         "en": "Several campuses, a specific need, a partnership? Write to us, we reply within {hours} business hours.",
                         "es": "¿Varios campus, una necesidad concreta, una alianza? Escríbanos, respondemos en {hours} h hábiles.",
                         "ru": "Несколько кампусов, особая задача, партнёрство? Напишите нам, ответим в течение {hours} рабочих часов.",
                         "hi": "कई कैंपस, कोई ख़ास ज़रूरत, साझेदारी? हमें लिखें, हम {hours} कार्य घंटों में उत्तर देते हैं।",
                         "uk": "Кілька кампусів, особлива потреба, партнерство? Напишіть нам, відповідаємо протягом {hours} робочих годин.",
                         "tr": "Birden fazla kampüs, özel bir ihtiyaç, bir ortaklık mı? Bize yazın, {hours} iş saati içinde yanıtlıyoruz.",
                         "ur": "کئی کیمپس، کوئی خاص ضرورت، کوئی شراکت داری؟ ہمیں لکھیں، ہم {hours} کاروباری گھنٹوں میں جواب دیتے ہیں۔",
                         "bn": "কয়েকটি ক্যাম্পাস, বিশেষ কোনো প্রয়োজন, কোনো অংশীদারিত্ব? আমাদের লিখুন, আমরা {hours} কর্মঘণ্টার মধ্যে উত্তর দিই।"},

    # ---- Register
    "reg.title":     {"fr": "Rejoindre, AubePilot", "en": "Join, AubePilot", "es": "Unirse, AubePilot", "ru": "Присоединиться, AubePilot", "hi": "शामिल हों, AubePilot", "uk": "Приєднатися, AubePilot", "tr": "Katıl, AubePilot", "ur": "شامل ہوں، AubePilot", "bn": "যোগ দিন, AubePilot"},
    "reg.eyebrow":   {"fr": "Rejoindre le réseau", "en": "Join the network", "es": "Unirse a la red", "ru": "Присоединиться к сети", "hi": "नेटवर्क से जुड़ें", "uk": "Приєднатися до мережі", "tr": "Ağa katılın", "ur": "نیٹ ورک میں شامل ہوں", "bn": "নেটওয়ার্কে যোগ দিন"},
    "reg.h1":        {"fr": "Embarquez dans l'équipage.", "en": "Step into the crew.", "es": "Súbase a la tripulación.", "ru": "Присоединяйтесь к экипажу.", "hi": "चालक दल में शामिल हों।", "uk": "Приєднуйтеся до екіпажу.", "tr": "Ekibe katılın.", "ur": "عملے میں شامل ہو جائیں۔", "bn": "ক্রুতে যোগ দিন।"},
    "reg.h1_em":     {"fr": "l'équipage", "en": "the crew", "es": "la tripulación", "ru": "экипаж", "hi": "चालक दल", "uk": "екіпажу", "tr": "Ekibe", "ur": "عملے", "bn": "ক্রুতে"},
    "reg.lead":      {"fr": "Que vous cherchiez un pilote ou que vous le soyez, vous gardez un seul compte AubePilot. Bascule entre les rôles à tout moment depuis votre espace.",
                       "en": "Whether you're looking for a pilot or you are one, you keep one AubePilot account. Switch roles anytime from your dashboard.",
                       "es": "Ya sea que busque un piloto o que lo sea, mantiene una sola cuenta de AubePilot. Cambie de rol en cualquier momento desde su panel.",
                       "ru": "Ищете ли вы пилота или сами им являетесь — у вас один аккаунт AubePilot. Переключайтесь между ролями в любой момент из кабинета.",
                       "hi": "चाहे आप पायलट खोज रहे हों या स्वयं पायलट हों, आपके पास एक ही AubePilot खाता रहता है। अपने डैशबोर्ड से कभी भी भूमिकाएँ बदलें।",
                       "uk": "Шукаєте ви пілота чи самі ним є — у вас лишається один акаунт AubePilot. Перемикайтеся між ролями будь-коли у своєму кабінеті.",
                       "tr": "İster pilot arıyor olun ister kendiniz pilot olun, tek bir AubePilot hesabınız olur. Rolleri panelinizden dilediğiniz zaman değiştirin.",
                       "ur": "چاہے آپ پائلٹ ڈھونڈ رہے ہوں یا خود پائلٹ ہوں، آپ کا AubePilot اکاؤنٹ ایک ہی رہتا ہے۔ اپنے ڈیش بورڈ سے جب چاہیں کردار بدل لیں۔",
                       "bn": "আপনি পাইলট খুঁজছেন হোক বা নিজেই পাইলট, আপনার AubePilot অ্যাকাউন্ট একটিই থাকে। ড্যাশবোর্ড থেকে যখন খুশি ভূমিকা বদলান।"},
    "reg.bullet1":   {"fr": "Compte unique pour publier et piloter, sans abonnement.",
                       "en": "Single account to post and fly, no subscription.",
                       "es": "Cuenta única para publicar y pilotar, sin suscripción.",
                       "ru": "Единый аккаунт для публикаций и полётов, без подписки.",
                       "hi": "पोस्ट करने और उड़ान भरने के लिए एक ही खाता, बिना सदस्यता।",
                       "uk": "Один акаунт, щоб публікувати й літати, без підписки.",
                       "tr": "Yayınlamak ve uçmak için tek hesap, abonelik yok.",
                       "ur": "کام دینے اور اُڑانے کے لیے ایک ہی اکاؤنٹ، بغیر سبسکرپشن کے۔",
                       "bn": "কাজ দেওয়া ও ওড়ানো, দুইয়ের জন্যই একটি অ্যাকাউন্ট, কোনো সাবস্ক্রিপশন ছাড়াই।"},
    "reg.bullet2":   {"fr": "Vos brevets et certifications mis en avant, DGAC, EASA, TC, FAA, ASECNA.",
                       "en": "Your licenses and certifications highlighted, DGAC, EASA, TC, FAA, ASECNA.",
                       "es": "Sus licencias y certificaciones destacadas, DGAC, EASA, TC, FAA, ASECNA.",
                       "ru": "Ваши удостоверения и сертификаты на видном месте: DGAC, EASA, TC, FAA, ASECNA.",
                       "hi": "आपके लाइसेंस और प्रमाणपत्र प्रमुखता से, DGAC, EASA, TC, FAA, ASECNA।",
                       "uk": "Ваші посвідчення та сертифікати на видноті: DGAC, EASA, TC, FAA, ASECNA.",
                       "tr": "Lisanslarınız ve sertifikalarınız öne çıkar: DGAC, EASA, TC, FAA, ASECNA.",
                       "ur": "آپ کے لائسنس اور اسناد نمایاں: DGAC، EASA، TC، FAA، ASECNA۔",
                       "bn": "আপনার লাইসেন্স ও সনদ সামনে: DGAC, EASA, TC, FAA, ASECNA।"},
    "reg.bullet3":   {"fr": "Recherche géolocalisée mondiale : Europe, Amérique, Maghreb, Afrique, Russie, Asie-Pacifique, Moyen-Orient.",
                       "en": "Worldwide geo-located search: Europe, Americas, Maghreb, Africa, Russia, Asia-Pacific, Middle East.",
                       "es": "Búsqueda geolocalizada mundial: Europa, América, Magreb, África, Rusia, Asia-Pacífico, Oriente Medio.",
                       "ru": "Глобальный геопоиск: Европа, Америка, Магриб, Африка, Россия, Азиатско-Тихоокеанский регион, Ближний Восток.",
                       "hi": "दुनिया भर में जियो-लोकेटेड खोज: यूरोप, अमेरिका, माघरेब, अफ़्रीका, रूस, एशिया-प्रशांत, मध्य पूर्व।",
                       "uk": "Геолокований пошук по всьому світу: Європа, Америка, Магриб, Африка, Росія, Азійсько-Тихоокеанський регіон, Близький Схід.",
                       "tr": "Dünya çapında konum tabanlı arama: Avrupa, Amerika kıtası, Mağrip, Afrika, Rusya, Asya-Pasifik, Orta Doğu.",
                       "ur": "دنیا بھر میں مقام کی بنیاد پر تلاش: یورپ، امریکہ، مغرب عربی، افریقہ، روس، ایشیا پیسیفک، مشرقِ وسطیٰ۔",
                       "bn": "বিশ্বজুড়ে অবস্থানভিত্তিক অনুসন্ধান: ইউরোপ, আমেরিকা, মাগরেব, আফ্রিকা, রাশিয়া, এশিয়া-প্যাসিফিক, মধ্যপ্রাচ্য।"},
    "reg.bullet4":   {"fr": "Commission plateforme uniquement sur missions livrées ({fee} %).",
                       "en": "Platform fee only on delivered missions ({fee}%).",
                       "es": "Comisión de la plataforma solo en misiones entregadas ({fee} %).",
                       "ru": "Комиссия платформы только за выполненные задания ({fee} %).",
                       "hi": "प्लेटफ़ॉर्म शुल्क केवल पूर्ण किए गए मिशनों पर ({fee} %)।",
                       "uk": "Комісія платформи лише за виконані місії ({fee} %).",
                       "tr": "Platform komisyonu yalnızca teslim edilen görevlerden (%{fee}).",
                       "ur": "پلیٹ فارم فیس صرف مکمل شدہ مشن پر ({fee}%)۔",
                       "bn": "প্ল্যাটফর্ম ফি কেবল সম্পন্ন মিশনেই ({fee}%)।"},
    "reg.bullet5":   {"fr": "Auth partagée avec l'écosystème L'Aube Étoilée.",
                       "en": "Shared auth with the L'Aube Étoilée ecosystem.",
                       "es": "Autenticación compartida con el ecosistema L'Aube Étoilée.",
                       "ru": "Общий вход с экосистемой L'Aube Étoilée.",
                       "hi": "L'Aube Étoilée इकोसिस्टम के साथ साझा प्रमाणीकरण।",
                       "uk": "Спільна автентифікація з екосистемою L'Aube Étoilée.",
                       "tr": "L'Aube Étoilée ekosistemiyle ortak kimlik doğrulaması.",
                       "ur": "L'Aube Étoilée کے ماحول کے ساتھ مشترکہ لاگ اِن۔",
                       "bn": "L'Aube Étoilée ইকোসিস্টেমের সঙ্গে যৌথ লগইন।"},
    "reg.h2":        {"fr": "Créer mon compte", "en": "Create my account", "es": "Crear mi cuenta", "ru": "Создать аккаунт", "hi": "मेरा खाता बनाएँ", "uk": "Створити акаунт", "tr": "Hesabımı oluştur", "ur": "میرا اکاؤنٹ بنائیں", "bn": "আমার অ্যাকাউন্ট তৈরি করুন"},
    "reg.role":      {"fr": "Mon rôle au décollage", "en": "My role at takeoff", "es": "Mi rol al despegar", "ru": "Моя роль на старте", "hi": "उड़ान भरते समय मेरी भूमिका", "uk": "Моя роль на старті", "tr": "Kalkıştaki rolüm", "ur": "پرواز کے آغاز پر میرا کردار", "bn": "শুরুতে আমার ভূমিকা"},
    "reg.role.client":      {"fr": "Je cherche un pilote", "en": "I'm looking for a pilot", "es": "Busco un piloto", "ru": "Я ищу пилота", "hi": "मुझे एक पायलट चाहिए", "uk": "Я шукаю пілота", "tr": "Pilot arıyorum", "ur": "مجھے پائلٹ چاہیے", "bn": "আমি পাইলট খুঁজছি"},
    "reg.role.client.desc": {"fr": "Je publie des missions et je sélectionne mon pilote.",
                              "en": "I post missions and pick my drone pilot.",
                              "es": "Publico misiones y elijo mi piloto de drones.",
                              "ru": "Я публикую задания и выбираю пилота дрона.",
                              "hi": "मैं मिशन पोस्ट करता हूँ और अपना ड्रोन पायलट चुनता हूँ।",
                              "uk": "Я публікую місії й обираю свого пілота.",
                              "tr": "Görev yayınlar ve pilotumu seçerim.",
                              "ur": "میں مشن شائع کرتا ہوں اور اپنا ڈرون پائلٹ چنتا ہوں۔",
                              "bn": "আমি মিশন প্রকাশ করি এবং আমার ড্রোন পাইলট বেছে নিই।"},
    "reg.role.pilot":       {"fr": "Je suis pilote", "en": "I'm a drone pilot", "es": "Soy piloto de drones", "ru": "Я пилот дрона", "hi": "मैं ड्रोन पायलट हूँ", "uk": "Я пілот", "tr": "Ben pilotum", "ur": "میں ڈرون پائلٹ ہوں", "bn": "আমি ড্রোন পাইলট"},
    "reg.role.pilot.desc":  {"fr": "Je présente mes brevets, ma flotte et je soumissionne.",
                              "en": "I list my licenses, my fleet and I bid.",
                              "es": "Presento mis licencias, mi flota y hago ofertas.",
                              "ru": "Я указываю свои удостоверения, парк и подаю предложения.",
                              "hi": "मैं अपने लाइसेंस, अपना बेड़ा प्रस्तुत करता हूँ और बोली लगाता हूँ।",
                              "uk": "Я показую свої посвідчення, свій парк дронів і подаю пропозиції.",
                              "tr": "Lisanslarımı ve filomu sergiler, teklif veririm.",
                              "ur": "میں اپنے لائسنس اور بیڑا درج کرتا ہوں اور بولی لگاتا ہوں۔",
                              "bn": "আমি আমার লাইসেন্স ও বহর তুলে ধরি এবং দর দিই।"},
    "reg.role.both":        {"fr": "Les deux", "en": "Both", "es": "Ambos", "ru": "Оба", "hi": "दोनों", "uk": "Обидві ролі", "tr": "İkisi de", "ur": "دونوں", "bn": "দুই-ই"},
    "reg.role.both.desc":   {"fr": "Je commande et j'opère selon les jours.",
                              "en": "I order and I operate, depending on the day.",
                              "es": "Encargo y opero según el día.",
                              "ru": "Заказываю и выполняю — в зависимости от дня.",
                              "hi": "दिन के अनुसार मैं ऑर्डर करता हूँ और संचालन भी करता हूँ।",
                              "uk": "Я замовляю і я літаю, залежно від дня.",
                              "tr": "Duruma göre hem sipariş veririm hem uçarım.",
                              "ur": "دن کے حساب سے میں کام دیتا بھی ہوں اور کرتا بھی ہوں۔",
                              "bn": "দিন বুঝে আমি কাজ দিই এবং কাজও করি।"},
    "reg.identity":  {"fr": "Identité", "en": "Identity", "es": "Identidad", "ru": "Личные данные", "hi": "पहचान", "uk": "Особисті дані", "tr": "Kimlik", "ur": "شناخت", "bn": "পরিচয়"},
    "reg.fullname":  {"fr": "Nom et prénom", "en": "Full name", "es": "Nombre y apellidos", "ru": "Имя и фамилия", "hi": "पूरा नाम", "uk": "Ім'я та прізвище", "tr": "Ad ve soyad", "ur": "پورا نام", "bn": "পুরো নাম"},
    "reg.username":  {"fr": "Identifiant",   "en": "Username", "es": "Usuario", "ru": "Имя пользователя", "hi": "उपयोगकर्ता नाम", "uk": "Ім'я користувача", "tr": "Kullanıcı adı", "ur": "صارف نام", "bn": "ইউজারনেম"},
    "reg.pwd":       {"fr": "Mot de passe",  "en": "Password", "es": "Contraseña", "ru": "Пароль", "hi": "पासवर्ड", "uk": "Пароль", "tr": "Parola", "ur": "پاس ورڈ", "bn": "পাসওয়ার্ড"},
    "reg.confirm":   {"fr": "Confirmer le mot de passe", "en": "Confirm password", "es": "Confirmar la contraseña", "ru": "Подтвердите пароль", "hi": "पासवर्ड की पुष्टि करें", "uk": "Підтвердьте пароль", "tr": "Parolayı doğrulayın", "ur": "پاس ورڈ کی تصدیق", "bn": "পাসওয়ার্ড নিশ্চিত করুন"},
    "reg.phone":     {"fr": "Téléphone",     "en": "Phone", "es": "Teléfono", "ru": "Телефон", "hi": "फ़ोन", "uk": "Телефон", "tr": "Telefon", "ur": "فون", "bn": "ফোন"},
    "reg.email_lbl": {"fr": "Email AubeMail","en": "AubeMail email", "es": "Correo AubeMail", "ru": "Почта AubeMail", "hi": "AubeMail ईमेल", "uk": "Пошта AubeMail", "tr": "AubeMail e-postası", "ur": "AubeMail ای میل", "bn": "AubeMail ইমেইল"},
    "reg.base":      {"fr": "Base d'opération","en": "Home base", "es": "Base de operaciones", "ru": "База операций", "hi": "संचालन केंद्र", "uk": "Основна база", "tr": "Ana üs", "ur": "مرکزی مقام", "bn": "মূল ঘাঁটি"},
    "reg.btn":       {"fr": "Créer mon compte","en": "Create my account", "es": "Crear mi cuenta", "ru": "Создать аккаунт", "hi": "मेरा खाता बनाएँ", "uk": "Створити акаунт", "tr": "Hesabımı oluştur", "ur": "میرا اکاؤنٹ بنائیں", "bn": "আমার অ্যাকাউন্ট তৈরি করুন"},
    "reg.alt":       {"fr": "Déjà membre ?", "en": "Already a member?", "es": "¿Ya es miembro?", "ru": "Уже участник?", "hi": "पहले से सदस्य हैं?", "uk": "Уже маєте акаунт?", "tr": "Zaten üye misiniz?", "ur": "پہلے سے رکن ہیں؟", "bn": "আগে থেকেই সদস্য?"},
    "reg.alt_link":  {"fr": "Connexion",     "en": "Sign in", "es": "Iniciar sesión", "ru": "Войти", "hi": "साइन इन", "uk": "Увійти", "tr": "Giriş", "ur": "سائن اِن", "bn": "সাইন ইন"},
    "reg.foot":      {"fr": "Vous pouvez compléter votre profil pilote après l'inscription.",
                       "en": "You can complete your pilot profile after signup.",
                       "es": "Puede completar su perfil de piloto después del registro.",
                       "ru": "Вы можете заполнить профиль пилота после регистрации.",
                       "hi": "आप पंजीकरण के बाद अपना पायलट प्रोफ़ाइल पूरा कर सकते हैं।",
                       "uk": "Профіль пілота можна доповнити після реєстрації.",
                       "tr": "Pilot profilinizi kayıttan sonra tamamlayabilirsiniz.",
                       "ur": "رجسٹریشن کے بعد آپ اپنا پائلٹ پروفائل مکمل کر سکتے ہیں۔",
                       "bn": "নিবন্ধনের পরে আপনি আপনার পাইলট প্রোফাইল সম্পূর্ণ করতে পারবেন।"},
    "reg.geo_btn":   {"fr": "⌖ Ma position", "en": "⌖ My location", "es": "⌖ Mi ubicación", "ru": "⌖ Моё местоположение", "hi": "⌖ मेरा स्थान", "uk": "⌖ Моє місцеперебування", "tr": "⌖ Konumum", "ur": "⌖ میرا مقام", "bn": "⌖ আমার অবস্থান"},

    # ---- Page d'inscription /inscription (chaines migrees depuis register.html)
    "register.h1_simple": {"fr": "Créez votre compte AubePilot.", "en": "Create your AubePilot account.", "es": "Cree su cuenta AubePilot.", "ru": "Создайте аккаунт AubePilot.", "hi": "अपना AubePilot खाता बनाएँ।", "uk": "Створіть обліковий запис AubePilot.", "tr": "AubePilot hesabınızı oluşturun.", "ur": "اپنا AubePilot اکاؤنٹ بنائیں۔", "bn": "আপনার AubePilot অ্যাকাউন্ট তৈরি করুন।"},
    "register.lead_simple": {"fr": "Gratuit, sans abonnement. Client, pilote ou les deux : vous changez de rôle quand vous voulez depuis votre espace.", "en": "Free, no subscription. Client, pilot or both: switch roles whenever you like from your dashboard.", "es": "Gratis, sin suscripción. Cliente, piloto o ambos: cambie de rol cuando quiera desde su espacio.", "ru": "Бесплатно, без подписки. Клиент, пилот или оба сразу: роль можно сменить в любой момент в личном кабинете.", "hi": "मुफ़्त, बिना सदस्यता। ग्राहक, पायलट या दोनों: अपने स्पेस से जब चाहें भूमिका बदलें।", "uk": "Безкоштовно, без підписки. Клієнт, пілот або обидва: змінюйте роль будь-коли у своєму кабінеті.", "tr": "Ücretsiz, aboneliksiz. Müşteri, pilot ya da her ikisi: rolünüzü alanınızdan istediğiniz zaman değiştirin.", "ur": "مفت، بغیر سبسکرپشن۔ کلائنٹ، پائلٹ یا دونوں: اپنی جگہ سے جب چاہیں کردار بدلیں۔", "bn": "বিনামূল্যে, সাবস্ক্রিপশন ছাড়া। গ্রাহক, পাইলট বা দুটোই: আপনার স্পেস থেকে যখন খুশি ভূমিকা বদলান।"},
    "register.step_role": {"fr": "Votre rôle", "en": "Your role", "es": "Su rol", "ru": "Ваша роль", "hi": "आपकी भूमिका", "uk": "Ваша роль", "tr": "Rolünüz", "ur": "آپ کا کردار", "bn": "আপনার ভূমিকা"},
    "register.step_kind": {"fr": "Quel type de pilote ?", "en": "What kind of pilot?", "es": "¿Qué tipo de piloto?", "ru": "Какой вы пилот?", "hi": "किस तरह के पायलट?", "uk": "Який ви пілот?", "tr": "Ne tür bir pilotsunuz?", "ur": "کس قسم کے پائلٹ؟", "bn": "কোন ধরনের পাইলট?"},
    "register.step_identity": {"fr": "Vos informations", "en": "Your details", "es": "Sus datos", "ru": "Ваши данные", "hi": "आपकी जानकारी", "uk": "Ваші дані", "tr": "Bilgileriniz", "ur": "آپ کی معلومات", "bn": "আপনার তথ্য"},
    "register.step_base": {"fr": "Où êtes-vous ?", "en": "Where are you?", "es": "¿Dónde está?", "ru": "Где вы находитесь?", "hi": "आप कहाँ हैं?", "uk": "Де ви?", "tr": "Neredesiniz?", "ur": "آپ کہاں ہیں؟", "bn": "আপনি কোথায়?"},
    "register.page_title": {"fr": "Rejoindre", "en": "Join", "es": "Unirse", "ru": "Присоединиться", "hi": "शामिल हों", "uk": "Приєднатися", "tr": "Katıl", "ur": "شامل ہوں", "bn": "যোগ দিন"},
    "register.eyebrow":    {"fr": "Rejoindre le réseau", "en": "Join the network", "es": "Unirse a la red", "ru": "Присоединиться к сети", "hi": "नेटवर्क से जुड़ें", "uk": "Приєднатися до мережі", "tr": "Ağa katılın", "ur": "نیٹ ورک میں شامل ہوں", "bn": "নেটওয়ার্কে যোগ দিন"},
    "register.h1a":        {"fr": "Embarquez dans ", "en": "Come aboard the ", "es": "Súbase a bordo de la ", "ru": "Поднимайтесь на борт к ", "hi": "हमारे ", "uk": "Приєднуйтеся до ", "tr": "Siz de ", "ur": "آئیے، ", "bn": "আসুন, "},
    "register.h1em":       {"fr": "l'équipage", "en": "crew", "es": "tripulación", "ru": "экипажу", "hi": "चालक दल", "uk": "екіпажу", "tr": "ekibin", "ur": "عملے", "bn": "ক্রুতে"},
    "register.h1b":        {"fr": ".", "en": ".", "es": ".", "ru": ".", "hi": " में शामिल हों।", "uk": ".", "tr": " parçası olun.", "ur": " میں شامل ہو جائیں۔", "bn": " যোগ দিন।"},
    "register.lead":       {"fr": "Que vous cherchiez un pilote ou que vous le soyez, vous gardez un seul compte AubePilot. Bascule entre les rôles à tout moment depuis votre espace.",
                            "en": "Whether you are looking for a pilot or you are one, you keep a single AubePilot account. Switch roles anytime from your dashboard.",
                            "es": "Ya sea que busque un piloto o que lo sea, mantiene una sola cuenta de AubePilot. Cambie de rol en cualquier momento desde su panel.",
                            "ru": "Ищете ли вы пилота или сами являетесь им — у вас остаётся один аккаунт AubePilot. Переключайтесь между ролями в любой момент из своего кабинета.",
                            "hi": "चाहे आप पायलट खोज रहे हों या स्वयं पायलट हों, आपके पास एक ही AubePilot खाता रहता है। अपने डैशबोर्ड से कभी भी भूमिकाएँ बदलें।",
                            "uk": "Шукаєте ви пілота чи самі ним є — у вас лишається один акаунт AubePilot. Перемикайтеся між ролями будь-коли у своєму кабінеті.",
                            "tr": "İster pilot arıyor olun ister kendiniz pilot olun, tek bir AubePilot hesabınız olur. Rolleri panelinizden dilediğiniz zaman değiştirin.",
                            "ur": "چاہے آپ پائلٹ ڈھونڈ رہے ہوں یا خود پائلٹ ہوں، آپ کا AubePilot اکاؤنٹ ایک ہی رہتا ہے۔ اپنے ڈیش بورڈ سے جب چاہیں کردار بدل لیں۔",
                            "bn": "আপনি পাইলট খুঁজছেন হোক বা নিজেই পাইলট, আপনার AubePilot অ্যাকাউন্ট একটিই থাকে। ড্যাশবোর্ড থেকে যখন খুশি ভূমিকা বদলান।"},
    "register.b1a":        {"fr": "Compte unique pour publier ", "en": "One account to post jobs ", "es": "Una cuenta única para publicar ", "ru": "Единый аккаунт, чтобы публиковать ", "hi": "पोस्ट करने ", "uk": "Один акаунт, щоб публікувати ", "tr": "Görev yayınlamak ", "ur": "ایک ہی اکاؤنٹ سے کام دیں ", "bn": "একটি অ্যাকাউন্টেই কাজ দিন "},
    "register.b1em":       {"fr": "et", "en": "and", "es": "y", "ru": "и", "hi": "और", "uk": "і", "tr": "ve", "ur": "اور", "bn": "এবং"},
    "register.b1b":        {"fr": " piloter, sans abonnement.", "en": " fly them, no subscription.", "es": " pilotar, sin suscripción.", "ru": " летать — без подписки.", "hi": " उड़ान भरने के लिए एक ही खाता, बिना किसी सदस्यता।", "uk": " та виконувати місії, без підписки.", "tr": " uçmak için tek hesap, abonelik yok.", "ur": " خود اُڑائیں، بغیر سبسکرپشن کے۔", "bn": " নিজে ওড়ান, কোনো সাবস্ক্রিপশন ছাড়াই।"},
    "register.bullet_licences": {"fr": "Vos brevets mis en avant, DGAC, EASA, TC, FAA, ASECNA, CAA UK, Rosaviatsia, CAAC, JCAB, CASA…",
                            "en": "Your licences front and centre: DGAC, EASA, TC, FAA, ASECNA, CAA UK, Rosaviatsia, CAAC, JCAB, CASA…",
                            "es": "Sus licencias en primer plano: DGAC, EASA, TC, FAA, ASECNA, CAA UK, Rosaviatsia, CAAC, JCAB, CASA…",
                            "ru": "Ваши удостоверения на первом плане: DGAC, EASA, TC, FAA, ASECNA, CAA UK, Росавиация, CAAC, JCAB, CASA…",
                            "hi": "आपके लाइसेंस सबसे आगे: DGAC, EASA, TC, FAA, ASECNA, CAA UK, Rosaviatsia, CAAC, JCAB, CASA…",
                            "uk": "Ваші посвідчення на видноті: DGAC, EASA, TC, FAA, ASECNA, CAA UK, Росавіація, CAAC, JCAB, CASA…",
                            "tr": "Lisanslarınız en önde: DGAC, EASA, TC, FAA, ASECNA, CAA UK, Rosaviatsia, CAAC, JCAB, CASA…",
                            "ur": "آپ کے لائسنس سب سے آگے: DGAC، EASA، TC، FAA، ASECNA، CAA UK، Rosaviatsia، CAAC، JCAB، CASA وغیرہ۔",
                            "bn": "আপনার লাইসেন্স সবার আগে: DGAC, EASA, TC, FAA, ASECNA, CAA UK, Rosaviatsia, CAAC, JCAB, CASA ইত্যাদি।"},
    "register.bullet_search": {"fr": "Recherche géolocalisée mondiale : Europe, Amérique, Maghreb, Afrique, Russie, Asie-Pacifique, Moyen-Orient.",
                            "en": "Worldwide location-based search: Europe, the Americas, Maghreb, Africa, Russia, Asia-Pacific, Middle East.",
                            "es": "Búsqueda geolocalizada mundial: Europa, América, Magreb, África, Rusia, Asia-Pacífico, Oriente Medio.",
                            "ru": "Глобальный геопоиск: Европа, Америка, Магриб, Африка, Россия, Азиатско-Тихоокеанский регион, Ближний Восток.",
                            "hi": "दुनिया भर में स्थान-आधारित खोज: यूरोप, अमेरिका, माघरेब, अफ़्रीका, रूस, एशिया-प्रशांत, मध्य पूर्व।",
                            "uk": "Геолокований пошук по всьому світу: Європа, Америка, Магриб, Африка, Росія, Азійсько-Тихоокеанський регіон, Близький Схід.",
                            "tr": "Dünya çapında konum tabanlı arama: Avrupa, Amerika kıtası, Mağrip, Afrika, Rusya, Asya-Pasifik, Orta Doğu.",
                            "ur": "دنیا بھر میں مقام کی بنیاد پر تلاش: یورپ، امریکہ، مغرب عربی، افریقہ، روس، ایشیا پیسیفک، مشرقِ وسطیٰ۔",
                            "bn": "বিশ্বজুড়ে অবস্থানভিত্তিক অনুসন্ধান: ইউরোপ, আমেরিকা, মাগরেব, আফ্রিকা, রাশিয়া, এশিয়া-প্যাসিফিক, মধ্যপ্রাচ্য।"},
    "register.bullet_fee": {"fr": "Commission plateforme uniquement sur missions livrées ({fee} %, dégressive).",
                            "en": "Platform fee only on delivered jobs ({fee}%, tapering down).",
                            "es": "Comisión de la plataforma solo en misiones entregadas ({fee} %, decreciente).",
                            "ru": "Комиссия платформы только за выполненные задания ({fee} %, снижающаяся).",
                            "hi": "प्लेटफ़ॉर्म शुल्क केवल पूर्ण किए गए कार्यों पर ({fee} %, घटता हुआ)।",
                            "uk": "Комісія платформи лише за виконані місії ({fee} %, зі зниженням).",
                            "tr": "Platform komisyonu yalnızca teslim edilen görevlerden (%{fee}, kademeli olarak azalır).",
                            "ur": "پلیٹ فارم فیس صرف مکمل شدہ کام پر ({fee}%، جو آگے کم ہوتی جاتی ہے)۔",
                            "bn": "প্ল্যাটফর্ম ফি কেবল সম্পন্ন কাজেই ({fee}%, যা ক্রমে কমে)।"},
    "register.eco_pre":    {"fr": "Auth partagée avec l'écosystème", "en": "Shared login with the", "es": "Inicio de sesión compartido con el ecosistema", "ru": "Общий вход в экосистему", "hi": "साझा प्रमाणीकरण,", "uk": "Спільний вхід з екосистемою", "tr": "Ortak giriş:", "ur": "مشترکہ لاگ اِن،", "bn": "যৌথ লগইন,"},
    "register.eco_post":   {"fr": ".", "en": " ecosystem.", "es": ".", "ru": ".", "hi": " इकोसिस्टम के साथ।", "uk": ".", "tr": " ekosistemi.", "ur": " کے ماحول کے ساتھ۔", "bn": " ইকোসিস্টেমের সঙ্গে।"},
    "register.accept_terms": {"fr": "J'ai l'âge de la majorité et j'accepte les Conditions d'utilisation et la Politique de confidentialité d'AubePilot.", "en": "I am of legal age and I accept AubePilot's Terms of use and Privacy policy.", "es": "Soy mayor de edad y acepto las Condiciones de uso y la Política de privacidad de AubePilot.", "ru": "Я достиг совершеннолетия и принимаю Условия использования и Политику конфиденциальности AubePilot.", "hi": "मैं वयस्क हूँ और AubePilot की उपयोग की शर्तें और गोपनीयता नीति स्वीकार करता/करती हूँ।", "uk": "Я досяг(ла) повноліття і приймаю Умови користування та Політику конфіденційності AubePilot.", "tr": "Reşit olduğumu beyan eder, AubePilot'un Kullanım koşullarını ve Gizlilik politikasını kabul ederim.", "ur": "میں بالغ ہوں اور AubePilot کی شرائطِ استعمال اور رازداری کی پالیسی قبول کرتا/کرتی ہوں۔", "bn": "আমি প্রাপ্তবয়স্ক এবং AubePilot-এর ব্যবহারের শর্ত ও গোপনীয়তা নীতি মেনে নিচ্ছি।"},
    "register.err_terms": {"fr": "Cochez la case pour confirmer votre âge et accepter les Conditions d'utilisation et la Politique de confidentialité.", "en": "Tick the box to confirm your age and accept the Terms of use and the Privacy policy.", "es": "Marque la casilla para confirmar su edad y aceptar las Condiciones de uso y la Política de privacidad.", "ru": "Отметьте флажок, чтобы подтвердить возраст и принять Условия использования и Политику конфиденциальности.", "hi": "अपनी आयु की पुष्टि करने और उपयोग की शर्तें व गोपनीयता नीति स्वीकार करने के लिए बॉक्स पर टिक करें।", "uk": "Позначте прапорець, щоб підтвердити вік і прийняти Умови користування та Політику конфіденційності.", "tr": "Yaşınızı onaylamak ve Kullanım koşulları ile Gizlilik politikasını kabul etmek için kutuyu işaretleyin.", "ur": "اپنی عمر کی تصدیق اور شرائطِ استعمال و رازداری کی پالیسی قبول کرنے کے لیے خانے پر نشان لگائیں۔", "bn": "আপনার বয়স নিশ্চিত করতে এবং ব্যবহারের শর্ত ও গোপনীয়তা নীতি মেনে নিতে বাক্সে টিক দিন।"},
    "register.create_account": {"fr": "Créer mon compte", "en": "Create my account", "es": "Crear mi cuenta", "ru": "Создать аккаунт", "hi": "मेरा खाता बनाएँ", "uk": "Створити акаунт", "tr": "Hesabımı oluştur", "ur": "میرا اکاؤنٹ بنائیں", "bn": "আমার অ্যাকাউন্ট তৈরি করুন"},
    "register.role_legend": {"fr": "Mon rôle au décollage", "en": "My role at takeoff", "es": "Mi rol al despegar", "ru": "Моя роль на взлёте", "hi": "उड़ान भरते समय मेरी भूमिका", "uk": "Моя роль на старті", "tr": "Kalkıştaki rolüm", "ur": "پرواز کے آغاز پر میرا کردار", "bn": "শুরুতে আমার ভূমিকা"},
    "register.role_client": {"fr": "Client", "en": "Client", "es": "Cliente", "ru": "Клиент", "hi": "ग्राहक", "uk": "Клієнт", "tr": "Müşteri", "ur": "کلائنٹ", "bn": "ক্লায়েন্ট"},
    "register.role_client_name": {"fr": "Je cherche un pilote", "en": "I am looking for a pilot", "es": "Busco un piloto", "ru": "Я ищу пилота", "hi": "मुझे एक पायलट की तलाश है", "uk": "Я шукаю пілота", "tr": "Pilot arıyorum", "ur": "مجھے پائلٹ چاہیے", "bn": "আমি পাইলট খুঁজছি"},
    "register.role_client_desc": {"fr": "Je publie des missions et je sélectionne mon pilote.",
                            "en": "I post jobs and choose my pilot.",
                            "es": "Publico misiones y elijo a mi piloto.",
                            "ru": "Я публикую задания и выбираю пилота.",
                            "hi": "मैं मिशन पोस्ट करता हूँ और अपना पायलट चुनता हूँ।",
                            "uk": "Я публікую місії й обираю свого пілота.",
                            "tr": "Görev yayınlar ve pilotumu seçerim.",
                            "ur": "میں کام شائع کرتا ہوں اور اپنا پائلٹ چنتا ہوں۔",
                            "bn": "আমি কাজ প্রকাশ করি এবং আমার পাইলট বেছে নিই।"},
    "register.role_pilot": {"fr": "Pilote", "en": "Pilot", "es": "Piloto", "ru": "Пилот", "hi": "पायलट", "uk": "Пілот", "tr": "Pilot", "ur": "پائلٹ", "bn": "পাইলট"},
    "register.role_pilot_name": {"fr": "Je suis pilote", "en": "I am a pilot", "es": "Soy piloto", "ru": "Я пилот", "hi": "मैं पायलट हूँ", "uk": "Я пілот", "tr": "Ben pilotum", "ur": "میں پائلٹ ہوں", "bn": "আমি পাইলট"},
    "register.role_pilot_desc": {"fr": "Je présente mes brevets, ma flotte et je soumissionne.",
                            "en": "I showcase my licences, my fleet, and bid on jobs.",
                            "es": "Presento mis licencias, mi flota y hago ofertas.",
                            "ru": "Я представляю свои удостоверения, парк и подаю заявки.",
                            "hi": "मैं अपने लाइसेंस, अपना बेड़ा प्रस्तुत करता हूँ और बोली लगाता हूँ।",
                            "uk": "Я показую свої посвідчення, свій парк дронів і подаю пропозиції на місії.",
                            "tr": "Lisanslarımı ve filomu sergiler, görevlere teklif veririm.",
                            "ur": "میں اپنے لائسنس اور بیڑا دکھاتا ہوں اور کاموں پر بولی لگاتا ہوں۔",
                            "bn": "আমি আমার লাইসেন্স ও বহর দেখাই এবং কাজে দর দিই।"},
    "register.role_both": {"fr": "Mixte", "en": "Both", "es": "Mixto", "ru": "Оба", "hi": "दोनों", "uk": "Змішаний", "tr": "Karma", "ur": "دونوں", "bn": "দুই-ই"},
    "register.role_both_name": {"fr": "Les deux", "en": "Both", "es": "Ambos", "ru": "Оба", "hi": "दोनों", "uk": "Обидві ролі", "tr": "İkisi de", "ur": "دونوں", "bn": "দুই-ই"},
    "register.role_both_desc": {"fr": "Je commande et j'opère selon les jours.",
                            "en": "I hire and I fly, depending on the day.",
                            "es": "Contrato y opero según el día.",
                            "ru": "Заказываю и летаю — в зависимости от дня.",
                            "hi": "दिन के अनुसार मैं ऑर्डर करता हूँ और उड़ान भी भरता हूँ।",
                            "uk": "Я замовляю і я літаю, залежно від дня.",
                            "tr": "Duruma göre hem işi verir hem uçarım.",
                            "ur": "دن کے حساب سے میں کام دیتا بھی ہوں اور اُڑاتا بھی ہوں۔",
                            "bn": "দিন বুঝে আমি কাজ দিই এবং ওড়াইও।"},
    "register.kind_legend": {"fr": "Type de profil", "en": "Profile type", "es": "Tipo de perfil", "ru": "Тип профиля", "hi": "प्रोफ़ाइल प्रकार", "uk": "Тип профілю", "tr": "Profil türü", "ur": "پروفائل کی قسم", "bn": "প্রোফাইলের ধরন"},
    "register.kind_pro_desc": {"fr": "Missions rémunérées, devis, paiements sécurisés.",
                            "en": "Paid jobs, quotes, secure payments.",
                            "es": "Misiones remuneradas, presupuestos, pagos seguros.",
                            "ru": "Оплачиваемые задания, сметы, безопасные платежи.",
                            "hi": "भुगतान वाले कार्य, कोटेशन, सुरक्षित भुगतान।",
                            "uk": "Оплачувані місії, кошториси, захищені платежі.",
                            "tr": "Ücretli görevler, teklifler, güvenli ödemeler.",
                            "ur": "معاوضے والے کام، تخمینے، محفوظ ادائیگیاں۔",
                            "bn": "পারিশ্রমিকের কাজ, দরপত্র, নিরাপদ অর্থপ্রদান।"},
    "register.kind_rec_desc": {"fr": "Vous volez pour le plaisir : visible sur la carte, échanges avec la communauté.",
                            "en": "You fly for fun: visible on the map, connect with the community.",
                            "es": "Vuela por placer: visible en el mapa, en contacto con la comunidad.",
                            "ru": "Вы летаете для удовольствия: видны на карте, общаетесь с сообществом.",
                            "hi": "आप शौक के लिए उड़ान भरते हैं: मानचित्र पर दिखते हैं, समुदाय से जुड़ते हैं।",
                            "uk": "Ви літаєте для задоволення: видимі на карті, спілкуєтеся зі спільнотою.",
                            "tr": "Keyif için uçuyorsunuz: haritada görünür olun, toplulukla bağlantı kurun.",
                            "ur": "آپ شوق کے لیے اُڑاتے ہیں: نقشے پر نظر آئیں، برادری سے جڑیں۔",
                            "bn": "আপনি শখে ওড়ান: মানচিত্রে দেখা যান, কমিউনিটির সঙ্গে যুক্ত হন।"},
    "register.kind_school_desc": {"fr": "Vous formez des pilotes : votre école sur la carte avec ses formations.",
                            "en": "You train pilots: your school on the map along with its courses.",
                            "es": "Forma pilotos: su escuela en el mapa junto con sus cursos.",
                            "ru": "Вы обучаете пилотов: ваша школа на карте вместе с её курсами.",
                            "hi": "आप पायलटों को प्रशिक्षित करते हैं: आपका स्कूल अपने पाठ्यक्रमों सहित मानचित्र पर।",
                            "uk": "Ви навчаєте пілотів: ваша школа на карті разом зі своїми курсами.",
                            "tr": "Pilot yetiştiriyorsunuz: okulunuz eğitimleriyle birlikte haritada.",
                            "ur": "آپ پائلٹ تربیت دیتے ہیں: آپ کا اسکول اپنے کورسز کے ساتھ نقشے پر۔",
                            "bn": "আপনি পাইলট প্রশিক্ষণ দেন: আপনার স্কুল তার কোর্সসহ মানচিত্রে।"},
    "register.kind_editable": {"fr": "Modifiable plus tard dans votre profil.",
                            "en": "Can be changed later in your profile.",
                            "es": "Se puede cambiar más tarde en su perfil.",
                            "ru": "Можно изменить позже в вашем профиле.",
                            "hi": "बाद में अपनी प्रोफ़ाइल में बदला जा सकता है।",
                            "uk": "Це можна змінити пізніше у вашому профілі.",
                            "tr": "Daha sonra profilinizden değiştirebilirsiniz.",
                            "ur": "بعد میں اپنے پروفائل سے بدلا جا سکتا ہے۔",
                            "bn": "পরে আপনার প্রোফাইল থেকে বদলানো যায়।"},
    "register.school_website": {"fr": "Site web de l'organisme", "en": "School website", "es": "Sitio web del organismo", "ru": "Сайт организации", "hi": "संस्थान की वेबसाइट", "uk": "Сайт організації", "tr": "Okulun web sitesi", "ur": "اسکول کی ویب سائٹ", "bn": "স্কুলের ওয়েবসাইট"},
    "register.optional":   {"fr": "optionnel", "en": "optional", "es": "opcional", "ru": "необязательно", "hi": "वैकल्पिक", "uk": "необов'язково", "tr": "isteğe bağlı", "ur": "اختیاری", "bn": "ঐচ্ছিক"},
    "register.school_courses": {"fr": "Formations proposées", "en": "Courses offered", "es": "Cursos ofrecidos", "ru": "Предлагаемые курсы", "hi": "प्रस्तावित पाठ्यक्रम", "uk": "Пропоновані курси", "tr": "Sunulan eğitimler", "ur": "پیش کردہ کورس", "bn": "দেওয়া কোর্স"},
    "register.one_per_line_optional": {"fr": "une par ligne, optionnel", "en": "one per line, optional", "es": "una por línea, opcional", "ru": "по одному в строке, необязательно", "hi": "एक प्रति पंक्ति, वैकल्पिक", "uk": "по одному в рядку, необов'язково", "tr": "her satıra bir tane, isteğe bağlı", "ur": "ہر سطر پر ایک، اختیاری", "bn": "প্রতি লাইনে একটি, ঐচ্ছিক"},
    "register.school_note": {"fr": "Le nom saisi plus bas devient le nom public de l'école ; formations et site apparaissent sur votre fiche et sur la carte dès l'inscription.",
                            "en": "The name entered below becomes the school's public name; courses and website appear on your listing and on the map as soon as you sign up.",
                            "es": "El nombre indicado más abajo se convierte en el nombre público de la escuela; los cursos y el sitio web aparecen en su ficha y en el mapa en cuanto se registra.",
                            "ru": "Имя, указанное ниже, становится публичным названием школы; курсы и сайт появляются в вашей карточке и на карте сразу после регистрации.",
                            "hi": "नीचे दर्ज किया गया नाम स्कूल का सार्वजनिक नाम बन जाता है; पंजीकरण करते ही पाठ्यक्रम और वेबसाइट आपकी सूची और मानचित्र पर दिखाई देते हैं।",
                            "uk": "Ім'я, вказане нижче, стає публічною назвою школи; курси та сайт з'являються на вашій сторінці та на карті одразу після реєстрації.",
                            "tr": "Aşağıya girdiğiniz ad okulun herkese açık adı olur; eğitimler ve web sitesi kaydolur olmaz ilanınızda ve haritada görünür.",
                            "ur": "نیچے لکھا گیا نام اسکول کا عوامی نام بن جاتا ہے؛ کورس اور ویب سائٹ رجسٹریشن کے فوراً بعد آپ کے صفحے پر اور نقشے پر نظر آنے لگتے ہیں۔",
                            "bn": "নিচে লেখা নামটিই স্কুলের প্রকাশ্য নাম হয়ে যায়; কোর্স ও ওয়েবসাইট নিবন্ধনের সঙ্গে সঙ্গেই আপনার পাতায় ও মানচিত্রে দেখা যায়।"},
    "register.identity_legend": {"fr": "Identité", "en": "Identity", "es": "Identidad", "ru": "Личные данные", "hi": "पहचान", "uk": "Особисті дані", "tr": "Kimlik", "ur": "شناخت", "bn": "পরিচয়"},
    "register.full_name":  {"fr": "Nom et prénom", "en": "Full name", "es": "Nombre y apellidos", "ru": "Имя и фамилия", "hi": "पूरा नाम", "uk": "Ім'я та прізвище", "tr": "Ad ve soyad", "ur": "پورا نام", "bn": "পুরো নাম"},
    "register.or_school_name": {"fr": "ou nom de l'école", "en": "or school name", "es": "o nombre de la escuela", "ru": "или название школы", "hi": "या स्कूल का नाम", "uk": "або назва школи", "tr": "veya okul adı", "ur": "یا اسکول کا نام", "bn": "বা স্কুলের নাম"},
    "register.full_name_ph": {"fr": "ex. Sophie Tremblay", "en": "e.g. Sophie Tremblay", "es": "p. ej. Sofía Ramírez", "ru": "напр. Софья Тремблэ", "hi": "उदा. सोफ़ी ट्रेम्बले", "uk": "напр. Софія Тремблей", "tr": "örn. Sophie Tremblay", "ur": "مثلاً Sophie Tremblay", "bn": "যেমন Sophie Tremblay"},
    "register.username":   {"fr": "Identifiant", "en": "Username", "es": "Usuario", "ru": "Имя пользователя", "hi": "उपयोगकर्ता नाम", "uk": "Ім'я користувача", "tr": "Kullanıcı adı", "ur": "صارف نام", "bn": "ইউজারনেম"},
    "register.aubemail_address": {"fr": "Votre adresse AubeMail", "en": "Your AubeMail address", "es": "Su dirección AubeMail", "ru": "Ваш адрес AubeMail", "hi": "आपका AubeMail पता", "uk": "Ваша адреса AubeMail", "tr": "AubeMail adresiniz", "ur": "آپ کا AubeMail پتہ", "bn": "আপনার AubeMail ঠিকানা"},
    "register.username_word": {"fr": "identifiant", "en": "username", "es": "usuario", "ru": "пользователь", "hi": "उपयोगकर्ता", "uk": "ім'я користувача", "tr": "kullanıcı adı", "ur": "صارف نام", "bn": "ইউজারনেম"},
    "register.password":   {"fr": "Mot de passe", "en": "Password", "es": "Contraseña", "ru": "Пароль", "hi": "पासवर्ड", "uk": "Пароль", "tr": "Parola", "ur": "پاس ورڈ", "bn": "পাসওয়ার্ড"},
    "register.show_password": {"fr": "Afficher le mot de passe", "en": "Show password", "es": "Mostrar la contraseña", "ru": "Показать пароль", "hi": "पासवर्ड दिखाएँ", "uk": "Показати пароль", "tr": "Parolayı göster", "ur": "پاس ورڈ دکھائیں", "bn": "পাসওয়ার্ড দেখান"},
    "register.password_hint": {"fr": "Au moins 8 caractères — c'est aussi votre mot de passe AubeMail (@aubemail.com), une seule identité pour tout l'écosystème.",
                            "en": "At least 8 characters — this is also your AubeMail password (@aubemail.com), one identity for the whole ecosystem.",
                            "es": "Al menos 8 caracteres: es también su contraseña de AubeMail (@aubemail.com), una sola identidad para todo el ecosistema.",
                            "ru": "Не менее 8 символов — это также ваш пароль AubeMail (@aubemail.com), единая учётная запись для всей экосистемы.",
                            "hi": "कम से कम 8 अक्षर — यह आपका AubeMail पासवर्ड (@aubemail.com) भी है, पूरे इकोसिस्टम के लिए एक ही पहचान।",
                            "uk": "Щонайменше 8 символів — це також ваш пароль AubeMail (@aubemail.com), одна особистість для всієї екосистеми.",
                            "tr": "En az 8 karakter — bu aynı zamanda AubeMail parolanızdır (@aubemail.com), tüm ekosistem için tek kimlik.",
                            "ur": "کم از کم 8 حروف۔ یہی آپ کا AubeMail پاس ورڈ بھی ہے (@aubemail.com)، پورے ماحول کے لیے ایک ہی شناخت۔",
                            "bn": "অন্তত 8টি অক্ষর। এটিই আপনার AubeMail পাসওয়ার্ড (@aubemail.com), গোটা ইকোসিস্টেমের জন্য একটিই পরিচয়।"},
    "register.confirm_password": {"fr": "Confirmer le mot de passe", "en": "Confirm password", "es": "Confirmar la contraseña", "ru": "Подтвердите пароль", "hi": "पासवर्ड की पुष्टि करें", "uk": "Підтвердьте пароль", "tr": "Parolayı doğrulayın", "ur": "پاس ورڈ کی تصدیق", "bn": "পাসওয়ার্ড নিশ্চিত করুন"},
    "register.phone":      {"fr": "Téléphone", "en": "Phone", "es": "Teléfono", "ru": "Телефон", "hi": "फ़ोन", "uk": "Телефон", "tr": "Telefon", "ur": "فون", "bn": "ফোন"},
    "register.home_base_legend": {"fr": "Base d'opération", "en": "Home base", "es": "Base de operaciones", "ru": "База операций", "hi": "संचालन केंद्र", "uk": "Основна база", "tr": "Ana üs", "ur": "مرکزی مقام", "bn": "মূল ঘাঁটি"},
    "register.country":    {"fr": "Pays", "en": "Country", "es": "País", "ru": "Страна", "hi": "देश", "uk": "Країна", "tr": "Ülke", "ur": "ملک", "bn": "দেশ"},
    "register.country_ph": {"fr": "ex. Canada", "en": "e.g. Canada", "es": "p. ej. Canadá", "ru": "напр. Канада", "hi": "उदा. कनाडा", "uk": "напр. Канада", "tr": "örn. Kanada", "ur": "مثلاً Canada", "bn": "যেমন Canada"},
    "register.city":       {"fr": "Ville", "en": "City", "es": "Ciudad", "ru": "Город", "hi": "शहर", "uk": "Місто", "tr": "Şehir", "ur": "شہر", "bn": "শহর"},
    "register.city_ph":    {"fr": "ex. Montréal", "en": "e.g. Montreal", "es": "p. ej. Montreal", "ru": "напр. Монреаль", "hi": "उदा. मॉन्ट्रियल", "uk": "напр. Монреаль", "tr": "örn. Montreal", "ur": "مثلاً Montréal", "bn": "যেমন Montréal"},
    "register.use_location": {"fr": "Utiliser ma position", "en": "Use my location", "es": "Usar mi ubicación", "ru": "Использовать моё местоположение", "hi": "मेरा स्थान उपयोग करें", "uk": "Використати моє місцеперебування", "tr": "Konumumu kullan", "ur": "میرا مقام استعمال کریں", "bn": "আমার অবস্থান ব্যবহার করুন"},
    "register.location_hint": {"fr": "Optionnel mais recommandé : permet aux clients de vous trouver « autour de moi », où que vous soyez dans le monde.",
                            "en": 'Optional but recommended: lets clients find you with "near me", wherever you are in the world.',
                            "es": "Opcional pero recomendado: permite que los clientes lo encuentren con «cerca de mí», dondequiera que esté en el mundo.",
                            "ru": "Необязательно, но рекомендуется: позволяет клиентам находить вас через «рядом со мной», где бы вы ни находились в мире.",
                            "hi": "वैकल्पिक लेकिन अनुशंसित: ग्राहकों को «मेरे पास» के ज़रिए आपको खोजने देता है, दुनिया में आप कहीं भी हों।",
                            "uk": "Необов'язково, але рекомендовано: дає клієнтам змогу знайти вас через «поруч зі мною», де б у світі ви не були.",
                            "tr": "İsteğe bağlı ama önerilir: müşterilerin sizi dünyanın neresinde olursanız olun “yakınımda” aramasıyla bulmasını sağlar.",
                            "ur": "اختیاری مگر مفید: اِس سے کلائنٹ آپ کو «میرے قریب» سے ڈھونڈ لیتے ہیں، آپ دنیا میں کہیں بھی ہوں۔",
                            "bn": "ঐচ্ছিক তবে সুপারিশ করা: এতে ক্লায়েন্টরা «আমার কাছে» দিয়ে আপনাকে খুঁজে পান, আপনি বিশ্বের যেখানেই থাকুন।"},
    "register.captcha_failed": {"fr": "Vérification anti-robot échouée. Réessayez.",
                            "en": "Anti-robot check failed. Please try again.",
                            "es": "La verificación anti-robot falló. Inténtelo de nuevo.",
                            "ru": "Проверка «не робот» не пройдена. Попробуйте ещё раз.",
                            "hi": "रोबोट-रोधी जाँच विफल रही। फिर से प्रयास करें।",
                            "uk": "Перевірку «не робот» не пройдено. Спробуйте ще раз.",
                            "tr": "Robot doğrulaması başarısız oldu. Lütfen tekrar deneyin.",
                            "ur": "روبوٹ مخالف تصدیق ناکام رہی۔ دوبارہ کوشش کریں۔",
                            "bn": "রোবট-বিরোধী যাচাই ব্যর্থ হয়েছে। আবার চেষ্টা করুন।"},
    "register.honeypot":   {"fr": "Ne pas remplir ce champ", "en": "Do not fill this field", "es": "No rellene este campo", "ru": "Не заполняйте это поле", "hi": "यह फ़ील्ड न भरें", "uk": "Не заповнюйте це поле", "tr": "Bu alanı doldurmayın", "ur": "یہ خانہ خالی چھوڑ دیں", "bn": "এই ঘরটি পূরণ করবেন না"},
    "register.already_member": {"fr": "Déjà membre ?", "en": "Already a member?", "es": "¿Ya es miembro?", "ru": "Уже участник?", "hi": "पहले से सदस्य हैं?", "uk": "Уже маєте акаунт?", "tr": "Zaten üye misiniz?", "ur": "پہلے سے رکن ہیں؟", "bn": "আগে থেকেই সদস্য?"},
    "register.login_link": {"fr": "Connexion", "en": "Log in", "es": "Iniciar sesión", "ru": "Войти", "hi": "साइन इन", "uk": "Увійти", "tr": "Giriş yap", "ur": "لاگ اِن", "bn": "লগ ইন"},
    "register.complete_later": {"fr": "Vous pouvez compléter votre profil pilote après l'inscription.",
                            "en": "You can complete your pilot profile after signing up.",
                            "es": "Puede completar su perfil de piloto después de registrarse.",
                            "ru": "Вы можете заполнить профиль пилота после регистрации.",
                            "hi": "आप पंजीकरण के बाद अपना पायलट प्रोफ़ाइल पूरा कर सकते हैं।",
                            "uk": "Профіль пілота можна доповнити після реєстрації.",
                            "tr": "Pilot profilinizi kaydolduktan sonra tamamlayabilirsiniz.",
                            "ur": "رجسٹریشن کے بعد آپ اپنا پائلٹ پروفائل مکمل کر سکتے ہیں۔",
                            "bn": "নিবন্ধনের পরে আপনি আপনার পাইলট প্রোফাইল সম্পূর্ণ করতে পারবেন।"},

    # ---- Spécialités / mission types
    "mission.photo":          {"fr": "Photographie aérienne",                "en": "Aerial photography", "es": "Fotografía aérea", "ru": "Аэрофотосъёмка", "hi": "हवाई फ़ोटोग्राफ़ी", "uk": "Аерофотозйомка", "tr": "Havadan fotoğrafçılık", "ur": "فضائی فوٹوگرافی", "bn": "আকাশ থেকে ফটোগ্রাফি"},
    "mission.video":          {"fr": "Vidéo aérienne / clip",                "en": "Aerial video / clip", "es": "Vídeo aéreo / clip", "ru": "Аэровидеосъёмка / клип", "hi": "हवाई वीडियो / क्लिप", "uk": "Аеровідео / кліп", "tr": "Havadan video / klip", "ur": "فضائی ویڈیو / کلپ", "bn": "আকাশ থেকে ভিডিও / ক্লিপ"},
    "mission.cinema":         {"fr": "Cinéma & FPV (cascades, racing)",      "en": "Cinema & FPV (stunts, racing)", "es": "Cine y FPV (acrobacias, carreras)", "ru": "Кино и FPV (трюки, гонки)", "hi": "सिनेमा और FPV (स्टंट, रेसिंग)", "uk": "Кіно та FPV (трюки, перегони)", "tr": "Sinema ve FPV (akrobasi, yarış)", "ur": "سنیما اور FPV (اسٹنٹ، ریسنگ)", "bn": "সিনেমা ও FPV (স্টান্ট, রেসিং)"},
    "mission.reportage":      {"fr": "Reportage / documentaire",             "en": "Reporting / documentary", "es": "Reportaje / documental", "ru": "Репортаж / документальная съёмка", "hi": "रिपोर्टिंग / वृत्तचित्र", "uk": "Репортаж / документальний фільм", "tr": "Haber çekimi / belgesel", "ur": "رپورٹنگ / دستاویزی فلم", "bn": "প্রতিবেদন / প্রামাণ্যচিত্র"},
    "mission.mariage":        {"fr": "Mariage / événement privé",            "en": "Wedding / private event", "es": "Boda / evento privado", "ru": "Свадьба / частное мероприятие", "hi": "शादी / निजी आयोजन", "uk": "Весілля / приватна подія", "tr": "Düğün / özel etkinlik", "ur": "شادی / نجی تقریب", "bn": "বিয়ে / ব্যক্তিগত অনুষ্ঠান"},
    "mission.evenement":      {"fr": "Événement public / sport",             "en": "Public event / sports", "es": "Evento público / deporte", "ru": "Публичное мероприятие / спорт", "hi": "सार्वजनिक आयोजन / खेल", "uk": "Публічна подія / спорт", "tr": "Halka açık etkinlik / spor", "ur": "عوامی تقریب / کھیل", "bn": "জনসমাগম / খেলাধুলা"},
    "mission.immobilier":     {"fr": "Immobilier résidentiel & commercial",  "en": "Real estate (residential & commercial)", "es": "Inmobiliario residencial y comercial", "ru": "Недвижимость (жилая и коммерческая)", "hi": "आवासीय और वाणिज्यिक रियल एस्टेट", "uk": "Нерухомість (житлова та комерційна)", "tr": "Gayrimenkul (konut ve ticari)", "ur": "جائیداد (رہائشی و تجارتی)", "bn": "রিয়েল এস্টেট (আবাসিক ও বাণিজ্যিক)"},
    "mission.patrimoine":     {"fr": "Patrimoine & monuments historiques",   "en": "Heritage & historical monuments", "es": "Patrimonio y monumentos históricos", "ru": "Наследие и исторические памятники", "hi": "विरासत और ऐतिहासिक स्मारक", "uk": "Культурна спадщина та історичні пам'ятки", "tr": "Kültürel miras ve tarihi anıtlar", "ur": "ورثہ اور تاریخی عمارات", "bn": "ঐতিহ্য ও ঐতিহাসিক স্থাপনা"},
    "mission.mapping":        {"fr": "Cartographie / orthophoto (RTK / PPK)","en": "Mapping / orthophoto (RTK / PPK)", "es": "Cartografía / ortofoto (RTK / PPK)", "ru": "Картография / ортофото (RTK / PPK)", "hi": "मैपिंग / ऑर्थोफ़ोटो (RTK / PPK)", "uk": "Картографування / ортофото (RTK / PPK)", "tr": "Haritalama / ortofoto (RTK / PPK)", "ur": "نقشہ سازی / آرتھو فوٹو (RTK / PPK)", "bn": "ম্যাপিং / অর্থোফটো (RTK / PPK)"},
    "mission.3d":             {"fr": "Modélisation 3D / photogrammétrie",    "en": "3D modeling / photogrammetry", "es": "Modelado 3D / fotogrametría", "ru": "3D-моделирование / фотограмметрия", "hi": "3D मॉडलिंग / फ़ोटोग्रामेट्री", "uk": "3D-моделювання / фотограмметрія", "tr": "3B modelleme / fotogrametri", "ur": "تھری ڈی ماڈلنگ / فوٹوگرامیٹری", "bn": "থ্রিডি মডেলিং / ফটোগ্রামেট্রি"},
    "mission.topographie":    {"fr": "Topographie & levés de terrain",       "en": "Topographic survey", "es": "Topografía y levantamientos", "ru": "Топография и полевые съёмки", "hi": "स्थलाकृति और भूमि सर्वेक्षण", "uk": "Топографічна зйомка", "tr": "Topografik ölçüm", "ur": "طبعی پیمائش (ٹوپوگرافی)", "bn": "ভূ-জরিপ (টপোগ্রাফি)"},
    "mission.volumes":        {"fr": "Mesure de volumes (stocks, carrières)","en": "Volume measurement (stockpiles, quarries)", "es": "Medición de volúmenes (acopios, canteras)", "ru": "Измерение объёмов (склады, карьеры)", "hi": "आयतन माप (स्टॉकपाइल, खदानें)", "uk": "Вимірювання об'ємів (склади сипких матеріалів, кар'єри)", "tr": "Hacim ölçümü (stok sahaları, taş ocakları)", "ur": "حجم کی پیمائش (ڈھیر، کانیں)", "bn": "আয়তন পরিমাপ (স্তূপ, খাদান)"},
    "mission.inspection":     {"fr": "Inspection technique (général)",       "en": "Technical inspection (general)", "es": "Inspección técnica (general)", "ru": "Техническая инспекция (общая)", "hi": "तकनीकी निरीक्षण (सामान्य)", "uk": "Технічна інспекція (загальна)", "tr": "Teknik muayene (genel)", "ur": "تکنیکی معائنہ (عمومی)", "bn": "কারিগরি পরিদর্শন (সাধারণ)"},
    "mission.toiture":        {"fr": "Inspection toiture & façade",          "en": "Roof & facade inspection", "es": "Inspección de tejados y fachadas", "ru": "Инспекция крыш и фасадов", "hi": "छत और अग्रभाग निरीक्षण", "uk": "Інспекція покрівлі та фасаду", "tr": "Çatı ve cephe muayenesi", "ur": "چھت اور بیرونی دیوار کا معائنہ", "bn": "ছাদ ও দেয়াল পরিদর্শন"},
    "mission.ouvrage_art":    {"fr": "Inspection ouvrages d'art (ponts, viaducs)", "en": "Civil structure inspection (bridges, viaducts)", "es": "Inspección de obras civiles (puentes, viaductos)", "ru": "Инспекция инженерных сооружений (мосты, виадуки)", "hi": "सिविल संरचना निरीक्षण (पुल, वायाडक्ट)", "uk": "Інспекція інженерних споруд (мости, віадуки)", "tr": "Sanat yapısı muayenesi (köprüler, viyadükler)", "ur": "بڑے ڈھانچوں کا معائنہ (پُل، ویاڈکٹ)", "bn": "পূর্ত অবকাঠামো পরিদর্শন (সেতু, উড়ালপথ)"},
    "mission.eolienne":       {"fr": "Inspection éolienne",                  "en": "Wind turbine inspection", "es": "Inspección de aerogeneradores", "ru": "Инспекция ветрогенераторов", "hi": "पवन टरबाइन निरीक्षण", "uk": "Інспекція вітрогенераторів", "tr": "Rüzgâr türbini muayenesi", "ur": "ونڈ ٹربائن کا معائنہ", "bn": "বায়ুকল পরিদর্শন"},
    "mission.photovoltaique": {"fr": "Inspection panneaux solaires",         "en": "Solar panel inspection", "es": "Inspección de paneles solares", "ru": "Инспекция солнечных панелей", "hi": "सौर पैनल निरीक्षण", "uk": "Інспекція сонячних панелей", "tr": "Güneş paneli muayenesi", "ur": "شمسی پینل کا معائنہ", "bn": "সৌর প্যানেল পরিদর্শন"},
    "mission.ligne_ht":       {"fr": "Inspection lignes électriques HT",     "en": "High-voltage power line inspection", "es": "Inspección de líneas eléctricas de alta tensión", "ru": "Инспекция высоковольтных ЛЭП", "hi": "उच्च-वोल्टेज विद्युत लाइन निरीक्षण", "uk": "Інспекція високовольтних ліній електропередачі", "tr": "Yüksek gerilim hattı muayenesi", "ur": "ہائی وولٹیج لائن کا معائنہ", "bn": "উচ্চ ভোল্টেজ লাইন পরিদর্শন"},
    "mission.pipeline":       {"fr": "Inspection pipelines / oléoducs",      "en": "Pipeline inspection", "es": "Inspección de tuberías / oleoductos", "ru": "Инспекция трубопроводов", "hi": "पाइपलाइन निरीक्षण", "uk": "Інспекція трубопроводів", "tr": "Boru hattı muayenesi", "ur": "پائپ لائن کا معائنہ", "bn": "পাইপলাইন পরিদর্শন"},
    "mission.ferroviaire":    {"fr": "Inspection ferroviaire",               "en": "Rail inspection", "es": "Inspección ferroviaria", "ru": "Инспекция железных дорог", "hi": "रेल निरीक्षण", "uk": "Інспекція залізниці", "tr": "Demiryolu muayenesi", "ur": "ریلوے کا معائنہ", "bn": "রেলপথ পরিদর্শন"},
    "mission.industriel":     {"fr": "Inspection industrielle (silos, cheminées)", "en": "Industrial inspection (silos, stacks)", "es": "Inspección industrial (silos, chimeneas)", "ru": "Промышленная инспекция (силосы, трубы)", "hi": "औद्योगिक निरीक्षण (साइलो, चिमनियाँ)", "uk": "Промислова інспекція (силоси, димові труби)", "tr": "Endüstriyel muayene (silolar, bacalar)", "ur": "صنعتی معائنہ (سائلو، چمنیاں)", "bn": "শিল্প পরিদর্শন (সাইলো, চিমনি)"},
    "mission.thermographie":  {"fr": "Thermographie énergétique / bâtiment", "en": "Thermal imaging (energy / buildings)", "es": "Termografía energética / edificios", "ru": "Тепловизионная съёмка (энергетика / здания)", "hi": "थर्मल इमेजिंग (ऊर्जा / भवन)", "uk": "Тепловізійна зйомка (енергетика / будівлі)", "tr": "Termal görüntüleme (enerji / binalar)", "ur": "تھرمل امیجنگ (توانائی / عمارات)", "bn": "তাপচিত্র (শক্তি / ভবন)"},
    "mission.btp":            {"fr": "BTP / suivi de chantier",              "en": "Construction / site progress", "es": "Construcción / seguimiento de obra", "ru": "Строительство / контроль хода работ", "hi": "निर्माण / साइट प्रगति", "uk": "Будівництво / контроль ходу робіт", "tr": "İnşaat / şantiye takibi", "ur": "تعمیرات / سائٹ کی پیش رفت", "bn": "নির্মাণ / সাইটের অগ্রগতি"},
    "mission.agriculture":    {"fr": "Agriculture (NDVI, suivi parcelle)",   "en": "Agriculture (NDVI, plot monitoring)", "es": "Agricultura (NDVI, monitoreo de parcelas)", "ru": "Сельское хозяйство (NDVI, мониторинг участков)", "hi": "कृषि (NDVI, खेत निगरानी)", "uk": "Сільське господарство (NDVI, моніторинг полів)", "tr": "Tarım (NDVI, parsel izleme)", "ur": "زراعت (NDVI، کھیتوں کی نگرانی)", "bn": "কৃষি (NDVI, জমি পর্যবেক্ষণ)"},
    "mission.epandage":       {"fr": "Pulvérisation & épandage agricole",    "en": "Crop spraying", "es": "Fumigación y esparcido agrícola", "ru": "Опрыскивание и внесение агрохимикатов", "hi": "फ़सल छिड़काव", "uk": "Обприскування посівів", "tr": "Tarımsal ilaçlama", "ur": "فصلوں پر چھڑکاؤ", "bn": "ফসলে স্প্রে"},
    "mission.foresterie":     {"fr": "Foresterie & inventaire forestier",    "en": "Forestry & forest inventory", "es": "Silvicultura e inventario forestal", "ru": "Лесоводство и лесная таксация", "hi": "वानिकी और वन सूची", "uk": "Лісове господарство та лісовпорядкування", "tr": "Ormancılık ve orman envanteri", "ur": "جنگلات اور جنگلاتی شماری", "bn": "বনায়ন ও বনজ শুমারি"},
    "mission.feux_foret":     {"fr": "Détection / suivi feux de forêt",      "en": "Wildfire detection / monitoring", "es": "Detección / seguimiento de incendios forestales", "ru": "Обнаружение и мониторинг лесных пожаров", "hi": "जंगल की आग का पता लगाना / निगरानी", "uk": "Виявлення та моніторинг лісових пожеж", "tr": "Orman yangını tespiti / izleme", "ur": "جنگل کی آگ کی نشاندہی / نگرانی", "bn": "দাবানল শনাক্তকরণ / পর্যবেক্ষণ"},
    "mission.surveillance":   {"fr": "Surveillance / sécurité privée",       "en": "Site surveillance / private security", "es": "Vigilancia / seguridad privada", "ru": "Наблюдение / частная охрана", "hi": "निगरानी / निजी सुरक्षा", "uk": "Спостереження за об'єктом / приватна охорона", "tr": "Saha gözetimi / özel güvenlik", "ur": "سائٹ کی نگرانی / نجی سیکیورٹی", "bn": "সাইট নজরদারি / বেসরকারি নিরাপত্তা"},
    "mission.sdis":           {"fr": "Sécurité civile / SDIS / pompiers",    "en": "Civil safety / fire departments", "es": "Protección civil / bomberos", "ru": "Гражданская безопасность / пожарные службы", "hi": "नागरिक सुरक्षा / अग्निशमन विभाग", "uk": "Цивільна безпека / пожежні служби", "tr": "Sivil savunma / itfaiye", "ur": "شہری تحفظ / فائر بریگیڈ", "bn": "বেসামরিক সুরক্ষা / দমকল"},
    "mission.recherche":      {"fr": "Recherche & sauvetage (SAR)",          "en": "Search and rescue (SAR)", "es": "Búsqueda y rescate (SAR)", "ru": "Поиск и спасение (SAR)", "hi": "खोज और बचाव (SAR)", "uk": "Пошук і рятування (SAR)", "tr": "Arama kurtarma (SAR)", "ur": "تلاش اور بچاؤ (SAR)", "bn": "অনুসন্ধান ও উদ্ধার (SAR)"},
    "mission.sinistre":       {"fr": "Constat d'assurance / sinistre",       "en": "Insurance claim / damage assessment", "es": "Peritaje de seguros / siniestros", "ru": "Страховая экспертиза / оценка ущерба", "hi": "बीमा दावा / क्षति आकलन", "uk": "Страховий випадок / оцінка збитків", "tr": "Sigorta hasar tespiti", "ur": "بیمہ کا دعویٰ / نقصان کا تخمینہ", "bn": "বিমা দাবি / ক্ষয়ক্ষতি নিরূপণ"},
    "mission.environnement":  {"fr": "Suivi environnemental / pollution",    "en": "Environmental monitoring / pollution", "es": "Monitoreo ambiental / contaminación", "ru": "Экологический мониторинг / загрязнение", "hi": "पर्यावरण निगरानी / प्रदूषण", "uk": "Екологічний моніторинг / забруднення", "tr": "Çevresel izleme / kirlilik", "ur": "ماحولیاتی نگرانی / آلودگی", "bn": "পরিবেশ পর্যবেক্ষণ / দূষণ"},
    "mission.livraison":      {"fr": "Livraison (charges légères)",          "en": "Light-payload delivery", "es": "Entrega (cargas ligeras)", "ru": "Доставка (лёгкие грузы)", "hi": "डिलीवरी (हल्का पेलोड)", "uk": "Доставка легких вантажів", "tr": "Hafif yük teslimatı", "ur": "ہلکے سامان کی ترسیل", "bn": "হালকা পণ্য সরবরাহ"},
    "mission.formation":      {"fr": "Formation / accompagnement vol",       "en": "Training / flight mentorship", "es": "Formación / acompañamiento de vuelo", "ru": "Обучение / наставничество в полёте", "hi": "प्रशिक्षण / उड़ान मार्गदर्शन", "uk": "Навчання / супровід у польоті", "tr": "Eğitim / uçuş mentorluğu", "ur": "تربیت / پرواز کی رہنمائی", "bn": "প্রশিক্ষণ / উড্ডয়ন পরামর্শ"},
    "mission.autre":          {"fr": "Autre / sur mesure",                   "en": "Other / custom", "es": "Otro / a medida", "ru": "Другое / индивидуально", "hi": "अन्य / अनुकूलित", "uk": "Інше / на замовлення", "tr": "Diğer / özel", "ur": "دیگر / خصوصی", "bn": "অন্যান্য / বিশেষ"},

    # ---- Groupes de spécialités (regroupement à l'affichage)
    "mission_group.Médias & cinéma":          {"fr": "Médias & cinéma",          "en": "Media & film", "es": "Medios y cine", "ru": "Медиа и кино", "hi": "मीडिया और फ़िल्म", "uk": "Медіа та кіно", "tr": "Medya ve sinema", "ur": "میڈیا اور سنیما", "bn": "মিডিয়া ও চলচ্চিত্র"},
    "mission_group.Immobilier & patrimoine":  {"fr": "Immobilier & patrimoine",  "en": "Real estate & heritage", "es": "Inmobiliario y patrimonio", "ru": "Недвижимость и наследие", "hi": "रियल एस्टेट और विरासत", "uk": "Нерухомість і спадщина", "tr": "Gayrimenkul ve miras", "ur": "جائیداد اور ورثہ", "bn": "রিয়েল এস্টেট ও ঐতিহ্য"},
    "mission_group.Cartographie & mesure":    {"fr": "Cartographie & mesure",    "en": "Mapping & surveying", "es": "Cartografía y medición", "ru": "Картография и съёмка", "hi": "मैपिंग और सर्वेक्षण", "uk": "Картографування та вимірювання", "tr": "Haritalama ve ölçüm", "ur": "نقشہ سازی اور پیمائش", "bn": "ম্যাপিং ও জরিপ"},
    "mission_group.Inspection technique":     {"fr": "Inspection technique",     "en": "Technical inspection", "es": "Inspección técnica", "ru": "Техническая инспекция", "hi": "तकनीकी निरीक्षण", "uk": "Технічна інспекція", "tr": "Teknik muayene", "ur": "تکنیکی معائنہ", "bn": "কারিগরি পরিদর্শন"},
    "mission_group.Construction & BTP":       {"fr": "Construction & BTP",       "en": "Construction", "es": "Construcción", "ru": "Строительство", "hi": "निर्माण", "uk": "Будівництво", "tr": "İnşaat", "ur": "تعمیرات", "bn": "নির্মাণ"},
    "mission_group.Agriculture & foresterie": {"fr": "Agriculture & foresterie", "en": "Agriculture & forestry", "es": "Agricultura y silvicultura", "ru": "Сельское и лесное хозяйство", "hi": "कृषि और वानिकी", "uk": "Сільське та лісове господарство", "tr": "Tarım ve ormancılık", "ur": "زراعت اور جنگلات", "bn": "কৃষি ও বনায়ন"},
    "mission_group.Sécurité & urgence":       {"fr": "Sécurité & urgence",       "en": "Safety & emergency", "es": "Seguridad y emergencia", "ru": "Безопасность и ЧС", "hi": "सुरक्षा और आपातकाल", "uk": "Безпека та надзвичайні ситуації", "tr": "Güvenlik ve acil durum", "ur": "سیکیورٹی اور ہنگامی حالات", "bn": "নিরাপত্তা ও জরুরি অবস্থা"},
    "mission_group.Environnement":            {"fr": "Environnement",            "en": "Environment", "es": "Medio ambiente", "ru": "Экология", "hi": "पर्यावरण", "uk": "Довкілля", "tr": "Çevre", "ur": "ماحول", "bn": "পরিবেশ"},
    "mission_group.Logistique & autres":      {"fr": "Logistique & autres",      "en": "Logistics & other", "es": "Logística y otros", "ru": "Логистика и прочее", "hi": "लॉजिस्टिक्स और अन्य", "uk": "Логістика та інше", "tr": "Lojistik ve diğer", "ur": "لاجسٹکس اور دیگر", "bn": "লজিস্টিকস ও অন্যান্য"},

    # ---- Emails (sujets)
    "email.welcome.subject":      {"fr": "Bienvenue sur AubePilot",
                                    "en": "Welcome to AubePilot",
                                    "es": "Bienvenido a AubePilot",
                                    "ru": "Добро пожаловать в AubePilot",
                                    "hi": "AubePilot में आपका स्वागत है",
                                    "uk": "Ласкаво просимо на AubePilot",
                                    "tr": "AubePilot'a hoş geldiniz",
                                    "ur": "AubePilot میں خوش آمدید",
                                    "bn": "AubePilot-এ স্বাগতম"},
    "email.new_bid.subject":      {"fr": "Nouvelle offre sur « {title} »",
                                    "en": "New bid on « {title} »",
                                    "es": "Nueva oferta en « {title} »",
                                    "ru": "Новое предложение по «{title}»",
                                    "hi": "«{title}» पर नई बोली",
                                    "uk": "Нова пропозиція щодо «{title}»",
                                    "tr": "“{title}” için yeni teklif",
                                    "ur": "« {title} » پر نئی بولی",
                                    "bn": "« {title} »-এ নতুন দর"},
    "email.bid_accepted.subject": {"fr": "Votre offre est acceptée, « {title} »",
                                    "en": "Your bid was accepted, « {title} »",
                                    "es": "Su oferta ha sido aceptada, « {title} »",
                                    "ru": "Ваше предложение принято, «{title}»",
                                    "hi": "आपकी बोली स्वीकार हो गई, «{title}»",
                                    "uk": "Вашу пропозицію прийнято, «{title}»",
                                    "tr": "Teklifiniz kabul edildi: “{title}”",
                                    "ur": "آپ کی بولی قبول ہو گئی، « {title} »",
                                    "bn": "আপনার দর গৃহীত হয়েছে, « {title} »"},
    "email.new_message.subject":  {"fr": "Nouveau message, {title}",
                                    "en": "New message, {title}",
                                    "es": "Nuevo mensaje, {title}",
                                    "ru": "Новое сообщение, {title}",
                                    "hi": "नया संदेश, {title}",
                                    "uk": "Нове повідомлення, {title}",
                                    "tr": "Yeni mesaj, {title}",
                                    "ur": "نیا پیغام، {title}",
                                    "bn": "নতুন বার্তা, {title}"},

    # ---- Footer légal (Loi 25 Québec)
    "footer.privacy":  {"fr": "Confidentialité",     "en": "Privacy", "es": "Privacidad", "ru": "Конфиденциальность", "hi": "गोपनीयता", "uk": "Конфіденційність", "tr": "Gizlilik", "ur": "رازداری", "bn": "গোপনীয়তা"},
    "footer.legal":    {"fr": "Mentions légales",    "en": "Legal notice", "es": "Aviso legal", "ru": "Правовая информация", "hi": "कानूनी सूचना", "uk": "Правова інформація", "tr": "Yasal bilgiler", "ur": "قانونی اطلاع", "bn": "আইনি নোটিশ"},
    "footer.terms":    {"fr": "Conditions d'utilisation", "en": "Terms of use", "es": "Condiciones de uso", "ru": "Условия использования", "hi": "उपयोग की शर्तें", "uk": "Умови користування", "tr": "Kullanım koşulları", "ur": "شرائطِ استعمال", "bn": "ব্যবহারের শর্ত"},
    "footer.cookies":  {"fr": "Cookies",             "en": "Cookies", "es": "Cookies", "ru": "Файлы cookie", "hi": "कुकीज़", "uk": "Файли cookie", "tr": "Çerezler", "ur": "کوکیز", "bn": "কুকি"},
    "footer.rprp":     {"fr": "Contacter le RPRP",   "en": "Contact our DPO", "es": "Contactar con el RPD", "ru": "Связаться с DPO", "hi": "हमारे DPO से संपर्क करें", "uk": "Написати відповідальному за захист даних", "tr": "Veri sorumlumuza ulaşın", "ur": "ہمارے ڈیٹا افسر سے رابطہ", "bn": "আমাদের ডেটা কর্মকর্তার সঙ্গে যোগাযোগ"},
    "footer.nav_label":{"fr": "Le réseau",           "en": "The network", "es": "La red", "ru": "Сеть", "hi": "नेटवर्क", "uk": "Мережа", "tr": "Ağ", "ur": "نیٹ ورک", "bn": "নেটওয়ার্ক"},
    "footer.become_pilot": {"fr": "Devenir pilote",  "en": "Become a pilot", "es": "Hacerse piloto", "ru": "Стать пилотом", "hi": "पायलट बनें", "uk": "Стати пілотом", "tr": "Pilot olun", "ur": "پائلٹ بنیں", "bn": "পাইলট হোন"},
    "footer.how":      {"fr": "Comment ça marche",   "en": "How it works", "es": "Cómo funciona", "ru": "Как это работает", "hi": "यह कैसे काम करता है", "uk": "Як це працює", "tr": "Nasıl çalışır", "ur": "یہ کیسے کام کرتا ہے", "bn": "এটি কীভাবে কাজ করে"},
    "footer.schools":  {"fr": "Écoles & organismes", "en": "Schools & organisations", "es": "Escuelas y organismos", "ru": "Школы и организации", "hi": "स्कूल और संगठन", "uk": "Школи та організації", "tr": "Okullar ve kuruluşlar", "ur": "اسکول اور ادارے", "bn": "স্কুল ও প্রতিষ্ঠান"},
    "footer.faq":      {"fr": "FAQ",                 "en": "FAQ", "es": "FAQ", "ru": "FAQ", "hi": "FAQ", "uk": "FAQ", "tr": "FAQ", "ur": "عام سوالات", "bn": "সাধারণ প্রশ্ন"},
    "footer.contact":  {"fr": "Nous joindre",        "en": "Contact us", "es": "Contáctenos", "ru": "Связаться с нами", "hi": "संपर्क करें", "uk": "Зв'язатися з нами", "tr": "Bize ulaşın", "ur": "ہم سے رابطہ کریں", "bn": "যোগাযোগ করুন"},
    "footer.updates": {"fr": "Nouveautés", "en": "What's new", "es": "Novedades", "ru": "Что нового", "hi": "नया क्या है", "uk": "Що нового", "tr": "Yenilikler", "ur": "نیا کیا ہے", "bn": "নতুন কী"},
    "footer.pitch": {"fr": "Le réseau mondial qui réunit pilotes de drone, clients et écoles sur une seule carte.", "en": "The worldwide network bringing drone pilots, clients and schools together on a single map.", "es": "La red mundial que reúne pilotos de dron, clientes y escuelas en un solo mapa.", "ru": "Всемирная сеть, объединяющая пилотов дронов, заказчиков и школы на одной карте.", "hi": "दुनिया भर का नेटवर्क जो ड्रोन पायलटों, ग्राहकों और स्कूलों को एक ही नक्शे पर जोड़ता है।", "uk": "Всесвітня мережа, що об'єднує пілотів дронів, замовників і школи на одній карті.", "tr": "Drone pilotlarını, müşterileri ve okulları tek bir haritada buluşturan dünya çapındaki ağ.", "ur": "دنیا بھر کا نیٹ ورک جو ڈرون پائلٹس، گاہکوں اور اسکولوں کو ایک ہی نقشے پر جوڑتا ہے۔", "bn": "বিশ্বব্যাপী নেটওয়ার্ক যা ড্রোন পাইলট, গ্রাহক ও স্কুলগুলিকে একটি মানচিত্রে একত্র করে।"},
    "footer.company": {"fr": "Entreprise", "en": "Company", "es": "Empresa", "ru": "Компания", "hi": "कंपनी", "uk": "Компанія", "tr": "Şirket", "ur": "کمپنی", "bn": "কোম্পানি"},
    "footer.follow": {"fr": "Suivez-nous", "en": "Follow us", "es": "Síganos", "ru": "Мы в соцсетях", "hi": "हमें फ़ॉलो करें", "uk": "Стежте за нами", "tr": "Bizi takip edin", "ur": "ہمیں فالو کریں", "bn": "আমাদের অনুসরণ করুন"},
    "updates.eyebrow": {"fr": "Nouveautés", "en": "What's new", "es": "Novedades", "ru": "Что нового", "hi": "नया क्या है", "uk": "Що нового", "tr": "Yenilikler", "ur": "نیا کیا ہے", "bn": "নতুন কী"},
    "updates.h": {"fr": "Ce qui a changé pour vous.", "en": "What changed for you.", "es": "Lo que cambió para usted.", "ru": "Что изменилось для вас.", "hi": "आपके लिए क्या बदला।", "uk": "Що змінилося для вас.", "tr": "Sizin için neler değişti.", "ur": "آپ کے لیے کیا بدلا۔", "bn": "আপনার জন্য কী বদলেছে।"},
    "updates.lead": {"fr": "Les fonctions ajoutées pour les pilotes et les clients, des plus récentes aux plus anciennes.", "en": "The features added for pilots and clients, newest first.", "es": "Las funciones añadidas para pilotos y clientes, de la más reciente a la más antigua.", "ru": "Функции, добавленные для пилотов и клиентов, от новых к старым.", "hi": "पायलटों और ग्राहकों के लिए जोड़ी गई सुविधाएँ, सबसे नई पहले।", "uk": "Функції, додані для пілотів і клієнтів, від найновіших до найстаріших.", "tr": "Pilotlar ve müşteriler için eklenen özellikler, en yeniden en eskiye.", "ur": "پائلٹس اور کلائنٹس کے لیے شامل کی گئی سہولتیں، سب سے نئی پہلے۔", "bn": "পাইলট ও ক্লায়েন্টদের জন্য যোগ করা ফিচার, নতুন থেকে পুরোনো।"},
    "updates.contact_p": {"fr": "Une fonction vous manque ? Dites-le nous, c'est comme ça que la liste s'allonge.", "en": "Missing a feature? Tell us, that is how this list grows.", "es": "¿Le falta una función? Díganoslo, así es como crece esta lista.", "ru": "Не хватает функции? Скажите нам, так этот список и растёт.", "hi": "कोई सुविधा चाहिए? हमें बताएँ, इसी तरह यह सूची बढ़ती है।", "uk": "Бракує функції? Скажіть нам, саме так цей список і росте.", "tr": "Eksik bir özellik mi var? Bize söyleyin, bu liste böyle uzuyor.", "ur": "کوئی سہولت کم ہے؟ ہمیں بتائیں، اسی طرح یہ فہرست بڑھتی ہے۔", "bn": "কোনো ফিচার দরকার? আমাদের জানান, এভাবেই তালিকাটা বড় হয়।"},
    "footer.visits":   {"fr": "visites",             "en": "visits", "es": "visitas", "ru": "посещений", "hi": "विज़िट", "uk": "відвідувань", "tr": "ziyaret", "ur": "وزٹ", "bn": "ভিজিট"},

    # ---- Statuts (mission / bid / booking), affichés dans les .tag
    "status.open":            {"fr": "ouverte",        "en": "open", "es": "abierta", "ru": "открыто", "hi": "खुला", "uk": "відкрита", "tr": "açık", "ur": "کھلا", "bn": "খোলা"},
    "status.assigned":        {"fr": "attribuée",      "en": "assigned", "es": "asignada", "ru": "назначено", "hi": "सौंपा गया", "uk": "призначена", "tr": "atandı", "ur": "تفویض شدہ", "bn": "বরাদ্দ"},
    "status.in_progress":     {"fr": "en cours",       "en": "in progress", "es": "en curso", "ru": "в процессе", "hi": "प्रगति पर", "uk": "у виконанні", "tr": "devam ediyor", "ur": "جاری", "bn": "চলমান"},
    "status.done":            {"fr": "terminée",       "en": "done", "es": "finalizada", "ru": "выполнено", "hi": "पूर्ण", "uk": "завершена", "tr": "tamamlandı", "ur": "مکمل", "bn": "সম্পন্ন"},
    "status.cancelled":       {"fr": "annulée",        "en": "cancelled", "es": "cancelada", "ru": "отменено", "hi": "रद्द", "uk": "скасована", "tr": "iptal edildi", "ur": "منسوخ", "bn": "বাতিল"},
    "status.pending":         {"fr": "en attente",     "en": "pending", "es": "pendiente", "ru": "в ожидании", "hi": "लंबित", "uk": "очікує", "tr": "beklemede", "ur": "زیرِ التوا", "bn": "অপেক্ষমাণ"},
    "status.accepted":        {"fr": "acceptée",       "en": "accepted", "es": "aceptada", "ru": "принято", "hi": "स्वीकृत", "uk": "прийнята", "tr": "kabul edildi", "ur": "قبول شدہ", "bn": "গৃহীত"},
    "status.rejected":        {"fr": "refusée",        "en": "rejected", "es": "rechazada", "ru": "отклонено", "hi": "अस्वीकृत", "uk": "відхилена", "tr": "reddedildi", "ur": "مسترد", "bn": "প্রত্যাখ্যাত"},
    "status.withdrawn":       {"fr": "retirée",        "en": "withdrawn", "es": "retirada", "ru": "отозвано", "hi": "वापस लिया गया", "uk": "відкликана", "tr": "geri çekildi", "ur": "واپس لیا گیا", "bn": "প্রত্যাহৃত"},
    "status.pending_payment": {"fr": "paiement en attente", "en": "pending payment", "es": "pago pendiente", "ru": "ожидает оплаты", "hi": "भुगतान लंबित", "uk": "очікує оплати", "tr": "ödeme bekleniyor", "ur": "ادائیگی زیرِ التوا", "bn": "অর্থপ্রদান অপেক্ষমাণ"},
    "status.funded":          {"fr": "payée",          "en": "funded", "es": "pagada", "ru": "оплачено", "hi": "भुगतान किया गया", "uk": "оплачена", "tr": "ödendi", "ur": "رقم جمع", "bn": "অর্থ জমা"},
    "status.completed":       {"fr": "terminée",       "en": "completed", "es": "completada", "ru": "завершено", "hi": "संपन्न", "uk": "завершена", "tr": "tamamlandı", "ur": "مکمل", "bn": "সমাপ্ত"},
    "status.disputed":        {"fr": "en litige",      "en": "disputed", "es": "en disputa", "ru": "спорно", "hi": "विवादित", "uk": "у спорі", "tr": "anlaşmazlıkta", "ur": "متنازع", "bn": "বিরোধপূর্ণ"},
    "status.refunded":        {"fr": "remboursée",     "en": "refunded", "es": "reembolsada", "ru": "возвращено", "hi": "वापस किया गया", "uk": "повернена", "tr": "iade edildi", "ur": "رقم واپس", "bn": "ফেরত দেওয়া"},

    # ---- Pages d'atterrissage de l'annuaire (pays, ville, specialite)
    "landing.eyebrow_specialty": {"fr": "Spécialité drone", "en": "Drone specialty", "es": "Especialidad con drones", "ru": "Специализация пилотов дронов", "hi": "ड्रोन विशेषज्ञता", "uk": "Дрон-спеціалізація", "tr": "Drone uzmanlığı", "ur": "ڈرون اسپیشلٹی", "bn": "ড্রোন বিশেষত্ব"},
    "landing.eyebrow_place":     {"fr": "Pilotes de drone", "en": "Drone pilots", "es": "Pilotos de drones", "ru": "Пилоты дронов", "hi": "ड्रोन पायलट", "uk": "Пілоти дронів", "tr": "Drone pilotları", "ur": "ڈرون پائلٹس", "bn": "ড্রোন পাইলট"},
    "landing.h1_specialty":      {"fr": "Pilotes de drone : {specialty}", "en": "Drone pilots: {specialty}", "es": "Pilotos de drones: {specialty}", "ru": "Пилоты дронов: {specialty}", "hi": "ड्रोन पायलट: {specialty}", "uk": "Пілоти дронів: {specialty}", "tr": "Drone pilotları: {specialty}", "ur": "ڈرون پائلٹس: {specialty}", "bn": "ড্রোন পাইলট: {specialty}"},
    "landing.h1_place":          {"fr": "Pilotes de drone {in_place}", "en": "Drone pilots in {place}", "es": "Pilotos de drones en {place}", "ru": "Пилоты дронов: {place}", "hi": "{place} में ड्रोन पायलट", "uk": "Пілоти дронів: {place}", "tr": "{place} drone pilotları", "ur": "{place} میں ڈرون پائلٹس", "bn": "{place}-এ ড্রোন পাইলট"},
    "landing.count":             {"fr": "{n} pilote(s) disponible(s)", "en": "{n} pilot(s) available", "es": "{n} piloto(s) disponible(s)", "ru": "Доступно пилотов: {n}", "hi": "{n} पायलट उपलब्ध", "uk": "Доступно пілотів: {n}", "tr": "{n} pilot müsait", "ur": "{n} پائلٹ دستیاب", "bn": "{n} জন পাইলট উপলব্ধ"},
    "landing.lead_specialty":    {"fr": "Pilotes de drone certifiés pour {specialty} : comparez brevets, matériel et avis, puis demandez un devis gratuit.",
                                  "en": "Certified drone pilots for {specialty}: compare licences, gear and reviews, then request a free quote.",
                                  "es": "Pilotos de drones certificados para {specialty}: compare licencias, equipo y reseñas, y luego solicite un presupuesto gratis.",
                                  "ru": "Сертифицированные пилоты дронов по направлению «{specialty}»: сравните лицензии, оборудование и отзывы, затем запросите бесплатный расчёт.",
                                  "hi": "{specialty} के लिए प्रमाणित ड्रोन पायलट: लाइसेंस, उपकरण और समीक्षाओं की तुलना करें, फिर मुफ़्त कोटेशन माँगें।",
                                  "uk": "Сертифіковані пілоти дронів у категорії «{specialty}»: порівняйте ліцензії, обладнання й відгуки, а тоді запросіть безкоштовний кошторис.",
                                  "tr": "{specialty} için sertifikalı drone pilotları: lisansları, ekipmanı ve yorumları karşılaştırın, ardından ücretsiz teklif isteyin.",
                                  "ur": "{specialty} کے لیے سرٹیفائیڈ ڈرون پائلٹس: لائسنس، آلات اور ریویوز کا موازنہ کریں، پھر مفت کوٹیشن طلب کریں۔",
                                  "bn": "{specialty} কাজের জন্য সার্টিফাইড ড্রোন পাইলট: লাইসেন্স, সরঞ্জাম ও রিভিউ তুলনা করুন, তারপর বিনামূল্যে কোটেশন চান।"},
    "landing.lead_place":        {"fr": "Pilotes de drone certifiés {in_place} : comparez brevets, matériel et avis, puis demandez un devis gratuit.",
                                  "en": "Certified drone pilots in {place}: compare licences, gear and reviews, then request a free quote.",
                                  "es": "Pilotos de drones certificados en {place}: compare licencias, equipo y reseñas, y luego solicite un presupuesto gratis.",
                                  "ru": "Сертифицированные пилоты дронов ({place}): сравните лицензии, оборудование и отзывы, затем запросите бесплатный расчёт.",
                                  "hi": "{place} में प्रमाणित ड्रोन पायलट: लाइसेंस, उपकरण और समीक्षाओं की तुलना करें, फिर मुफ़्त कोटेशन माँगें।",
                                  "uk": "Сертифіковані пілоти дронів, {place}: порівняйте ліцензії, обладнання й відгуки, а тоді запросіть безкоштовний кошторис.",
                                  "tr": "{place} bölgesinde sertifikalı drone pilotları: lisansları, ekipmanı ve yorumları karşılaştırın, ardından ücretsiz teklif isteyin.",
                                  "ur": "{place} میں سرٹیفائیڈ ڈرون پائلٹس: لائسنس، آلات اور ریویوز کا موازنہ کریں، پھر مفت کوٹیشن طلب کریں۔",
                                  "bn": "{place}-এ সার্টিফাইড ড্রোন পাইলট: লাইসেন্স, সরঞ্জাম ও রিভিউ তুলনা করুন, তারপর বিনামূল্যে কোটেশন চান।"},
    "landing.empty":             {"fr": "Aucun pilote pour cette recherche pour le moment. Parcourez tous les pilotes ou publiez une mission : les pilotes du réseau vous répondent.",
                                  "en": "No pilot for this search yet. Browse all pilots or post a mission: the network's pilots will answer.",
                                  "es": "Por el momento no hay pilotos para esta búsqueda. Explore todos los pilotos o publique una misión: los pilotos de la red le responderán.",
                                  "ru": "По этому запросу пока нет пилотов. Посмотрите всех пилотов или разместите заказ: пилоты сети вам ответят.",
                                  "hi": "इस खोज के लिए अभी कोई पायलट नहीं है। सभी पायलट देखें या कोई मिशन पोस्ट करें: नेटवर्क के पायलट आपको जवाब देंगे।",
                                  "uk": "За цим запитом поки немає пілотів. Перегляньте всіх пілотів або опублікуйте завдання: пілоти мережі вам відповідять.",
                                  "tr": "Bu arama için henüz pilot yok. Tüm pilotlara göz atın veya bir görev yayınlayın: ağdaki pilotlar size yanıt verir.",
                                  "ur": "اس تلاش کے لیے فی الحال کوئی پائلٹ نہیں۔ تمام پائلٹس دیکھیں یا مشن پوسٹ کریں: نیٹ ورک کے پائلٹس آپ کو جواب دیں گے۔",
                                  "bn": "এই অনুসন্ধানের জন্য এখনও কোনো পাইলট নেই। সব পাইলট দেখুন অথবা একটি মিশন পোস্ট করুন: নেটওয়ার্কের পাইলটরা আপনাকে সাড়া দেবেন।"},
    "landing.hub_title":         {"fr": "Explorer l'annuaire", "en": "Explore the directory", "es": "Explorar el directorio", "ru": "Смотреть каталог", "hi": "डायरेक्टरी देखें", "uk": "Переглянути каталог", "tr": "Rehberi keşfedin", "ur": "ڈائریکٹری براؤز کریں", "bn": "ডিরেক্টরি ঘুরে দেখুন"},
    "landing.by_country":        {"fr": "Par pays", "en": "By country", "es": "Por país", "ru": "По странам", "hi": "देश के अनुसार", "uk": "За країною", "tr": "Ülkeye göre", "ur": "ملک کے لحاظ سے", "bn": "দেশ অনুযায়ী"},
    "landing.by_city":           {"fr": "Par ville", "en": "By city", "es": "Por ciudad", "ru": "По городам", "hi": "शहर के अनुसार", "uk": "За містом", "tr": "Şehre göre", "ur": "شہر کے لحاظ سے", "bn": "শহর অনুযায়ী"},
    "nav.suggest_lang":          {"fr": "Ce site existe aussi en français.", "en": "This site is also available in English.", "es": "Este sitio también está disponible en español.", "ru": "Этот сайт доступен и на русском языке.", "hi": "यह साइट हिन्दी में भी उपलब्ध है।", "uk": "Цей сайт доступний і українською.", "tr": "Bu site Türkçe olarak da mevcut.", "ur": "یہ سائٹ اردو میں بھی دستیاب ہے۔", "bn": "এই সাইটটি বাংলাতেও পাওয়া যায়।"},
    "nav.suggest_open":          {"fr": "Voir en français", "en": "View in English", "es": "Ver en español", "ru": "Открыть на русском", "hi": "हिन्दी में देखें", "uk": "Відкрити українською", "tr": "Türkçe görüntüle", "ur": "اردو میں دیکھیں", "bn": "বাংলায় দেখুন"},
    "nav.suggest_close":         {"fr": "Non merci", "en": "No thanks", "es": "No, gracias", "ru": "Нет, спасибо", "hi": "नहीं, धन्यवाद", "uk": "Ні, дякую", "tr": "Hayır, teşekkürler", "ur": "نہیں، شکریہ", "bn": "না, ধন্যবাদ"},
    "nav.breadcrumb":            {"fr": "Fil d'Ariane", "en": "Breadcrumb", "es": "Ruta de navegación", "ru": "Навигационная цепочка", "hi": "ब्रेडक्रम्ब", "uk": "Навігаційний ланцюжок", "tr": "Gezinti yolu", "ur": "راستہ", "bn": "ব্রেডক্রাম্ব"},

    # ---- Carte interactive (fenetres, calques)
    "map.view_profile":          {"fr": "Voir le profil →", "en": "View profile →", "es": "Ver el perfil →", "ru": "Открыть профиль →", "hi": "प्रोफ़ाइल देखें →", "uk": "Переглянути профіль →", "tr": "Profili gör →", "ur": "پروفائل دیکھیں →", "bn": "প্রোফাইল দেখুন →"},
    "map.view_mission":          {"fr": "Voir la mission →", "en": "View mission →", "es": "Ver la misión →", "ru": "Открыть задание →", "hi": "मिशन देखें →", "uk": "Переглянути місію →", "tr": "Görevi gör →", "ur": "مشن دیکھیں →", "bn": "মিশন দেখুন →"},
    "map.members":               {"fr": "membres", "en": "members", "es": "miembros", "ru": "участников", "hi": "सदस्य", "uk": "учасників", "tr": "üye", "ur": "اراکین", "bn": "সদস্য"},
    "map.radius":                {"fr": "rayon", "en": "radius", "es": "radio", "ru": "радиус", "hi": "दायरा", "uk": "радіус", "tr": "yarıçap", "ur": "دائرہ", "bn": "ব্যাসার্ধ"},
    "map.points":                {"fr": "{n} point(s) sur la carte", "en": "{n} point(s) on the map", "es": "{n} punto(s) en el mapa", "ru": "{n} точек на карте", "hi": "मानचित्र पर {n} बिंदु", "uk": "{n} точок на мапі", "tr": "Haritada {n} nokta", "ur": "نقشے پر {n} مقامات", "bn": "মানচিত্রে {n}টি পয়েন্ট"},
    "map.satellite":             {"fr": "Satellite", "en": "Satellite", "es": "Satélite", "ru": "Спутник", "hi": "सैटेलाइट", "uk": "Супутник", "tr": "Uydu", "ur": "سیٹلائٹ", "bn": "স্যাটেলাইট"},
    "map.plan":                  {"fr": "Plan", "en": "Map", "es": "Mapa", "ru": "Карта", "hi": "नक्शा", "uk": "Мапа", "tr": "Harita", "ur": "نقشہ", "bn": "মানচিত্র"},
    "map.to_satellite":          {"fr": "Voir en satellite", "en": "Switch to satellite", "es": "Ver en satélite", "ru": "Спутниковый вид", "hi": "सैटेलाइट दृश्य", "uk": "Супутниковий вигляд", "tr": "Uydu görünümüne geç", "ur": "سیٹلائٹ منظر", "bn": "স্যাটেলাইট ভিউ"},
    "map.to_plan":               {"fr": "Revenir au plan", "en": "Switch back to map", "es": "Volver al mapa", "ru": "Вернуться к карте", "hi": "नक्शे पर लौटें", "uk": "Повернутися до мапи", "tr": "Haritaya dön", "ur": "نقشے پر واپس", "bn": "মানচিত্রে ফিরুন"},
    "map.mission":               {"fr": "Mission", "en": "Mission", "es": "Misión", "ru": "Задание", "hi": "मिशन", "uk": "Місія", "tr": "Görev", "ur": "مشن", "bn": "মিশন"},
    # ---- Livrables : ce que le client recoit
    "deliverable.photos_hd":         {"fr": "Photos haute définition", "en": "High-resolution photos", "es": "Fotos en alta definición", "ru": "Фото высокого разрешения", "hi": "हाई-रिज़ॉल्यूशन तस्वीरें", "uk": "Фото високої роздільності", "tr": "Yüksek çözünürlüklü fotoğraf", "ur": "ہائی ریزولوشن تصاویر", "bn": "উচ্চ রেজোলিউশনের ছবি"},
    "deliverable.photos_raw":        {"fr": "Fichiers RAW", "en": "RAW files", "es": "Archivos RAW", "ru": "Файлы RAW", "hi": "RAW फ़ाइलें", "uk": "Файли RAW", "tr": "RAW dosyaları", "ur": "RAW فائلیں", "bn": "RAW ফাইল"},
    "deliverable.video_4k":          {"fr": "Vidéo 4K", "en": "4K video", "es": "Vídeo 4K", "ru": "Видео 4K", "hi": "4K वीडियो", "uk": "Відео 4K", "tr": "4K video", "ur": "4K ویڈیو", "bn": "4K ভিডিও"},
    "deliverable.video_montee":      {"fr": "Vidéo montée", "en": "Edited video", "es": "Vídeo editado", "ru": "Смонтированное видео", "hi": "संपादित वीडियो", "uk": "Змонтоване відео", "tr": "Kurgulanmış video", "ur": "ایڈٹ شدہ ویڈیو", "bn": "সম্পাদিত ভিডিও"},
    "deliverable.panorama_360":      {"fr": "Panorama 360°", "en": "360° panorama", "es": "Panorama 360°", "ru": "Панорама 360°", "hi": "360° पैनोरमा", "uk": "Панорама 360°", "tr": "360° panorama", "ur": "360° پینوراما", "bn": "360° প্যানোরামা"},
    "deliverable.visite_virtuelle":  {"fr": "Visite virtuelle", "en": "Virtual tour", "es": "Visita virtual", "ru": "Виртуальный тур", "hi": "वर्चुअल टूर", "uk": "Віртуальний тур", "tr": "Sanal tur", "ur": "ورچوئل ٹور", "bn": "ভার্চুয়াল ট্যুর"},
    "deliverable.orthophoto":        {"fr": "Orthophoto géoréférencée", "en": "Georeferenced orthophoto", "es": "Ortofoto georreferenciada", "ru": "Геопривязанная ортофотокарта", "hi": "जियोरेफ़रेंस्ड ऑर्थोफ़ोटो", "uk": "Геоприв'язана ортофото", "tr": "Coğrafi referanslı ortofoto", "ur": "جیو ریفرنسڈ آرتھو فوٹو", "bn": "জিওরেফারেন্সড অর্থোফটো"},
    "deliverable.modele_3d":         {"fr": "Modèle 3D", "en": "3D model", "es": "Modelo 3D", "ru": "3D-модель", "hi": "3D मॉडल", "uk": "3D-модель", "tr": "3D model", "ur": "تھری ڈی ماڈل", "bn": "থ্রিডি মডেল"},
    "deliverable.nuage_points":      {"fr": "Nuage de points", "en": "Point cloud", "es": "Nube de puntos", "ru": "Облако точек", "hi": "पॉइंट क्लाउड", "uk": "Хмара точок", "tr": "Nokta bulutu", "ur": "پوائنٹ کلاؤڈ", "bn": "পয়েন্ট ক্লাউড"},
    "deliverable.mnt":               {"fr": "Modèle numérique de terrain", "en": "Digital terrain model", "es": "Modelo digital del terreno", "ru": "Цифровая модель рельефа", "hi": "डिजिटल भू-भाग मॉडल", "uk": "Цифрова модель рельєфу", "tr": "Sayısal arazi modeli", "ur": "ڈیجیٹل زمینی ماڈل", "bn": "ডিজিটাল ভূমি মডেল"},
    "deliverable.rapport_inspection":{"fr": "Rapport d'inspection PDF", "en": "PDF inspection report", "es": "Informe de inspección en PDF", "ru": "Отчёт об осмотре в PDF", "hi": "PDF निरीक्षण रिपोर्ट", "uk": "Звіт про огляд у PDF", "tr": "PDF muayene raporu", "ur": "PDF معائنہ رپورٹ", "bn": "PDF পরিদর্শন প্রতিবেদন"},
    "deliverable.rapport_thermique": {"fr": "Rapport thermographique", "en": "Thermal report", "es": "Informe termográfico", "ru": "Тепловизионный отчёт", "hi": "थर्मल रिपोर्ट", "uk": "Тепловізійний звіт", "tr": "Termal rapor", "ur": "تھرمل رپورٹ", "bn": "তাপীয় প্রতিবেদন"},
    "deliverable.ndvi":              {"fr": "Cartographie NDVI", "en": "NDVI mapping", "es": "Cartografía NDVI", "ru": "NDVI-картография", "hi": "NDVI मानचित्रण", "uk": "NDVI-картографування", "tr": "NDVI haritalama", "ur": "NDVI نقشہ سازی", "bn": "NDVI ম্যাপিং"},
    "deliverable.timelapse":         {"fr": "Timelapse", "en": "Timelapse", "es": "Timelapse", "ru": "Таймлапс", "hi": "टाइमलैप्स", "uk": "Таймлапс", "tr": "Timelapse", "ur": "ٹائم لیپس", "bn": "টাইমল্যাপস"},
    "deliverable.cloud":             {"fr": "Remise par lien cloud", "en": "Delivery via cloud link", "es": "Entrega por enlace en la nube", "ru": "Передача по облачной ссылке", "hi": "क्लाउड लिंक से सुपुर्दगी", "uk": "Передача за хмарним посиланням", "tr": "Bulut bağlantısıyla teslim", "ur": "کلاؤڈ لنک سے حوالگی", "bn": "ক্লাউড লিংকে হস্তান্তর"},

    "deliverables.title":  {"fr": "Livrables proposés", "en": "Deliverables offered", "es": "Entregables ofrecidos", "ru": "Что вы получите", "hi": "प्रस्तावित डिलिवरेबल", "uk": "Що ви отримаєте", "tr": "Sunulan çıktılar", "ur": "پیش کردہ نتائج", "bn": "প্রদত্ত ডেলিভারেবল"},
    "deliverables.none":   {"fr": "Livrables non renseignés.", "en": "No deliverables listed.", "es": "Entregables no indicados.", "ru": "Не указано.", "hi": "कोई डिलिवरेबल नहीं बताया गया।", "uk": "Не вказано.", "tr": "Belirtilmemiş.", "ur": "کچھ درج نہیں۔", "bn": "কিছু জানানো হয়নি।"},
    "deliverables.hint":   {"fr": "Ce que le client repart avec, à la fin de la mission.", "en": "What the client walks away with at the end of the job.", "es": "Lo que el cliente se lleva al terminar la misión.", "ru": "То, что клиент получает по итогам задания.", "hi": "मिशन के अंत में ग्राहक जो लेकर जाता है।", "uk": "Те, що клієнт отримує наприкінці місії.", "tr": "Görev sonunda müşterinin eline geçen şey.", "ur": "مشن کے آخر میں کلائنٹ کو کیا ملتا ہے۔", "bn": "মিশন শেষে ক্লায়েন্ট যা নিয়ে যান।"},

    # ---- Liens professionnels : preuves hors plateforme
    "links.title":         {"fr": "Présence professionnelle", "en": "Professional presence", "es": "Presencia profesional", "ru": "Профессиональное присутствие", "hi": "पेशेवर उपस्थिति", "uk": "Професійна присутність", "tr": "Profesyonel varlık", "ur": "پیشہ ورانہ موجودگی", "bn": "পেশাদার উপস্থিতি"},
    "links.hidden":        {"fr": "Ce pilote a {n} référence(s) publique(s). Les adresses sont révélées après le paiement d'une première mission.",
                            "en": "This pilot has {n} public reference(s). The addresses are revealed after a first job is paid.",
                            "es": "Este piloto tiene {n} referencia(s) pública(s). Las direcciones se revelan tras pagar una primera misión.",
                            "ru": "У этого пилота {n} публичных ссылок. Адреса открываются после оплаты первого задания.",
                            "hi": "इस पायलट के {n} सार्वजनिक संदर्भ हैं। पहला मिशन भुगतान के बाद पते दिखाए जाते हैं।",
                            "uk": "У цього пілота {n} публічних посилань. Адреси відкриваються після оплати першої місії.",
                            "tr": "Bu pilotun {n} herkese açık referansı var. Adresler ilk görev ödendikten sonra açılır.",
                            "ur": "اس پائلٹ کے {n} عوامی حوالے ہیں۔ پتے پہلے مشن کی ادائیگی کے بعد ظاہر ہوتے ہیں۔",
                            "bn": "এই পাইলটের {n}টি প্রকাশ্য সূত্র আছে। প্রথম মিশনের অর্থ পরিশোধের পরে ঠিকানা দেখানো হয়।"},
    "links.hint":          {"fr": "Site, avis Google, réseaux : la preuve de votre travail hors de la plateforme.",
                            "en": "Website, Google reviews, networks: proof of your work outside the platform.",
                            "es": "Sitio, reseñas de Google, redes: la prueba de su trabajo fuera de la plataforma.",
                            "ru": "Сайт, отзывы Google, соцсети: подтверждение вашей работы вне платформы.",
                            "hi": "वेबसाइट, Google समीक्षाएँ, नेटवर्क: मंच के बाहर आपके काम का प्रमाण।",
                            "uk": "Сайт, відгуки Google, мережі: підтвердження вашої роботи поза платформою.",
                            "tr": "Site, Google yorumları, ağlar: platform dışındaki işinizin kanıtı.",
                            "ur": "ویب سائٹ، گوگل جائزے، نیٹ ورکس: پلیٹ فارم سے باہر آپ کے کام کا ثبوت۔",
                            "bn": "ওয়েবসাইট, গুগল রিভিউ, নেটওয়ার্ক: প্ল্যাটফর্মের বাইরে আপনার কাজের প্রমাণ।"},

    # ---- Trafic aerien ADS-B sur la carte (adsb.lol)
    "adsb.button":      {"fr": "Aéronefs", "en": "Aircraft", "es": "Aeronaves", "ru": "Самолёты", "hi": "विमान", "uk": "Літаки", "tr": "Uçaklar", "ur": "طیارے", "bn": "উড়োজাহাজ"},
    "adsb.on":          {"fr": "Afficher le trafic aérien en direct", "en": "Show live air traffic", "es": "Mostrar el tráfico aéreo en directo", "ru": "Показать воздушное движение", "hi": "लाइव हवाई यातायात दिखाएँ", "uk": "Показати повітряний рух", "tr": "Canlı hava trafiğini göster", "ur": "براہِ راست فضائی ٹریفک دکھائیں", "bn": "সরাসরি আকাশপথের ট্রাফিক দেখান"},
    "adsb.off":         {"fr": "Masquer le trafic aérien", "en": "Hide air traffic", "es": "Ocultar el tráfico aéreo", "ru": "Скрыть воздушное движение", "hi": "हवाई यातायात छिपाएँ", "uk": "Сховати повітряний рух", "tr": "Hava trafiğini gizle", "ur": "فضائی ٹریفک چھپائیں", "bn": "আকাশপথের ট্রাফিক লুকান"},
    "adsb.summary":     {"fr": "{n} aéronef(s) dans la zone · {low} sous 1 500 m", "en": "{n} aircraft in range · {low} below 1,500 m", "es": "{n} aeronave(s) en la zona · {low} por debajo de 1 500 m", "ru": "{n} ВС в зоне · {low} ниже 1 500 м", "hi": "क्षेत्र में {n} विमान · {low} 1,500 मी से नीचे", "uk": "{n} ПС у зоні · {low} нижче 1 500 м", "tr": "Bölgede {n} uçak · {low} tanesi 1.500 m altında", "ur": "علاقے میں {n} طیارے · {low} 1500 میٹر سے نیچے", "bn": "এলাকায় {n}টি উড়োজাহাজ · {low}টি 1,500 মিটারের নিচে"},
    "adsb.unavailable": {"fr": "Trafic aérien indisponible pour le moment.", "en": "Air traffic unavailable right now.", "es": "Tráfico aéreo no disponible por ahora.", "ru": "Данные о движении сейчас недоступны.", "hi": "हवाई यातायात अभी उपलब्ध नहीं।", "uk": "Дані про рух зараз недоступні.", "tr": "Hava trafiği şu an alınamıyor.", "ur": "فضائی ٹریفک فی الحال دستیاب نہیں۔", "bn": "আকাশপথের ট্রাফিক এখন পাওয়া যাচ্ছে না।"},
    "adsb.notice":      {"fr": "Récepteurs bénévoles : les aéronefs sans transpondeur ADS-B n'apparaissent pas. Altitude barométrique, par rapport à la mer. Ce n'est pas un radar de contrôle aérien.",
                         "en": "Volunteer receivers: aircraft without an ADS-B transponder do not appear. Barometric altitude, above sea level. This is not an air traffic control radar.",
                         "es": "Receptores voluntarios: las aeronaves sin transpondedor ADS-B no aparecen. Altitud barométrica sobre el nivel del mar. No es un radar de control aéreo.",
                         "ru": "Любительские приёмники: борта без транспондера ADS-B не видны. Барометрическая высота над уровнем моря. Это не радар УВД.",
                         "hi": "स्वयंसेवी रिसीवर: ADS-B ट्रांसपोंडर रहित विमान नहीं दिखते। बैरोमीट्रिक ऊँचाई, समुद्र तल से। यह हवाई यातायात नियंत्रण रडार नहीं है।",
                         "uk": "Волонтерські приймачі: борти без транспондера ADS-B не видно. Барометрична висота над рівнем моря. Це не радар УПР.",
                         "tr": "Gönüllü alıcılar: ADS-B transponderi olmayan uçaklar görünmez. Deniz seviyesine göre barometrik irtifa. Bu bir hava trafik kontrol radarı değildir.",
                         "ur": "رضاکار ریسیورز: ADS-B ٹرانسپونڈر کے بغیر طیارے نظر نہیں آتے۔ بیرومیٹرک بلندی، سطحِ سمندر سے۔ یہ ایئر ٹریفک کنٹرول ریڈار نہیں ہے۔",
                         "bn": "স্বেচ্ছাসেবী রিসিভার: ADS-B ট্রান্সপন্ডারবিহীন উড়োজাহাজ দেখা যায় না। ব্যারোমেট্রিক উচ্চতা, সমুদ্রপৃষ্ঠ থেকে। এটি এয়ার ট্রাফিক কন্ট্রোল রাডার নয়।"},
    "adsb.credit":      {"fr": "Trafic : adsb.lol (réseau communautaire, données ODbL)", "en": "Traffic: adsb.lol (community network, ODbL data)", "es": "Tráfico: adsb.lol (red comunitaria, datos ODbL)", "ru": "Движение: adsb.lol (сообщество, данные ODbL)", "hi": "यातायात: adsb.lol (सामुदायिक नेटवर्क, ODbL डेटा)", "uk": "Рух: adsb.lol (спільнота, дані ODbL)", "tr": "Trafik: adsb.lol (topluluk ağı, ODbL veri)", "ur": "ٹریفک: adsb.lol (کمیونٹی نیٹ ورک، ODbL ڈیٹا)", "bn": "ট্রাফিক: adsb.lol (কমিউনিটি নেটওয়ার্ক, ODbL ডেটা)"},
    "adsb.zoom_in":     {"fr": "Zoomez sur une zone : le trafic s'affiche dans un rayon de 280 km autour du centre de la carte.", "en": "Zoom in on an area: traffic is shown within 280 km of the map centre.", "es": "Acerque una zona: el tráfico se muestra en un radio de 280 km alrededor del centro del mapa.", "ru": "Приблизьте карту: движение показывается в радиусе 280 км от центра.", "hi": "किसी क्षेत्र पर ज़ूम करें: मानचित्र के केंद्र से 280 किमी के भीतर यातायात दिखता है।", "uk": "Наблизьте мапу: рух показано в радіусі 280 км від центру.", "tr": "Bir bölgeye yakınlaşın: trafik harita merkezinin 280 km çevresinde gösterilir.", "ur": "کسی علاقے پر زوم کریں: ٹریفک نقشے کے مرکز سے 280 کلومیٹر کے دائرے میں دکھائی جاتی ہے۔", "bn": "কোনো এলাকায় জুম করুন: মানচিত্রের কেন্দ্র থেকে 280 কিমির মধ্যে ট্রাফিক দেখানো হয়।"},
    "map.about":        {"fr": "À propos de ces données", "en": "About this data", "es": "Sobre estos datos", "ru": "Об этих данных", "hi": "इस डेटा के बारे में", "uk": "Про ці дані", "tr": "Bu veriler hakkında", "ur": "اس ڈیٹا کے بارے میں", "bn": "এই তথ্য সম্পর্কে"},
    "map.close":        {"fr": "Fermer", "en": "Close", "es": "Cerrar", "ru": "Закрыть", "hi": "बंद करें", "uk": "Закрити", "tr": "Kapat", "ur": "بند کریں", "bn": "বন্ধ করুন"},
    "adsb.alt":         {"fr": "altitude", "en": "altitude", "es": "altitud", "ru": "высота", "hi": "ऊँचाई", "uk": "висота", "tr": "irtifa", "ur": "بلندی", "bn": "উচ্চতা"},
    "adsb.speed":       {"fr": "vitesse", "en": "speed", "es": "velocidad", "ru": "скорость", "hi": "गति", "uk": "швидкість", "tr": "hız", "ur": "رفتار", "bn": "গতি"},
    "adsb.track":       {"fr": "cap", "en": "track", "es": "rumbo", "ru": "курс", "hi": "दिशा", "uk": "курс", "tr": "rota", "ur": "سمت", "bn": "গতিপথ"},
    "adsb.climb":       {"fr": "en montée", "en": "climbing", "es": "en ascenso", "ru": "набор", "hi": "चढ़ाई", "uk": "набір", "tr": "tırmanıyor", "ur": "بلند ہو رہا", "bn": "উঠছে"},
    "adsb.descent":     {"fr": "en descente", "en": "descending", "es": "en descenso", "ru": "снижение", "hi": "उतराई", "uk": "зниження", "tr": "alçalıyor", "ur": "نیچے آ رہا", "bn": "নামছে"},
    "adsb.ground":      {"fr": "au sol", "en": "on ground", "es": "en tierra", "ru": "на земле", "hi": "ज़मीन पर", "uk": "на землі", "tr": "yerde", "ur": "زمین پر", "bn": "মাটিতে"},
    "adsb.low":         {"fr": "basse altitude", "en": "low altitude", "es": "baja altitud", "ru": "малая высота", "hi": "कम ऊँचाई", "uk": "мала висота", "tr": "alçak irtifa", "ur": "کم بلندی", "bn": "নিম্ন উচ্চতা"},
    "adsb.emergency":   {"fr": "URGENCE", "en": "EMERGENCY", "es": "EMERGENCIA", "ru": "АВАРИЯ", "hi": "आपातकाल", "uk": "АВАРІЯ", "tr": "ACİL DURUM", "ur": "ہنگامی", "bn": "জরুরি"},
    "adsb.squawk":      {"fr": "transpondeur", "en": "squawk", "es": "transpondedor", "ru": "сквок", "hi": "स्क्वॉक", "uk": "сквок", "tr": "squawk", "ur": "اسکواک", "bn": "স্কোয়াক"},
    "adsb.cat.light":      {"fr": "avion léger", "en": "light aircraft", "es": "avión ligero", "ru": "лёгкий самолёт", "hi": "हल्का विमान", "uk": "легкий літак", "tr": "hafif uçak", "ur": "ہلکا طیارہ", "bn": "হালকা বিমান"},
    "adsb.cat.small":      {"fr": "avion moyen", "en": "small aircraft", "es": "avión mediano", "ru": "малый самолёт", "hi": "छोटा विमान", "uk": "малий літак", "tr": "küçük uçak", "ur": "چھوٹا طیارہ", "bn": "ছোট বিমান"},
    "adsb.cat.large":      {"fr": "avion de ligne", "en": "airliner", "es": "avión de línea", "ru": "лайнер", "hi": "यात्री विमान", "uk": "лайнер", "tr": "yolcu uçağı", "ur": "مسافر طیارہ", "bn": "যাত্রীবাহী বিমান"},
    "adsb.cat.heavy":      {"fr": "gros porteur", "en": "heavy", "es": "gran porte", "ru": "тяжёлый", "hi": "भारी विमान", "uk": "важкий", "tr": "ağır uçak", "ur": "بھاری طیارہ", "bn": "ভারী বিমান"},
    "adsb.cat.highperf":   {"fr": "haute performance", "en": "high performance", "es": "alto rendimiento", "ru": "скоростной", "hi": "उच्च प्रदर्शन", "uk": "швидкісний", "tr": "yüksek performans", "ur": "تیز رفتار", "bn": "উচ্চ কর্মক্ষমতা"},
    "adsb.cat.rotorcraft": {"fr": "hélicoptère", "en": "helicopter", "es": "helicóptero", "ru": "вертолёт", "hi": "हेलीकॉप्टर", "uk": "гелікоптер", "tr": "helikopter", "ur": "ہیلی کاپٹر", "bn": "হেলিকপ্টার"},
    "adsb.cat.glider":     {"fr": "planeur", "en": "glider", "es": "planeador", "ru": "планер", "hi": "ग्लाइडर", "uk": "планер", "tr": "planör", "ur": "گلائیڈر", "bn": "গ্লাইডার"},
    "adsb.cat.balloon":    {"fr": "ballon", "en": "balloon", "es": "globo", "ru": "аэростат", "hi": "गुब्बारा", "uk": "аеростат", "tr": "balon", "ur": "غبارہ", "bn": "বেলুন"},
    "adsb.cat.ultralight": {"fr": "ULM", "en": "ultralight", "es": "ultraligero", "ru": "сверхлёгкий", "hi": "अल्ट्रालाइट", "uk": "надлегкий", "tr": "ultralight", "ur": "الٹرا لائٹ", "bn": "আল্ট্রালাইট"},
    "adsb.cat.uav":        {"fr": "drone", "en": "drone", "es": "dron", "ru": "беспилотник", "hi": "ड्रोन", "uk": "безпілотник", "tr": "drone", "ur": "ڈرون", "bn": "ড্রোন"},
    "adsb.cat.space":      {"fr": "véhicule spatial", "en": "space vehicle", "es": "vehículo espacial", "ru": "космический аппарат", "hi": "अंतरिक्ष यान", "uk": "космічний апарат", "tr": "uzay aracı", "ur": "خلائی گاڑی", "bn": "মহাকাশযান"},
    "adsb.cat.vehicle":    {"fr": "véhicule au sol", "en": "ground vehicle", "es": "vehículo terrestre", "ru": "наземное ТС", "hi": "भूमि वाहन", "uk": "наземний транспорт", "tr": "yer aracı", "ur": "زمینی گاڑی", "bn": "ভূমি যান"},
    "adsb.cat.unknown":    {"fr": "aéronef", "en": "aircraft", "es": "aeronave", "ru": "ВС", "hi": "विमान", "uk": "ПС", "tr": "uçak", "ur": "طیارہ", "bn": "উড়োজাহাজ"},

    # ---- Meteo sur la carte (Open-Meteo + radar RainViewer)
    "meteo.button":     {"fr": "Météo", "en": "Weather", "es": "Tiempo", "ru": "Погода", "hi": "मौसम", "uk": "Погода", "tr": "Hava", "ur": "موسم", "bn": "আবহাওয়া"},
    "meteo.on":         {"fr": "Afficher la météo et le radar", "en": "Show weather and radar", "es": "Mostrar el tiempo y el radar", "ru": "Показать погоду и радар", "hi": "मौसम और रडार दिखाएँ", "uk": "Показати погоду та радар", "tr": "Hava durumunu ve radarı göster", "ur": "موسم اور ریڈار دکھائیں", "bn": "আবহাওয়া ও রাডার দেখান"},
    "meteo.off":        {"fr": "Masquer la météo", "en": "Hide weather", "es": "Ocultar el tiempo", "ru": "Скрыть погоду", "hi": "मौसम छिपाएँ", "uk": "Сховати погоду", "tr": "Hava durumunu gizle", "ur": "موسم چھپائیں", "bn": "আবহাওয়া লুকান"},
    "meteo.here":       {"fr": "Au centre de la carte", "en": "At the map centre", "es": "En el centro del mapa", "ru": "В центре карты", "hi": "मानचित्र के केंद्र में", "uk": "У центрі мапи", "tr": "Harita merkezinde", "ur": "نقشے کے مرکز میں", "bn": "মানচিত্রের কেন্দ্রে"},
    "meteo.wind":       {"fr": "vent {v} km/h", "en": "wind {v} km/h", "es": "viento {v} km/h", "ru": "ветер {v} км/ч", "hi": "हवा {v} किमी/घं", "uk": "вітер {v} км/год", "tr": "rüzgâr {v} km/sa", "ur": "ہوا {v} کلومیٹر فی گھنٹہ", "bn": "বাতাস {v} কিমি/ঘণ্টা"},
    "meteo.gusts":      {"fr": "rafales {v}", "en": "gusts {v}", "es": "rachas {v}", "ru": "порывы {v}", "hi": "झोंके {v}", "uk": "пориви {v}", "tr": "hamle {v}", "ur": "جھونکے {v}", "bn": "দমকা {v}"},
    "meteo.flight":     {"fr": "Conditions de vol", "en": "Flight conditions", "es": "Condiciones de vuelo", "ru": "Условия полёта", "hi": "उड़ान की स्थिति", "uk": "Умови польоту", "tr": "Uçuş koşulları", "ur": "پرواز کے حالات", "bn": "উড্ডয়নের অবস্থা"},
    "meteo.favorable":  {"fr": "favorables", "en": "favourable", "es": "favorables", "ru": "благоприятные", "hi": "अनुकूल", "uk": "сприятливі", "tr": "uygun", "ur": "موزوں", "bn": "অনুকূল"},
    "meteo.caution":    {"fr": "prudence", "en": "caution", "es": "precaución", "ru": "осторожно", "hi": "सावधानी", "uk": "обережно", "tr": "dikkat", "ur": "احتیاط", "bn": "সতর্কতা"},
    "meteo.nogo":       {"fr": "vol déconseillé", "en": "flying not advised", "es": "vuelo desaconsejado", "ru": "полёт не рекомендуется", "hi": "उड़ान अनुशंसित नहीं", "uk": "політ не рекомендовано", "tr": "uçuş önerilmez", "ur": "پرواز مناسب نہیں", "bn": "উড্ডয়ন অনুচিত"},
    "meteo.r.wind":     {"fr": "vent", "en": "wind", "es": "viento", "ru": "ветер", "hi": "हवा", "uk": "вітер", "tr": "rüzgâr", "ur": "ہوا", "bn": "বাতাস"},
    "meteo.r.rain":     {"fr": "précipitations", "en": "precipitation", "es": "precipitaciones", "ru": "осадки", "hi": "वर्षा", "uk": "опади", "tr": "yağış", "ur": "بارش", "bn": "বৃষ্টিপাত"},
    "meteo.r.snow":     {"fr": "neige", "en": "snow", "es": "nieve", "ru": "снег", "hi": "बर्फ", "uk": "сніг", "tr": "kar", "ur": "برف", "bn": "তুষার"},
    "meteo.r.storm":    {"fr": "orage", "en": "thunderstorm", "es": "tormenta", "ru": "гроза", "hi": "आँधी-तूफ़ान", "uk": "гроза", "tr": "fırtına", "ur": "طوفان", "bn": "বজ্রঝড়"},
    "meteo.r.visibility": {"fr": "visibilité", "en": "visibility", "es": "visibilidad", "ru": "видимость", "hi": "दृश्यता", "uk": "видимість", "tr": "görüş", "ur": "حدِ نگاہ", "bn": "দৃশ্যমানতা"},
    "meteo.r.cold":     {"fr": "froid (batteries)", "en": "cold (batteries)", "es": "frío (baterías)", "ru": "холод (батареи)", "hi": "ठंड (बैटरी)", "uk": "холод (батареї)", "tr": "soğuk (piller)", "ur": "سردی (بیٹریاں)", "bn": "ঠান্ডা (ব্যাটারি)"},
    "meteo.cond.clear":   {"fr": "ciel dégagé", "en": "clear sky", "es": "cielo despejado", "ru": "ясно", "hi": "साफ़ आसमान", "uk": "ясно", "tr": "açık", "ur": "صاف آسمان", "bn": "পরিষ্কার আকাশ"},
    "meteo.cond.partly":  {"fr": "partiellement nuageux", "en": "partly cloudy", "es": "parcialmente nublado", "ru": "переменная облачность", "hi": "आंशिक बादल", "uk": "мінлива хмарність", "tr": "parçalı bulutlu", "ur": "جزوی ابر آلود", "bn": "আংশিক মেঘলা"},
    "meteo.cond.cloudy":  {"fr": "couvert", "en": "overcast", "es": "cubierto", "ru": "пасмурно", "hi": "बादल छाए", "uk": "хмарно", "tr": "kapalı", "ur": "ابر آلود", "bn": "মেঘাচ্ছন্ন"},
    "meteo.cond.fog":     {"fr": "brouillard", "en": "fog", "es": "niebla", "ru": "туман", "hi": "कोहरा", "uk": "туман", "tr": "sis", "ur": "دھند", "bn": "কুয়াশা"},
    "meteo.cond.drizzle": {"fr": "bruine", "en": "drizzle", "es": "llovizna", "ru": "морось", "hi": "बूंदाबांदी", "uk": "мряка", "tr": "çisenti", "ur": "ہلکی بارش", "bn": "গুঁড়ি গুঁড়ি বৃষ্টি"},
    "meteo.cond.rain":    {"fr": "pluie", "en": "rain", "es": "lluvia", "ru": "дождь", "hi": "बारिश", "uk": "дощ", "tr": "yağmur", "ur": "بارش", "bn": "বৃষ্টি"},
    "meteo.cond.snow":    {"fr": "neige", "en": "snow", "es": "nieve", "ru": "снег", "hi": "बर्फ़बारी", "uk": "сніг", "tr": "kar", "ur": "برف باری", "bn": "তুষারপাত"},
    "meteo.cond.storm":   {"fr": "orage", "en": "thunderstorm", "es": "tormenta", "ru": "гроза", "hi": "तूफ़ान", "uk": "гроза", "tr": "gök gürültülü fırtına", "ur": "گرج چمک", "bn": "বজ্রঝড়"},
    "meteo.cond.unknown": {"fr": "conditions inconnues", "en": "unknown conditions", "es": "condiciones desconocidas", "ru": "нет данных", "hi": "अज्ञात", "uk": "немає даних", "tr": "bilinmiyor", "ur": "نامعلوم", "bn": "অজানা"},
    "meteo.radar_time": {"fr": "Radar : image de {t}", "en": "Radar: image from {t}", "es": "Radar: imagen de las {t}", "ru": "Радар: снимок {t}", "hi": "रडार: {t} की छवि", "uk": "Радар: знімок {t}", "tr": "Radar: {t} görüntüsü", "ur": "ریڈار: {t} کی تصویر", "bn": "রাডার: {t}-এর ছবি"},
    "meteo.radar_empty":{"fr": "Transparent là où il ne pleut pas : pas de couleur, pas de précipitations.", "en": "Transparent where it is not raining: no colour means no precipitation.", "es": "Transparente donde no llueve: sin color, sin precipitaciones.", "ru": "Прозрачен там, где нет дождя: нет цвета, нет осадков.", "hi": "जहाँ बारिश नहीं वहाँ पारदर्शी: रंग नहीं तो वर्षा नहीं।", "uk": "Прозорий там, де не йде дощ: немає кольору, немає опадів.", "tr": "Yağmur olmayan yerde saydam: renk yoksa yağış yok.", "ur": "جہاں بارش نہیں وہاں شفاف: رنگ نہیں تو بارش نہیں۔", "bn": "যেখানে বৃষ্টি নেই সেখানে স্বচ্ছ: রং নেই মানে বৃষ্টিপাত নেই।"},
    "meteo.radar_error":{"fr": "Radar indisponible (service ou limite de requêtes atteinte).", "en": "Radar unavailable (service down or request limit reached).", "es": "Radar no disponible (servicio caído o límite de peticiones).", "ru": "Радар недоступен (сбой сервиса или лимит запросов).", "hi": "रडार अनुपलब्ध (सेवा बंद या अनुरोध सीमा)।", "uk": "Радар недоступний (збій сервісу або ліміт запитів).", "tr": "Radar kullanılamıyor (servis kesintisi veya istek sınırı).", "ur": "ریڈار دستیاب نہیں (سروس یا درخواستوں کی حد)۔", "bn": "রাডার অনুপলব্ধ (সেবা বন্ধ বা অনুরোধ সীমা)।"},
    "meteo.precip":     {"fr": "précipitations {v} mm/h", "en": "precipitation {v} mm/h", "es": "precipitación {v} mm/h", "ru": "осадки {v} мм/ч", "hi": "वर्षा {v} मिमी/घं", "uk": "опади {v} мм/год", "tr": "yağış {v} mm/sa", "ur": "بارش {v} ملی میٹر فی گھنٹہ", "bn": "বৃষ্টিপাত {v} মিমি/ঘণ্টা"},
    "meteo.legend":     {"fr": "faible → forte", "en": "light → heavy", "es": "débil → fuerte", "ru": "слабые → сильные", "hi": "हल्की → भारी", "uk": "слабкі → сильні", "tr": "hafif → şiddetli", "ur": "ہلکی → شدید", "bn": "হালকা → ভারী"},
    "meteo.radar":      {"fr": "Radar de précipitations", "en": "Precipitation radar", "es": "Radar de precipitaciones", "ru": "Радар осадков", "hi": "वर्षा रडार", "uk": "Радар опадів", "tr": "Yağış radarı", "ur": "بارش ریڈار", "bn": "বৃষ্টিপাত রাডার"},
    "meteo.unavailable":{"fr": "Météo indisponible pour le moment.", "en": "Weather unavailable right now.", "es": "Tiempo no disponible por ahora.", "ru": "Погода сейчас недоступна.", "hi": "मौसम अभी उपलब्ध नहीं।", "uk": "Погода зараз недоступна.", "tr": "Hava durumu şu an alınamıyor.", "ur": "موسم فی الحال دستیاب نہیں۔", "bn": "আবহাওয়া এখন পাওয়া যাচ্ছে না।"},
    "meteo.disclaimer": {"fr": "Aide à la décision, pas une autorisation : la réglementation locale et votre jugement priment.",
                         "en": "Decision support, not a clearance: local rules and your judgement come first.",
                         "es": "Ayuda a la decisión, no una autorización: la normativa local y su criterio prevalecen.",
                         "ru": "Подсказка, а не разрешение: местные правила и ваше суждение важнее.",
                         "hi": "निर्णय में सहायता, अनुमति नहीं: स्थानीय नियम और आपका विवेक पहले।",
                         "uk": "Підказка, а не дозвіл: місцеві правила та ваше судження понад усе.",
                         "tr": "Karar desteğidir, izin değil: yerel kurallar ve sizin muhakemeniz önce gelir.",
                         "ur": "فیصلے میں مدد، اجازت نہیں: مقامی قواعد اور آپ کی رائے مقدم ہیں۔",
                         "bn": "সিদ্ধান্তের সহায়ক, অনুমতি নয়: স্থানীয় নিয়ম ও আপনার বিচারই আগে।"},
    "meteo.credit":     {"fr": "Météo : Open-Meteo · Radar : RainViewer", "en": "Weather: Open-Meteo · Radar: RainViewer", "es": "Tiempo: Open-Meteo · Radar: RainViewer", "ru": "Погода: Open-Meteo · Радар: RainViewer", "hi": "मौसम: Open-Meteo · रडार: RainViewer", "uk": "Погода: Open-Meteo · Радар: RainViewer", "tr": "Hava: Open-Meteo · Radar: RainViewer", "ur": "موسم: Open-Meteo · ریڈار: RainViewer", "bn": "আবহাওয়া: Open-Meteo · রাডার: RainViewer"},

    # ---- Collecte « Soutenez ce pilote »
    # Reperes de confiance sur la fiche (anciennete, reactivite, livraisons)
    "trust.active_today": {"fr": "Actif aujourd'hui", "en": "Active today", "es": "Activo hoy", "ru": "Был сегодня", "hi": "आज सक्रिय", "uk": "Був сьогодні", "tr": "Bugün aktif", "ur": "آج فعال", "bn": "আজ সক্রিয়"},
    "trust.active_week": {"fr": "Actif cette semaine", "en": "Active this week", "es": "Activo esta semana", "ru": "Был на этой неделе", "hi": "इस सप्ताह सक्रिय", "uk": "Був цього тижня", "tr": "Bu hafta aktif", "ur": "اس ہفتے فعال", "bn": "এই সপ্তাহে সক্রিয়"},
    "trust.active_month": {"fr": "Actif ce mois-ci", "en": "Active this month", "es": "Activo este mes", "ru": "Был в этом месяце", "hi": "इस महीने सक्रिय", "uk": "Був цього місяця", "tr": "Bu ay aktif", "ur": "اس مہینے فعال", "bn": "এই মাসে সক্রিয়"},
    "trust.active_older": {"fr": "Dernière activité il y a plus d'un mois", "en": "Last active over a month ago", "es": "Última actividad hace más de un mes", "ru": "Последняя активность более месяца назад", "hi": "एक महीने से अधिक पहले सक्रिय", "uk": "Остання активність понад місяць тому", "tr": "Son etkinlik bir aydan uzun süre önce", "ur": "آخری سرگرمی ایک ماہ سے زیادہ پہلے", "bn": "শেষ সক্রিয়তা এক মাসের বেশি আগে"},
    "trust.active_title": {"fr": "Dernière connexion, par tranche : nous n'affichons jamais l'heure exacte", "en": "Last sign-in, in ranges: we never show the exact time", "es": "Última conexión, por tramos: nunca mostramos la hora exacta", "ru": "Последний вход, по периодам: точное время не показываем", "hi": "अंतिम साइन-इन, अवधि में: हम सटीक समय कभी नहीं दिखाते", "uk": "Останній вхід, за періодами: точний час не показуємо", "tr": "Son giriş, aralık olarak: tam saati asla göstermeyiz", "ur": "آخری لاگ اِن، مدت کے حساب سے: ہم کبھی درست وقت نہیں دکھاتے", "bn": "শেষ লগইন, সময়সীমায়: আমরা কখনও সঠিক সময় দেখাই না"},
    "trust.member_since":    {"fr": "Membre depuis {date}", "en": "Member since {date}", "es": "Miembro desde {date}", "ru": "На платформе с {date}", "hi": "{date} से सदस्य", "uk": "На платформі з {date}", "tr": "{date} tarihinden beri üye", "ur": "{date} سے رکن", "bn": "{date} থেকে সদস্য"},
    "trust.responds_h":      {"fr": "Répond en général en moins de {n} h", "en": "Usually replies within {n} h", "es": "Suele responder en menos de {n} h", "ru": "Обычно отвечает быстрее чем за {n} ч", "hi": "आम तौर पर {n} घंटे के भीतर जवाब", "uk": "Зазвичай відповідає менш ніж за {n} год", "tr": "Genellikle {n} saat içinde yanıtlar", "ur": "عموماً {n} گھنٹے میں جواب", "bn": "সাধারণত {n} ঘণ্টার মধ্যে উত্তর"},
    "trust.responds_d":      {"fr": "Répond en général en moins de {n} jours", "en": "Usually replies within {n} days", "es": "Suele responder en menos de {n} días", "ru": "Обычно отвечает быстрее чем за {n} дн.", "hi": "आम तौर पर {n} दिनों के भीतर जवाब", "uk": "Зазвичай відповідає менш ніж за {n} дні", "tr": "Genellikle {n} gün içinde yanıtlar", "ur": "عموماً {n} دن میں جواب", "bn": "সাধারণত {n} দিনের মধ্যে উত্তর"},
    "trust.responds_title":  {"fr": "Mesuré sur ses conversations des 6 derniers mois", "en": "Measured on their conversations over the last 6 months", "es": "Medido en sus conversaciones de los últimos 6 meses", "ru": "По переписке за последние 6 месяцев", "hi": "पिछले 6 महीनों की बातचीत पर मापा गया", "uk": "За листуванням за останні 6 місяців", "tr": "Son 6 aydaki yazışmalarına göre", "ur": "پچھلے 6 ماہ کی گفتگو پر ماپا گیا", "bn": "গত ৬ মাসের কথোপকথনের ভিত্তিতে"},
    "trust.completed":       {"fr": "{n} mission(s) livrée(s) ici", "en": "{n} job(s) delivered here", "es": "{n} misión(es) entregada(s) aquí", "ru": "{n} заказ(ов) выполнено здесь", "hi": "यहाँ {n} मिशन पूरे", "uk": "{n} замовлень виконано тут", "tr": "Burada {n} görev teslim edildi", "ur": "یہاں {n} مشن مکمل", "bn": "এখানে {n}টি মিশন সম্পন্ন"},
    "campaign.eyebrow":      {"fr": "Soutenez ce pilote", "en": "Support this pilot", "es": "Apoye a este piloto", "ru": "Поддержите пилота", "hi": "इस पायलट का समर्थन करें", "uk": "Підтримайте пілота", "tr": "Bu pilotu destekleyin", "ur": "اس پائلٹ کی مدد کریں", "bn": "এই পাইলটকে সহায়তা করুন"},
    "campaign.for":          {"fr": "Pour financer :", "en": "To fund:", "es": "Para financiar:", "ru": "Цель сбора:", "hi": "इसके लिए धन:", "uk": "Мета збору:", "tr": "Finanse edilecek:", "ur": "مالی مدد کے لیے:", "bn": "অর্থায়নের জন্য:"},
    "campaign.why":          {"fr": "Pourquoi", "en": "Why", "es": "Por qué", "ru": "Зачем", "hi": "क्यों", "uk": "Навіщо", "tr": "Neden", "ur": "کیوں", "bn": "কেন"},
    "campaign.supporters":   {"fr": "{n} soutien(s)", "en": "{n} supporter(s)", "es": "{n} apoyo(s)", "ru": "{n} участник(ов)", "hi": "{n} समर्थक", "uk": "{n} учасник(ів)", "tr": "{n} destekçi", "ur": "{n} معاون", "bn": "{n} জন সহায়ক"},
    "campaign.reached":      {"fr": "objectif atteint", "en": "goal reached", "es": "objetivo alcanzado", "ru": "цель достигнута", "hi": "लक्ष्य पूरा", "uk": "мету досягнуто", "tr": "hedefe ulaşıldı", "ur": "ہدف مکمل", "bn": "লক্ষ্য অর্জিত"},
    "campaign.other":        {"fr": "Autre", "en": "Other", "es": "Otro", "ru": "Другая", "hi": "अन्य", "uk": "Інша", "tr": "Diğer", "ur": "دیگر", "bn": "অন্য"},
    "campaign.your_name":    {"fr": "Votre nom (facultatif)", "en": "Your name (optional)", "es": "Su nombre (opcional)", "ru": "Ваше имя (необязательно)", "hi": "आपका नाम (वैकल्पिक)", "uk": "Ваше ім'я (необов'язково)", "tr": "Adınız (isteğe bağlı)", "ur": "آپ کا نام (اختیاری)", "bn": "আপনার নাম (ঐচ্ছিক)"},
    "campaign.your_email":   {"fr": "Votre courriel (reçu)", "en": "Your email (receipt)", "es": "Su correo (recibo)", "ru": "Ваша почта (чек)", "hi": "आपका ईमेल (रसीद)", "uk": "Ваша пошта (квитанція)", "tr": "E-postanız (makbuz)", "ur": "آپ کا ای میل (رسید)", "bn": "আপনার ইমেইল (রসিদ)"},
    "campaign.message":      {"fr": "Un mot pour le pilote (facultatif)", "en": "A word for the pilot (optional)", "es": "Un mensaje para el piloto (opcional)", "ru": "Пара слов пилоту (необязательно)", "hi": "पायलट के लिए संदेश (वैकल्पिक)", "uk": "Кілька слів пілоту (необов'язково)", "tr": "Pilota bir not (isteğe bağlı)", "ur": "پائلٹ کے لیے پیغام (اختیاری)", "bn": "পাইলটের জন্য একটি বার্তা (ঐচ্ছিক)"},
    "campaign.message_ph":   {"fr": "Bon vol !", "en": "Safe flying!", "es": "¡Buen vuelo!", "ru": "Удачных полётов!", "hi": "शुभ उड़ान!", "uk": "Вдалих польотів!", "tr": "İyi uçuşlar!", "ur": "اچھی پرواز!", "bn": "শুভ উড্ডয়ন!"},
    "campaign.anonymous":    {"fr": "Rester anonyme sur la fiche", "en": "Stay anonymous on the page", "es": "Permanecer anónimo en la ficha", "ru": "Не показывать моё имя", "hi": "पेज पर गुमनाम रहें", "uk": "Не показувати моє ім'я", "tr": "Sayfada anonim kal", "ur": "صفحے پر گمنام رہیں", "bn": "পাতায় নাম প্রকাশ করবেন না"},
    "campaign.terms":        {"fr": "Chaque contribution est versée au pilote dès qu'elle est payée, moins {fee} % pour AubePilot, frais de paiement inclus. Ce n'est pas un achat ni un don déductible : il n'y a pas de contrepartie garantie, et pas de remboursement si l'objectif n'est pas atteint.",
                              "en": "Each contribution is paid out to the pilot as soon as it clears, minus {fee}% for AubePilot, payment fees included. This is neither a purchase nor a tax-deductible donation: there is no guaranteed reward, and no refund if the goal is not reached.",
                              "es": "Cada contribución se entrega al piloto en cuanto se paga, menos un {fee} % para AubePilot, comisiones de pago incluidas. No es una compra ni un donativo deducible: no hay contraprestación garantizada ni reembolso si no se alcanza el objetivo.",
                              "ru": "Каждый взнос выплачивается пилоту сразу после оплаты за вычетом {fee} % для AubePilot, включая комиссию за платёж. Это не покупка и не вычитаемое пожертвование: вознаграждение не гарантировано, возврата при недостижении цели нет.",
                              "hi": "हर योगदान भुगतान होते ही पायलट को दे दिया जाता है, AubePilot के लिए {fee}% घटाकर (भुगतान शुल्क सहित)। यह खरीद या कर-कटौती योग्य दान नहीं है: कोई गारंटीड प्रतिफल नहीं, लक्ष्य न पहुँचने पर वापसी नहीं।",
                              "uk": "Кожен внесок виплачується пілоту одразу після оплати, за вирахуванням {fee} % для AubePilot, включно з комісією за платіж. Це не покупка і не пожертва з податковою пільгою: винагороди не гарантовано, повернення при недосягненні мети немає.",
                              "tr": "Her katkı ödendiği anda pilota aktarılır; AubePilot için, ödeme masrafları dahil %{fee} kesilir. Bu bir satın alma ya da vergiden düşülebilir bağış değildir: garantili bir karşılık yoktur, hedefe ulaşılmazsa iade yapılmaz.",
                              "ur": "ہر تعاون ادائیگی ہوتے ہی پائلٹ کو منتقل ہو جاتا ہے، AubePilot کے لیے {fee} فیصد کاٹ کر (ادائیگی کی فیس شامل)۔ یہ خرید یا ٹیکس چھوٹ والا عطیہ نہیں: کوئی ضمانتی صلہ نہیں، اور ہدف پورا نہ ہونے پر واپسی نہیں۔",
                              "bn": "প্রতিটি অবদান পরিশোধের সঙ্গে সঙ্গে পাইলটকে দেওয়া হয়, AubePilot-এর জন্য {fee}% (পেমেন্ট ফি সহ) বাদ দিয়ে। এটি কেনাকাটা বা করছাড়যোগ্য দান নয়: নিশ্চিত প্রতিদান নেই, লক্ষ্য না পৌঁছালে ফেরত নেই।"},
    "campaign.pilot_terms":  {"fr": "Vous recevez chaque contribution dès son paiement, moins {fee} % tout compris (frais bancaires inclus, rien d'autre). Vous vous engagez à utiliser les fonds pour ce que vous décrivez ; AubePilot peut fermer une collecte trompeuse.",
                              "en": "You receive each contribution as soon as it clears, minus {fee}% all-in (payment fees included, nothing else). You commit to using the funds for what you describe; AubePilot may close a misleading fundraiser.",
                              "es": "Recibe cada contribución en cuanto se paga, menos un {fee} % todo incluido (comisiones de pago incluidas, nada más). Se compromete a usar los fondos para lo que describe; AubePilot puede cerrar una colecta engañosa.",
                              "ru": "Вы получаете каждый взнос сразу после оплаты за вычетом {fee} % — всё включено (комиссия за платёж внутри, больше ничего). Вы обязуетесь использовать средства на описанное; AubePilot может закрыть вводящий в заблуждение сбор.",
                              "hi": "हर योगदान भुगतान होते ही आपको मिलता है, {fee}% घटाकर (भुगतान शुल्क सहित, और कुछ नहीं)। आप धन का उपयोग बताए गए उद्देश्य के लिए करने का वचन देते हैं; AubePilot भ्रामक संग्रह बंद कर सकता है।",
                              "uk": "Ви отримуєте кожен внесок одразу після оплати, за вирахуванням {fee} % — усе включено (комісія за платіж усередині, більше нічого). Ви зобов'язуєтесь використати кошти на описане; AubePilot може закрити оманливий збір.",
                              "tr": "Her katkıyı ödendiği anda, her şey dahil %{fee} kesintiyle alırsınız (ödeme masrafları dahil, başka bir şey yok). Fonları anlattığınız amaç için kullanmayı taahhüt edersiniz; AubePilot yanıltıcı bir kampanyayı kapatabilir.",
                              "ur": "آپ کو ہر تعاون ادائیگی ہوتے ہی ملتا ہے، {fee} فیصد کاٹ کر، سب شامل (ادائیگی کی فیس سمیت، اور کچھ نہیں)۔ آپ رقم بیان کردہ مقصد پر خرچ کرنے کا عہد کرتے ہیں؛ AubePilot گمراہ کن مہم بند کر سکتا ہے۔",
                              "bn": "প্রতিটি অবদান পরিশোধের সঙ্গে সঙ্গে আপনি পান, {fee}% বাদে — সব সহ (পেমেন্ট ফি অন্তর্ভুক্ত, আর কিছু নয়)। আপনি বর্ণিত উদ্দেশ্যেই অর্থ ব্যবহারের অঙ্গীকার করেন; AubePilot বিভ্রান্তিকর সংগ্রহ বন্ধ করতে পারে।"},
    "campaign.contrib_soon": {"fr": "Les contributions en ligne ne sont pas encore ouvertes pour cette collecte. En attendant, le meilleur soutien est de la faire connaître.",
                              "en": "Online contributions are not open yet for this fundraiser. Until then, the best support is to spread the word.",
                              "es": "Las contribuciones en línea aún no están abiertas para esta colecta. Mientras tanto, el mejor apoyo es darla a conocer.",
                              "ru": "Онлайн-взносы для этого сбора пока не открыты. А пока лучшая поддержка — рассказать о нём.",
                              "hi": "इस संग्रह के लिए ऑनलाइन योगदान अभी शुरू नहीं हुआ है। तब तक सबसे अच्छा समर्थन है इसे लोगों तक पहुँचाना।",
                              "uk": "Онлайн-внески для цього збору ще не відкриті. Поки що найкраща підтримка — розповісти про нього.",
                              "tr": "Bu kampanya için çevrimiçi katkılar henüz açık değil. O zamana kadar en iyi destek, onu duyurmaktır.",
                              "ur": "اس مہم کے لیے آن لائن تعاون ابھی کھلا نہیں ہے۔ تب تک بہترین مدد اسے آگے پھیلانا ہے۔",
                              "bn": "এই সংগ্রহের জন্য অনলাইন অবদান এখনো চালু হয়নি। ততক্ষণ সবচেয়ে ভালো সহায়তা হলো এটি ছড়িয়ে দেওয়া।"},
    "campaign.share_hint":  {"fr": "Partagez cette collecte : chaque partage peut amener un soutien.",
                              "en": "Share this fundraiser: every share can bring a supporter.",
                              "es": "Comparta esta colecta: cada envío puede traer un apoyo.",
                              "ru": "Поделитесь этим сбором: каждый репост может привести участника.",
                              "hi": "इस संग्रह को साझा करें: हर शेयर एक समर्थक ला सकता है।",
                              "uk": "Поділіться цим збором: кожен репост може привести учасника.",
                              "tr": "Bu kampanyayı paylaşın: her paylaşım bir destekçi getirebilir.",
                              "ur": "اس مہم کو شیئر کریں: ہر شیئر ایک معاون لا سکتا ہے۔",
                              "bn": "এই সংগ্রহটি শেয়ার করুন: প্রতিটি শেয়ার একজন সহায়ক আনতে পারে।"},
    "campaign.cta":          {"fr": "Contribuer", "en": "Contribute", "es": "Contribuir", "ru": "Поддержать", "hi": "योगदान दें", "uk": "Підтримати", "tr": "Katkıda bulun", "ur": "تعاون کریں", "bn": "অবদান রাখুন"},
    "campaign.recent":       {"fr": "Derniers soutiens", "en": "Recent supporters", "es": "Últimos apoyos", "ru": "Последние участники", "hi": "हाल के समर्थक", "uk": "Останні учасники", "tr": "Son destekçiler", "ur": "حالیہ معاونین", "bn": "সাম্প্রতিক সহায়ক"},
    "campaign.anon":         {"fr": "Anonyme", "en": "Anonymous", "es": "Anónimo", "ru": "Аноним", "hi": "गुमनाम", "uk": "Анонім", "tr": "Anonim", "ur": "گمنام", "bn": "বেনামি"},
    "campaign.thanks_title": {"fr": "Merci", "en": "Thank you", "es": "Gracias", "ru": "Спасибо", "hi": "धन्यवाद", "uk": "Дякуємо", "tr": "Teşekkürler", "ur": "شکریہ", "bn": "ধন্যবাদ"},
    "campaign.thanks":       {"fr": "Votre contribution est enregistrée. Elle apparaîtra ici dès que le paiement est confirmé.", "en": "Your contribution is recorded. It will appear here once the payment is confirmed.", "es": "Su contribución está registrada. Aparecerá aquí cuando se confirme el pago.", "ru": "Ваш взнос зарегистрирован. Он появится здесь после подтверждения платежа.", "hi": "आपका योगदान दर्ज है। भुगतान की पुष्टि होते ही यहाँ दिखेगा।", "uk": "Ваш внесок зареєстровано. Він з'явиться тут після підтвердження платежу.", "tr": "Katkınız kaydedildi. Ödeme onaylanınca burada görünecek.", "ur": "آپ کا تعاون درج ہو گیا۔ ادائیگی کی تصدیق پر یہاں نظر آئے گا۔", "bn": "আপনার অবদান নথিভুক্ত। অর্থপ্রদান নিশ্চিত হলে এখানে দেখা যাবে।"},

    # ---- Partage d'une fiche ou d'une mission
    "share.title":       {"fr": "Partager", "en": "Share", "es": "Compartir", "ru": "Поделиться", "hi": "साझा करें", "uk": "Поділитися", "tr": "Paylaş", "ur": "شیئر کریں", "bn": "শেয়ার করুন"},
    "share.pilot_hint":  {"fr": "Faites connaître cette fiche : chaque partage lui donne une adresse de plus sur le web.",
                          "en": "Spread this page: every share gives it one more address on the web.",
                          "es": "Difunda esta ficha: cada vez que se comparte gana una dirección más en la web.",
                          "ru": "Расскажите об этой странице: каждый репост даёт ей ещё один адрес в сети.",
                          "hi": "इस पेज को फैलाएँ: हर शेयर उसे वेब पर एक और पता देता है।",
                          "uk": "Розкажіть про цю сторінку: кожен допис дає їй ще одну адресу в мережі.",
                          "tr": "Bu sayfayı duyurun: her paylaşım ona internette bir adres daha kazandırır.",
                          "ur": "اس صفحے کو پھیلائیں: ہر شیئر اسے ویب پر ایک اور پتہ دیتا ہے۔",
                          "bn": "এই পাতাটি ছড়িয়ে দিন: প্রতিটি শেয়ার ওয়েবে তাকে আরেকটি ঠিকানা দেয়।"},
    "share.own_hint":    {"fr": "Partagez votre fiche à vos clients et sur vos réseaux : c'est la façon la plus directe d'être trouvé.",
                          "en": "Share your page with your clients and on your networks: it is the most direct way to be found.",
                          "es": "Comparta su ficha con sus clientes y en sus redes: es la forma más directa de que le encuentren.",
                          "ru": "Делитесь своей страницей с клиентами и в соцсетях: это самый прямой способ быть найденным.",
                          "hi": "अपने ग्राहकों और अपने नेटवर्क पर अपना पेज साझा करें: यही सबसे सीधा तरीका है खोजे जाने का।",
                          "uk": "Діліться своєю сторінкою з клієнтами та в мережах: це найпряміший спосіб бути знайденим.",
                          "tr": "Sayfanızı müşterilerinizle ve ağlarınızda paylaşın: bulunmanın en doğrudan yolu budur.",
                          "ur": "اپنا صفحہ اپنے کلائنٹس اور اپنے نیٹ ورکس پر شیئر کریں: یہی سب سے سیدھا طریقہ ہے نظر میں آنے کا۔",
                          "bn": "আপনার পাতাটি ক্লায়েন্ট ও নিজের নেটওয়ার্কে শেয়ার করুন: খুঁজে পাওয়ার সবচেয়ে সরাসরি উপায় এটিই।"},
    "share.copy":        {"fr": "Copier le lien", "en": "Copy link", "es": "Copiar enlace", "ru": "Скопировать ссылку", "hi": "लिंक कॉपी करें", "uk": "Скопіювати посилання", "tr": "Bağlantıyı kopyala", "ur": "لنک کاپی کریں", "bn": "লিংক কপি করুন"},
    "share.copied":      {"fr": "Lien copié", "en": "Link copied", "es": "Enlace copiado", "ru": "Ссылка скопирована", "hi": "लिंक कॉपी हो गया", "uk": "Посилання скопійовано", "tr": "Bağlantı kopyalandı", "ur": "لنک کاپی ہو گیا", "bn": "লিংক কপি হয়েছে"},
    "share.email":       {"fr": "Courriel", "en": "Email", "es": "Correo", "ru": "Эл. почта", "hi": "ईमेल", "uk": "Пошта", "tr": "E-posta", "ur": "ای میل", "bn": "ইমেইল"},
    "share.more":        {"fr": "Autre…", "en": "More…", "es": "Más…", "ru": "Ещё…", "hi": "और…", "uk": "Ще…", "tr": "Diğer…", "ur": "مزید…", "bn": "আরও…"},

    # ---- Visibilite du pilote : ce qui lui manque pour etre trouve
    "vis.title":         {"fr": "Être trouvé", "en": "Getting found", "es": "Que le encuentren", "ru": "Чтобы вас находили", "hi": "खोजे जाना", "uk": "Щоб вас знаходили", "tr": "Bulunmak", "ur": "نظر میں آنا", "bn": "খুঁজে পাওয়া"},
    "vis.views":         {"fr": "Votre fiche a été vue {n} fois sur 30 jours ({w} sur 7 jours).", "en": "Your page was viewed {n} times over 30 days ({w} over 7 days).", "es": "Su ficha se vio {n} veces en 30 días ({w} en 7 días).", "ru": "Ваш профиль просмотрели {n} раз за 30 дней ({w} за 7 дней).", "hi": "आपकी प्रोफ़ाइल 30 दिनों में {n} बार देखी गई (7 दिनों में {w})।", "uk": "Ваш профіль переглянули {n} разів за 30 днів ({w} за 7 днів).", "tr": "Profiliniz 30 günde {n} kez görüntülendi (7 günde {w}).", "ur": "آپ کا پروفائل 30 دنوں میں {n} بار دیکھا گیا (7 دنوں میں {w})۔", "bn": "আপনার প্রোফাইল ৩০ দিনে {n} বার দেখা হয়েছে (৭ দিনে {w})।"},
    "vis.views_none":    {"fr": "Aucune vue de votre fiche sur 30 jours : chaque point ci-dessous la rend plus visible.", "en": "No views of your page over 30 days: each item below makes it more visible.", "es": "Ninguna visita a su ficha en 30 días: cada punto de abajo la hace más visible.", "ru": "Ни одного просмотра профиля за 30 дней: каждый пункт ниже делает его заметнее.", "hi": "30 दिनों में आपकी प्रोफ़ाइल की कोई व्यू नहीं: नीचे का हर बिंदु इसे और दृश्य बनाता है।", "uk": "Жодного перегляду профілю за 30 днів: кожен пункт нижче робить його помітнішим.", "tr": "30 günde profil görüntülenmesi yok: aşağıdaki her madde onu daha görünür kılar.", "ur": "30 دنوں میں آپ کے پروفائل کا کوئی ویو نہیں: نیچے کا ہر نکتہ اسے نمایاں بناتا ہے۔", "bn": "৩০ দিনে আপনার প্রোফাইলের কোনো ভিউ নেই: নিচের প্রতিটি বিষয় এটিকে আরও দৃশ্যমান করে।"},
    "vis.score":         {"fr": "Fiche complète à {n} %", "en": "Profile {n}% complete", "es": "Ficha completa al {n} %", "ru": "Профиль заполнен на {n} %", "hi": "प्रोफ़ाइल {n}% पूर्ण", "uk": "Профіль заповнено на {n} %", "tr": "Profil %{n} tamam", "ur": "پروفائل {n} فیصد مکمل", "bn": "প্রোফাইল {n}% সম্পূর্ণ"},
    "vis.blocking":      {"fr": "Bloquant : tant que ce point manque, vous êtes absent d'un canal entier.",
                          "en": "Blocking: while this is missing you are absent from an entire channel.",
                          "es": "Bloqueante: mientras falte, usted no aparece en todo un canal.",
                          "ru": "Блокирует: пока этого нет, вас нет в целом канале.",
                          "hi": "अवरोधक: जब तक यह नहीं है, आप एक पूरे माध्यम से गायब हैं।",
                          "uk": "Блокує: доки цього немає, вас немає в цілому каналі.",
                          "tr": "Engelleyici: bu eksik olduğu sürece koca bir kanalda görünmezsiniz.",
                          "ur": "رکاوٹ: جب تک یہ نہیں ہوگا، آپ ایک پورے ذریعے سے غائب رہیں گے۔",
                          "bn": "প্রতিবন্ধক: এটি না থাকলে আপনি একটি গোটা মাধ্যম থেকেই অনুপস্থিত।"},
    "fleet.illustration": {"fr": "Illustration", "en": "Illustration", "es": "Ilustración", "ru": "Иллюстрация", "hi": "प्रतीकात्मक चित्र", "uk": "Ілюстрація", "tr": "Temsili görsel", "ur": "علامتی تصویر", "bn": "প্রতীকী ছবি"},
    "vis.done":          {"fr": "Tout y est. Votre fiche est complète.", "en": "All done. Your profile is complete.", "es": "Todo listo. Su ficha está completa.", "ru": "Всё готово. Профиль заполнен.", "hi": "सब पूरा। आपकी प्रोफ़ाइल पूर्ण है।", "uk": "Усе готово. Ваш профіль заповнений.", "tr": "Hepsi tamam. Profiliniz eksiksiz.", "ur": "سب مکمل۔ آپ کی پروفائل مکمل ہے۔", "bn": "সব হয়েছে। আপনার প্রোফাইল সম্পূর্ণ।"},
    "landing.by_specialty":      {"fr": "Par spécialité", "en": "By specialty", "es": "Por especialidad", "ru": "По специализациям", "hi": "विशेषज्ञता के अनुसार", "uk": "За спеціалізацією", "tr": "Uzmanlığa göre", "ur": "اسپیشلٹی کے لحاظ سے", "bn": "বিশেষত্ব অনুযায়ী"},
    # ---- AubeBeacon (balises de telemetrie, cf. beacon/) ; les 22 autres langues dans translations/<code>.json
    "beacon.nav": {"fr": "AubeBeacon", "en": "AubeBeacon", "es": "AubeBeacon", "ru": "AubeBeacon", "hi": "AubeBeacon", "uk": "AubeBeacon", "tr": "AubeBeacon", "ur": "AubeBeacon", "bn": "AubeBeacon"},
    "beacon.lead": {"fr": "Une balise AubeBeacon posée sur un drone envoie sa position en direct. Vous seul voyez vos drones ; rien n'est public.", "en": "An AubeBeacon module mounted on a drone streams its position live. Only you can see your drones; nothing is public.", "es": "Una baliza AubeBeacon instalada en un dron envía su posición en directo. Solo usted ve sus drones; nada es público.", "ru": "Маяк AubeBeacon, установленный на дроне, передаёт его положение в реальном времени. Ваши дроны видите только вы; ничего не публикуется.", "hi": "ड्रोन पर लगा AubeBeacon मॉड्यूल उसकी स्थिति लाइव भेजता है। आपके ड्रोन केवल आप देखते हैं; कुछ भी सार्वजनिक नहीं है।", "uk": "Маяк AubeBeacon, встановлений на дроні, передає його положення наживо. Ваші дрони бачите лише ви; нічого не публікується.", "tr": "Bir drona takılan AubeBeacon modülü konumunu canlı olarak gönderir. Dronlarınızı yalnızca siz görürsünüz; hiçbir şey herkese açık değildir.", "ur": "ڈرون پر نصب AubeBeacon ماڈیول اس کی پوزیشن براہِ راست بھیجتا ہے۔ آپ کے ڈرون صرف آپ دیکھتے ہیں؛ کچھ بھی عوامی نہیں ہے۔", "bn": "ড্রোনে বসানো AubeBeacon মডিউল তার অবস্থান সরাসরি পাঠায়। আপনার ড্রোন শুধু আপনিই দেখেন; কিছুই প্রকাশ্য নয়।"},
    "beacon.fleet_link": {"fr": "Suivre mes drones en direct avec AubeBeacon", "en": "Follow my drones live with AubeBeacon", "es": "Seguir mis drones en directo con AubeBeacon", "ru": "Следить за моими дронами в реальном времени с AubeBeacon", "hi": "AubeBeacon के साथ मेरे ड्रोन लाइव देखें", "uk": "Стежити за моїми дронами наживо з AubeBeacon", "tr": "Dronlarımı AubeBeacon ile canlı izle", "ur": "AubeBeacon کے ساتھ اپنے ڈرون براہِ راست دیکھیں", "bn": "AubeBeacon দিয়ে আমার ড্রোন সরাসরি দেখুন"},
    "beacon.new": {"fr": "Nouvelle balise", "en": "New beacon", "es": "Nueva baliza", "ru": "Новый маяк", "hi": "नया बीकन", "uk": "Новий маяк", "tr": "Yeni işaretçi", "ur": "نیا بیکن", "bn": "নতুন বিকন"},
    "beacon.label": {"fr": "Nom (facultatif)", "en": "Name (optional)", "es": "Nombre (opcional)", "ru": "Название (необязательно)", "hi": "नाम (वैकल्पिक)", "uk": "Назва (необов'язково)", "tr": "Ad (isteğe bağlı)", "ur": "نام (اختیاری)", "bn": "নাম (ঐচ্ছিক)"},
    "beacon.uid": {"fr": "Identifiant", "en": "Identifier", "es": "Identificador", "ru": "Идентификатор", "hi": "पहचानकर्ता", "uk": "Ідентифікатор", "tr": "Tanımlayıcı", "ur": "شناخت کنندہ", "bn": "শনাক্তকারী"},
    "beacon.uid_hint": {"fr": "Vide : numéro de série attribué. « SIM001 » pour une balise simulée.", "en": "Empty: a serial number is assigned. Use \"SIM001\" for a simulated beacon.", "es": "Vacío: se asigna un número de serie. «SIM001» para una baliza simulada.", "ru": "Пусто: будет присвоен серийный номер. «SIM001» для имитируемого маяка.", "hi": "खाली: क्रम संख्या दी जाएगी। सिम्युलेटेड बीकन के लिए \"SIM001\"।", "uk": "Порожньо: буде присвоєно серійний номер. «SIM001» для імітованого маяка.", "tr": "Boş: bir seri numarası atanır. Simüle işaretçi için \"SIM001\".", "ur": "خالی: سیریل نمبر دیا جائے گا۔ نقلی بیکن کے لیے \"SIM001\"۔", "bn": "খালি: একটি ক্রমিক নম্বর দেওয়া হবে। সিমুলেটেড বিকনের জন্য \"SIM001\"।"},
    "beacon.drone": {"fr": "Drone associé", "en": "Linked drone", "es": "Dron asociado", "ru": "Связанный дрон", "hi": "जुड़ा ड्रोन", "uk": "Пов'язаний дрон", "tr": "Bağlı dron", "ur": "منسلک ڈرون", "bn": "যুক্ত ড্রোন"},
    "beacon.no_drone": {"fr": "Aucun drone", "en": "No drone", "es": "Ningún dron", "ru": "Без дрона", "hi": "कोई ड्रोन नहीं", "uk": "Без дрона", "tr": "Dron yok", "ur": "کوئی ڈرون نہیں", "bn": "কোনো ড্রোন নেই"},
    "beacon.add_drone_first": {"fr": "Ajoutez d'abord un drone à votre flotte.", "en": "Add a drone to your fleet first.", "es": "Añada primero un dron a su flota.", "ru": "Сначала добавьте дрон в свой парк.", "hi": "पहले अपने बेड़े में एक ड्रोन जोड़ें।", "uk": "Спершу додайте дрон до свого парку.", "tr": "Önce filonuza bir dron ekleyin.", "ur": "پہلے اپنے بیڑے میں ایک ڈرون شامل کریں۔", "bn": "প্রথমে আপনার বহরে একটি ড্রোন যোগ করুন।"},
    "beacon.create": {"fr": "Créer la balise", "en": "Create the beacon", "es": "Crear la baliza", "ru": "Создать маяк", "hi": "बीकन बनाएँ", "uk": "Створити маяк", "tr": "İşaretçiyi oluştur", "ur": "بیکن بنائیں", "bn": "বিকন তৈরি করুন"},
    "beacon.reveal_title": {"fr": "Jeton de la balise {uid}", "en": "Token for beacon {uid}", "es": "Token de la baliza {uid}", "ru": "Токен маяка {uid}", "hi": "बीकन {uid} का टोकन", "uk": "Токен маяка {uid}", "tr": "{uid} işaretçisinin belirteci", "ur": "بیکن {uid} کا ٹوکن", "bn": "বিকন {uid}-এর টোকেন"},
    "beacon.reveal_text": {"fr": "Copiez-le maintenant dans le micrologiciel ou le simulateur : il ne sera plus affiché. Vous pourrez le régénérer.", "en": "Copy it now into the firmware or the simulator: it will not be shown again. You can regenerate it.", "es": "Cópielo ahora en el firmware o en el simulador: no volverá a mostrarse. Podrá regenerarlo.", "ru": "Скопируйте его сейчас в прошивку или симулятор: он больше не будет показан. Его можно сгенерировать заново.", "hi": "इसे अभी फ़र्मवेयर या सिम्युलेटर में कॉपी करें: यह दोबारा नहीं दिखेगा। आप इसे फिर से बना सकते हैं।", "uk": "Скопіюйте його зараз у прошивку або симулятор: він більше не показуватиметься. Його можна згенерувати знову.", "tr": "Şimdi bellenime veya simülatöre kopyalayın: bir daha gösterilmeyecek. Yeniden oluşturabilirsiniz.", "ur": "اسے ابھی فرم ویئر یا سمولیٹر میں کاپی کریں: یہ دوبارہ نہیں دکھایا جائے گا۔ آپ اسے دوبارہ بنا سکتے ہیں۔", "bn": "এখনই ফার্মওয়্যার বা সিমুলেটরে কপি করুন: এটি আর দেখানো হবে না। আপনি এটি পুনরায় তৈরি করতে পারবেন।"},
    "beacon.status.ONLINE": {"fr": "Connecté", "en": "Connected", "es": "Conectado", "ru": "Подключён", "hi": "जुड़ा हुआ", "uk": "Підключено", "tr": "Bağlı", "ur": "منسلک", "bn": "সংযুক্ত"},
    "beacon.status.DEGRADED": {"fr": "Signal faible", "en": "Weak signal", "es": "Señal débil", "ru": "Слабый сигнал", "hi": "कमज़ोर सिग्नल", "uk": "Слабкий сигнал", "tr": "Zayıf sinyal", "ur": "کمزور سگنل", "bn": "দুর্বল সংকেত"},
    "beacon.status.OFFLINE": {"fr": "Signal perdu", "en": "Signal lost", "es": "Señal perdida", "ru": "Сигнал потерян", "hi": "सिग्नल खो गया", "uk": "Сигнал втрачено", "tr": "Sinyal kayboldu", "ur": "سگنل ختم", "bn": "সংকেত হারিয়েছে"},
    "beacon.status.NEVER": {"fr": "Jamais connecté", "en": "Never connected", "es": "Nunca conectado", "ru": "Никогда не подключался", "hi": "कभी नहीं जुड़ा", "uk": "Ніколи не підключався", "tr": "Hiç bağlanmadı", "ur": "کبھی منسلک نہیں ہوا", "bn": "কখনো সংযুক্ত হয়নি"},
    "beacon.state.OFFLINE": {"fr": "Hors ligne", "en": "Offline", "es": "Sin conexión", "ru": "Не в сети", "hi": "ऑफ़लाइन", "uk": "Поза мережею", "tr": "Çevrimdışı", "ur": "آف لائن", "bn": "অফলাইন"},
    "beacon.state.CONNECTED": {"fr": "Connecté au réseau", "en": "Network attached", "es": "Conectado a la red", "ru": "Подключён к сети", "hi": "नेटवर्क से जुड़ा", "uk": "Підключено до мережі", "tr": "Ağa bağlı", "ur": "نیٹ ورک سے منسلک", "bn": "নেটওয়ার্কে সংযুক্ত"},
    "beacon.state.READY": {"fr": "Prêt au sol", "en": "Ready on the ground", "es": "Listo en tierra", "ru": "Готов на земле", "hi": "ज़मीन पर तैयार", "uk": "Готовий на землі", "tr": "Yerde hazır", "ur": "زمین پر تیار", "bn": "মাটিতে প্রস্তুত"},
    "beacon.state.FLYING": {"fr": "En vol", "en": "Flying", "es": "En vuelo", "ru": "В полёте", "hi": "उड़ान में", "uk": "У польоті", "tr": "Uçuşta", "ur": "پرواز میں", "bn": "উড়ছে"},
    "beacon.state.LANDED": {"fr": "Posé", "en": "Landed", "es": "Aterrizado", "ru": "Приземлился", "hi": "उतर गया", "uk": "Приземлився", "tr": "İndi", "ur": "اتر گیا", "bn": "অবতরণ করেছে"},
    "beacon.state.GPS_LOST": {"fr": "GPS perdu", "en": "GPS lost", "es": "GPS perdido", "ru": "GPS потерян", "hi": "GPS खो गया", "uk": "GPS втрачено", "tr": "GPS kayboldu", "ur": "GPS ختم", "bn": "GPS হারিয়েছে"},
    "beacon.state.NETWORK_LOST": {"fr": "Réseau perdu", "en": "Network lost", "es": "Red perdida", "ru": "Сеть потеряна", "hi": "नेटवर्क खो गया", "uk": "Мережу втрачено", "tr": "Ağ kayboldu", "ur": "نیٹ ورک ختم", "bn": "নেটওয়ার্ক হারিয়েছে"},
    "beacon.last_data": {"fr": "Dernière donnée", "en": "Last data", "es": "Último dato", "ru": "Последние данные", "hi": "अंतिम डेटा", "uk": "Останні дані", "tr": "Son veri", "ur": "آخری ڈیٹا", "bn": "শেষ তথ্য"},
    "beacon.ago_s": {"fr": "il y a {n} s", "en": "{n} s ago", "es": "hace {n} s", "ru": "{n} с назад", "hi": "{n} से. पहले", "uk": "{n} с тому", "tr": "{n} sn önce", "ur": "{n} سیکنڈ پہلے", "bn": "{n} সে. আগে"},
    "beacon.ago_min": {"fr": "il y a {n} min", "en": "{n} min ago", "es": "hace {n} min", "ru": "{n} мин назад", "hi": "{n} मिनट पहले", "uk": "{n} хв тому", "tr": "{n} dk önce", "ur": "{n} منٹ پہلے", "bn": "{n} মিনিট আগে"},
    "beacon.ago_h": {"fr": "il y a {n} h", "en": "{n} h ago", "es": "hace {n} h", "ru": "{n} ч назад", "hi": "{n} घंटे पहले", "uk": "{n} год тому", "tr": "{n} sa önce", "ur": "{n} گھنٹے پہلے", "bn": "{n} ঘণ্টা আগে"},
    "beacon.never": {"fr": "jamais", "en": "never", "es": "nunca", "ru": "никогда", "hi": "कभी नहीं", "uk": "ніколи", "tr": "hiç", "ur": "کبھی نہیں", "bn": "কখনো নয়"},
    "beacon.firmware": {"fr": "Micrologiciel", "en": "Firmware", "es": "Firmware", "ru": "Прошивка", "hi": "फ़र्मवेयर", "uk": "Прошивка", "tr": "Bellenim", "ur": "فرم ویئر", "bn": "ফার্মওয়্যার"},
    "beacon.signal": {"fr": "Signal", "en": "Signal", "es": "Señal", "ru": "Сигнал", "hi": "सिग्नल", "uk": "Сигнал", "tr": "Sinyal", "ur": "سگنل", "bn": "সংকেত"},
    "beacon.battery": {"fr": "Batterie", "en": "Battery", "es": "Batería", "ru": "Батарея", "hi": "बैटरी", "uk": "Батарея", "tr": "Pil", "ur": "بیٹری", "bn": "ব্যাটারি"},
    "beacon.satellites": {"fr": "{n} satellites", "en": "{n} satellites", "es": "{n} satélites", "ru": "{n} спутников", "hi": "{n} उपग्रह", "uk": "{n} супутників", "tr": "{n} uydu", "ur": "{n} سیٹلائٹ", "bn": "{n}টি স্যাটেলাইট"},
    "beacon.no_fix": {"fr": "sans fix GPS", "en": "no GPS fix", "es": "sin fix GPS", "ru": "нет фиксации GPS", "hi": "GPS फ़िक्स नहीं", "uk": "без фіксації GPS", "tr": "GPS sabitlemesi yok", "ur": "GPS فکس نہیں", "bn": "GPS ফিক্স নেই"},
    "beacon.last_position": {"fr": "Dernière position", "en": "Last position", "es": "Última posición", "ru": "Последнее положение", "hi": "अंतिम स्थिति", "uk": "Останнє положення", "tr": "Son konum", "ur": "آخری پوزیشن", "bn": "শেষ অবস্থান"},
    "beacon.height": {"fr": "Hauteur", "en": "Height", "es": "Altura", "ru": "Высота", "hi": "ऊँचाई", "uk": "Висота", "tr": "Yükseklik", "ur": "بلندی", "bn": "উচ্চতা"},
    "beacon.speed": {"fr": "Vitesse", "en": "Speed", "es": "Velocidad", "ru": "Скорость", "hi": "गति", "uk": "Швидкість", "tr": "Hız", "ur": "رفتار", "bn": "গতি"},
    "beacon.heading": {"fr": "Cap", "en": "Heading", "es": "Rumbo", "ru": "Курс", "hi": "दिशा", "uk": "Курс", "tr": "Yön", "ur": "سمت", "bn": "দিক"},
    "beacon.attach": {"fr": "Associer", "en": "Link", "es": "Asociar", "ru": "Связать", "hi": "जोड़ें", "uk": "Пов'язати", "tr": "Bağla", "ur": "منسلک کریں", "bn": "যুক্ত করুন"},
    "beacon.detach": {"fr": "Dissocier", "en": "Unlink", "es": "Desasociar", "ru": "Отвязать", "hi": "अलग करें", "uk": "Від'єднати", "tr": "Ayır", "ur": "الگ کریں", "bn": "বিচ্ছিন্ন করুন"},
    "beacon.disable": {"fr": "Désactiver", "en": "Disable", "es": "Desactivar", "ru": "Отключить", "hi": "निष्क्रिय करें", "uk": "Вимкнути", "tr": "Devre dışı bırak", "ur": "غیر فعال کریں", "bn": "নিষ্ক্রিয় করুন"},
    "beacon.enable": {"fr": "Réactiver", "en": "Re-enable", "es": "Reactivar", "ru": "Включить снова", "hi": "फिर सक्रिय करें", "uk": "Увімкнути знову", "tr": "Yeniden etkinleştir", "ur": "دوبارہ فعال کریں", "bn": "পুনরায় সক্রিয় করুন"},
    "beacon.rotate": {"fr": "Régénérer le jeton", "en": "Regenerate the token", "es": "Regenerar el token", "ru": "Сгенерировать токен заново", "hi": "टोकन फिर से बनाएँ", "uk": "Згенерувати токен знову", "tr": "Belirteci yeniden oluştur", "ur": "ٹوکن دوبارہ بنائیں", "bn": "টোকেন পুনরায় তৈরি করুন"},
    "beacon.disabled": {"fr": "Désactivée", "en": "Disabled", "es": "Desactivada", "ru": "Отключён", "hi": "निष्क्रिय", "uk": "Вимкнено", "tr": "Devre dışı", "ur": "غیر فعال", "bn": "নিষ্ক্রিয়"},
    "beacon.flights": {"fr": "Vols", "en": "Flights", "es": "Vuelos", "ru": "Полёты", "hi": "उड़ानें", "uk": "Польоти", "tr": "Uçuşlar", "ur": "پروازیں", "bn": "ফ্লাইট"},
    "beacon.no_flights": {"fr": "Aucun vol enregistré.", "en": "No flight recorded.", "es": "Ningún vuelo registrado.", "ru": "Полётов не записано.", "hi": "कोई उड़ान दर्ज नहीं।", "uk": "Польотів не записано.", "tr": "Kayıtlı uçuş yok.", "ur": "کوئی پرواز درج نہیں۔", "bn": "কোনো ফ্লাইট রেকর্ড নেই।"},
    "beacon.no_devices": {"fr": "Aucune balise pour l'instant.", "en": "No beacon yet.", "es": "Ninguna baliza por ahora.", "ru": "Маяков пока нет.", "hi": "अभी कोई बीकन नहीं।", "uk": "Маяків поки немає.", "tr": "Henüz işaretçi yok.", "ur": "ابھی کوئی بیکن نہیں۔", "bn": "এখনো কোনো বিকন নেই।"},
    "beacon.flight": {"fr": "Vol", "en": "Flight", "es": "Vuelo", "ru": "Полёт", "hi": "उड़ान", "uk": "Політ", "tr": "Uçuş", "ur": "پرواز", "bn": "ফ্লাইট"},
    "beacon.takeoff": {"fr": "Décollage", "en": "Takeoff", "es": "Despegue", "ru": "Взлёт", "hi": "उड़ान भरना", "uk": "Зліт", "tr": "Kalkış", "ur": "ٹیک آف", "bn": "টেকঅফ"},
    "beacon.landing": {"fr": "Atterrissage", "en": "Landing", "es": "Aterrizaje", "ru": "Посадка", "hi": "उतरना", "uk": "Посадка", "tr": "İniş", "ur": "لینڈنگ", "bn": "অবতরণ"},
    "beacon.duration": {"fr": "Durée", "en": "Duration", "es": "Duración", "ru": "Длительность", "hi": "अवधि", "uk": "Тривалість", "tr": "Süre", "ur": "دورانیہ", "bn": "সময়কাল"},
    "beacon.distance": {"fr": "Distance", "en": "Distance", "es": "Distancia", "ru": "Расстояние", "hi": "दूरी", "uk": "Відстань", "tr": "Mesafe", "ur": "فاصلہ", "bn": "দূরত্ব"},
    "beacon.max_speed": {"fr": "Vitesse max", "en": "Max speed", "es": "Velocidad máx.", "ru": "Макс. скорость", "hi": "अधिकतम गति", "uk": "Макс. швидкість", "tr": "Azami hız", "ur": "زیادہ سے زیادہ رفتار", "bn": "সর্বোচ্চ গতি"},
    "beacon.max_height": {"fr": "Hauteur max", "en": "Max height", "es": "Altura máx.", "ru": "Макс. высота", "hi": "अधिकतम ऊँचाई", "uk": "Макс. висота", "tr": "Azami yükseklik", "ur": "زیادہ سے زیادہ بلندی", "bn": "সর্বোচ্চ উচ্চতা"},
    "beacon.points": {"fr": "Points GPS", "en": "GPS points", "es": "Puntos GPS", "ru": "Точки GPS", "hi": "GPS बिंदु", "uk": "Точки GPS", "tr": "GPS noktaları", "ur": "GPS پوائنٹس", "bn": "GPS পয়েন্ট"},
    "beacon.view_flight": {"fr": "Voir le vol", "en": "View flight", "es": "Ver el vuelo", "ru": "Открыть полёт", "hi": "उड़ान देखें", "uk": "Переглянути політ", "tr": "Uçuşu gör", "ur": "پرواز دیکھیں", "bn": "ফ্লাইট দেখুন"},
    "beacon.read_title": {"fr": "Lecture de la flotte (AubeControl)", "en": "Fleet reading (AubeControl)", "es": "Lectura de la flota (AubeControl)", "ru": "Чтение парка (AubeControl)", "hi": "बेड़ा पढ़ना (AubeControl)", "uk": "Читання флоту (AubeControl)", "tr": "Filo okuma (AubeControl)", "ur": "بیڑے کی ریڈنگ (AubeControl)", "bn": "বহর পড়া (AubeControl)"},
    "beacon.read_text": {"fr": "Un jeton qui permet à AubeControl, sur votre téléphone ou votre PC, d'afficher vos drones en direct (écran Flotte). Il ne fait que lire : il n'envoie rien et ne commande aucun drone.", "en": "A token that lets AubeControl, on your phone or PC, show your drones live (Fleet screen). It only reads: it sends nothing and controls no drone.", "es": "Un token que permite a AubeControl, en su teléfono o PC, mostrar sus drones en directo (pantalla Flota). Solo lee: no envía nada y no controla ningún dron.", "ru": "Токен, с которым AubeControl на телефоне или ПК показывает ваши дроны в реальном времени (экран «Парк»). Он только читает: ничего не отправляет и не управляет дронами.", "hi": "एक टोकन जिससे आपके फ़ोन या पीसी पर AubeControl आपके ड्रोन लाइव दिखाता है (बेड़ा स्क्रीन)। यह केवल पढ़ता है: कुछ नहीं भेजता और किसी ड्रोन को नियंत्रित नहीं करता।", "uk": "Токен, з яким AubeControl на телефоні чи ПК показує ваші дрони наживо (екран «Флот»). Він лише читає: нічого не надсилає і не керує дронами.", "tr": "Telefonunuzdaki veya bilgisayarınızdaki AubeControl'ün dronlarınızı canlı göstermesini sağlayan bir belirteç (Filo ekranı). Yalnızca okur: hiçbir şey göndermez ve hiçbir dronu yönetmez.", "ur": "ایک ٹوکن جس سے آپ کے فون یا پی سی پر AubeControl آپ کے ڈرون براہ راست دکھاتا ہے (بیڑا اسکرین)۔ یہ صرف پڑھتا ہے: کچھ نہیں بھیجتا اور کسی ڈرون کو کنٹرول نہیں کرتا۔", "bn": "একটি টোকেন যা দিয়ে আপনার ফোন বা পিসিতে AubeControl আপনার ড্রোনগুলো সরাসরি দেখায় (বহর স্ক্রিন)। এটি শুধু পড়ে: কিছু পাঠায় না এবং কোনো ড্রোন নিয়ন্ত্রণ করে না।"},
    "beacon.read_create": {"fr": "Créer le jeton de lecture", "en": "Create the read token", "es": "Crear el token de lectura", "ru": "Создать токен чтения", "hi": "पढ़ने का टोकन बनाएँ", "uk": "Створити токен читання", "tr": "Okuma belirtecini oluştur", "ur": "ریڈنگ ٹوکن بنائیں", "bn": "পড়ার টোকেন তৈরি করুন"},
    "beacon.read_replace": {"fr": "Remplacer le jeton", "en": "Replace the token", "es": "Reemplazar el token", "ru": "Заменить токен", "hi": "टोकन बदलें", "uk": "Замінити токен", "tr": "Belirteci değiştir", "ur": "ٹوکن بدلیں", "bn": "টোকেন বদলান"},
    "beacon.read_revoke": {"fr": "Révoquer", "en": "Revoke", "es": "Revocar", "ru": "Отозвать", "hi": "रद्द करें", "uk": "Відкликати", "tr": "İptal et", "ur": "منسوخ کریں", "bn": "বাতিল করুন"},
    "beacon.read_reveal": {"fr": "Collez-le maintenant dans AubeControl, écran Flotte : il ne sera plus affiché. L'ancien jeton ne marche plus.", "en": "Paste it now into AubeControl, Fleet screen: it will not be shown again. The previous token no longer works.", "es": "Péguelo ahora en AubeControl, pantalla Flota: no volverá a mostrarse. El token anterior ya no funciona.", "ru": "Вставьте его сейчас в AubeControl, экран «Парк»: он больше не будет показан. Прежний токен больше не действует.", "hi": "इसे अभी AubeControl की बेड़ा स्क्रीन में चिपकाएँ: यह दोबारा नहीं दिखेगा। पुराना टोकन अब काम नहीं करता।", "uk": "Вставте його зараз у AubeControl, екран «Флот»: він більше не показуватиметься. Попередній токен більше не діє.", "tr": "Şimdi AubeControl'de Filo ekranına yapıştırın: bir daha gösterilmeyecek. Önceki belirteç artık çalışmaz.", "ur": "اسے ابھی AubeControl کی بیڑا اسکرین میں چسپاں کریں: یہ دوبارہ نہیں دکھایا جائے گا۔ پرانا ٹوکن اب کام نہیں کرتا۔", "bn": "এখনই AubeControl-এর বহর স্ক্রিনে এটি পেস্ট করুন: এটি আর দেখানো হবে না। আগের টোকেন আর কাজ করে না।"},
    "beacon.fstatus.PREPARING": {"fr": "Préparation", "en": "Preparing", "es": "Preparación", "ru": "Подготовка", "hi": "तैयारी", "uk": "Підготовка", "tr": "Hazırlık", "ur": "تیاری", "bn": "প্রস্তুতি"},
    "beacon.fstatus.ACTIVE": {"fr": "En cours", "en": "In progress", "es": "En curso", "ru": "Выполняется", "hi": "जारी", "uk": "Триває", "tr": "Sürüyor", "ur": "جاری", "bn": "চলছে"},
    "beacon.fstatus.FINISHED": {"fr": "Terminé", "en": "Finished", "es": "Terminado", "ru": "Завершён", "hi": "समाप्त", "uk": "Завершено", "tr": "Bitti", "ur": "مکمل", "bn": "সমাপ্ত"},
    "beacon.fstatus.ABORTED": {"fr": "Interrompu", "en": "Aborted", "es": "Interrumpido", "ru": "Прерван", "hi": "बाधित", "uk": "Перервано", "tr": "Kesildi", "ur": "منقطع", "bn": "বাধাগ্রস্ত"},
    "beacon.live_map": {"fr": "Carte en direct", "en": "Live map", "es": "Mapa en directo", "ru": "Карта в реальном времени", "hi": "लाइव मानचित्र", "uk": "Карта наживо", "tr": "Canlı harita", "ur": "براہِ راست نقشہ", "bn": "লাইভ মানচিত্র"},
    "beacon.realtime_off": {"fr": "Temps réel indisponible : positions rafraîchies toutes les 5 s.", "en": "Real time unavailable: positions refreshed every 5 s.", "es": "Tiempo real no disponible: posiciones actualizadas cada 5 s.", "ru": "Реальное время недоступно: положения обновляются каждые 5 с.", "hi": "रियल टाइम उपलब्ध नहीं: स्थितियाँ हर 5 से. में ताज़ा होती हैं।", "uk": "Реальний час недоступний: положення оновлюються кожні 5 с.", "tr": "Gerçek zaman kullanılamıyor: konumlar her 5 sn'de yenilenir.", "ur": "ریئل ٹائم دستیاب نہیں: پوزیشنیں ہر 5 سیکنڈ بعد تازہ ہوتی ہیں۔", "bn": "রিয়েল টাইম অনুপলব্ধ: অবস্থান প্রতি ৫ সে. পর পর হালনাগাদ হয়।"},
    "beacon.height_note": {"fr": "La hauteur affichée est barométrique, relative au point de décollage ; l'altitude GNSS n'est pas une hauteur au-dessus du sol.", "en": "The height shown is barometric, relative to the takeoff point; GNSS altitude is not a height above ground.", "es": "La altura mostrada es barométrica, relativa al punto de despegue; la altitud GNSS no es una altura sobre el suelo.", "ru": "Показанная высота барометрическая, относительно точки взлёта; высота GNSS не является высотой над землёй.", "hi": "दिखाई गई ऊँचाई बैरोमीटर आधारित है, उड़ान भरने के बिंदु के सापेक्ष; GNSS ऊँचाई ज़मीन से ऊपर की ऊँचाई नहीं है।", "uk": "Показана висота барометрична, відносно точки зльоту; висота GNSS не є висотою над землею.", "tr": "Gösterilen yükseklik barometriktir ve kalkış noktasına görelidir; GNSS irtifası yerden yükseklik değildir.", "ur": "دکھائی گئی بلندی بیرومیٹرک ہے، ٹیک آف پوائنٹ کے نسبت؛ GNSS بلندی زمین سے اونچائی نہیں ہے۔", "bn": "দেখানো উচ্চতা ব্যারোমেট্রিক, টেকঅফ বিন্দুর সাপেক্ষে; GNSS উচ্চতা মাটি থেকে উচ্চতা নয়।"},
    "beacon.journal": {"fr": "Journal", "en": "Log", "es": "Registro", "ru": "Журнал", "hi": "लॉग", "uk": "Журнал", "tr": "Günlük", "ur": "لاگ", "bn": "লগ"},
    "beacon.start": {"fr": "Départ", "en": "Start", "es": "Salida", "ru": "Старт", "hi": "प्रारंभ", "uk": "Старт", "tr": "Başlangıç", "ur": "آغاز", "bn": "শুরু"},
    "beacon.end": {"fr": "Arrivée", "en": "End", "es": "Llegada", "ru": "Финиш", "hi": "अंत", "uk": "Фініш", "tr": "Bitiş", "ur": "اختتام", "bn": "শেষ"},
    "beacon.all_devices": {"fr": "Toutes les balises (administration)", "en": "All beacons (administration)", "es": "Todas las balizas (administración)", "ru": "Все маяки (администрирование)", "hi": "सभी बीकन (प्रशासन)", "uk": "Усі маяки (адміністрування)", "tr": "Tüm işaretçiler (yönetim)", "ur": "تمام بیکن (انتظامیہ)", "bn": "সব বিকন (প্রশাসন)"},
    "beacon.state_label": {"fr": "État", "en": "Status", "es": "Estado", "ru": "Состояние", "hi": "स्थिति", "uk": "Стан", "tr": "Durum", "ur": "حالت", "bn": "অবস্থা"},
    # ---- AubeLink (drone AubeLink associé à une balise, cf. beacon/aubelink.py) ;
    # les 22 autres langues dans translations/<code>.json. Les codes AubeLink
    # (CONNECTED, FLYING, LOW_BATTERY...) ne sont jamais traduits.
    "aubelink.title": {"fr": "AubeLink", "en": "AubeLink", "es": "AubeLink", "ru": "AubeLink", "hi": "AubeLink", "uk": "AubeLink", "tr": "AubeLink", "ur": "AubeLink", "bn": "AubeLink"},
    "aubelink.drone": {"fr": "Drone AubeLink", "en": "AubeLink drone", "es": "Dron AubeLink", "ru": "Дрон AubeLink", "hi": "AubeLink ड्रोन", "uk": "Дрон AubeLink", "tr": "AubeLink dronu", "ur": "AubeLink ڈرون", "bn": "AubeLink ড্রোন"},
    "aubelink.link_state": {"fr": "Liaison", "en": "Link", "es": "Enlace", "ru": "Связь", "hi": "लिंक", "uk": "Зв'язок", "tr": "Bağlantı", "ur": "رابطہ", "bn": "লিংক"},
    "aubelink.flight_state": {"fr": "Vol", "en": "Flight", "es": "Vuelo", "ru": "Полёт", "hi": "उड़ान", "uk": "Політ", "tr": "Uçuş", "ur": "پرواز", "bn": "ফ্লাইট"},
    "aubelink.last_frame": {"fr": "Dernière trame", "en": "Last frame", "es": "Última trama", "ru": "Последний кадр", "hi": "अंतिम फ़्रेम", "uk": "Останній кадр", "tr": "Son çerçeve", "ur": "آخری فریم", "bn": "শেষ ফ্রেম"},
    "aubelink.alerts": {"fr": "Alertes actives", "en": "Active alerts", "es": "Alertas activas", "ru": "Активные оповещения", "hi": "सक्रिय अलर्ट", "uk": "Активні сповіщення", "tr": "Etkin uyarılar", "ur": "فعال انتباہات", "bn": "সক্রিয় সতর্কতা"},
    "aubelink.no_alerts": {"fr": "Aucune alerte active.", "en": "No active alerts.", "es": "Ninguna alerta activa.", "ru": "Нет активных оповещений.", "hi": "कोई सक्रिय अलर्ट नहीं।", "uk": "Немає активних сповіщень.", "tr": "Etkin uyarı yok.", "ur": "کوئی فعال انتباہ نہیں۔", "bn": "কোনো সক্রিয় সতর্কতা নেই।"},
    "aubelink.messages": {"fr": "Derniers messages", "en": "Latest messages", "es": "Últimos mensajes", "ru": "Последние сообщения", "hi": "नवीनतम संदेश", "uk": "Останні повідомлення", "tr": "Son mesajlar", "ur": "تازہ ترین پیغامات", "bn": "সাম্প্রতিক বার্তা"},
    "aubelink.no_messages": {"fr": "Aucun message récent.", "en": "No recent messages.", "es": "Ningún mensaje reciente.", "ru": "Нет недавних сообщений.", "hi": "कोई हालिया संदेश नहीं।", "uk": "Немає нещодавніх повідомлень.", "tr": "Yakın zamanda mesaj yok.", "ur": "کوئی حالیہ پیغام نہیں۔", "bn": "কোনো সাম্প্রতিক বার্তা নেই।"},
    "aubelink.open": {"fr": "Ouvrir dans AubeLink", "en": "Open in AubeLink", "es": "Abrir en AubeLink", "ru": "Открыть в AubeLink", "hi": "AubeLink में खोलें", "uk": "Відкрити в AubeLink", "tr": "AubeLink'te aç", "ur": "AubeLink میں کھولیں", "bn": "AubeLink-এ খুলুন"},
    "aubelink.open_flight": {"fr": "Vol en cours dans AubeLink", "en": "Current flight in AubeLink", "es": "Vuelo en curso en AubeLink", "ru": "Текущий полёт в AubeLink", "hi": "AubeLink में जारी उड़ान", "uk": "Поточний політ в AubeLink", "tr": "AubeLink'te süren uçuş", "ur": "AubeLink میں جاری پرواز", "bn": "AubeLink-এ চলমান ফ্লাইট"},
    "aubelink.not_linked": {"fr": "Aucun drone AubeLink associé à cette balise.", "en": "No AubeLink drone is paired with this beacon.", "es": "Ningún dron AubeLink asociado a esta baliza.", "ru": "К этому маяку не привязан ни один дрон AubeLink.", "hi": "इस बीकन से कोई AubeLink ड्रोन जुड़ा नहीं है।", "uk": "До цього маяка не прив'язано жодного дрона AubeLink.", "tr": "Bu işaretçiyle eşleşmiş AubeLink dronu yok.", "ur": "اس بیکن سے کوئی AubeLink ڈرون منسلک نہیں۔", "bn": "এই বিকনের সঙ্গে কোনো AubeLink ড্রোন জোড়া নেই।"},
    "aubelink.pair": {"fr": "Associer à AubeLink", "en": "Pair with AubeLink", "es": "Asociar a AubeLink", "ru": "Привязать к AubeLink", "hi": "AubeLink से जोड़ें", "uk": "Прив'язати до AubeLink", "tr": "AubeLink ile eşleştir", "ur": "AubeLink سے جوڑیں", "bn": "AubeLink-এর সঙ্গে জোড়া দিন"},
    "aubelink.unpair": {"fr": "Dissocier d'AubeLink", "en": "Unpair from AubeLink", "es": "Desasociar de AubeLink", "ru": "Отвязать от AubeLink", "hi": "AubeLink से अलग करें", "uk": "Відв'язати від AubeLink", "tr": "AubeLink eşleşmesini kaldır", "ur": "AubeLink سے جوڑ ختم کریں", "bn": "AubeLink থেকে জোড়া খুলুন"},
    "aubelink.carries": {"fr": "porte {uid}", "en": "carries {uid}", "es": "lleva {uid}", "ru": "несёт {uid}", "hi": "{uid} लगा है", "uk": "несе {uid}", "tr": "{uid} taşıyor", "ur": "{uid} نصب ہے", "bn": "{uid} বহন করছে"},
    "aubelink.no_drones": {"fr": "Aucun drone AubeLink sur ce compte.", "en": "No AubeLink drone on this account.", "es": "Ningún dron AubeLink en esta cuenta.", "ru": "На этом аккаунте нет дронов AubeLink.", "hi": "इस खाते में कोई AubeLink ड्रोन नहीं है।", "uk": "На цьому обліковому записі немає дронів AubeLink.", "tr": "Bu hesapta AubeLink dronu yok.", "ur": "اس اکاؤنٹ میں کوئی AubeLink ڈرون نہیں۔", "bn": "এই অ্যাকাউন্টে কোনো AubeLink ড্রোন নেই।"},
    "aubelink.unavailable": {"fr": "AubeLink ne répond pas : dernières données connues affichées.", "en": "AubeLink is not responding: showing the last known data.", "es": "AubeLink no responde: se muestran los últimos datos conocidos.", "ru": "AubeLink не отвечает: показаны последние известные данные.", "hi": "AubeLink जवाब नहीं दे रहा: अंतिम ज्ञात डेटा दिखाया जा रहा है।", "uk": "AubeLink не відповідає: показано останні відомі дані.", "tr": "AubeLink yanıt vermiyor: bilinen son veriler gösteriliyor.", "ur": "AubeLink جواب نہیں دے رہا: آخری معلوم ڈیٹا دکھایا جا رہا ہے۔", "bn": "AubeLink সাড়া দিচ্ছে না: সর্বশেষ জানা তথ্য দেখানো হচ্ছে।"},
    "aubelink.busy": {"fr": "AubeLink est très sollicité : nouvel essai dans un instant.", "en": "AubeLink is busy: retrying shortly.", "es": "AubeLink está muy solicitado: nuevo intento en un momento.", "ru": "AubeLink перегружен: повторная попытка через мгновение.", "hi": "AubeLink बहुत व्यस्त है: थोड़ी देर में फिर कोशिश की जाएगी।", "uk": "AubeLink перевантажений: повторна спроба за мить.", "tr": "AubeLink çok yoğun: birazdan yeniden denenecek.", "ur": "AubeLink بہت مصروف ہے: تھوڑی دیر میں دوبارہ کوشش کی جائے گی۔", "bn": "AubeLink খুব ব্যস্ত: একটু পরে আবার চেষ্টা করা হবে।"},
    "aubelink.paired": {"fr": "Balise associée au drone AubeLink {drone}.", "en": "Beacon paired with AubeLink drone {drone}.", "es": "Baliza asociada al dron AubeLink {drone}.", "ru": "Маяк привязан к дрону AubeLink {drone}.", "hi": "बीकन AubeLink ड्रोन {drone} से जोड़ा गया।", "uk": "Маяк прив'язано до дрона AubeLink {drone}.", "tr": "İşaretçi, {drone} AubeLink dronuyla eşleştirildi.", "ur": "بیکن AubeLink ڈرون {drone} سے جوڑ دیا گیا۔", "bn": "বিকন AubeLink ড্রোন {drone}-এর সঙ্গে জোড়া দেওয়া হয়েছে।"},
    "aubelink.unpaired": {"fr": "Balise dissociée du drone AubeLink {drone}.", "en": "Beacon unpaired from AubeLink drone {drone}.", "es": "Baliza desasociada del dron AubeLink {drone}.", "ru": "Маяк отвязан от дрона AubeLink {drone}.", "hi": "बीकन AubeLink ड्रोन {drone} से अलग किया गया।", "uk": "Маяк відв'язано від дрона AubeLink {drone}.", "tr": "İşaretçinin {drone} AubeLink dronuyla eşleşmesi kaldırıldı.", "ur": "بیکن کا AubeLink ڈرون {drone} سے جوڑ ختم کر دیا گیا۔", "bn": "বিকন AubeLink ড্রোন {drone} থেকে জোড়া খোলা হয়েছে।"},
    "aubelink.err.taken_by": {"fr": "Cette balise est déjà associée au drone AubeLink {drone} : dissociez-la d'abord.", "en": "This beacon is already paired with AubeLink drone {drone}: unpair it first.", "es": "Esta baliza ya está asociada al dron AubeLink {drone}: desasóciela primero.", "ru": "Этот маяк уже привязан к дрону AubeLink {drone}: сначала отвяжите его.", "hi": "यह बीकन पहले से AubeLink ड्रोन {drone} से जुड़ा है: पहले इसे अलग करें।", "uk": "Цей маяк уже прив'язано до дрона AubeLink {drone}: спершу відв'яжіть його.", "tr": "Bu işaretçi zaten {drone} AubeLink dronuyla eşleşmiş: önce eşleşmeyi kaldırın.", "ur": "یہ بیکن پہلے ہی AubeLink ڈرون {drone} سے جڑا ہوا ہے: پہلے اس کا جوڑ ختم کریں۔", "bn": "এই বিকন ইতিমধ্যে AubeLink ড্রোন {drone}-এর সঙ্গে জোড়া: আগে জোড়া খুলুন।"},
    "aubelink.err.taken": {"fr": "Cette balise est déjà associée à un drone AubeLink d'un autre compte. Un administrateur AubeLink peut la libérer.", "en": "This beacon is already paired with an AubeLink drone on another account. An AubeLink administrator can release it.", "es": "Esta baliza ya está asociada a un dron AubeLink de otra cuenta. Un administrador de AubeLink puede liberarla.", "ru": "Этот маяк уже привязан к дрону AubeLink другого аккаунта. Администратор AubeLink может его освободить.", "hi": "यह बीकन पहले से किसी दूसरे खाते के AubeLink ड्रोन से जुड़ा है। AubeLink का प्रशासक इसे मुक्त कर सकता है।", "uk": "Цей маяк уже прив'язано до дрона AubeLink іншого облікового запису. Адміністратор AubeLink може його звільнити.", "tr": "Bu işaretçi zaten başka bir hesaba ait bir AubeLink dronuyla eşleşmiş. Bir AubeLink yöneticisi onu serbest bırakabilir.", "ur": "یہ بیکن پہلے ہی کسی دوسرے اکاؤنٹ کے AubeLink ڈرون سے جڑا ہوا ہے۔ AubeLink کا منتظم اسے آزاد کر سکتا ہے۔", "bn": "এই বিকন ইতিমধ্যে অন্য একটি অ্যাকাউন্টের AubeLink ড্রোনের সঙ্গে জোড়া। একজন AubeLink প্রশাসক এটি মুক্ত করতে পারেন।"},
    "aubelink.err.drone_busy": {"fr": "Le drone AubeLink {drone} porte déjà la balise {uid} : dissociez-la d'abord ou choisissez un autre drone.", "en": "AubeLink drone {drone} already carries beacon {uid}: unpair it first or choose another drone.", "es": "El dron AubeLink {drone} ya lleva la baliza {uid}: desasóciela primero o elija otro dron.", "ru": "Дрон AubeLink {drone} уже несёт маяк {uid}: сначала отвяжите его или выберите другой дрон.", "hi": "AubeLink ड्रोन {drone} पर पहले से बीकन {uid} लगा है: पहले उसे अलग करें या कोई दूसरा ड्रोन चुनें।", "uk": "Дрон AubeLink {drone} уже несе маяк {uid}: спершу відв'яжіть його або виберіть інший дрон.", "tr": "{drone} AubeLink dronu zaten {uid} işaretçisini taşıyor: önce eşleşmeyi kaldırın veya başka bir dron seçin.", "ur": "AubeLink ڈرون {drone} پر پہلے ہی بیکن {uid} نصب ہے: پہلے اس کا جوڑ ختم کریں یا کوئی دوسرا ڈرون منتخب کریں۔", "bn": "AubeLink ড্রোন {drone} ইতিমধ্যে বিকন {uid} বহন করছে: আগে জোড়া খুলুন বা অন্য একটি ড্রোন বেছে নিন।"},
    "aubelink.err.drone_not_found": {"fr": "Ce drone AubeLink n'existe pas sur ce compte.", "en": "This AubeLink drone does not exist on this account.", "es": "Este dron AubeLink no existe en esta cuenta.", "ru": "Этого дрона AubeLink нет на этом аккаунте.", "hi": "यह AubeLink ड्रोन इस खाते में मौजूद नहीं है।", "uk": "Цього дрона AubeLink немає на цьому обліковому записі.", "tr": "Bu AubeLink dronu bu hesapta yok.", "ur": "یہ AubeLink ڈرون اس اکاؤنٹ میں موجود نہیں۔", "bn": "এই AubeLink ড্রোন এই অ্যাকাউন্টে নেই।"},
    "aubelink.err.not_linked": {"fr": "Cette balise n'est associée à aucun drone AubeLink.", "en": "This beacon is not paired with any AubeLink drone.", "es": "Esta baliza no está asociada a ningún dron AubeLink.", "ru": "Этот маяк не привязан ни к одному дрону AubeLink.", "hi": "यह बीकन किसी भी AubeLink ड्रोन से जुड़ा नहीं है।", "uk": "Цей маяк не прив'язано до жодного дрона AubeLink.", "tr": "Bu işaretçi hiçbir AubeLink dronuyla eşleşmemiş.", "ur": "یہ بیکن کسی بھی AubeLink ڈرون سے جڑا ہوا نہیں۔", "bn": "এই বিকন কোনো AubeLink ড্রোনের সঙ্গে জোড়া নয়।"},
    "aubelink.err.invalid_drone": {"fr": "Identifiant de drone AubeLink invalide.", "en": "Invalid AubeLink drone identifier.", "es": "Identificador de dron AubeLink no válido.", "ru": "Недопустимый идентификатор дрона AubeLink.", "hi": "अमान्य AubeLink ड्रोन पहचानकर्ता।", "uk": "Недійсний ідентифікатор дрона AubeLink.", "tr": "Geçersiz AubeLink dron tanımlayıcısı.", "ur": "AubeLink ڈرون کا شناخت کنندہ غلط ہے۔", "bn": "অবৈধ AubeLink ড্রোন শনাক্তকারী।"},
    "aubelink.err.refused": {"fr": "AubeLink a refusé la demande ({code}).", "en": "AubeLink refused the request ({code}).", "es": "AubeLink rechazó la solicitud ({code}).", "ru": "AubeLink отклонил запрос ({code}).", "hi": "AubeLink ने अनुरोध अस्वीकार कर दिया ({code})।", "uk": "AubeLink відхилив запит ({code}).", "tr": "AubeLink isteği reddetti ({code}).", "ur": "AubeLink نے درخواست مسترد کر دی ({code})۔", "bn": "AubeLink অনুরোধটি প্রত্যাখ্যান করেছে ({code})।"},
    "aubelink.err.unreachable": {"fr": "AubeLink ne répond pas : réessayez dans un instant.", "en": "AubeLink is not responding: try again shortly.", "es": "AubeLink no responde: inténtelo de nuevo en un momento.", "ru": "AubeLink не отвечает: повторите попытку чуть позже.", "hi": "AubeLink जवाब नहीं दे रहा: थोड़ी देर में फिर कोशिश करें।", "uk": "AubeLink не відповідає: спробуйте ще раз за мить.", "tr": "AubeLink yanıt vermiyor: birazdan yeniden deneyin.", "ur": "AubeLink جواب نہیں دے رہا: تھوڑی دیر میں دوبارہ کوشش کریں۔", "bn": "AubeLink সাড়া দিচ্ছে না: একটু পরে আবার চেষ্টা করুন।"},
    "aubelink.delete_orphan": {"fr": "Balise supprimée, mais AubeLink n'a pas pu être prévenu : l'association y reste jusqu'à ce qu'un administrateur la retire.", "en": "Beacon deleted, but AubeLink could not be notified: the pairing remains there until an administrator removes it.", "es": "Baliza eliminada, pero no se pudo avisar a AubeLink: la asociación permanece allí hasta que un administrador la retire.", "ru": "Маяк удалён, но уведомить AubeLink не удалось: привязка останется там, пока её не снимет администратор.", "hi": "बीकन हटा दिया गया, पर AubeLink को सूचित नहीं किया जा सका: जुड़ाव वहाँ तब तक रहेगा जब तक कोई प्रशासक उसे न हटाए।", "uk": "Маяк видалено, але сповістити AubeLink не вдалося: прив'язка залишається там, доки адміністратор її не зніме.", "tr": "İşaretçi silindi, ancak AubeLink'e bildirilemedi: eşleşme, bir yönetici kaldırana kadar orada kalır.", "ur": "بیکن حذف ہو گیا، لیکن AubeLink کو اطلاع نہیں دی جا سکی: جوڑ وہاں اس وقت تک رہے گا جب تک کوئی منتظم اسے نہ ہٹائے۔", "bn": "বিকন মুছে ফেলা হয়েছে, কিন্তু AubeLink-কে জানানো যায়নি: কোনো প্রশাসক না সরানো পর্যন্ত জোড়াটি সেখানে থেকে যাবে।"},
    "aubelink.reload": {"fr": "L'état AubeLink a changé : rechargez la page pour mettre à jour les boutons.", "en": "AubeLink status has changed: reload the page to update the buttons.", "es": "El estado de AubeLink ha cambiado: recargue la página para actualizar los botones.", "ru": "Состояние AubeLink изменилось: перезагрузите страницу, чтобы обновить кнопки.", "hi": "AubeLink की स्थिति बदल गई है: बटन अपडेट करने के लिए पेज फिर से लोड करें।", "uk": "Стан AubeLink змінився: перезавантажте сторінку, щоб оновити кнопки.", "tr": "AubeLink durumu değişti: düğmeleri güncellemek için sayfayı yeniden yükleyin.", "ur": "AubeLink کی حالت بدل گئی ہے: بٹن تازہ کرنے کے لیے صفحہ دوبارہ لوڈ کریں۔", "bn": "AubeLink-এর অবস্থা বদলেছে: বোতামগুলো হালনাগাদ করতে পাতাটি আবার লোড করুন।"},
    "aubelink.owner_deleted": {"fr": "Compte du propriétaire supprimé : AubeLink n'est plus consulté en son nom.", "en": "The owner's account has been deleted: AubeLink is no longer queried on their behalf.", "es": "Cuenta del propietario eliminada: ya no se consulta AubeLink en su nombre.", "ru": "Аккаунт владельца удалён: AubeLink больше не запрашивается от его имени.", "hi": "स्वामी का खाता हटा दिया गया है: अब उसकी ओर से AubeLink से पूछताछ नहीं की जाती।", "uk": "Акаунт власника видалено: AubeLink більше не запитується від його імені.", "tr": "Sahibin hesabı silindi: AubeLink artık onun adına sorgulanmıyor.", "ur": "مالک کا اکاؤنٹ حذف ہو چکا ہے: اب اس کی جانب سے AubeLink سے رابطہ نہیں کیا جاتا۔", "bn": "মালিকের অ্যাকাউন্ট মুছে ফেলা হয়েছে: তার পক্ষে আর AubeLink-এ অনুসন্ধান করা হয় না।"},
}


# ---------------------------------------------------------------------------
# Langues ajoutees apres coup : translations/<code>.json = {"months": [...],
# "ui": {cle: texte}, "seo": {cle: texte}, "countries": {nom_fr: nom}}.
# Fusionnees ici dans _T, MONTHS et _COUNTRY_NAMES (seo.py lit sa part
# lui-meme). Une cle absente du JSON retombe sur le francais, et le test de
# parite (tests/test_i18n_parite.py) le signale.
# ---------------------------------------------------------------------------

# Textes sortis des gabarits le 2026-09-18 (anciens « 'fr' if fr else 'en' ») :
# translations/_templates.json = {cle: {fr, en, es, ru, hi, uk, tr, ur, bn}}.
# Les langues externes recoivent ces cles dans la section "ui" de leur JSON.
_TEMPLATES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations", "_templates.json")
try:
    with open(_TEMPLATES_FILE, encoding="utf-8") as _f:
        for _key, _entry in json.load(_f).items():
            _T[_key] = dict(_entry)
except (OSError, ValueError):
    pass

# Offres d'emploi deposees par les entreprises (2026-09-25) : toutes les langues
# dans un seul fichier, translations/_jobs.json = {cle: {code: texte}}. Un
# fichier illisible est journalise : ses cles manqueraient partout (le test
# tests/test_opportunities_offres.py le verifie).
_JOBS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations", "_jobs.json")
try:
    with open(_JOBS_FILE, encoding="utf-8") as _f:
        for _key, _entry in json.load(_f).items():
            _T[_key] = dict(_entry)
except (OSError, ValueError) as _exc:
    import logging as _logging
    _logging.getLogger("aubepilot.i18n").error("translations/_jobs.json illisible : %s", _exc)

# Premier contact (message direct au pilote depuis sa fiche, 2026-09-27) :
# meme forme que _jobs.json, toutes les langues dans un seul fichier.
_CONTACT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations", "_contact.json")
try:
    with open(_CONTACT_FILE, encoding="utf-8") as _f:
        for _key, _entry in json.load(_f).items():
            _T[_key] = dict(_entry)
except (OSError, ValueError) as _exc:
    import logging as _logging
    _logging.getLogger("aubepilot.i18n").error("translations/_contact.json illisible : %s", _exc)

# Fiches des organisations (entreprise, ecole, boutique, 2026-10-05) : nom de
# l'organisation a l'inscription, fiche a part ; meme forme que _contact.json.
_ORG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations", "_org.json")
try:
    with open(_ORG_FILE, encoding="utf-8") as _f:
        for _key, _entry in json.load(_f).items():
            _T[_key] = dict(_entry)
except (OSError, ValueError) as _exc:
    import logging as _logging
    _logging.getLogger("aubepilot.i18n").error("translations/_org.json illisible : %s", _exc)

# « Mes statistiques » du pilote dans son espace (2026-10-11) : meme forme.
_STATS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations", "_stats.json")
try:
    with open(_STATS_FILE, encoding="utf-8") as _f:
        for _key, _entry in json.load(_f).items():
            _T[_key] = dict(_entry)
except (OSError, ValueError) as _exc:
    import logging as _logging
    _logging.getLogger("aubepilot.i18n").error("translations/_stats.json illisible : %s", _exc)

# Connexion (messages d'erreur traduits, 2026-11-19) : meme forme.
_AUTH_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations", "_auth.json")
try:
    with open(_AUTH_FILE, encoding="utf-8") as _f:
        for _key, _entry in json.load(_f).items():
            _T[_key] = dict(_entry)
except (OSError, ValueError) as _exc:
    import logging as _logging
    _logging.getLogger("aubepilot.i18n").error("translations/_auth.json illisible : %s", _exc)

# Fil des pilotes /fil (2026-11-20) : meme forme.
_FEED_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations", "_feed.json")
try:
    with open(_FEED_FILE, encoding="utf-8") as _f:
        for _key, _entry in json.load(_f).items():
            _T[_key] = dict(_entry)
except (OSError, ValueError) as _exc:
    import logging as _logging
    _logging.getLogger("aubepilot.i18n").error("translations/_feed.json illisible : %s", _exc)

# Ameliorations de l'espace pilote du 2026-12-06 (televersement, carrousel du
# fil, abonnements, livrables, onglets du profil) : meme forme.
_PLUS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations", "_plus.json")
try:
    with open(_PLUS_FILE, encoding="utf-8") as _f:
        for _key, _entry in json.load(_f).items():
            _T[_key] = dict(_entry)
except (OSError, ValueError) as _exc:
    import logging as _logging
    _logging.getLogger("aubepilot.i18n").error("translations/_plus.json illisible : %s", _exc)

# Bouton « Couper les animations » du pied de page (2026-11-19) : meme forme.
_FX_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations", "_fx.json")
try:
    with open(_FX_FILE, encoding="utf-8") as _f:
        for _key, _entry in json.load(_f).items():
            _T[_key] = dict(_entry)
except (OSError, ValueError) as _exc:
    import logging as _logging
    _logging.getLogger("aubepilot.i18n").error("translations/_fx.json illisible : %s", _exc)

# Galerie publique des realisations /realisations (2026-10-12) : meme forme.
_GALLERY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations", "_gallery.json")
try:
    with open(_GALLERY_FILE, encoding="utf-8") as _f:
        for _key, _entry in json.load(_f).items():
            _T[_key] = dict(_entry)
except (OSError, ValueError) as _exc:
    import logging as _logging
    _logging.getLogger("aubepilot.i18n").error("translations/_gallery.json illisible : %s", _exc)

# Page « Avant de faire voler » pour les clients (2026-10-12) : meme forme.
_FLY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations", "_avant_vol.json")
try:
    with open(_FLY_FILE, encoding="utf-8") as _f:
        for _key, _entry in json.load(_f).items():
            _T[_key] = dict(_entry)
except (OSError, ValueError) as _exc:
    import logging as _logging
    _logging.getLogger("aubepilot.i18n").error("translations/_avant_vol.json illisible : %s", _exc)

# Verrou du compte de paiement Stripe avant tout devis (2026-10-16) : meme forme.
_PAY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations", "_paiement.json")
try:
    with open(_PAY_FILE, encoding="utf-8") as _f:
        for _key, _entry in json.load(_f).items():
            _T[_key] = dict(_entry)
except (OSError, ValueError) as _exc:
    import logging as _logging
    _logging.getLogger("aubepilot.i18n").error("translations/_paiement.json illisible : %s", _exc)

# Taxes de vente TPS/TVH/TVQ (taxes.py, 2026-10-16) : meme forme.
_TAX_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations", "_taxes.json")
try:
    with open(_TAX_FILE, encoding="utf-8") as _f:
        for _key, _entry in json.load(_f).items():
            _T[_key] = dict(_entry)
except (OSError, ValueError) as _exc:
    import logging as _logging
    _logging.getLogger("aubepilot.i18n").error("translations/_taxes.json illisible : %s", _exc)

# Envoi des livrables vers AubeDrive / AubePhotos (aube_push.py, 2026-10-18).
_PUSH_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations", "_livrables.json")
try:
    with open(_PUSH_FILE, encoding="utf-8") as _f:
        for _key, _entry in json.load(_f).items():
            _T[_key] = dict(_entry)
except (OSError, ValueError) as _exc:
    import logging as _logging
    _logging.getLogger("aubepilot.i18n").error("translations/_livrables.json illisible : %s", _exc)

# Croissance du 2026-12-07 (plafond des videos du fil, traduction des bios et
# forfaits, page « Pays couverts », adresse postale) : meme forme.
_GROWTH_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations", "_croissance.json")
try:
    with open(_GROWTH_FILE, encoding="utf-8") as _f:
        for _key, _entry in json.load(_f).items():
            _T[_key] = dict(_entry)
except (OSError, ValueError) as _exc:
    import logging as _logging
    _logging.getLogger("aubepilot.i18n").error("translations/_croissance.json illisible : %s", _exc)

# Badge, QR code et CV du pilote (reference.py), dans toutes les langues du site.
_REFERENCE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations", "_reference.json")
try:
    with open(_REFERENCE_FILE, encoding="utf-8") as _f:
        for _key, _entry in json.load(_f).items():
            _T[_key] = dict(_entry)
except (OSError, ValueError) as _exc:
    import logging as _logging
    _logging.getLogger("aubepilot.i18n").error("translations/_reference.json illisible : %s", _exc)

# Textes sortis des gabarits et du code le 2026-12-11 (page d'une mission et
# devis, reservation, messages d'erreur, FAQ, listes) : ils etaient ecrits en
# dur en francais, donc en francais dans toutes les langues.
# translations/_interface.json = {cle: {code: texte}}, meme forme que _jobs.json.
# Une langue pas encore traduite pour une de ces cles affiche l'ANGLAIS (plus lu
# que le francais hors francophonie) : liste dans _INTERFACE_EN_ATTENTE, remplie
# plus bas une fois SUPPORTED connu. Completer avec tools/langue_completer.py.
_INTERFACE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations", "_interface.json")
_INTERFACE_KEYS = []
try:
    with open(_INTERFACE_FILE, encoding="utf-8") as _f:
        for _key, _entry in json.load(_f).items():
            if isinstance(_entry, dict):
                _T.setdefault(_key, {}).update(_entry)
                _INTERFACE_KEYS.append(_key)
except (OSError, ValueError) as _exc:
    import logging as _logging
    _logging.getLogger("aubepilot.i18n").error("_interface.json illisible : %s", _exc)

# Le Hangar (hangar.py) : meme forme et meme repli en anglais.
_HANGAR_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations", "_hangar.json")
try:
    with open(_HANGAR_FILE, encoding="utf-8") as _f:
        for _key, _entry in json.load(_f).items():
            _T[_key] = dict(_entry)
            _INTERFACE_KEYS.append(_key)
except (OSError, ValueError) as _exc:
    import logging as _logging
    _logging.getLogger("aubepilot.i18n").error("_hangar.json illisible : %s", _exc)

EXTRA_LANGS = ("ar", "pt", "de", "vi", "id", "zh", "zh-hant", "ja", "it", "sw", "tl", "fa", "ko", "pl",
               "am", "ne", "th", "ta", "he", "ha", "nl", "el", "ro",
               "sv", "cs", "hu", "da", "fi", "nb",
               "sk", "bg", "hr", "sl", "lt", "lv", "et",
               "sr", "ms", "ca", "sq", "mk", "is", "af", "kk", "mr", "ka", "pa", "te", "mn",
               "tg", "ky", "tk", "ps", "az", "uz", "hy",
               "gu", "kn", "ml", "yo", "ig", "so", "zu")
# Repli en anglais des cles d'interface pas encore traduites (voir plus haut).
_INTERFACE_EN_ATTENTE = sorted({_lang for _key in _INTERFACE_KEYS for _lang in SUPPORTED
                                if not (_T[_key].get(_lang) or "").strip()})
for _key in _INTERFACE_KEYS:
    for _lang in _INTERFACE_EN_ATTENTE:
        if not (_T[_key].get(_lang) or "").strip():
            _T[_key][_lang] = _T[_key]["en"]
_TRANSLATIONS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations")


def load_extra(code: str) -> dict:
    """Le fichier JSON d'une langue externe ({} s'il manque ou est invalide)."""
    try:
        with open(os.path.join(_TRANSLATIONS_DIR, f"{code}.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


for _code in EXTRA_LANGS:
    _data = load_extra(_code)
    for _key, _txt in (_data.get("ui") or {}).items():
        if _key in _T:
            _T[_key][_code] = _txt
    if len(_data.get("months") or ()) == 12:
        MONTHS[_code] = tuple(_data["months"])
    if _data.get("countries"):
        _COUNTRY_NAMES[_code] = dict(_data["countries"])


# Ponctuation que les gabarits collent derriere un texte traduit. Elle etait
# ecrite a la francaise (espace insecable avant « : » et « ? ») dans toutes
# les langues : « Forgot password ? ».
_QUESTION_MARKS = {"ar": "؟", "fa": "؟", "ur": "؟", "ps": "؟", "zh": "？", "zh-hant": "？", "ja": "？", "el": ";"}


def colon(lang: Optional[str] = None) -> str:
    """Les deux-points a coller derriere un libelle : espace insecable en francais seulement."""
    return "\u00a0:" if (lang or DEFAULT) == "fr" else ":"


def question(text: str, lang: Optional[str] = None) -> str:
    """Le texte suivi du point d'interrogation de la langue, sauf s'il en porte deja un."""
    text = (text or "").rstrip()
    if text.endswith(("?", "؟", "？", ";", "՞")):
        return text
    lang = lang or DEFAULT
    return text + ("\u00a0?" if lang == "fr" else _QUESTION_MARKS.get(lang, "?"))


def status_label(code: str, lang: Optional[str] = None) -> str:
    """Label localise pour les status mission/bid/booking. Fallback : code brut."""
    if not code:
        return ""
    return t(f"status.{code}", lang=lang)
