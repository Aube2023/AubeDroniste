"""AubePilot - marketplace pilotes <-> clients.

Point d'entree Flask. Auth PAM partagee, SQLite local, templates Jinja
+ une API JSON pour la recherche dynamique cote frontend.
"""
import hmac
import json
import logging
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, quote, urlsplit, urlunsplit

from flask import has_request_context
from markupsafe import Markup
from flask import (
    Flask, abort, flash, g, jsonify, make_response, redirect,
    Response, render_template, request, send_from_directory, stream_with_context, url_for,
)

import auth
import autotranslate
import beacon
import bots
import config
import content
import db
import drone_photos
import forfaits
import adsb
import albums
import geocode
import geoip
import i18n
import feed
import fx
import hangar
import job_posts
import meteo
import payments
import projects
import projects_web
import security
import seo
import services
import site_preview
import taxes
import thumbs
import presets
import videos
from config import (
    ALLOWED_DOC_EXT,
    CANCELLATION_GRACE_HOURS,
    CANCELLATION_PILOT_FEE_CAP,
    CANCELLATION_PILOT_FEE_PCT,
    LATE_CANCELLATION_FEE_PCT,
    LATE_CANCELLATION_HOURS,
    PLATFORM_FEE_TIERS,
    ANDROID_CERT_SHA256,
    ANDROID_PACKAGE,
    IOS_APP_IDS,
    AUBECREW_URL,
    AUBEMAIL_URL,
    AUTO_RELEASE_DAYS,
    CURRENCIES,
    DEFAULT_CURRENCY,
    DEFAULT_SEARCH_RADIUS_KM,
    DRONE_BRANDS,
    DRONE_CAPABILITIES,
    DRONE_CAPABILITY_GROUPS,
    DRONE_CAPABILITY_LABELS,
    DRONE_CATEGORIES,
    DRONE_MODELS_BY_BRAND,
    COUNTRIES,
    FEATURED_COUNTRIES,
    GOOGLE_SITE_VERIFICATION,
    BAIDU_SITE_VERIFICATION,
    HOST,
    LICENCE_AUTHORITIES,
    LICENCE_AUTHORITY_GROUPS,
    LICENCE_TITLES_BY_AUTHORITY,
    LICENCE_VERIFY_HINTS,
    PROFILE_KINDS,
    PROFILE_KIND_CODES,
    MAX_UPLOAD_MB,
    MAX_DELIVERABLE_MB,
    MAX_AVATAR_MB,
    MAX_COVER_MB,
    MAX_PORTFOLIO_MB,
    MAX_PORTFOLIO_VIDEOS,
    MAX_FEED_VIDEOS,
    PUBLIC_VIDEOS_ENABLED,
    ALLOWED_DELIVERABLE_EXT,
    ALLOWED_AVATAR_EXT,
    ALLOWED_PORTFOLIO_EXT,
    CONTACT_EMAIL,
    CONTACT_REPLY_HOURS,
    MISSION_TYPES,
    PILOT_SHARE_PCT,
    PLATFORM_FEE_PCT,
    PORT,
    SEARCH_RADIUS_CHOICES,
    SECRET_KEY,
    SESSION_COOKIE_NAME,
    SOCIAL_LINKS,
    STRIPE_PUBLISHABLE_KEY,
    UPLOAD_DIR,
)
import aube_push
import mailer
import mission_suivi
import diagnostic

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("aubepilot")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")

app = Flask(__name__)
app.secret_key = SECRET_KEY
# Le max global doit couvrir le PLUS GROS upload accepte par n'importe quelle
# route (sinon Flask coupe en 413 avant la verif fine). La limite par usage
# est verifiee dans chaque route (10 Mo docs, 1 Go portfolio/livrables).
app.config["MAX_CONTENT_LENGTH"] = (
    max(MAX_UPLOAD_MB, MAX_PORTFOLIO_MB, MAX_DELIVERABLE_MB) * 1024 * 1024
)
app.config["SITE_URL"] = os.environ.get("SITE_URL", f"http://localhost:{PORT}")

# Cookies durcis : httpOnly toujours, secure si HTTPS, SameSite=Lax
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=app.config["SITE_URL"].startswith("https://"),
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * 30,  # 30 jours
)

# Refuse la cle SECRET par defaut en prod
security.assert_production_ready(app)


# ---------------------------------------------------------------------------
# Bootstrap
# ---------------------------------------------------------------------------

def bootstrap_db():
    db.init_schema(SCHEMA_PATH)
    log.info("schema initialise -> %s", db.DB_PATH)


with app.app_context():
    # schema_ready() plutot que "fichier present" : avec plusieurs workers
    # gunicorn, un worker peut voir le fichier cree par un autre avant que le
    # schema n'y soit (init_schema est idempotent : CREATE ... IF NOT EXISTS).
    if not db.schema_ready():
        bootstrap_db()
    db.run_migrations()


# ---------------------------------------------------------------------------
# Hooks
# ---------------------------------------------------------------------------

@app.teardown_appcontext
def _teardown(exc):
    db.close_db(exc)


@app.before_request
def _attach():
    # Nonce CSP par requete : autorise les <script> inline legitimes (marques
    # nonce="{{ csp_nonce }}") sans 'unsafe-inline'. Voir security.py.
    g.csp_nonce = secrets.token_urlsafe(16)
    auth.attach_user()
    # Langue : prefixe d'URL (/en/...) > cookie > preference du compte. Sur une
    # page publique sans prefixe, l'URL nue EST la version francaise : on ne
    # negocie pas sur Accept-Language (le contenu ne concorderait plus avec la
    # canonique, et un robot verrait une page differente selon son en-tete) ;
    # on propose la langue du navigateur dans un bandeau, c'est tout. Les
    # pages privees, hors moteurs, gardent la negociation.
    g.in_app = _in_app()
    url_lang = getattr(g, "url_lang", None)
    u = getattr(g, "user", None)
    cookie = request.cookies.get(i18n.COOKIE)
    chosen = cookie if cookie in i18n.SUPPORTED else (
        u["lang"] if u and u.get("lang") in i18n.SUPPORTED else None)
    public = request.endpoint in LANG_ENDPOINTS
    g.lang_suggest = None
    if url_lang:
        g.lang = url_lang
    elif chosen:
        g.lang = chosen
    elif public:
        g.lang = i18n.DEFAULT
        try:
            langs = endpoint_langs(request.endpoint)
            # Alias navigateur (« fil » -> tl) : on les propose aussi, puis on
            # ramene au code de la langue reelle.
            aliases = {a: c for a, c in i18n.ACCEPT_ALIASES.items() if c in langs}
            best = request.accept_languages.best_match(list(langs) + list(aliases))
            best = aliases.get(best, best)
        except Exception:
            best = None
        if best and best != i18n.DEFAULT:
            g.lang_suggest = best
    else:
        g.lang = i18n.resolve_lang()
    # URL nue visitee avec une langue choisie : on renvoie vers l'URL de cette
    # langue, pour qu'adresse et contenu concordent (302 : depend du visiteur).
    if (not url_lang and chosen and g.lang != i18n.DEFAULT and public
            and request.method == "GET" and g.lang in endpoint_langs(request.endpoint)):
        return redirect(i18n.localized_path(request.full_path.rstrip("?"), g.lang), code=302)


@app.before_request
def _csrf_check():
    security.validate_csrf()


# Liens d'inscription suivis (2026-12-07) : /inscription?src=linkedin-in,
# /?src=courriel-mx... Le code (nettoye) reste dans la session signee jusqu'a
# la creation du compte, qui l'enregistre dans users.signup_source ; l'admin
# compte les inscriptions par source (/admin/visites). Rien d'autre n'est
# garde sur le visiteur.
SIGNUP_SRC_KEY = "signup_src"
# Les pages Emplois et Appels d'offres sont aussi des pages d'arrivée : les
# publications LinkedIn/X y renvoient (/emplois?src=linkedin).
_SIGNUP_SRC_ENDPOINTS = ("index", "register", "jobs", "opportunities")


def clean_signup_source(raw) -> str:
    """Lettres, chiffres et tirets seulement, en minuscules, 40 caracteres."""
    return re.sub(r"[^a-z0-9-]", "", str(raw or "").strip().lower())[:40].strip("-")


@app.before_request
def _capture_signup_source():
    if request.method != "GET" or request.endpoint not in _SIGNUP_SRC_ENDPOINTS:
        return
    src = clean_signup_source(request.args.get("src"))
    if src:
        from flask import session as flask_session
        # Conserver la campagne d'arrivée quand le visiteur suit un lien interne.
        if src in {"carte", "accueil", "annuaire"}:
            flask_session.setdefault(SIGNUP_SRC_KEY, src)
        else:
            flask_session[SIGNUP_SRC_KEY] = src


# Cache-busting des assets statiques : ajoute ?v=<mtime> a chaque URL
# url_for('static', ...). Les fichiers sont mis en cache 30 jours cote nginx ;
# sans version, un app.js/style.css modifie n'etait pas recharge (le bouton
# « Nuit » et les autres data-action cassaient pour les visiteurs recurrents).
# Le cache mtime est vide au demarrage du process (donc rafraichi a chaque
# `systemctl restart aubepilot` apres deploiement).
_static_ver_cache: dict = {}


# Pages publiques qui existent dans chaque langue sous une URL distincte
# (/en/pilotes/5). Les espaces prives restent sur le cookie : ils sont hors
# robots de toute facon. Les regles prefixees sont ajoutees en fin de module
# par _register_lang_routes().
# Une page n'existe dans une langue que si son CONTENU y existe : la FAQ
# n'est ecrite qu'en francais et en anglais, les pages legales qu'en francais
# (donc absentes d'ici : une seule URL, pas d'alternates). Publier du francais
# sous /ru/faq en le declarant russe tromperait les moteurs.
LANG_ENDPOINTS = {
    "index": None, "pilots_search": None, "pilots_compare": None, "pilot_detail": None, "pilot_hangar": None,
    "missions_search": None, "mission_detail": None, "schools": None, "gallery": None,
    "before_you_fly": None,
    "opportunities": None, "jobs": None,
    "job_detail": None,
    "projects_list": None, "project_detail": None,
    "partners": None,
    "feed_index": None, "feed_post": None,
    "contact_form": None, "contact_submit": None, "login": None, "register": None,
    "pilots_by_specialty": None, "pilots_by_country": None, "pilots_by_city": None,
    "countries_page": None,
    "faq": seo.FAQ_LANGS,
    "updates": content.UPDATES_LANGS,
    "part107": None,   # redirection seulement (voir part107)
}


def endpoint_langs(endpoint) -> tuple:
    """Langues ou la page existe ; vide pour une page hors LANG_ENDPOINTS."""
    if endpoint not in LANG_ENDPOINTS:
        return ()
    return tuple(LANG_ENDPOINTS[endpoint] or i18n.SUPPORTED)


@app.template_filter("urlquote")
def _urlquote(value) -> str:
    """Encodage complet pour une VALEUR de parametre (les « / » compris) : le
    filtre `urlencode` de Jinja les laisse passer, ce qui suffit en general
    mais casse avec les analyseurs stricts des reseaux sociaux."""
    return quote(str(value or ""), safe="")


@app.template_filter("money")
def _money(value) -> str:
    """Montant pour l'affichage : entier quand il tombe juste (2100), sinon
    deux decimales (1.60). `|int` tronquait : 1,60 $ affiche « 1 »."""
    try:
        v = round(float(value or 0), 2)
    except (TypeError, ValueError):
        return str(value)
    return str(int(v)) if v == int(v) else "%.2f" % v


def _visitor_country() -> str:
    """Code ISO2 du visiteur : pays du compte, sinon pays de la connexion (résolu
    à la volée, jamais gardé). '' pour un robot ou un pays inconnu."""
    if not hasattr(g, "visitor_country"):
        user = getattr(g, "user", None)
        iso = geoip.iso_for_name(user.get("country") or "") if user else ""
        if not iso and not bots.is_bot(request.headers):
            iso = geoip.country_code(security.client_ip()) or ""
        g.visitor_country = iso
    return g.visitor_country


def _visitor_currency() -> str:
    """Monnaie du visiteur, '' si on ne sait pas : prix d'origine."""
    return fx.currency_for(_visitor_country())


@app.template_global()
def salary(low, high, currency) -> Markup:
    """Salaire annoncé, dans la monnaie de l'offre, et sa valeur chez le visiteur."""
    def span(a, b):
        return f"{a} – {b}" if b and b != a else a
    def whole(v):
        return f"{v:,}".replace(",", "\u202f") if v else ""
    own = span(whole(low), whole(high)) + (f" {currency}" if currency else "")
    cur = _visitor_currency()
    near = [fx.local_text(v, currency or "", cur) for v in (low, high)]
    if not near[0]:
        return Markup("{}").format(own)
    text = span(near[0].rsplit("\u00a0", 1)[0], near[1].rsplit("\u00a0", 1)[0]) + "\u00a0" + cur
    return Markup('{} <span class="px-near">≈ {}</span>').format(own, text)


@app.template_global()
def price(amount, currency, per: str = "") -> Markup:
    """Prix d'une carte, dans la monnaie du visiteur quand on sait la convertir
    (« ≈ 25 CAD », le prix d'origine au survol), sinon tel que le pilote l'a fixé."""
    own = f"{_money(amount)} {currency or ''}".strip()
    local = fx.local_text(amount, currency or "", _visitor_currency())
    if not local:
        return Markup("{}{}").format(own, per)
    return Markup('<span class="px-local" title="{0}{2}">≈ {1}{2}</span>').format(own, local, per)


@app.template_global()
def price_local(amount, currency, per: str = "") -> Markup:
    """Sous le prix du pilote, sa valeur dans la monnaie du visiteur ; rien si c'est la même."""
    local = fx.local_text(amount, currency or "", _visitor_currency())
    if not local:
        return Markup("")
    lang = getattr(g, "lang", i18n.DEFAULT)
    return Markup('<span class="px-near" title="{}">≈ {}{}</span>').format(
        i18n.t("px.note", lang, currency=currency), local, per)


@app.template_filter("mission_budget")
def _mission_budget(mission) -> str:
    """Un seul montant pour un forfait, une fourchette si les bornes diffèrent."""
    low, high = mission.get("budget_min"), mission.get("budget_max")
    if low and high and low != high:
        return f"{_money(low)}–{_money(high)}"
    return _money(low or high) if low or high else ""


@app.url_value_preprocessor
def _pull_lang(endpoint, values):
    # Retire <lang> des arguments de vue : les fonctions gardent leur signature.
    # Toujours (re)pose : sous un app_context deja pousse (tests), `g` survit
    # d'une requete a l'autre et la langue de l'URL precedente collerait.
    g.url_lang = None
    if values and "lang" in values and endpoint in LANG_ENDPOINTS:
        g.url_lang = values.pop("lang")


@app.url_defaults
def _push_lang(endpoint, values):
    # url_for('pilot_detail', user_id=5) -> /en/pilotes/5 quand la page est en
    # anglais : la regle prefixee a plus d'arguments, Werkzeug la prefere des
    # que `lang` est fourni ; sans `lang`, il retombe sur la regle nue (fr).
    if endpoint in LANG_ENDPOINTS and "lang" not in values:
        lang = getattr(g, "lang", i18n.DEFAULT)
        if lang != i18n.DEFAULT and lang in endpoint_langs(endpoint):
            values["lang"] = lang
    elif values.get("lang") == i18n.DEFAULT:
        values.pop("lang")


@app.url_defaults
def _static_cache_bust(endpoint, values):
    if endpoint != "static" or not values.get("filename"):
        return
    filename = values["filename"]
    version = _static_ver_cache.get(filename)
    if version is None:
        try:
            version = int(os.path.getmtime(os.path.join(app.static_folder, filename)))
        except OSError:
            version = 0
        _static_ver_cache[filename] = version
    if version:
        values["v"] = version


@app.after_request
def _security_headers(resp):
    return security.apply_security_headers(resp)


@app.after_request
def _refresh_session_cookie(resp):
    # Renouvellement glissant (voir auth.load_user_from_request) : re-pose le
    # cookie avec un max_age complet, sinon le navigateur l'expire 30 jours
    # apres le login initial meme pour un utilisateur actif tous les jours.
    token = getattr(g, "refreshed_session_token", None)
    if token:
        resp.set_cookie(
            SESSION_COOKIE_NAME, token, httponly=True, samesite="Lax",
            secure=app.config.get("SESSION_COOKIE_SECURE", False),
            max_age=auth.session_cookie_max_age(getattr(g, "refreshed_session_persistent", True)),
        )
    return resp


@app.after_request
def _remember_url_lang(resp):
    # Un visiteur arrive sur /ur/pilotes/5 : les pages privees (sans prefixe)
    # doivent suivre. On aligne le cookie sur la langue de l'URL.
    url_lang = getattr(g, "url_lang", None)
    if url_lang and request.cookies.get(i18n.COOKIE) != url_lang:
        resp.set_cookie(i18n.COOKIE, url_lang, max_age=i18n.COOKIE_MAX_AGE,
                        httponly=False, samesite="Lax")
    return resp


def _is_bot() -> bool:
    """Robots comptes a part pour ne pas gonfler la frequentation « humaine » :
    agents avoues (GPTBot, Semrush...) ET collecteurs deguises en Chrome, que
    seuls les en-tetes trahissent (voir bots.py). Aucun en-tete n'est garde."""
    why = bots.reason(request.headers)
    if why in ("referer-origin", "referer-redirect"):
        # Etude du collecteur du 13 septembre 2026 : on note ce qu'il envoie
        # (sans adresse ni cookie) pour affiner les regles ; a retirer ensuite.
        app.logger.info("robot deguise (%s) %s : %s", why, request.path, bots.describe(request.headers))
    return why is not None


# Application mobile (mobile/, Flutter) : WebView avec sa propre barre
# d'onglets native. Elle se presente avec cet agent ; on ne lui sert alors ni
# la barre d'onglets web ni le pied de page, sinon la navigation est en double.
APP_UA_MARK = "aubepilotmobile"


def _in_app() -> bool:
    return APP_UA_MARK in (request.user_agent.string or "").lower()


@app.after_request
def _count_visit(resp):
    # Pages servies, SANS AUCUN COOKIE : robot, ou « non confirmee » tant que la
    # page n'a pas renvoye son jeton (visit_beacon). Rien n'est depose chez le
    # visiteur, rien ne l'identifie.
    try:
        if not (request.method == "GET" and resp.status_code == 200
                and "text/html" in resp.headers.get("Content-Type", "")):
            return resp
        bot = _is_bot()
        # Provenance : pays resolu a la volee, jamais l'IP (voir geoip.py) ;
        # page vue et domaine d'origine (jamais le chemin du referent).
        if request.endpoint in LANG_ENDPOINTS:
            country = geoip.country_code(security.client_ip())
            services.bump_country_visit(country, is_bot=bot)
            services.bump_page_visit(request.path, is_bot=bot)
            # Vues de fiche : comptees par /pilotes/<id>/vue, que la page
            # appelle elle-meme apres 2 s d'affichage (static/js/view-beacon.js).
            # Un collecteur qui imite Chrome sans executer la page n'y arrive pas.
    except Exception:
        pass
    return resp


_VISIT_SALT = "page-visit-v1"
_VISIT_MIN_SECONDS = 1


def _visit_token():
    """Jeton signe glisse dans chaque page publique : son chemin et le domaine
    d'arrivee. La page le renvoie une fois affichee. None hors comptage."""
    if request.method != "GET" or request.endpoint not in LANG_ENDPOINTS or _is_bot():
        return None
    from itsdangerous import URLSafeTimedSerializer
    return URLSafeTimedSerializer(config.SECRET_KEY, salt=_VISIT_SALT).dumps(
        {"p": request.path[:120], "r": services.referrer_host(request.referrer, request.host)})


@app.route("/visite", methods=["POST"])
@security.rate_limit(per_minute=60, per_hour=600)
def visit_beacon():
    """La page a ete affichee (static/js/visit-beacon.js) : elle compte comme
    vue par un visiteur. Ni cookie, ni adresse, ni identifiant conserve."""
    from itsdangerous import BadSignature, URLSafeTimedSerializer
    try:
        data, ts = URLSafeTimedSerializer(config.SECRET_KEY, salt=_VISIT_SALT).loads(
            request.form.get("t") or "", max_age=6 * 3600, return_timestamp=True)
    except BadSignature:                                  # expire compris
        return ("", 204)
    if bots.signal_reason(request.headers) or \
            (datetime.now(timezone.utc) - ts).total_seconds() < _VISIT_MIN_SECONDS:
        return ("", 204)
    if services.confirm_visit(ts.strftime("%Y-%m-%d"), data["p"],
                              geoip.country_code(security.client_ip()), data.get("r")) \
            and i18n.split_prefix(data["p"])[1] == "/":
        services.bump_visits()                            # compteur public : l'accueil
    return ("", 204)


def _visits_display() -> int:
    """Total affiche = base (config) + cumul reel. Jamais bloquant."""
    try:
        return config.SITE_VISIT_BASE + services.get_visits()
    except Exception:
        return config.SITE_VISIT_BASE


def _country_options(names) -> list:
    """[(valeur en base, libelle affiche)] tries dans la langue de la page :
    un Americain voit « United States » a sa place, pas « États-Unis »."""
    import unicodedata
    lang = getattr(g, "lang", i18n.DEFAULT)

    def key(label):
        return unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode().casefold()

    out = [(c, i18n.country_name(c, lang)) for c in names]
    return sorted(out, key=lambda x: key(x[1]))


@app.context_processor
def _inject_globals():
    return {
        "current_user": getattr(g, "user", None),
        "in_app": bool(getattr(g, "in_app", False)),
        "unread_messages": (services.unread_count(g.user["id"]) if getattr(g, "user", None) else 0),
        "feed_unread": (feed.unread_count(g.user["id"]) if getattr(g, "user", None) else 0),
        "site_visits": _visits_display(),
        "visit_token": _visit_token,
        "mission_types": MISSION_TYPES,
        "drone_categories": [(c, _drone_label(c)) for c, _ in DRONE_CATEGORIES],
        "drone_capabilities": DRONE_CAPABILITIES,
        "drone_capability_groups": _group_titles(
            DRONE_CAPABILITY_GROUPS, config.DRONE_CAPABILITY_GROUP_KEYS, "cap.group"),
        "cap_label": _cap_label,
        "drone_brands": DRONE_BRANDS,
        "drone_models_by_brand": DRONE_MODELS_BY_BRAND,
        "licence_authorities": LICENCE_AUTHORITIES,
        "licence_authority_groups": _group_titles(
            LICENCE_AUTHORITY_GROUPS, config.LICENCE_AUTHORITY_GROUP_KEYS, "autho.group"),
        "licence_titles_by_authority": LICENCE_TITLES_BY_AUTHORITY,
        "deliverable_groups": _group_titles(
            config.DELIVERABLE_GROUPS, config.DELIVERABLE_GROUP_KEYS, "delgroup"),
        "deliverable_label": lambda c: i18n.t(f"deliverable.{c}", getattr(g, "lang", i18n.DEFAULT)),
        "pilot_link_kinds": [(k, _link_label(k)) for k, _ in config.PILOT_LINK_KINDS],
        "featured_countries": FEATURED_COUNTRIES,
        "countries": COUNTRIES,
        "currencies": CURRENCIES,
        "min_quote_label": services.min_quote_label,
        "default_currency": DEFAULT_CURRENCY,
        "now": lambda: datetime.now(timezone.utc),
        # i18n
        "t": lambda key, **kwargs: i18n.t(key, lang=getattr(g, "lang", i18n.DEFAULT), **kwargs),
        "lang": getattr(g, "lang", i18n.DEFAULT),
        "supported_langs": i18n.SUPPORTED,
        "lang_name": i18n.lang_name,
        "lang_flag": i18n.lang_flag,
        "lang_dir": i18n.lang_dir,
        "lang_prefix": i18n.url_prefix(getattr(g, "lang", i18n.DEFAULT)),
        # Palette du compte connecte (le navigateur garde aussi la sienne)
        "accent": ((getattr(g, "user", None) or {}).get("accent") or ""),
        "accents": i18n.ACCENTS,
        "slugify": seo.slugify,
        "country_name": lambda name: i18n.country_name(name, getattr(g, "lang", i18n.DEFAULT)),
        "country_flag": geoip.flag_for_name,
        "country_options": _country_options,
        "auth_chip": lambda code: "FAA Part 107" if code == "FAA" else code.replace("_", " "),
        "og_locale": i18n.og_locale,
        # Stripe
        "stripe_mode": payments.banner_mode(),
        "stripe_pubkey": STRIPE_PUBLISHABLE_KEY,
        # Versements auto Connect actifs ? Sinon : « paiement en direct » (UI masquee)
        "stripe_connect_enabled": config.STRIPE_CONNECT_ENABLED and payments.is_available(),
        "payments_paused": config.PAYMENTS_PAUSED,
        "animations_enabled": config.ANIMATIONS_ENABLED,
        # URLs cross-service ecosysteme
        "aubecrew_url": AUBECREW_URL,
        "hangar_enabled": config.HANGAR_ENABLED,
        "aubemail_url": AUBEMAIL_URL,
        # AubeCaptcha : widget affiche seulement si une sitekey est configuree
        "aubecaptcha_sitekey": config.AUBECAPTCHA_SITEKEY,
        "aubecaptcha_url": config.AUBECAPTCHA_URL,
        # Nonce CSP pour les <script> inline
        "csp_nonce": getattr(g, "csp_nonce", ""),
        # Contact public + reseaux (pied de page, page contact, accueil)
        "contact_email": CONTACT_EMAIL,
        "contact_reply_hours": CONTACT_REPLY_HOURS,
        "social_links": SOCIAL_LINKS,
        "company_name": config.COMPANY_NAME,
        "company_address": config.COMPANY_ADDRESS,
        # Section partenaires : invisible tant qu'aucun partenaire n'est actif.
        "partners_visible": services.partners_visible(),
        "search_radius_choices": SEARCH_RADIUS_CHOICES,
        # Economie plateforme : surface unique (jamais "20 %"/"80 %" en dur en vue)
        "platform_fee_pct": int(PLATFORM_FEE_PCT),
        "pilot_share_pct": int(PILOT_SHARE_PCT),
        "platform_fee_tiers": _fee_tiers_display(),
        "booking_fee_pct": services.booking_fee_pct,   # taux reel d'un booking
        "cancellation_grace_hours": CANCELLATION_GRACE_HOURS,
        "cancellation_pilot_fee_pct": int(CANCELLATION_PILOT_FEE_PCT),
        "cancellation_pilot_fee_cap": int(CANCELLATION_PILOT_FEE_CAP),
        "late_cancellation_hours": LATE_CANCELLATION_HOURS,
        "late_cancellation_fee_pct": int(LATE_CANCELLATION_FEE_PCT),
        # Blocage : le gabarit sait si l'utilisateur courant a bloque untel
        "has_blocked": (lambda uid: bool(g.user) and services.has_blocked(g.user["id"], uid)),
        # CSRF
        "csrf_token": security.csrf_token,
        "csrf_input": security.csrf_input,
        # Cache-busting des assets statiques (?v=<mtime>)
        "static_v": _static_v,
        # SEO : base canonique + JSON-LD globaux (Organization + WebSite)
        "canonical_base": seo.CANONICAL_BASE,
        "google_site_verification": GOOGLE_SITE_VERIFICATION,
        "baidu_site_verification": BAIDU_SITE_VERIFICATION,
        "seo_global": seo.global_ld(getattr(g, "lang", i18n.DEFAULT)),
        "seo": {},   # defaut ; surcharge par page via render_template(seo=...)
        # Titre/description par defaut dans la langue de la page (pages sans seo=)
        "seo_default": seo.home(getattr(g, "lang", i18n.DEFAULT)),
        # hreflang : {code: URL absolue} pour les pages publiques, sinon {}
        "seo_alternates": _seo_alternates(),
        "lang_suggestion": _lang_suggestion(),
        "map_l10n": _map_l10n(),
        "meteo_enabled": config.METEO_ENABLED,
    }


def _seo_alternates() -> dict:
    """Versions linguistiques de la page courante (balises hreflang).
    Vide pour les pages privees (une seule URL) et hors requete HTTP : les
    courriels sont rendus dans un fil de fond avec un simple app_context."""
    if not has_request_context() or request.endpoint not in LANG_ENDPOINTS:
        return {}
    _cur, bare = i18n.split_prefix(request.path)
    return {code: seo.lang_url(bare, code) for code in endpoint_langs(request.endpoint)}


def _lang_suggestion():
    """Bandeau « ce site existe aussi en … » : langue du navigateur, quand le
    visiteur n'a rien choisi et qu'une page publique est servie en francais."""
    code = getattr(g, "lang_suggest", None)
    if not code or not has_request_context():
        return None
    path = request.full_path.rstrip("?")
    return {
        "code": code,
        "text": i18n.t("nav.suggest_lang", code),
        "open": i18n.t("nav.suggest_open", code),
        "close": i18n.t("nav.suggest_close", code),
        "href": i18n.localized_path(path, code),
        "dismiss": url_for("set_lang", code=i18n.DEFAULT, next=path),
    }


def _map_l10n() -> dict:
    """Libelles de la carte pour le JS (fenetres, calques, types de profil)."""
    lang = getattr(g, "lang", i18n.DEFAULT)
    t = lambda k, **kw: i18n.t(k, lang, **kw)
    return {
        "viewProfile": t("map.view_profile"), "viewMission": t("map.view_mission"),
        "missions": t("nav.missions"), "quote": t("tpl.sur_devis"),
        "members": t("map.members"), "radius": t("map.radius"),
        "points": t("map.points", n="{n}"), "sat": t("map.satellite"), "plan": t("map.plan"),
        "toSat": t("map.to_satellite"), "toPlan": t("map.to_plan"), "mission": t("map.mission"),
        # Selecteur de fond de carte (gris, noir, bleu nuit, couleurs, clair).
        "styleLabel": t("map.style_label"),
        "styles": {k: t(f"map.style_{k}") for k in ("gris", "noir", "nuit", "couleurs", "clair")},
        "reviews": t("common.reviews", n="{n}"), "new": t("common.new_pilot"),
        "verified": t("common.verified"), "urgent": t("common.urgent"),
        "kinds": {k: t(f"kind.{k}.short") for k in ("pro", "recreational", "school", "company", "shop")},
        "adsb": {
            "button": t("adsb.button"), "on": t("adsb.on"), "off": t("adsb.off"),
            "summary": t("adsb.summary", n="{n}", low="{low}"), "unavailable": t("adsb.unavailable"),
            "zoomIn": t("adsb.zoom_in"),
            "notice": t("adsb.notice"), "credit": t("adsb.credit"),
            "alt": t("adsb.alt"), "speed": t("adsb.speed"), "track": t("adsb.track"),
            "climb": t("adsb.climb"), "descent": t("adsb.descent"), "ground": t("adsb.ground"),
            "low": t("adsb.low"), "emergency": t("adsb.emergency"), "squawk": t("adsb.squawk"),
            "cat": {k: t(f"adsb.cat.{k}") for k in ("light", "small", "large", "heavy", "highperf",
                                                     "rotorcraft", "glider", "balloon", "ultralight",
                                                     "uav", "space", "vehicle", "unknown")},
        },
        "about": t("map.about"), "close": t("map.close"),
        "meteo": {
            "button": t("meteo.button"), "on": t("meteo.on"), "off": t("meteo.off"),
            "here": t("meteo.here"), "wind": t("meteo.wind", v="{v}"), "gusts": t("meteo.gusts", v="{v}"),
            "flight": t("meteo.flight"), "radar": t("meteo.radar"),
            "radarTime": t("meteo.radar_time", t="{t}"), "radarEmpty": t("meteo.radar_empty"),
            "radarError": t("meteo.radar_error"), "precip": t("meteo.precip", v="{v}"),
            "legend": t("meteo.legend"),
            "unavailable": t("meteo.unavailable"), "disclaimer": t("meteo.disclaimer"),
            "credit": t("meteo.credit"),
            "levels": {k: t(f"meteo.{k}") for k in ("favorable", "caution", "nogo")},
            "reasons": {k: t(f"meteo.r.{k}") for k in ("wind", "rain", "snow", "storm", "visibility", "cold")},
            "cond": {k: t(f"meteo.cond.{k}") for k in ("clear", "partly", "cloudy", "fog", "drizzle", "rain", "snow", "storm", "unknown")},
        },
    }


def _fee_tiers_display() -> list:
    """Paliers de commission lisibles : [{'from': 1, 'to': 3, 'pct': 20}, ...]
    ('to' = None pour le dernier palier)."""
    out = []
    for i, (threshold, pct) in enumerate(PLATFORM_FEE_TIERS):
        nxt = PLATFORM_FEE_TIERS[i + 1][0] if i + 1 < len(PLATFORM_FEE_TIERS) else None
        out.append({"from": threshold + 1, "to": nxt, "pct": int(pct)})
    return out


def _static_v(filename: str) -> str:
    """URL d'un asset statique. Le suffixe ?v=<mtime> est ajoute automatiquement
    par @app.url_defaults (_static_cache_bust) : on delegue donc a url_for."""
    return url_for("static", filename=filename)


def _label(pairs, code, fallback=""):
    for k, v in pairs:
        if k == code:
            return v
    return fallback or code


def _cap_label(code: str, lang=None) -> str:
    """Libelle d'un equipement de drone, traduit (cle cap.<code>). Sans cle
    (LiDAR, RTK / PPK : des sigles), le libelle de config.py tel quel."""
    key = f"cap.{code}"
    if code in DRONE_CAPABILITY_LABELS and i18n._T.get(key):
        return i18n.t(key, lang or getattr(g, "lang", i18n.DEFAULT))
    return DRONE_CAPABILITY_LABELS.get(code, code)


_AUTHORITY_LABELS = dict(LICENCE_AUTHORITIES)


def _auth_label(code: str, lang=None) -> str:
    """Libelle d'une autorite de brevet, traduit (cle autho.<code>, le code en
    minuscules et tirets bas : « Transport Canada » -> autho.transport_canada).
    Code inconnu (autorite saisie librement) : rendu tel quel."""
    key = "autho." + (code or "").lower().replace(" ", "_")
    if code in _AUTHORITY_LABELS and i18n._T.get(key):
        return i18n.t(key, lang or getattr(g, "lang", i18n.DEFAULT))
    return _AUTHORITY_LABELS.get(code, code)


_DRONE_CATEGORY_LABELS = dict(DRONE_CATEGORIES)
_LINK_KIND_LABELS = dict(config.PILOT_LINK_KINDS)


def _drone_visuel(d):
    slug = drone_photos.photo_modele(d)
    if slug and slug in drone_photos.PHOTOS:
        return dict(drone_photos.PHOTOS[slug], photo=True,
                    src=_static_v("img/drones/modeles/" + slug + ".webp"))
    return {"photo": False, "src": _static_v("img/drones/" + services.drone_illustration(d) + ".webp")}


def _drone_label(code: str, lang=None) -> str:
    """Libelle d'une categorie de drone, traduit (cle dronecat.<code>). Les
    gabarits coupent au premier « ( » pour retirer les exemples de modeles."""
    key = f"dronecat.{code}"
    if code in _DRONE_CATEGORY_LABELS and i18n._T.get(key):
        return i18n.t(key, lang or getattr(g, "lang", i18n.DEFAULT))
    return _DRONE_CATEGORY_LABELS.get(code, code)


def _link_label(kind: str, lang=None) -> str:
    """Libelle d'un type de lien professionnel, traduit (cle linkkind.<code> :
    site web, avis Google, autre). Un nom de reseau (LinkedIn, YouTube…) n'a
    pas de cle : rendu tel quel."""
    key = f"linkkind.{kind}"
    if kind in _LINK_KIND_LABELS and i18n._T.get(key):
        return i18n.t(key, lang or getattr(g, "lang", i18n.DEFAULT))
    return _LINK_KIND_LABELS.get(kind, kind)


def _group_titles(groups, keys: dict, prefix: str) -> list:
    """[(titre, codes)] avec le titre du groupe dans la langue de la page
    (cle <prefix>.<code>) : les gabarits affichent le titre tel quel."""
    lang = getattr(g, "lang", i18n.DEFAULT)
    out = []
    for name, codes in groups:
        key = f"{prefix}.{keys.get(name, '')}"
        out.append((i18n.t(key, lang) if i18n._T.get(key) else name, codes))
    return out


def _mission_label(code: str) -> str:
    """Libelle d'un type de mission, traduit via i18n si dispo (cle mission.<code>)."""
    lang = getattr(g, "lang", i18n.DEFAULT)
    key = f"mission.{code}"
    if i18n._T.get(key):
        return i18n.t(key, lang=lang)
    return _label(MISSION_TYPES, code, code)


def _mission_group_label(name: str) -> str:
    """Libelle d'un groupe de specialites, traduit via i18n (cle mission_group.<nom>)."""
    lang = getattr(g, "lang", i18n.DEFAULT)
    key = f"mission_group.{name}"
    if i18n._T.get(key):
        return i18n.t(key, lang=lang)
    return name


def _pilot_payout_context() -> dict:
    """Contexte du bandeau « Activez vos paiements » pour le pilote connecte.
    Non-pilote / anonyme -> pas de bandeau (valeurs True). `pilot_pay_state`
    : voir services.pilot_payment_state ; tant qu'il vaut "none" ou
    "pending", le pilote ne peut pas envoyer de devis."""
    u = getattr(g, "user", None)
    if not u or u.get("role") not in ("pilot", "both"):
        return {"pilot_payouts_ok": True, "pilot_country_payable": True, "pilot_pay_state": "na"}
    state = services.pilot_payment_state(services.get_pilot_profile(u["id"]))
    payable = payments.country_is_payable(u.get("country") or "")
    return {
        # Pays non desservi : bandeau d'explication (base.html) quand Connect est ouvert
        "pilot_payouts_ok": state == "ok" or (state == "na" and payable),
        "pilot_country_payable": payable,
        "pilot_pay_state": state,
    }


@app.context_processor
def _inject_helpers():
    from i18n import status_label
    return {
        "site_version": content.VERSION,
        "mission_label": _mission_label,
        "tiers_of": forfaits.tiers,
        "profile_kinds": PROFILE_KINDS,
        "kind_label": lambda c, short=False: i18n.t(
            f"kind.{c if c in PROFILE_KIND_CODES else 'pro'}" + (".short" if short else ""),
            lang=getattr(g, "lang", i18n.DEFAULT)),
        # Nom public d'une fiche : ecole en clair, personne masquee
        "public_name": services.public_name,
        # Miniature WebP d'une image de /media (voir thumbs.py) : thumb(p.avatar_path, 160)
        "thumb": thumbs.url,
        # Image en grand (zoom) : original de /media, ou le SVG tout fait (presets.py).
        "media_full": lambda rel: (thumbs.url(rel, 0) if presets.is_preset(rel)
                                   else "/media/" + (rel or "")[8:]),
        "default_cover": presets.default_cover,
        "feed_reactions": feed.REACTIONS,
        "videos_open": PUBLIC_VIDEOS_ENABLED,   # ajout de videos au portfolio et au fil
        "video_max_seconds": videos.MAX_SECONDS,   # duree max d'une video publique (videos.compact)
        "activity_bucket": services.activity_bucket,
        "drone_label": _drone_label,
        # Image d'un appareil sans photo du pilote : vraie photo libre du modèle
        # (drone_photos.py, avec auteur et licence), sinon illustration 3D de sa famille.
        "drone_visuel": _drone_visuel,
        "auth_label": _auth_label,
        "mission_groups": __import__("config").MISSION_TYPE_GROUPS,
        "mission_group_label": _mission_group_label,
        # Ponctuation collee a un texte traduit (voir i18n.colon / i18n.question)
        "colon": i18n.colon(getattr(g, "lang", i18n.DEFAULT)),
        "question": lambda text: i18n.question(text, getattr(g, "lang", i18n.DEFAULT)),
        # Dans la langue de la page : sans elle, « ouverte », « en attente »,
        # « refusée » s'affichaient en français partout (constat du 2026-12-11).
        "status_label": lambda code: status_label(code, getattr(g, "lang", i18n.DEFAULT)),
        # Anti-bypass : nom anonymise dans toutes les listes / cartes
        # (la fiche detail decide cas par cas via has_funded_relation).
        "mask_name": services.mask_full_name,
        # Taxes (taxes.py) : lignes stockees en JSON sur le devis et la
        # reservation, noms traduits (TPS / GST...), totaux client et pilote.
        "tax_lines": taxes.loads,
        "tax_label": _tax_label,
        "is_canada": taxes.is_canada,
        "vat_country": taxes.vat_country,
        "vat_rates": taxes.VAT_RATES,
        "tax_rates": lambda lines: taxes.rates_label(
            lines, _tax_label, comma=getattr(g, "lang", i18n.DEFAULT) == "fr"),
        "booking_total": services.booking_total,
        "pilot_net": services.pilot_net,
        "platform_tax_ids": {"name": config.PLATFORM_LEGAL_NAME,
                             "gst": config.PLATFORM_GST_NUMBER,
                             "qst": config.PLATFORM_QST_NUMBER,
                             "pst": {k: v for k, v in config.PLATFORM_PST_NUMBERS.items() if v}},
        **_pilot_payout_context(),
    }


def _tax_label(code: str) -> str:
    """Nom affiche d'une taxe : GST -> « TPS » en francais, « GST » ailleurs."""
    return i18n.t(f"tax.{code}", lang=getattr(g, "lang", i18n.DEFAULT))


def _pct(rate) -> str:
    """Taux a la francaise : 9.975 -> « 9,975 », 5.0 -> « 5 »."""
    return f"{float(rate):g}".replace(".", ",")


# ---------------------------------------------------------------------------
# Helpers requete
# ---------------------------------------------------------------------------

def _to_float(v, default=None):
    try:
        return float(v) if v not in (None, "") else default
    except (TypeError, ValueError):
        return default


def _to_int(v, default=None):
    try:
        return int(v) if v not in (None, "") else default
    except (TypeError, ValueError):
        return default


def _to_bool(v):
    return str(v).lower() in {"1", "true", "on", "yes", "oui"}


def _profile_kind(value) -> str:
    """Type de profil valide ('' = tous)."""
    v = (value or "").strip()
    return v if v in PROFILE_KIND_CODES else ""


def _resolve_near(country: str = "") -> dict:
    """Lit les parametres geo d'une recherche : `lat`/`lng` explicites
    (geoloc navigateur, pastille zone) ou `near` = code postal / adresse /
    ville a geocoder (cf. geocode.py). Retourne un dict :
      lat, lng        -> centre (ou None)
      near            -> saisie brute (re-affichee dans le champ)
      near_label      -> libelle resolu (« 75011 Paris, France »)
      near_error      -> True si la saisie n'a pas pu etre localisee
      radius_km       -> rayon choisi (borne)
      near_only       -> True = exclure hors rayon (sinon tri seulement)
    """
    near = (request.args.get("near") or "").strip()[:geocode.MAX_QUERY_LEN]
    lat = _to_float(request.args.get("lat"))
    lng = _to_float(request.args.get("lng"))
    if lat is None or lng is None or not (-90 <= lat <= 90 and -180 <= lng <= 180):
        lat = lng = None
    radius_km = _to_int(request.args.get("radius_km"), DEFAULT_SEARCH_RADIUS_KM)
    radius_km = max(1, min(radius_km or DEFAULT_SEARCH_RADIUS_KM, SEARCH_RADIUS_CHOICES[-1]))
    out = {"near": near, "near_label": "", "near_error": False,
           "radius_km": radius_km,
           "near_only": _to_bool(request.args.get("near_only", "0"))}
    coords = re.fullmatch(r"(-?\d{1,2}(?:\.\d+)?),\s*(-?\d{1,3}(?:\.\d+)?)", near)
    if lat is None and coords and abs(float(coords[1])) <= 90 and abs(float(coords[2])) <= 180:
        lat, lng = float(coords[1]), float(coords[2])
    if lat is not None:
        out["near_label"] = f"{lat:.5f}, {lng:.5f}"
        out["near"] = out["near_label"]
    elif near:
        geo = geocode.lookup(near, country or "", getattr(g, "lang", i18n.DEFAULT))
        if geo:
            lat, lng = geo["lat"], geo["lng"]
            out["near_label"] = geo["label"]
        else:
            out["near_error"] = True
    out["lat"], out["lng"] = lat, lng
    return out


def _map_center(geo: dict) -> dict:
    """Centre a passer a la carte (_map.html) quand une zone est resolue."""
    if geo.get("lat") is None or geo.get("lng") is None:
        return {}
    return {"lat": geo["lat"], "lng": geo["lng"],
            "label": geo.get("near_label") or "", "radius_km": geo["radius_km"]}


# ---------------------------------------------------------------------------
# Selecteur de langue
# ---------------------------------------------------------------------------

@app.route("/lang/<code>")
def set_lang(code):
    if code not in i18n.SUPPORTED:
        abort(404)
    next_url = security.safe_next(
        request.args.get("next") or request.referrer,
        fallback=url_for("index", lang=code),
    )
    resp = make_response(redirect(_localized_next(next_url, code)))
    resp.set_cookie(
        i18n.COOKIE, code,
        max_age=i18n.COOKIE_MAX_AGE,
        httponly=False, samesite="Lax",
    )
    return resp


def _localized_next(next_url: str, code: str) -> str:
    """/pilotes/5 -> /ur/pilotes/5 si la page existe par langue ; les autres
    chemins (espace prive, API) restent tels quels, le cookie fait le reste."""
    parsed = urlsplit(next_url)
    _cur, bare = i18n.split_prefix(parsed.path or "/")
    try:
        endpoint, _args = app.url_map.bind(request.host).match(bare, method="GET")
    except Exception:
        return next_url
    if endpoint not in LANG_ENDPOINTS:
        return next_url
    # La page n'existe pas dans cette langue (ex. FAQ en ourdou) : on y va
    # sous son URL francaise, le cookie porte la langue du reste du site.
    target = code if code in endpoint_langs(endpoint) else i18n.DEFAULT
    return urlunsplit((parsed.scheme, parsed.netloc,
                       i18n.localized_path(bare, target), parsed.query, ""))


# ---------------------------------------------------------------------------
# Pages publiques
# ---------------------------------------------------------------------------

def _network_summary(lang: str, top: int = 14) -> dict:
    """Bandeau « Reseau mondial » de l'accueil : totaux + pays les plus
    fournis (drapeau, nom, lien). Comptes seulement, aucune personne."""
    rows = services.covered_countries()
    rows.sort(key=lambda r: -r["n"])
    return {
        **services.network_totals(rows),
        "top": [{"flag": geoip.flag(r["iso"]) if r["iso"] else "🌐",
                 "label": i18n.country_name(r["name"], lang), "n": r["n"],
                 "url": url_for("pilots_by_country", slug=r["slug"])} for r in rows[:top]],
    }


@app.route("/")
def index():
    return render_template(
        "index.html",
        home_opportunities=services.localize_opportunities(services.list_opportunities(limit=4), getattr(g, "lang", i18n.DEFAULT)),
        stats=services.public_stats(),
        featured_pilots=services.featured_pilots(12),
        kind_counts=services.count_pilots_by_kind(),
        home_partners=services.list_partners(),
        latest_missions=autotranslate.localize_missions(services.latest_missions(8),
                                                        getattr(g, "lang", i18n.DEFAULT)),
        latest_reviews=services.latest_reviews(3),
        home_gallery=autotranslate.localize_titles(services.public_portfolio(kind="image", limit=6),
                                                   getattr(g, "lang", i18n.DEFAULT)),
        country_breakdown=services.country_breakdown(12),
        network=_network_summary(getattr(g, "lang", i18n.DEFAULT)),
        faq_entries=content.faq(getattr(g, "lang", i18n.DEFAULT), featured_only=True),
        seo=seo.home(getattr(g, "lang", i18n.DEFAULT)),
    )


# Relais de la carte (2026-12-11). En production, nginx sert /tuiles/ et
# /satellite/ lui-meme (proxy avec cache vers OpenFreeMap et Esri) : le
# navigateur ne contacte que notre domaine, ce qui garde la carte visible la
# ou ces services sont bloques (Chine). Ces routes ne servent qu'en local ou
# si le bloc nginx manque : simple redirection vers la source.
_RELAIS_CARTE = {
    "tuiles": "https://tiles.openfreemap.org/",
    "satellite": "https://server.arcgisonline.com/",
    # Relief 3D du mode « Terre » (2026-12-12) : altitudes libres AWS Terrain Tiles.
    "relief": "https://s3.amazonaws.com/elevation-tiles-prod/",
}


@app.route("/tuiles/<path:chemin>")
@app.route("/satellite/<path:chemin>")
@app.route("/relief/<path:chemin>")
def relais_carte(chemin):
    racine = request.path.split("/", 2)[1]
    if ".." in chemin or chemin.startswith("/"):
        abort(404)
    return redirect(_RELAIS_CARTE[racine] + chemin, code=302)


@app.route("/robots.txt")
def robots_txt():
    lines = ["User-agent: *", "Allow: /$", "Allow: /"]
    lines += [f"Disallow: {d}" for d in seo.ROBOTS_DISALLOW]
    lines.append("")
    lines.append(f"Sitemap: {seo.CANONICAL_BASE}/sitemap.xml")
    resp = make_response("\n".join(lines) + "\n")
    resp.headers["Content-Type"] = "text/plain; charset=utf-8"
    return resp


@app.route("/.well-known/assetlinks.json")
def assetlinks_json():
    """App Links Android : declare que l'app mobile (package + certificat)
    est autorisee a ouvrir les liens du site directement."""
    return jsonify([{
        "relation": ["delegate_permission/common.handle_all_urls"],
        "target": {
            "namespace": "android_app",
            "package_name": ANDROID_PACKAGE,
            "sha256_cert_fingerprints": ANDROID_CERT_SHA256,
        },
    }])


@app.route("/.well-known/apple-app-site-association")
def apple_app_site_association():
    """Liens universels iOS : declare que l'app iPhone (equipe + bundle id)
    ouvre les liens du site. Servi en JSON, sans redirection : iOS le
    telecharge via le CDN d'Apple a l'installation de l'app. Les fichiers
    statiques et les medias restent dans le navigateur."""
    excluded = ["/static/*", "/media/*", "/sw.js", "/.well-known/*"]
    resp = jsonify({
        "applinks": {
            "details": [{
                "appIDs": IOS_APP_IDS,
                "components": [{"/": p, "exclude": True} for p in excluded]
                + [{"/": "*"}],
            }],
        },
    })
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@app.route("/sw.js")
def service_worker():
    """Service worker servi a la racine (scope '/') plutot que /static/."""
    resp = send_from_directory(app.static_folder or "static", "sw.js")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.route("/favicon.ico")
def favicon():
    """Favicon a la racine : demande par defaut des navigateurs et des outils
    qui ignorent les balises <link> (lecteurs RSS, messageries, moteurs)."""
    resp = send_from_directory(os.path.join(app.static_folder or "static", "brand"), "favicon.ico")
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@app.route("/offline")
def offline():
    """Page de secours affichee par le service worker sans reseau."""
    return render_template("offline.html")


@app.route("/sitemap.xml")
def sitemap_xml():
    """Chaque page publique, dans chaque langue, avec ses alternates ; plus
    les fiches pilotes, les missions ouvertes et les pages d'atterrissage
    qui ont au moins un pilote (voir seo.render_sitemap)."""
    resp = make_response(seo.render_sitemap_index())
    resp.headers["Content-Type"] = "application/xml; charset=utf-8"
    return resp


@app.route("/sitemap-<code>.xml")
def sitemap_lang(code):
    if code not in i18n.SUPPORTED:
        abort(404)
    resp = make_response(seo.render_sitemap(_sitemap_entries(), code))
    resp.headers["Content-Type"] = "application/xml; charset=utf-8"
    return resp


def _sitemap_entries() -> list:
    """(chemin, lastmod, priorite, frequence, langues) pour chaque page publique.
    Une page n'est listee que dans les langues ou elle existe (voir
    LANG_ENDPOINTS) ; les pages d'atterrissage seulement avec des pilotes."""
    adapter = app.url_map.bind(seo.CANONICAL_BASE.split("://", 1)[1])

    def langs_of(path):
        try:
            endpoint, _ = adapter.match(path, method="GET")
        except Exception:
            return (i18n.DEFAULT,)
        return endpoint_langs(endpoint) or (i18n.DEFAULT,)

    entries = [(path, "", prio, freq, langs_of(path)) for path, prio, freq in seo.PUBLIC_ROUTES]
    if services.partners_visible():
        entries.append(("/partenaires", "", "0.5", "monthly", langs_of("/partenaires")))
    if services.public_portfolio_counts()["all"]:
        entries.append(("/realisations", "", "0.6", "weekly", langs_of("/realisations")))
    all_langs = tuple(i18n.SUPPORTED)
    for p in services.sitemap_pilots():
        entries.append((f"/pilotes/{p['id']}", str(p.get("lastmod") or "")[:10], "0.7", "weekly", all_langs))
    for a in albums.sitemap():
        entries.append((f"/pilotes/{a['pilot_user_id']}/albums/{a['id']}", str(a.get("lastmod") or "")[:10],
                        "0.5", "monthly", all_langs))
    for m in services.sitemap_missions():
        entries.append((f"/missions/{m['id']}", str(m.get("lastmod") or "")[:10], "0.6", "weekly", all_langs))
    for p in job_posts.sitemap_posts():
        entries.append((f"/emplois/{p['id']}", str(p.get("lastmod") or "")[:10], "0.6", "weekly", all_langs))
    for p in projects.sitemap():
        entries.append((f"/projets/{p['id']}", str(p.get("lastmod") or "")[:10], "0.6", "weekly", all_langs))
    for c in services.landing_countries():
        entries.append((f"/pilotes/pays/{c['slug']}", "", "0.6", "weekly", all_langs))
    for c in services.landing_cities():
        entries.append((f"/pilotes/pays/{c['country_slug']}/{quote(c['slug'])}", "", "0.6", "weekly", all_langs))
    for sp in services.landing_specialties():
        entries.append((f"/pilotes/specialite/{sp['code']}", "", "0.6", "weekly", all_langs))
    return entries


@app.route(f"/{seo.INDEXNOW_KEY}.txt")
def indexnow_key():
    # Preuve de propriete demandee par IndexNow : le fichier contient la cle.
    resp = make_response(seo.INDEXNOW_KEY)
    resp.headers["Content-Type"] = "text/plain; charset=utf-8"
    return resp


def _ping_index(paths):
    """Signale un changement de page aux moteurs (IndexNow). Jamais bloquant."""
    try:
        seo.indexnow_ping(paths)
    except Exception as exc:
        log.warning("IndexNow : %s", exc)


# ---------------------------------------------------------------------------
# Pages legales (Loi 25 Quebec — confidentialite, mentions, CGU, cookies)
# ---------------------------------------------------------------------------

@app.route("/confidentialite")
def page_privacy():
    return render_template("legal_privacy.html", seo=_legal_seo("footer.privacy"))


@app.route("/supprimer-mon-compte")
def page_account_delete():
    """Page publique de suppression de compte (exigee par Google Play : un
    lien accessible sans connexion qui explique comment supprimer son compte
    et ce qui est efface). Bilingue FR/EN, hors i18n comme les pages legales."""
    page = seo.simple_page(i18n.DEFAULT, title_key="tpl.supprimer_mon_compte")
    page["description"] = ("Comment supprimer votre compte AubePilot depuis l'application ou par courriel, "
                           "ce qui est effacé et ce qui est conservé. How to delete your AubePilot account.")
    return render_template("account_delete.html", seo=page)


@app.route("/mentions-legales")
def page_legal():
    return render_template("legal_notice.html", seo=_legal_seo("footer.legal"))


@app.route("/cgu")
def page_terms():
    return render_template(
        "legal_terms.html", seo=_legal_seo("footer.terms"),
        auto_release_days=config.AUTO_RELEASE_DAYS,
        campaign_fee_pct=int(config.CAMPAIGN_FEE_PCT),
        contribution_min=int(config.CONTRIBUTION_MIN),
        contribution_max=int(config.CONTRIBUTION_MAX),
    )


@app.route("/cgu/2.1")
def page_terms_v2_1():
    """Version 2.1 archivee (CGU art. 28 : les versions anterieures restent
    consultables). Les frais d'annulation de l'epoque sont figes ici : ils ne
    sont plus dans la configuration depuis la version 2.2."""
    return render_template(
        "legal_terms_v2_1.html", seo=_legal_seo("footer.terms"),
        auto_release_days=config.AUTO_RELEASE_DAYS,
        campaign_fee_pct=int(config.CAMPAIGN_FEE_PCT),
        contribution_min=int(config.CONTRIBUTION_MIN),
        contribution_max=int(config.CONTRIBUTION_MAX),
        cancellation_service_fee_pct=10, cancellation_service_fee_cap=150,
    )


# Pages legales : francais uniquement (une seule URL), description propre a
# chacune plutot que celle de l'accueil en double. Le titre vient du gabarit.
_LEGAL_DESC = {
    "footer.terms": "Conditions d'utilisation de la plateforme AubePilot : compte, missions, devis, paiement sous séquestre, annulation, responsabilités.",
    "footer.privacy": "Politique de confidentialité d'AubePilot (Loi 25, RGPD) : données collectées, usages, conservation, droits d'accès et de suppression.",
    "footer.legal": "Mentions légales d'AubePilot : éditeur, hébergement, contact, propriété intellectuelle.",
}


def _legal_seo(title_key):
    page = seo.simple_page(i18n.DEFAULT, title_key=title_key)
    page["description"] = _LEGAL_DESC[title_key]
    return page


def _mission_target(args, *, posting=False):
    """Ne transmettre que le forfait et le pilote, sans perdre une cible invalide."""
    target = {}
    for key, field in (("package", "from_package_id"), ("pilot", "targeted_pilot_id")):
        name = field if posting else key
        if name in args:
            value = _to_int(args[name])
            if value is None or not 0 < value < 2**63:
                abort(404)
            target[key] = value
    return target


def _mission_tier(values):
    """Niveau de forfait choisi (standard, premium) ; le niveau de base sinon."""
    tier = (values.get("tier") or values.get("package_tier") or "").strip()
    return tier if tier in forfaits.TIERS and tier != "basic" else ""


def _mission_url():
    tier = _mission_tier(request.args)
    return url_for("mission_create", **_mission_target(request.args), **({"tier": tier} if tier else {}))


def _login_page(next_url):
    dest = urlsplit(next_url)
    signup = {}
    if dest.path == url_for("mission_create"):
        params = dict(parse_qsl(dest.query, keep_blank_values=True))
        signup = dict(mission=1, **_mission_target(params))
    return render_template("login.html", next_url=next_url, seo=_login_seo(), signup=signup)


def _register_page(step: int = 2, *, preset=None):
    """Re-affiche l'inscription apres une erreur : valeurs saisies conservees
    et assistant rouvert a l'etape concernee (2 = identite, 3 = captcha)."""
    return render_template("register.html", seo=_register_seo(),
                           form=request.form if preset is None else preset, start_step=step,
                           mission_url=_mission_url() if request.args.get("mission") == "1" else None)


def _register_seo():
    out = seo.simple_page(getattr(g, "lang", i18n.DEFAULT), title_key="register.page_title",
                          description_key="register.lead")
    # /inscription?role=pilot : meme page, profil preselectionne.
    return seo.query_variant(out) if request.args else out


def _login_seo():
    # Page de connexion : rien a referencer, et pas de description en double
    return seo.simple_page(getattr(g, "lang", i18n.DEFAULT), title_key="login.title",
                           robots="noindex, follow")


# ---------------------------------------------------------------------------
# FAQ + contact (pages de confiance : ce qu'un annuaire local affiche, en
# version marketplace mondiale)
# ---------------------------------------------------------------------------

@app.route("/ecoles")
def schools():
    """Page publique « Écoles & organismes de formation » : pourquoi
    s'inscrire, la liste des ecoles deja presentes, l'inscription directe."""
    lang = getattr(g, "lang", i18n.DEFAULT)
    schools_list = services.search_pilots(kind="school", only_available=False, limit=100)
    return render_template(
        "schools.html", schools=schools_list,
        seo=seo.schools_page(lang),
    )


@app.route("/avant-de-faire-voler")
def before_you_fly():
    """« Avant de faire voler » : deux reperes generaux pour le client, valables
    dans tous les pays (verifier la reglementation locale, verifier le
    pilote), sans entrer dans les regles d'un pays en particulier."""
    lang = getattr(g, "lang", i18n.DEFAULT)
    return render_template(
        "before_you_fly.html",
        seo=seo.simple_page(lang, title_key="fly.title", description_key="fly.description"),
    )


@app.route("/realisations")
def gallery():
    """Galerie publique des realisations : les photos et videos du portfolio
    de tous les pilotes, chacune liee a la fiche de son pilote. Hors index
    tant qu'elle est vide ; les onglets ?type= sont des variantes."""
    lang = getattr(g, "lang", i18n.DEFAULT)
    kind = request.args.get("type", "")
    if kind not in ("image", "video", "album"):
        kind = ""
    counts = services.public_portfolio_counts()
    entries = albums.tidy(services.public_portfolio(kind=kind if kind != "album" else "", limit=LIST_MAX))
    # « Tout » : les pièces d'un même album tiennent en une seule carte (albums.py).
    grouped = albums.group(entries) if kind in ("", "album") else entries
    counts["album"] = sum("album" in e for e in grouped) if kind in ("", "album") else len(albums.sitemap())
    if kind == "album":
        grouped = [e for e in grouped if "album" in e]
    pg = _pages(len(grouped), GALLERY_PER_PAGE)
    items = grouped[pg["start"]:pg["stop"]]
    autotranslate.localize_titles([e for e in items if "album" not in e], lang)
    albums.localize([e["album"] for e in items if "album" in e], lang)
    page_seo = seo.simple_page(lang, title_key="gallery.title", description_key="gallery.description",
                               robots=None if counts["all"] else "noindex, follow")
    if kind or pg["page"] > 1:
        page_seo = seo.query_variant(page_seo)
    return render_template(
        "gallery.html", items=items,
        kind=kind, pg=pg,
        counts=counts, seo=page_seo,
    )


@app.route("/partenaires")
def partners():
    """Page publique des partenaires. Tant qu'aucun partenaire n'est actif,
    elle n'existe pas pour le public (404) ; l'admin la previsualise."""
    lang = getattr(g, "lang", i18n.DEFAULT)
    visible = services.partners_visible()
    is_admin = bool(getattr(g, "user", None) and g.user.get("is_admin"))
    if not visible and not is_admin:
        abort(404)
    items = services.list_partners(active_only=visible)
    return render_template(
        "partners.html", partners=items, preview=not visible,
        blurb=lambda p: services.partner_blurb(p, lang),
        seo=seo.partners_page(lang),
    )


_PARTNER_LOGO_EXT = {"png", "jpg", "jpeg", "webp"}
MAX_PARTNER_LOGO_MB = 2


def _save_partner_logo(partner_id: int):
    """Enregistre le logo du champ `logo` ; retourne 'uploads/...' ou None.
    Pas de SVG : /media refuse les formats actifs (script possible)."""
    f = request.files.get("logo")
    if not (f and f.filename):
        return None
    ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
    if ext not in _PARTNER_LOGO_EXT:
        flash("Logo : PNG, JPG ou WebP seulement.", "error")
        return None
    f.stream.seek(0, os.SEEK_END)
    size = f.stream.tell()
    f.stream.seek(0)
    if size > MAX_PARTNER_LOGO_MB * 1024 * 1024:
        flash(f"Logo trop lourd (max {MAX_PARTNER_LOGO_MB} Mo).", "error")
        return None
    safe = f"partner_{partner_id}_{int(time.time())}.{ext}"
    f.save(os.path.join(UPLOAD_DIR, safe))
    return f"uploads/{safe}"


@app.route("/admin/partenaires")
@auth.admin_required
def admin_partners():
    return render_template(
        "admin_partners.html",
        partners=services.list_partners(active_only=False),
        kinds=services.PARTNER_KINDS,
        visible=services.partners_visible(),
        max_logo_mb=MAX_PARTNER_LOGO_MB,
    )


@app.route("/admin/partenaires", methods=["POST"])
@auth.admin_required
def admin_partner_create():
    pid = services.create_partner(request.form)
    if not pid:
        flash("Le nom du partenaire est obligatoire.", "error")
        return redirect(url_for("admin_partners"))
    logo = _save_partner_logo(pid)
    if logo:
        services.set_partner_logo(pid, logo)
    flash("Partenaire ajouté.", "success")
    return redirect(url_for("admin_partners"))


@app.route("/admin/partenaires/<int:partner_id>", methods=["POST"])
@auth.admin_required
def admin_partner_update(partner_id):
    if not services.get_partner(partner_id):
        abort(404)
    if not services.update_partner(partner_id, request.form):
        flash("Le nom du partenaire est obligatoire.", "error")
        return redirect(url_for("admin_partners"))
    logo = _save_partner_logo(partner_id)
    if logo:
        _remove_upload(services.set_partner_logo(partner_id, logo))
    elif request.form.get("remove_logo"):
        _remove_upload(services.set_partner_logo(partner_id, None))
    flash("Partenaire mis à jour.", "success")
    return redirect(url_for("admin_partners"))


@app.route("/admin/partenaires/<int:partner_id>/supprimer", methods=["POST"])
@auth.admin_required
def admin_partner_delete(partner_id):
    _remove_upload(services.delete_partner(partner_id))
    flash("Partenaire supprimé.", "info")
    return redirect(url_for("admin_partners"))


# Fiches par page (numéros en bas des listes, templates/_pager.html).
# Longues pages (demande de Nicolas du 2026-12-19 : changer de page pour voir
# les autres pilotes gênait) : les numéros ne servent qu'au-delà.
OPP_PER_PAGE = 20
PILOTS_PER_PAGE = 120
MISSIONS_PER_PAGE = 40
GALLERY_PER_PAGE = 60
# L'annuaire et la galerie chargent tout puis découpent : au-delà, il faudrait
# paginer en SQL (la recherche par distance trie en Python).
LIST_MAX = 5000


def _pages(total: int, per_page: int) -> dict:
    """Page demandée (?page=, ramenée dans les bornes) et numéros à afficher :
    la première, la dernière et les voisines, None pour les points de suite."""
    pages = max(1, -(-total // per_page))
    try:
        page = min(max(1, int(request.args.get("page") or 1)), pages)
    except ValueError:
        page = 1
    numbers, last = [], 0
    for n in range(1, pages + 1):
        if n in (1, pages) or abs(n - page) <= 1:
            if n - last == 2:
                numbers.append(n - 1)
            elif n - last > 2:
                numbers.append(None)
            numbers.append(n)
            last = n
    args = {k: v for k, v in request.args.to_dict().items() if not k.startswith("_")}
    return {"page": page, "pages": pages, "numbers": numbers, "start": (page - 1) * per_page,
            "stop": page * per_page,
            "url": lambda n: url_for(request.endpoint, **{**args, "page": n}, _anchor="resultats")}


def _opportunities_page(kind: str):
    """Page commune aux appels d'offres (kind=tender) et aux emplois
    (kind=job) : mêmes filtres, mêmes fiches, onglet pour passer de l'un à
    l'autre."""
    lang = getattr(g, "lang", i18n.DEFAULT)
    country = (request.args.get("country") or "").strip()
    region = (request.args.get("region") or "").strip()
    # Ville : seulement une ville de la liste (un vieux lien ou une autre
    # province ne filtre pas en silence). Sans pays, toutes les villes.
    cities = services.opportunity_cities(country, region, kind)
    city = (request.args.get("city") or "").strip()
    if city not in {c["city"] for c in cities}:
        city = ""
    specialty = (request.args.get("mission_type") or "").strip()
    text = (request.args.get("q") or "").strip()[:80]
    filters = dict(kind=kind, country=country, region=region, city=city, specialty=specialty, text=text)
    total = services.count_filtered_opportunities(**filters)
    pg = _pages(total, OPP_PER_PAGE)
    # Sans pays choisi, celui du visiteur passe en premier.
    home = "" if country else geoip.name_for_iso(_visitor_country())
    items = services.localize_opportunities(
        services.list_opportunities(**filters, first_country=home, limit=OPP_PER_PAGE, offset=pg["start"]), lang)
    countries = services.opportunity_countries(kind)
    chips = [c for c in countries if c["country"] in (home, country)]
    chips += [c for c in countries if c not in chips][:max(0, 7 - len(chips))]
    return render_template(
        "opportunities.html", kind=kind, items=items, total=total, pg=pg,
        regions=services.opportunity_regions(country, kind) if country else [],
        cities=cities, city=city,
        countries=countries, chips=chips,
        counts={"tender": services.count_opportunities("tender"), "job": services.count_opportunities("job")},
        country=country, region=region, specialty=specialty, q=text,
        sources=__import__("opportunities").localized_sources(kind, lang),
        seo=seo.jobs_page(lang) if kind == "job" else seo.opportunities_page(lang),
    )


@app.route("/opportunites")
def opportunities():
    """Appels d'offres publics pour les pros du drone, repris de données
    ouvertes (CanadaBuys, SEAO, TED…) avec leur source et un lien vers l'avis."""
    return _opportunities_page("tender")


@app.route("/emplois")
def jobs():
    """Offres d'emploi drone reprises de flux et d'API officiels
    (Guichet-Emplois, Adzuna), avec leur source et un lien vers l'offre."""
    return _opportunities_page("job")


# ---------------------------------------------------------------------------
# Offres d'emploi déposées par les entreprises et les écoles (gratuit, avec
# logo, vérifiées avant la mise en ligne). Métier dans job_posts.py.
# ---------------------------------------------------------------------------

def _job_form_context(form: dict, post=None) -> dict:
    low, high = job_posts.date_bounds()
    page = seo.simple_page(getattr(g, "lang", i18n.DEFAULT), title_key="job.edit_h1" if post else "job.form_h1",
                           robots="noindex, nofollow")
    return {"form": form, "post": post, "employment_types": job_posts.EMPLOYMENT_TYPES,
            "logo_url": job_posts.logo_url(g.user["id"]), "max_logo_mb": job_posts.MAX_LOGO_MB,
            "default_days": job_posts.DEFAULT_DAYS, "max_days": job_posts.MAX_DAYS,
            "min_date": low, "max_date": high, "seo": page}


def _job_mail_admin(opp_id: int, fields: dict, edited: bool) -> None:
    """Prévient l'équipe qu'une offre attend sa vérification. Jamais bloquant."""
    u = g.user
    try:
        mailer.send(
            to=CONTACT_EMAIL,
            subject=f"[AubePilot] Offre d'emploi à vérifier : {fields['title']} ({fields['org']})",
            template="contact_message",
            context={"name": u.get("full_name") or u.get("username") or "", "email": u.get("email") or "",
                     "topic": "Offre d'emploi modifiée" if edited else "Offre d'emploi à vérifier",
                     "body": (f"{fields['title']}\n{fields['org']} · {fields['city']} {fields['region']} "
                              f"{fields['country']}\n\n{fields['description'][:1500]}\n\n"
                              f"À valider : {url_for('admin_opportunities', _external=True)}"),
                     "user": {"id": u["id"], "username": u.get("username") or ""}, "ip": ""},
        )
    except Exception as exc:
        log.warning("courriel d'offre #%s à vérifier non envoyé : %s", opp_id, exc)


def _job_mail_poster(post: dict, decision: str, note: str = "") -> None:
    """Prévient l'auteur que son offre est en ligne ou refusée (avec le motif)."""
    try:
        poster = db.fetchone("SELECT email FROM users WHERE id=? AND deleted_at IS NULL", (post["posted_by"],))
        if not poster:
            return
        ok = decision == "published"
        mailer.send(
            to=poster["email"],
            subject=(f"Votre offre est en ligne / Your job posting is live : {post['title_fr']}" if ok else
                     f"Votre offre n'a pas été publiée / Your job posting was not published : {post['title_fr']}"),
            template="job_post_reviewed",
            context={"post": post, "decision": decision, "note": note,
                     "post_url": seo.CANONICAL_BASE + f"/emplois/{post['id']}",
                     "mine_url": seo.CANONICAL_BASE + "/espace/offres"},
        )
    except Exception as exc:
        log.warning("courriel de revue d'offre #%s non envoyé : %s", post.get("id"), exc)


def _job_save(post, fields: dict, errors: list):
    """Enregistre une offre neuve (post=None) ou modifiée, logo compris. En
    cas d'erreur, le formulaire revient avec ce qui a été saisi."""
    lang = getattr(g, "lang", i18n.DEFAULT)
    logo_rel = ""
    if not errors:
        logo_rel, logo_err = job_posts.save_logo(request.files.get("logo"), g.user["id"])
        if logo_err:
            errors.append(logo_err)
    if errors:
        for key in errors:
            flash(i18n.t(key, lang, max=job_posts.MAX_DAYS, mb=job_posts.MAX_LOGO_MB, n=job_posts.MAX_ACTIVE), "error")
        typed = {k: (request.form.get(k) or "") for k in job_posts.FIELDS}
        return render_template("job_form.html", **_job_form_context(typed, post)), 400
    publish = bool(g.user.get("is_admin"))   # l'équipe publie sans se vérifier elle-même
    if post:
        job_posts.update(post["id"], g.user["id"], fields, publish=publish)
        opp_id = post["id"]
    else:
        opp_id = job_posts.create(g.user["id"], fields, publish=publish)
    if logo_rel:
        _remove_upload(job_posts.set_logo(g.user["id"], logo_rel))
    security.audit(g.user["id"], "job_post_edited" if post else "job_post_created", target=f"opportunity:{opp_id}")
    if publish:
        _ping_index([f"/emplois/{opp_id}", "/emplois"])
        flash("Offre publiée.", "success")
    else:
        _job_mail_admin(opp_id, fields, edited=bool(post))
        flash(i18n.t("job.updated" if post else "job.sent", lang), "success")
    return redirect(url_for("my_job_posts"))


@app.route("/emplois/publier", methods=["GET", "POST"])
@auth.login_required
@security.rate_limit(per_minute=10, per_hour=60)
def job_post_new():
    """Formulaire de dépôt d'une offre : tout compte connecté, gratuit."""
    if request.method == "POST":
        fields, errors = job_posts.validate(request.form)
        if job_posts.count_active(g.user["id"]) >= job_posts.MAX_ACTIVE:
            errors.append("job.err_limit")
        return _job_save(None, fields, errors)
    u = g.user
    form = dict.fromkeys(job_posts.FIELDS, "")
    form.update(org=job_posts.default_org(u["id"]), city=u.get("city") or "",
                country=u.get("country") if u.get("country") in COUNTRIES else "",
                employment_type=job_posts.EMPLOYMENT_TYPES[0])
    return render_template("job_form.html", **_job_form_context(form))


@app.route("/emplois/<int:opp_id>")
def job_detail(opp_id):
    """Fiche d'une offre déposée sur AubePilot. En vérification, refusée ou
    close : visible seulement de son auteur et de l'équipe."""
    post = job_posts.get(opp_id)
    if not post:
        abort(404)
    user = getattr(g, "user", None)
    is_owner = bool(user and user["id"] == post.get("posted_by"))
    is_admin = bool(user and user.get("is_admin"))
    public = job_posts.is_public(post)
    if not public and not (is_owner or is_admin):
        abort(404)
    lang = getattr(g, "lang", i18n.DEFAULT)
    logo = job_posts.logo_url(post.get("posted_by"))
    page_seo = seo.job_posting(
        lang, post=post, url=seo.lang_url(f"/emplois/{opp_id}", lang),
        logo=(seo.CANONICAL_BASE + logo) if logo else None,
        country_code=job_posts.country_iso2(post.get("country") or ""),
        employment_type=job_posts.SCHEMA_EMPLOYMENT.get(post.get("employment_type") or "", ""),
    )
    if not public:
        page_seo["robots"] = "noindex, nofollow"
        page_seo.pop("jsonld", None)
    return render_template("job_detail.html", post=post, logo_url=logo, public=public,
                           is_owner=is_owner, seo=page_seo,
                           application=job_posts.application_of(opp_id, user["id"]) if user else None,
                           can_apply=public and not is_owner and job_posts.applicant_ok(user),
                           message_max=job_posts.MESSAGE_MAX)


@app.route("/emplois/<int:opp_id>/postuler", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=10, per_hour=40)
def job_apply(opp_id):
    """Candidature avec la fiche du pilote : l'employeur la reçoit dans sa
    messagerie et par courriel. Gratuit des deux côtés."""
    post, lang = job_posts.get(opp_id), getattr(g, "lang", i18n.DEFAULT)
    if not post or not job_posts.is_public(post):
        abort(404)
    if job_posts.apply(post, g.user, request.form.get("message") or ""):
        flash(i18n.t("job.apply_done", lang), "success")
    elif not job_posts.applicant_ok(g.user):
        flash(i18n.t("job.apply_need_profile", lang), "error")
        return redirect(url_for("pilot_edit"))
    return redirect(url_for("job_detail", opp_id=opp_id) + "#postuler")


@app.route("/emplois/<int:opp_id>/retirer", methods=["POST"])
@auth.login_required
def job_withdraw(opp_id):
    if job_posts.withdraw(opp_id, g.user["id"]):
        flash(i18n.t("job.apply_withdrawn", getattr(g, "lang", i18n.DEFAULT)), "info")
    if job_posts.is_public(job_posts.get(opp_id)):
        return redirect(url_for("job_detail", opp_id=opp_id))
    return redirect(url_for("my_job_posts"))


def _own_job(opp_id: int) -> dict:
    post = job_posts.get(opp_id)
    if not post or post.get("posted_by") != g.user["id"] or post.get("status") == "hidden":
        abort(404)
    return post


@app.route("/espace/offres/<int:opp_id>/candidatures")
@auth.login_required
def job_applications(opp_id):
    """Candidats d'une offre, et pilotes du pays à inviter."""
    post = _own_job(opp_id)
    public = job_posts.is_public(post)
    return render_template("job_applications.html", post=post, public=public,
                           applications=job_posts.applications(opp_id), statuses=job_posts.APPLICATION_STATUSES,
                           suggestions=job_posts.suggestions(post) if public else [],
                           invited=job_posts.invited_ids(opp_id),
                           seo=seo.simple_page(getattr(g, "lang", i18n.DEFAULT), title_key="job.apps_h",
                                               robots="noindex, nofollow"))


@app.route("/espace/offres/<int:opp_id>/candidatures/<int:application_id>", methods=["POST"])
@auth.login_required
def job_application_status(opp_id, application_id):
    _own_job(opp_id)
    job_posts.set_application_status(opp_id, application_id, request.form.get("status") or "")
    return redirect(url_for("job_applications", opp_id=opp_id) + f"#candidat-{application_id}")


@app.route("/espace/offres/<int:opp_id>/inviter/<int:pilot_id>", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=15, per_hour=60)
def job_invite(opp_id, pilot_id):
    error = job_posts.invite(_own_job(opp_id), pilot_id)
    lang = getattr(g, "lang", i18n.DEFAULT)
    flash(i18n.t(error or "job.invited", lang, n=job_posts.MAX_INVITES), "error" if error else "success")
    return redirect(url_for("job_applications", opp_id=opp_id) + "#inviter")


@app.route("/espace/offres")
@auth.login_required
def my_job_posts():
    return render_template("my_job_posts.html", posts=job_posts.list_for_user(g.user["id"]),
                           counts=job_posts.application_counts(g.user["id"]),
                           my_applications=job_posts.my_applications(g.user["id"]),
                           logo_url=job_posts.logo_url(g.user["id"]),
                           seo=seo.simple_page(getattr(g, "lang", i18n.DEFAULT), title_key="job.mine_h1",
                                               robots="noindex, nofollow"))


@app.route("/espace/offres/<int:opp_id>/modifier", methods=["GET", "POST"])
@auth.login_required
@security.rate_limit(per_minute=10, per_hour=60)
def job_post_edit(opp_id):
    post = job_posts.get(opp_id)
    if not post or post.get("posted_by") != g.user["id"] or post.get("status") == "hidden":
        abort(404)
    if request.method == "POST":
        fields, errors = job_posts.validate(request.form)
        return _job_save(post, fields, errors)
    return render_template("job_form.html", **_job_form_context(job_posts.form_values(post), post))


@app.route("/espace/offres/<int:opp_id>/fermer", methods=["POST"])
@auth.login_required
def job_post_close(opp_id):
    if job_posts.close(opp_id, g.user["id"]):
        flash(i18n.t("job.closed_msg", getattr(g, "lang", i18n.DEFAULT)), "info")
    return redirect(url_for("my_job_posts"))


@app.route("/espace/offres/<int:opp_id>/supprimer", methods=["POST"])
@auth.login_required
def job_post_delete(opp_id):
    if job_posts.delete(opp_id, g.user["id"]):
        flash(i18n.t("job.deleted_msg", getattr(g, "lang", i18n.DEFAULT)), "info")
    return redirect(url_for("my_job_posts"))


@app.route("/espace/offres/logo/supprimer", methods=["POST"])
@auth.login_required
def job_logo_remove():
    _remove_upload(job_posts.clear_logo(g.user["id"]))
    flash(i18n.t("job.logo_removed", getattr(g, "lang", i18n.DEFAULT)), "info")
    return redirect(url_for("my_job_posts"))


@app.route("/admin/opportunites/<int:opp_id>/valider", methods=["POST"])
@auth.admin_required
def admin_job_approve(opp_id):
    post = job_posts.approve(opp_id, g.user["id"])
    if post:
        _job_mail_poster(post, "published")
        _ping_index([f"/emplois/{opp_id}", "/emplois"])
        flash("Offre publiée, l'auteur est prévenu par courriel.", "success")
    else:
        flash("Offre introuvable ou déjà traitée.", "error")
    return redirect(url_for("admin_opportunities"))


@app.route("/admin/opportunites/<int:opp_id>/refuser", methods=["POST"])
@auth.admin_required
def admin_job_reject(opp_id):
    note = (request.form.get("note") or "").strip()
    if len(note) < 3:
        flash("Indiquez le motif du refus : l'auteur le verra.", "error")
        return redirect(url_for("admin_opportunities"))
    post = job_posts.reject(opp_id, g.user["id"], note)
    if post:
        _job_mail_poster(post, "rejected", note)
        flash("Offre refusée, l'auteur est prévenu avec le motif.", "info")
    else:
        flash("Offre introuvable ou déjà traitée.", "error")
    return redirect(url_for("admin_opportunities"))


@app.route("/admin/opportunites")
@auth.admin_required
def admin_opportunities():
    return render_template("admin_opportunities.html",
                           items=services.list_opportunities(limit=400, include_hidden=True),
                           pending=job_posts.list_pending())


@app.route("/admin/opportunites/<int:opp_id>/statut", methods=["POST"])
@auth.admin_required
def admin_opportunity_status(opp_id):
    services.set_opportunity_status(opp_id, request.form.get("status") or "hidden")
    return redirect(url_for("admin_opportunities"))


@app.route("/faq")
def faq():
    lang = getattr(g, "lang", i18n.DEFAULT)
    return render_template(
        "faq.html",
        faq_entries=content.faq(lang),
        faq_categories=content.faq_categories(lang),
        seo=seo.faq_page(lang),
    )


@app.route("/nouveautes")
def updates():
    """Ce qui a change pour les pilotes et les clients, mois par mois. Le
    contenu vit dans content.py (fr, en, es) ; jamais de cuisine interne."""
    lang = getattr(g, "lang", i18n.DEFAULT)
    return render_template("updates.html", releases=content.updates(lang), version_date=content.VERSION_DATE,
                           seo=seo.updates_page(lang))


@app.route("/part-107")
def part107():
    """Ancienne page à part pour les pilotes Part 107 (retirée le 2026-12-12,
    décision de Nicolas : les pilotes américains s'inscrivent et apparaissent
    comme tout le monde). L'adresse renvoie vers l'annuaire des États-Unis."""
    return redirect(url_for("pilots_by_country", slug="etats-unis"), code=301)


# Sujets du formulaire de contact : libellés sous les clés ct.<code>.
CONTACT_TOPICS = ("client", "pilot", "partnership", "press", "other")


def _contact_topics(lang: str) -> list:
    return [(code, i18n.t(f"ct.{code}", lang)) for code in CONTACT_TOPICS]


def _contact_context(form: dict) -> dict:
    lang = getattr(g, "lang", i18n.DEFAULT)
    u = getattr(g, "user", None)
    return {
        "topics": _contact_topics(lang),
        "form": {
            "name": form.get("name") or (u.get("full_name") if u else "") or "",
            "email": form.get("email") or (u.get("email") if u else "") or "",
            "topic": form.get("topic") or "",
            "message": form.get("message") or "",
        },
        "seo": seo.contact_page(lang),
    }


@app.route("/contact", methods=["GET"])
def contact_form():
    return render_template("contact.html", **_contact_context({}))


@app.route("/contact", methods=["POST"])
@security.rate_limit(per_minute=5, per_hour=20)
def contact_submit():
    lang = getattr(g, "lang", i18n.DEFAULT)
    form = {k: (request.form.get(k) or "").strip() for k in
            ("name", "email", "topic", "message", "website")}
    # Pot de miel : un humain ne voit pas le champ `website` (masque en CSS) ;
    # un bot le remplit -> on fait semblant d'accepter, sans rien envoyer.
    if form["website"]:
        flash(i18n.t("fl.contact_recorded", lang), "success")
        return redirect(url_for("contact_form"))
    # Le sujet est rangé dans la boîte de l'équipe et cité dans les courriels
    # (bilingues) : en français, ou en anglais pour un visiteur anglophone,
    # comme avant. La liste déroulante, elle, suit la langue de la page.
    topics = dict(_contact_topics("en" if lang == "en" else i18n.DEFAULT))
    errors = []
    if len(form["name"]) < 2:
        errors.append(i18n.t("fl.contact_err_name", lang))
    if not re.match(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$", form["email"]):
        errors.append(i18n.t("fl.contact_err_email", lang))
    if form["topic"] not in topics:
        errors.append(i18n.t("fl.contact_err_topic", lang))
    if len(form["message"]) < 10:
        errors.append(i18n.t("fl.contact_err_short", lang))
    if len(form["message"]) > 5000:
        errors.append(i18n.t("fl.contact_err_long", lang))
    if errors:
        for e in errors:
            flash(e, "error")
        return render_template("contact.html", **_contact_context(form)), 400

    topic_label = topics[form["topic"]]
    user = getattr(g, "user", None)
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "")
    # 1) Enregistre d'abord (boite de reception admin) : un SMTP en panne ne
    #    fait jamais perdre une demande.
    msg_id = services.create_contact_message(
        name=form["name"], email=form["email"], topic=topic_label,
        body=form["message"], user_id=user["id"] if user else None, ip=ip,
    )
    # 2) Courriel a l'equipe, synchrone pour savoir s'il est parti.
    notified = mailer.send_contact_message(
        to=CONTACT_EMAIL, name=form["name"], email=form["email"],
        topic=topic_label, body=form["message"],
        user={"id": user["id"], "username": user["username"]} if user else None,
        ip=ip, async_=False,
    )
    if notified:
        services.mark_contact_notified(msg_id)
    else:
        log.error("contact #%s : courriel equipe NON transmis (SMTP) — visible "
                  "dans /admin/messages", msg_id)
    # 3) Accuse de reception a l'expediteur (best effort).
    mailer.send_contact_ack(
        to=form["email"], name=form["name"], topic=topic_label,
        body=form["message"], reply_hours=CONTACT_REPLY_HOURS,
    )
    security.audit(user["id"] if user else None, "contact_message",
                   target=form["email"],
                   payload={"topic": form["topic"], "id": msg_id, "notified": notified})
    flash(i18n.t("fl.contact_sent", lang, hours=CONTACT_REPLY_HOURS), "success")
    return redirect(url_for("contact_form"))


# Les API JSON publiques (/api/near, /api/pilotes, /api/missions) ne sont pas
# authentifiees : elles ne doivent exposer QUE ce que voit un visiteur anonyme
# sur les pages HTML (nom public, coordonnees arrondies a ~100 m). Les
# routines de recherche renvoient les lignes brutes (nom complet, lat/lng
# exacts, username, bio, nom du client, adresse de mission) pour l'usage
# serveur : on les assainit ici avant serialisation (minimisation, Loi 25).
def _public_pilot_json(p: dict) -> dict:
    out = dict(p)
    # Nom public masque (les ecoles gardent leur raison sociale, non nominative).
    out["full_name"] = services.public_name(p)
    # Coordonnees arrondies a ~100 m, comme la carte — jamais la porte exacte.
    out["lat"] = services._fuzz_coord(p.get("lat"), 3)
    out["lng"] = services._fuzz_coord(p.get("lng"), 3)
    out.pop("username", None)   # handle d'identite AubeMail -> pas public
    out.pop("bio", None)        # texte libre potentiellement nominatif
    return out


def _public_mission_json(m: dict) -> dict:
    out = dict(m)
    out.pop("client_name", None)     # nom du donneur d'ordre -> non public
    out.pop("client_user_id", None)
    out.pop("address", None)         # adresse precise du chantier -> non public
    out["lat"] = services._fuzz_coord(m.get("lat"), 2)
    out["lng"] = services._fuzz_coord(m.get("lng"), 2)
    return out


@app.route("/api/meteo")
@security.rate_limit(per_minute=60, per_hour=900)
def api_meteo():
    """Conditions au point + verdict de vol (relais Open-Meteo, cache 10 min).
    204 si la source ne repond pas : la carte reste utilisable sans meteo."""
    if not config.METEO_ENABLED:
        abort(404)
    lat = _to_float(request.args.get("lat"))
    lng = _to_float(request.args.get("lng"))
    if lat is None or lng is None:
        return jsonify({"error": "lat/lng requis"}), 400
    data = meteo.current(lat, lng)
    if not data:
        return ("", 204)
    resp = jsonify(data)
    resp.headers["Cache-Control"] = "public, max-age=300"
    return resp


@app.route("/api/adsb")
@security.rate_limit(per_minute=40, per_hour=1200)
def api_adsb():
    """Trafic aerien ADS-B autour d'un point (relais adsb.lol, cache 10 s).
    Une carte interroge toutes les 15 s tant que le calque est actif."""
    lat = _to_float(request.args.get("lat"))
    lng = _to_float(request.args.get("lng"))
    if lat is None or lng is None:
        return jsonify({"error": "lat/lng requis"}), 400
    data = adsb.nearby(lat, lng, _to_int(request.args.get("radius_nm"), 50) or 50)
    if data is None:
        return ("", 204)
    resp = jsonify(data)
    resp.headers["Cache-Control"] = "public, max-age=10"
    return resp


@app.route("/api/meteo/radar")
@security.rate_limit(per_minute=30, per_hour=300)
def api_meteo_radar():
    if not config.METEO_ENABLED:
        abort(404)
    data = meteo.radar()
    if not data:
        return ("", 204)
    resp = jsonify(data)
    resp.headers["Cache-Control"] = "public, max-age=120"
    return resp


@app.route("/api/near")
@security.rate_limit(per_minute=60, per_hour=600)
def api_near():
    lat = _to_float(request.args.get("lat"))
    lng = _to_float(request.args.get("lng"))
    radius = _to_int(request.args.get("radius_km"), 100)
    if lat is None or lng is None:
        return jsonify({"error": "lat/lng requis"}), 400
    res = services.near_geo(lat, lng, radius_km=radius)
    return jsonify({
        "pilots": [_public_pilot_json(p) for p in res.get("pilots", [])],
        "missions": [_public_mission_json(m) for m in res.get("missions", [])],
    })


@app.route("/api/country-breakdown")
@security.rate_limit(per_minute=60, per_hour=600)
def api_country_breakdown():
    return jsonify(services.country_breakdown(_api_limit(50)))


@app.route("/api/map")
@security.rate_limit(per_minute=60, per_hour=600)
def api_map():
    country = "" if _to_bool(request.args.get("anywhere")) else request.args.get("country", "").strip()
    geo = _resolve_near(country)
    return jsonify(services.map_markers(
        country=country, city=request.args.get("city", "").strip(),
        mission_type=request.args.get("mission_type", "").strip(),
        kind=_profile_kind(request.args.get("kind")),
        only_urgent=_to_bool(request.args.get("only_urgent")),
        lat=geo["lat"], lng=geo["lng"], radius_km=geo["radius_km"],
        strict_radius=geo["near_only"], pilot_filters=_pilot_filters(),
        limit=_api_limit(500),
    ))


def _pilot_filters():
    return {
        "capability": request.args.get("capability", "").strip(),
        "min_rating": _to_float(request.args.get("min_rating"), 0) or 0,
        "only_available": _to_bool(request.args.get("only_available", "1")),
        "only_verified": _to_bool(request.args.get("only_verified", "0")),
        "only_insured": _to_bool(request.args.get("only_insured", "0")),
        "authority": request.args.get("authority", "").strip(),
        "text": request.args.get("q", "").strip(),
    }


@app.route("/pilotes")
def pilots_search():
    # 'near_only' borne au rayon ; sinon lat/lng ne servent qu'au tri par
    # distance (les pilotes lointains restent visibles -> pilote de partout).
    # `near` (code postal / adresse / ville) est geocode cote serveur.
    country = request.args.get("country", "").strip()
    geo = _resolve_near(country)
    params = {
        "country": country,
        "city": request.args.get("city", "").strip(),
        "mission_type": request.args.get("mission_type", "").strip(),
        "kind": _profile_kind(request.args.get("kind")),
        "sort": request.args.get("sort", "") if request.args.get("sort") in services.PILOT_SORTS else "",
        **_pilot_filters(),
    }
    pilots = services.search_pilots(
        lat=geo["lat"], lng=geo["lng"], radius_km=geo["radius_km"],
        strict_radius=geo["near_only"], limit=LIST_MAX, **params,
    )
    params.update(geo)
    pg = _pages(len(pilots), PILOTS_PER_PAGE)
    # Nombre par catégorie pour CETTE recherche : « 78 pilotes » comptait aussi
    # les entreprises et les écoles.
    every = pilots if not params["kind"] else services.search_pilots(
        lat=geo["lat"], lng=geo["lng"], radius_km=geo["radius_km"], strict_radius=geo["near_only"],
        limit=LIST_MAX, **{k: v for k, v in params.items() if k not in geo and k != "kind"})
    kind_counts = {code: 0 for code in services.PROFILE_KIND_CODES}
    for p in every:
        kind_counts[p.get("kind") if p.get("kind") in kind_counts else "pro"] += 1
    kind_counts["all"] = len(every)
    return render_template(
        "pilots_search.html", pilots=pilots, shown=pilots[pg["start"]:pg["stop"]], pg=pg, params=params,
        kind_counts=kind_counts,
        map_center=_map_center(geo),
        seo=seo.pilots_list(getattr(g, "lang", i18n.DEFAULT), params,
                            filtered=bool(request.args)),
        hub=_directory_hub(),
    )


COMPARE_MAX = 4


@app.route("/pilotes/comparer")
def pilots_compare():
    """Jusqu'a 4 pilotes cote a cote (?ids=3,8). Numeros inconnus, comptes
    supprimes et doublons sont ignores : un vieux lien partage reste valide."""
    ids = []
    for raw in request.args.get("ids", "")[:200].split(","):
        if raw.isascii() and raw.isdigit() and len(raw) < 10 and int(raw) not in ids:
            ids.append(int(raw))
    pilots, same_rows = services.compare_pilots(ids[:COMPARE_MAX])
    kept = [p["id"] for p in pilots]
    lang = getattr(g, "lang", i18n.DEFAULT)
    return render_template(
        "pilots_compare.html", pilots=pilots, same_rows=same_rows,
        others={i: ",".join(str(k) for k in kept if k != i) for i in kept},
        seo=seo.query_variant(seo.simple_page(lang, title_key="cmp.title", description_key="cmp.intro")))


# ---------------------------------------------------------------------------
# Pages d'atterrissage de l'annuaire : /pilotes/pays/<pays>[/<ville>] et
# /pilotes/specialite/<code>. Ce sont les requetes que les gens tapent
# (« pilote de drone Montréal », « inspection de toiture par drone ») ; chaque
# page existe dans chaque langue (voir LANG_ENDPOINTS) et n'est indexable que
# si elle liste au moins un pilote.
# ---------------------------------------------------------------------------

def _directory_hub() -> dict:
    return {
        "countries": services.landing_countries(),
        "cities": services.landing_cities(),
        "specialties": services.landing_specialties(),
    }


def _render_landing(*, path, pilots, specialty="", country="", country_slug="", city=""):
    lang = getattr(g, "lang", i18n.DEFAULT)
    landing = {
        "specialty": specialty, "country": country, "country_slug": country_slug,
        "city": city, "count": len(pilots),
        "place": city or i18n.country_name(country, lang),
        "in_place": i18n.fr_place(city, "" if city else country),
    }
    page_seo = seo.landing_page(
        lang, path=path, specialty=specialty, city=city, country="" if city else country,
        count=len(pilots), pilot_ids=[p["id"] for p in pilots],
    )
    # Services offerts sur place, en toutes lettres : « inspection par drone
    # Montreal » menait a une page qui n'en parlait pas (Search Console, 2026-12-16).
    landing["services"] = [] if specialty else services.specialties_of(p["id"] for p in pilots)
    return render_template("pilots_landing.html", pilots=pilots, landing=landing,
                           seo=page_seo, hub=_directory_hub())


@app.route("/pilotes/specialite/<code>")
def pilots_by_specialty(code):
    if code not in dict(MISSION_TYPES):
        abort(404)
    pilots = services.search_pilots(mission_type=code, limit=100)
    return _render_landing(path=f"/pilotes/specialite/{code}", pilots=pilots,
                           specialty=_mission_label(code))


@app.route("/pilotes/pays/<slug>")
def pilots_by_country(slug):
    country = services.resolve_country_slug(slug)
    if not country:
        abort(404)
    pilots = services.pilots_in_place(country_names=country["names"])
    return _render_landing(path=f"/pilotes/pays/{slug}", pilots=pilots,
                           country=country["name"], country_slug=slug)


@app.route("/pays")
def countries_page():
    """Pays couverts : carte du monde + liste des pays ou des pilotes sont
    visibles, avec leur nombre. Un pays sans pilote visible n'apparait pas."""
    lang = getattr(g, "lang", i18n.DEFAULT)
    rows = services.covered_countries()
    for r in rows:
        r["label"] = i18n.country_name(r["name"], lang)
        r["flag"] = geoip.flag(r["iso"]) if r["iso"] else "🌐"
        r["url"] = url_for("pilots_by_country", slug=r["slug"])
    rows.sort(key=lambda r: (-r["n"], r["label"]))
    points = [{"lat": r["lat"], "lng": r["lng"], "n": r["n"], "pilots": r["pilots"],
               "companies": r["companies"], "schools": r["schools"],
               "name": r["label"], "url": r["url"]}
              for r in rows if r["lat"] is not None]
    return render_template(
        "countries.html", rows=rows, points=points, total=sum(r["n"] for r in rows),
        network=services.network_totals(rows),
        seo=seo.simple_page(lang, title_key="countries.h1", description_key="countries.lead"),
    )


@app.route("/pilotes/pays/<slug>/<city_slug>")
def pilots_by_city(slug, city_slug):
    country = services.resolve_country_slug(slug)
    city = country and services.resolve_city_slug(slug, city_slug)
    if country and not city:
        current = services.city_slug_from_legacy(slug, city_slug)
        if current:
            return redirect(url_for("pilots_by_city", slug=slug, city_slug=current), code=301)
    if not city:
        abort(404)
    pilots = services.pilots_in_place(country_names=country["names"], city_slug=city_slug)
    return _render_landing(path=f"/pilotes/pays/{slug}/{city_slug}", pilots=pilots,
                           country=country["name"], country_slug=slug, city=city["name"])


@app.route("/missions")
def missions_search():
    # Pilote de n'importe ou : par defaut on montre les missions de PARTOUT.
    # 'anywhere' (ou pays vide) = aucun filtre pays ; lat/lng servent au tri
    # par distance sans EXCLURE (strict_radius=False) sauf si 'near_only'.
    anywhere = _to_bool(request.args.get("anywhere", "0"))
    country = "" if anywhere else request.args.get("country", "").strip()
    geo = _resolve_near(country)
    params = {
        "country": country,
        "city": request.args.get("city", "").strip(),
        "mission_type": request.args.get("mission_type", "").strip(),
        "only_urgent": _to_bool(request.args.get("only_urgent", "0")),
        "anywhere": anywhere,
        **geo,
    }
    missions = services.search_missions(
        status="open", limit=LIST_MAX,
        country=params["country"], city=params["city"],
        mission_type=params["mission_type"], only_urgent=params["only_urgent"],
        lat=geo["lat"], lng=geo["lng"], radius_km=geo["radius_km"],
        strict_radius=geo["near_only"],
    )
    pg = _pages(len(missions), MISSIONS_PER_PAGE)
    shown = missions[pg["start"]:pg["stop"]]
    autotranslate.localize_missions(shown, getattr(g, "lang", i18n.DEFAULT))
    return render_template(
        "missions_search.html", missions=missions, shown=shown, pg=pg, params=params,
        map_center=_map_center(geo),
        seo=seo.missions_list(getattr(g, "lang", i18n.DEFAULT)),
    )


@app.route("/pilotes/<int:user_id>")
def pilot_detail(user_id):
    profile = services.get_pilot_profile(user_id)
    if not profile or profile.get("role") not in ("pilot", "both"):
        abort(404)
    # Liens professionnels : « Site web », « Avis Google » dans la langue de la page.
    for _link in profile.get("links") or []:
        _link["label"] = _link_label(_link["kind"])
    viewer_id = (g.user["id"] if getattr(g, "user", None) else 0)
    reveal = services.has_funded_relation(viewer_id, user_id)
    can_view_credentials = services.client_can_view_pilot_credentials(viewer_id, user_id)
    masked = profile["full_name"]   # nom complet public depuis le 2026-09-19
    public_name = profile["full_name"]
    # Apercu partage (og:image) : l'image de couverture d'abord (paysage, le
    # format que LinkedIn et Facebook affichent sans recadrer), sinon la photo
    # de profil, sinon la premiere realisation plutot que le logo generique.
    avatar_url = None
    for candidate in (profile.get("cover_path") or "", profile.get("avatar_path") or ""):
        if candidate.startswith("uploads/"):
            avatar_url = seo.CANONICAL_BASE + "/media/" + candidate[8:]
            break
    if not avatar_url:
        cover = services.portfolio_cover(user_id)
        if cover:
            avatar_url = seo.CANONICAL_BASE + "/media/" + cover
    page_seo = seo.pilot_profile(
        getattr(g, "lang", i18n.DEFAULT),
        name=public_name, city=profile.get("city") or "",
        country=profile.get("country") or "",
        headline=profile.get("headline") or "", bio=profile.get("bio") or "",
        rating=services.pilot_rating(user_id), image=avatar_url, user_id=user_id,
    )
    # Bio et forfaits traduits dans la langue de la page (cache seulement,
    # jamais d'appel reseau ici ; cf. autotranslate.localize_fields).
    _page_lang = getattr(g, "lang", i18n.DEFAULT)
    autotranslate.localize_fields([profile], ("bio",), _page_lang, profile.get("lang"))
    packages = autotranslate.localize_fields(
        services.list_pilot_packages(user_id, only_active=True),
        ("title", "description", "deliverables", *forfaits.TRANSLATED), _page_lang, profile.get("lang"))
    _service_cards(packages, profile)
    # Aperçu de son site web : même règle que le lien (toujours pour une
    # organisation, après une mission payée pour un pilote individuel).
    site = site_preview.for_profile(profile, reveal or profile.get("kind") in config.ORG_KINDS)
    if site:
        g.frame_src = site["frame_src"]
    portfolio = autotranslate.localize_titles(albums.tidy(services.list_portfolio_items(user_id)), _page_lang,
                                              profile.get("lang"))
    pilot_albums, loose = albums.split(user_id, portfolio)
    albums.localize(pilot_albums, _page_lang, profile.get("lang"))
    return render_template(
        "pilot_detail.html",
        pilot=profile,
        albums=pilot_albums, loose=loose,
        site=site,
        shared_projects=projects.of_user(user_id), licences=projects.LICENCES,
        hangar_open=config.HANGAR_ENABLED and hangar.get(user_id)["is_public"],
        pilot_unpayable=_pilot_unpayable(user_id),
        reviews=services.reviews_for(user_id),
        reveal_identity=reveal,
        can_view_credentials=can_view_credentials,
        insurance=services.insurance_state(profile),
        trust={
            "member_since": i18n.month_year(profile.get("created_at"), getattr(g, "lang", i18n.DEFAULT)),
            "response": services.pilot_response_time(user_id),
            "completed": services.pilot_completed_count(user_id),
            "active": services.activity_bucket(profile.get("last_seen_at")),
        },
        campaign=services.active_campaign_for(user_id),
        campaign_contributions=(lambda c: services.list_contributions(c["id"], 12) if c else [])(services.active_campaign_for(user_id)),
        contributions_open=_contributions_open_for(profile),
        contribution_presets=config.CONTRIBUTION_PRESETS,
        contribution_min=int(config.CONTRIBUTION_MIN), contribution_max=int(config.CONTRIBUTION_MAX),
        masked_name=masked,
        packages=packages,
        portfolio=portfolio,
        my_review_booking=services.reviewable_booking_for(viewer_id, user_id),
        view_token=_profile_view_token(user_id),
        feed_posts=feed.list_posts(viewer_id, author_id=user_id, limit=3, comments_per_post=0),
        followers=feed.follower_count(user_id),
        is_following=feed.is_following(viewer_id, user_id),
        seo=page_seo,
    )


@app.route("/espace/pilote/apercu-site", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=3, per_hour=10)
def site_preview_refresh():
    """Le membre redemande l'image de son site (il vient de le refaire, par exemple)."""
    if site_preview.sync(g.user["id"], force=True):
        flash(i18n.t("site.preparing", getattr(g, "lang", i18n.DEFAULT)), "success")
    return redirect(url_for("pilot_detail", user_id=g.user["id"]) + "#site")


def _service_images(profile):
    """Images d'illustration des services d'un pilote : ses réalisations en
    photo, sinon son image de couverture (celle du pilote ou celle par défaut)."""
    # Même forme que cover_path (« uploads/… ») : thumb() et media_full() la lisent.
    imgs = ["uploads/" + it["stored_filename"] for it in services.list_portfolio_items(profile["id"])
            if it.get("kind") == "image" and it.get("stored_filename")]
    return imgs or [profile.get("cover_path") or presets.default_cover(profile["id"])]


def _service_cards(packages, profile):
    """Ajoute à chaque forfait ses niveaux, son prix « à partir de » et une
    image (une réalisation différente par service quand il y en a assez)."""
    imgs = _service_images(profile)
    for i, p in enumerate(packages):
        p["tiers"] = forfaits.tiers(p)
        p["from_price"] = forfaits.from_price(p)
        p["image"] = imgs[i % len(imgs)]
    return packages


@app.route("/pilotes/<int:user_id>/albums/<int:album_id>")
def album_page(user_id, album_id):
    """Page publique d'un album de réalisations (albums.py)."""
    profile = services.get_pilot_profile(user_id)
    if not profile or profile.get("role") not in ("pilot", "both"):
        abort(404)
    lang = getattr(g, "lang", i18n.DEFAULT)
    items = autotranslate.localize_titles(albums.tidy(services.list_portfolio_items(user_id)), lang, profile.get("lang"))
    # Le pilote voit aussi un album resté à une seule photo ; le public, non.
    mine = getattr(g, "user", None) and g.user["id"] == user_id
    shown = albums.for_pilot(user_id, items) if mine else albums.split(user_id, items)[0]
    albums.localize(shown, lang, profile.get("lang"))
    album = next((a for a in shown if a["id"] == album_id), None)
    if not album:
        abort(404)
    autotranslate.localize_fields([album], ("description",), lang, profile.get("lang"))
    cover = album["cover"] if album["cover"] and album["cover"]["kind"] == "image" else None
    name = services.public_name(profile)
    return render_template(
        "album.html", pilot=profile, pilot_name=name, album=album,
        others=[a for a in shown if a["id"] != album_id and a["count"] >= albums.MIN_ITEMS][:6],
        seo=seo.album_page(
            lang, title=album["title_shown"], pilot_name=name, description=album["description_tr"]["text"],
            image=seo.CANONICAL_BASE + "/media/" + cover["stored_filename"] if cover else None,
            path=f"/pilotes/{user_id}/albums/{album_id}", count=album["count"]),
    )


@app.route("/pilotes/<int:user_id>/services/<int:package_id>")
def service_detail(user_id, package_id):
    """Page d'un service (un forfait), comme une place de marché de services :
    galerie, description, comparaison des niveaux, boîte de réservation."""
    profile = services.get_pilot_profile(user_id)
    if not profile or profile.get("role") not in ("pilot", "both") or profile.get("kind") == "shop":
        abort(404)
    _page_lang = getattr(g, "lang", i18n.DEFAULT)
    packages = autotranslate.localize_fields(
        services.list_pilot_packages(user_id, only_active=True),
        ("title", "description", "deliverables", *forfaits.TRANSLATED), _page_lang, profile.get("lang"))
    _service_cards(packages, profile)
    pkg = next((p for p in packages if p["id"] == package_id), None)
    if not pkg:
        abort(404)
    autotranslate.localize_fields([profile], ("bio",), _page_lang, profile.get("lang"))
    imgs = _service_images(profile)
    # La galerie commence par l'image de la carte du service.
    start = imgs.index(pkg["image"]) if pkg["image"] in imgs else 0
    gallery = (imgs[start:] + imgs[:start])[:8]
    rating = services.pilot_rating(user_id)
    image_url = None
    if gallery and str(gallery[0]).startswith("uploads/"):
        image_url = seo.CANONICAL_BASE + "/media/" + gallery[0][8:]
    page_seo = seo.service_page(
        _page_lang, title=pkg["title_tr"]["text"] if pkg.get("title_tr") else pkg["title"],
        pilot_name=profile["full_name"], description=pkg["description"],
        price=pkg["from_price"], currency=pkg.get("currency") or "",
        image=image_url, path=f"/pilotes/{user_id}/services/{package_id}", rating=rating)
    return render_template(
        "service_detail.html",
        pilot=profile, pkg=pkg, gallery=gallery,
        others=[p for p in packages if p["id"] != package_id],
        reviews=services.reviews_for(user_id, limit=6),
        pilot_unpayable=_pilot_unpayable(user_id),
        trust={
            "member_since": i18n.month_year(profile.get("created_at"), _page_lang),
            "response": services.pilot_response_time(user_id),
            "completed": services.pilot_completed_count(user_id),
            "active": services.activity_bucket(profile.get("last_seen_at")),
        },
        seo=page_seo,
    )


_VIEW_SALT = "profile-view-v1"
_VIEW_MIN_SECONDS = 2


def _profile_view_token(pilot_id):
    """Jeton signe glisse dans la fiche : la vue ne compte que si la page le
    renvoie, au moins 2 s apres l'affichage. None pour un robot ou le pilote."""
    me = getattr(g, "user", None)
    if (me and me["id"] == pilot_id) or _is_bot():
        return None
    from itsdangerous import URLSafeTimedSerializer
    return URLSafeTimedSerializer(config.SECRET_KEY, salt=_VIEW_SALT).dumps({"p": pilot_id})


@app.route("/pilotes/<int:user_id>/vue", methods=["POST"])
@security.rate_limit(per_minute=20, per_hour=300)
def pilot_view_beacon(user_id):
    """Compte une vue de fiche (hors robots, hors le pilote lui-meme). Rien
    n'est conserve sur le visiteur : ni cookie, ni adresse, ni identifiant."""
    from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
    try:
        data, ts = URLSafeTimedSerializer(config.SECRET_KEY, salt=_VIEW_SALT).loads(
            request.form.get("t") or "", max_age=1800, return_timestamp=True)
    except (BadSignature, SignatureExpired):
        return ("", 204)
    if data.get("p") != user_id or bots.signal_reason(request.headers):
        return ("", 204)
    age = (datetime.now(timezone.utc) - ts).total_seconds()
    me = getattr(g, "user", None)
    if age >= _VIEW_MIN_SECONDS and not (me and me["id"] == user_id):
        country = geoip.country_code(security.client_ip())
        services.bump_profile_view(
            user_id, country, services.profile_view_source(request.form.get("r") or None, request.host))
    return ("", 204)


# ---------------------------------------------------------------------------
# La reference du pilote : badge, QR code et CV (reference.py)
# Tout est deja public sur la fiche ; ces adresses servent a l'emporter ailleurs.
# ---------------------------------------------------------------------------

def _public_pilot_or_404(user_id: int) -> dict:
    profile = services.get_pilot_profile(user_id)
    if not profile or profile.get("role") not in ("pilot", "both"):
        abort(404)
    return profile


def _public_asset(body, mimetype: str, filename: str = "", max_age: int = 3600):
    resp = make_response(body)
    resp.headers["Content-Type"] = mimetype
    resp.headers["Cache-Control"] = f"public, max-age={max_age}"
    if filename:
        resp.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp


@app.route("/pilotes/<int:user_id>/badge.svg")
def pilot_badge_svg(user_id):
    import reference
    profile = _public_pilot_or_404(user_id)
    lang = reference.badge_lang(request.args.get("l"), profile.get("lang"))
    svg = reference.badge_svg(profile, services.insurance_state(profile), lang)
    return _public_asset(svg, "image/svg+xml; charset=utf-8")


@app.route("/pilotes/<int:user_id>/badge.png")
def pilot_badge_png(user_id):
    """Badge en PNG pour les signatures de courriel (Gmail et Outlook
    n'affichent pas le SVG)."""
    import reference
    profile = _public_pilot_or_404(user_id)
    lang = reference.badge_lang(request.args.get("l"), profile.get("lang"))
    return _public_asset(reference.badge_png(profile, services.insurance_state(profile), lang),
                         "image/png")


@app.route("/pilotes/<int:user_id>/qr.<fmt>")
def pilot_qr(user_id, fmt):
    import reference
    if fmt not in ("svg", "png"):
        abort(404)
    _public_pilot_or_404(user_id)
    url = reference.profile_url(seo.CANONICAL_BASE, user_id, "qr")
    name = f"aubepilot-{user_id}-qr.{fmt}" if request.args.get("dl") else ""
    if fmt == "svg":
        return _public_asset(reference.qr_svg(url), "image/svg+xml; charset=utf-8", name, 86400)
    return _public_asset(reference.qr_png(url), "image/png", name, 86400)


@app.route("/pilotes/<int:user_id>/cv.pdf")
@security.rate_limit(per_minute=10, per_hour=120)
def pilot_cv_pdf(user_id):
    import reference
    profile = _public_pilot_or_404(user_id)
    lang = reference.pdf_lang(request.args.get("l") or getattr(g, "lang", i18n.DEFAULT))
    titles = [it.get("title") for it in services.list_portfolio_items(user_id)]
    pdf = reference.cv_pdf(
        profile, services.insurance_state(profile), lang=lang, base_url=seo.CANONICAL_BASE,
        mission_label=lambda c: (i18n.t(f"mission.{c}", lang=lang) if i18n._T.get(f"mission.{c}")
                                 else _label(MISSION_TYPES, c, c)),
        drone_label=lambda c: _drone_label(c, lang),
        auth_label=lambda c: _auth_label(c, lang),
        portfolio_titles=titles, upload_dir=config.UPLOAD_DIR,
    )
    slug = re.sub(r"[^a-z0-9]+", "-", (profile.get("full_name") or "pilote").lower()).strip("-") or "pilote"
    resp = make_response(pdf)
    resp.headers["Content-Type"] = "application/pdf"
    resp.headers["Content-Disposition"] = f'inline; filename="cv-{slug[:40]}-aubepilot.pdf"'
    resp.headers["Cache-Control"] = "private, max-age=300"
    return resp


@app.route("/espace/badge-cv")
@auth.login_required
def pilot_reference():
    import reference
    if g.user["role"] not in ("pilot", "both"):
        return redirect(url_for("pilot_edit"))
    uid = g.user["id"]
    profile = services.get_pilot_profile(uid) or {}
    lang = getattr(g, "lang", i18n.DEFAULT)
    insurance = services.insurance_state(profile)
    base = seo.CANONICAL_BASE
    tr = reference.trust(profile, insurance)
    alt = (i18n.t("ref.badge_verified" if tr["verified"] else "ref.badge_member", lang=lang)
           + " · " + (profile.get("full_name") or ""))
    from markupsafe import escape as _esc
    badge_link = reference.profile_url(base, uid, "badge")
    # Signature de courriel : image PNG cliquable (copie « riche »).
    signature_html = (f'<a href="{badge_link}"><img src="{base}/pilotes/{uid}/badge.png?l={lang}" '
                      f'alt="{_esc(alt)}" width="{{w}}" height="72" style="border:0"></a>')
    from PIL import Image as _PILImage
    from io import BytesIO as _BytesIO
    with _PILImage.open(_BytesIO(reference.badge_png(profile, insurance, lang))) as _im:
        signature_html = signature_html.replace("{w}", str(_im.width // 2))
    # Site web : SVG (net a toutes les tailles).
    snippet = (f'<a href="{badge_link}" target="_blank" rel="noopener">'
               f'<img src="{base}/pilotes/{uid}/badge.svg?l={lang}" alt="{_esc(alt)}" height="72"></a>')
    return render_template(
        "pilot_reference.html",
        profile=profile,
        trust=tr,
        badge_src=url_for("pilot_badge_svg", user_id=uid, l=lang),
        signature_html=signature_html,
        snippet=snippet,
        link=reference.profile_url(base, uid, "lien"),
        linkedin_url=reference.linkedin_add_url(profile, base, lang) if tr["verified"] else "",
        cv_lang=reference.pdf_lang(lang),
        seo=_NOINDEX,
    )


# ---------------------------------------------------------------------------
# Le Hangar : structure 3D du pilote (hangar.py, static/js/hangar.js)
# ---------------------------------------------------------------------------

def _hangar_page(user_id: int, owner: bool):
    profile = _public_pilot_or_404(user_id)
    decor = hangar.get(user_id)
    items = hangar.list_items(user_id, public_only=not owner)
    lang = getattr(g, "lang", i18n.DEFAULT)
    avatar = thumbs.url(profile["avatar_path"], 320) if profile.get("avatar_path") else ""
    score = services.pilot_visibility(user_id)["score"] if owner else None
    for d in profile.get("drones") or []:
        d["category_label"] = _drone_label(d["category"], lang)
    data = hangar.scene(profile, decor, items, owner=owner, avatar=avatar, score=score)
    return render_template(
        "hangar.html", owner=owner, pilot=profile, decor=decor, items=items, scene=data, score=score,
        can_message=(profile.get("kind") or "pro") not in config.NO_MISSION_KINDS,
        styles=hangar.STYLES, walls=hangar.WALLS, floors=hangar.FLOORS, lights=hangar.LIGHTS,
        kinds=hangar.KINDS, statuses=hangar.STATUSES, limits=hangar,
        share_url=f"{seo.CANONICAL_BASE}/pilotes/{user_id}/hangar",
        aubeapp_url=config.AUBEAPP_URL, aubesite_url=config.AUBESITE_URL, aubedesign_url=config.AUBEDESIGN_URL,
        tools=config.HANGAR_TOOLS, gifts=hangar.gifts(profile),
        seo={"title": i18n.t("hgr.title_of", lang, name=data["sign"]) + " · AubePilot",
             "description": i18n.t("hgr.meta", lang, name=data["who"]), "robots": "noindex, follow"},
    )


def _hangar_owner() -> int:
    """Identifiant du propriétaire connecté ; 404 si le hangar est fermé, 403 sans profil pilote."""
    if not config.HANGAR_ENABLED:
        abort(404)
    if g.user["role"] not in ("pilot", "both"):
        abort(403)
    return g.user["id"]


@app.route("/espace/hangar")
@auth.login_required
def my_hangar():
    if config.HANGAR_ENABLED and g.user["role"] not in ("pilot", "both"):
        return redirect(url_for("pilot_edit"))
    return _hangar_page(_hangar_owner(), owner=True)


@app.route("/pilotes/<int:user_id>/hangar")
def pilot_hangar(user_id):
    if not config.HANGAR_ENABLED or not hangar.get(user_id)["is_public"]:
        abort(404)
    return _hangar_page(user_id, owner=False)


@app.route("/internal/membre", methods=["POST"])
def internal_member():
    """AubeApp demande si une adresse AubeMail est celle d'un pilote, d'une
    entreprise ou d'une ecole VERIFIE (brevet ou justificatif valide par
    l'admin, non expire) : ces comptes ont une application gratuite. Les autres
    repondent non. Meme cle que les appels a AubeMail."""
    key = config.AUBE_INTERNAL_API_KEY
    if not config.HANGAR_ENABLED or not key:
        abort(404)
    if not hmac.compare_digest(request.headers.get("X-Aube-Internal-Key", "").encode(), key.encode()):
        abort(403)
    email = str((request.get_json(silent=True) or {}).get("courriel") or "").strip().lower()
    row = db.fetchone("SELECT 1 FROM users WHERE lower(email)=? AND role IN ('pilot', 'both') "
                      "AND is_verified=1 AND deleted_at IS NULL", (email,))
    return jsonify(membre=bool(email and row))


@app.route("/espace/hangar/decor", methods=["POST"])
@auth.login_required
def hangar_decor():
    hangar.save_decor(_hangar_owner(), request.form)
    if request.headers.get("X-Requested-With") == "fetch":   # enregistré à chaque choix
        return "", 204
    return redirect(url_for("my_hangar") + "#decor")


@app.route("/espace/hangar/public", methods=["POST"])
@auth.login_required
def hangar_public():
    hangar.set_public(_hangar_owner(), bool(request.form.get("is_public")))
    return redirect(url_for("my_hangar") + "#vitrine")


@app.route("/espace/hangar/projet", methods=["POST"])
@app.route("/espace/hangar/projet/<int:item_id>", methods=["POST"])
@auth.login_required
def hangar_item(item_id=None):
    uid, lang = _hangar_owner(), getattr(g, "lang", i18n.DEFAULT)
    fields, error = hangar.validate_item(request.form)
    if error:
        flash(i18n.t(error, lang), "error")
    elif item_id is None:
        item_id = hangar.add_item(uid, fields)
        if item_id is None:
            flash(i18n.t("hgr.err_full", lang, n=hangar.MAX_ITEMS), "error")
    elif not hangar.update_item(item_id, uid, fields):
        abort(404)
    return redirect(url_for("my_hangar") + (f"#projet-{item_id}" if item_id else "#projets"))


@app.route("/espace/hangar/projet/<int:item_id>/supprimer", methods=["POST"])
@auth.login_required
def hangar_item_delete(item_id):
    if not hangar.delete_item(item_id, _hangar_owner()):
        abort(404)
    return redirect(url_for("my_hangar") + "#projets")


@app.route("/pilotes/<int:user_id>/avis", methods=["POST"])
@auth.login_required
def pilot_review(user_id):
    profile = services.get_pilot_profile(user_id)
    if not profile or profile.get("role") not in ("pilot", "both"):
        abort(404)
    booking = services.reviewable_booking_for(g.user["id"], user_id)
    if not booking:
        flash(i18n.t("fl.review_needs_mission", getattr(g, "lang", i18n.DEFAULT)), "error")
        return redirect(url_for("pilot_detail", user_id=user_id))
    services.add_review(
        booking_id=booking["id"],
        author_user_id=g.user["id"],
        target_user_id=user_id,
        rating=_to_int(request.form.get("rating"), 5) or 5,
        comment=(request.form.get("comment") or "").strip(),
    )
    flash(i18n.t("fl.review_thanks", getattr(g, "lang", i18n.DEFAULT)), "success")
    return redirect(url_for("pilot_detail", user_id=user_id) + "#avis")


@app.route("/missions/<int:mission_id>")
def mission_detail(mission_id):
    mission = services.get_mission(mission_id)
    if not mission:
        abort(404)
    user = getattr(g, "user", None)
    # Demande privee : seuls le client, le pilote vise et l'admin la voient.
    if mission.get("is_private") and not (user and (
            user["id"] == mission["client_user_id"]
            or user["id"] == mission.get("targeted_pilot_id")
            or user.get("is_admin"))):
        abort(404)
    all_bids = mission.get("bids") or []
    is_client = bool(user and user["id"] == mission["client_user_id"])
    my_bid = None
    if user and not is_client:
        for b in all_bids:
            if b["pilot_user_id"] == user["id"]:
                my_bid = b
                break
    has_my_bid = my_bid is not None

    # Historique de revisions :
    #   - cote pilote : son propre devis
    #   - cote client : tous les devis (pour comprendre l'evolution)
    bid_revisions = {}
    if is_client:
        for b in all_bids:
            revs = services.list_bid_revisions(b["id"])
            if revs:
                bid_revisions[b["id"]] = revs
    elif my_bid:
        revs = services.list_bid_revisions(my_bid["id"])
        if revs:
            bid_revisions[my_bid["id"]] = revs

    # Fil de discussion pre-booking : client <-> chaque pilote ayant
    # soumis un devis (cote client), ou pilote <-> client (cote pilote).
    threads = {}
    if user:
        if is_client:
            for b in all_bids:
                threads[b["pilot_user_id"]] = services.thread(
                    mission_id, user["id"], b["pilot_user_id"],
                )
        elif has_my_bid:
            threads[mission["client_user_id"]] = services.thread(
                mission_id, user["id"], mission["client_user_id"],
            )
    # Pilote sans devis (pays sans versement Stripe, compte pas encore verifie,
    # simple question) : il peut ecrire au client d'une mission ouverte a tous.
    can_write_client = bool(
        user and not is_client and not has_my_bid
        and (services.can_write_first(mission_id, user["id"], mission["client_user_id"])
             or services.can_message(mission_id, user["id"], mission["client_user_id"]))
        and not services.is_blocked_between(user["id"], mission["client_user_id"]))
    if can_write_client:
        threads[mission["client_user_id"]] = services.thread(
            mission_id, user["id"], mission["client_user_id"])

    # Loi 101 / 96 : client ou chantier au Quebec = devis en francais. Le pilote
    # qui regarde ne compte pas : un Montrealais qui repond a un client chilien
    # n'a pas a lui ecrire en francais (2026-12-16).
    client_party = db.fetchone(
        "SELECT country, city FROM users WHERE id=?",
        (mission["client_user_id"],),
    )
    french_only = services.contract_french_only([
        dict(client_party) if client_party else None,
        mission,
    ])

    # Reservation issue d'un devis accepte (pour lier vers le suivi de mission)
    bookings_by_bid = {}
    if is_client:
        for b in all_bids:
            if b["status"] == "accepted":
                bk = services.get_booking_by_bid(b["id"])
                if bk:
                    bookings_by_bid[b["id"]] = bk
    elif my_bid and my_bid["status"] == "accepted":
        bk = services.get_booking_by_bid(my_bid["id"])
        if bk:
            bookings_by_bid[my_bid["id"]] = bk

    autotranslate.localize_missions([mission], getattr(g, "lang", i18n.DEFAULT))
    mission_seo = seo.mission_posting(
        getattr(g, "lang", i18n.DEFAULT),
        mission={**mission, "title": mission["title_tr"]["text"],
                 "description": mission["description_tr"]["text"],
                 "country": i18n.country_name(mission.get("country") or "", getattr(g, "lang", i18n.DEFAULT))},
        mission_type_label=_mission_label(mission.get("mission_type") or ""),
        url=seo.lang_url(f"/missions/{mission_id}", getattr(g, "lang", i18n.DEFAULT)),
    )
    return render_template(
        "mission_detail.html",
        mission=mission,
        has_my_bid=has_my_bid,
        is_client=is_client,
        my_bid=my_bid,
        bid_count=len(all_bids),
        bid_revisions=bid_revisions,
        threads=threads,
        can_write_client=can_write_client,
        french_only=french_only,
        bookings_by_bid=bookings_by_bid,
        bid_tax_note=_bid_tax_note(user, mission),
        vat_choice=_vat_choice(user, mission),
        seo=mission_seo,
        suivi=mission_suivi.stats(mission),
        questions=mission_suivi.questions(mission_id) if not mission.get("is_private") else [],
        responders=mission_suivi.participants(mission_id) if is_client else [],
        chosen_pilot=(db.fetchone("SELECT id, full_name FROM users WHERE id=?", (mission["chosen_pilot_id"],))
                      if mission.get("chosen_pilot_id") else None),
    )


def _own_vat_choice():
    """Choix du pilote sur le devis : ajouter sa TVA (True), non (False),
    pas de question posee (None)."""
    return {"add": True, "none": False}.get(request.form.get("own_vat"))


def _vat_choice(user, mission: dict, client: "dict | None" = None, place_unknown: bool = False):
    """Menu « ajouter ma TVA ? » du formulaire de devis d'un pilote inscrit
    hors du Canada : {label, add}. None quand la question ne se pose pas.
    `place_unknown` : le lieu se choisit dans le meme formulaire."""
    if not user or user.get("role") not in ("pilot", "both"):
        return None
    party = services.pilot_tax_party(user["id"])
    line = taxes.own_vat_line(party)
    if not line or (not place_unknown and (not mission.get("country") or taxes.is_canada(mission["country"]))):
        return None
    if client is None and mission.get("client_user_id"):
        client = services.pilot_tax_party(mission["client_user_id"])
    add = taxes.vat_default(party, mission, client)
    if request.method == "POST":
        add = _own_vat_choice() if _own_vat_choice() is not None else add
    elif mission.get("id"):
        mine = db.fetchone("SELECT taxes FROM bids WHERE mission_id=? AND pilot_user_id=?",
                           (mission["id"], user["id"]))
        if mine:
            add = any(l.get("code") in ("VAT", "SALES") for l in taxes.loads(mine["taxes"]))
    return {"label": taxes.rates_label([line], _tax_label, comma=getattr(g, "lang", i18n.DEFAULT) == "fr"),
            "add": add}


def _bid_tax_note(user, mission: dict, client: "dict | None" = None) -> str:
    """Phrase sous le prix du formulaire de devis : pour un pilote etabli au
    Canada, les taxes qui s'ajouteront pour le client (taxes.mission_taxes)
    ou le rappel qu'il n'a declare aucun numero ; pour tout pilote, la TVP
    que la plateforme percevra. Vide ailleurs."""
    if not user or user.get("role") not in ("pilot", "both"):
        return ""
    lang = getattr(g, "lang", i18n.DEFAULT)
    party = services.pilot_tax_party(user["id"])
    if client is None and mission.get("client_user_id"):
        client = services.pilot_tax_party(mission["client_user_id"])
    preview = taxes.mission_taxes(100, party, mission, client)
    own = [l for l in preview["lines"] if l.get("by") != "platform"]
    collected = [l for l in preview["lines"] if l.get("by") == "platform"]
    notes = []
    if taxes.is_canada(user.get("country")):
        if not (party.get("gst_number") or party.get("qst_number")):
            notes.append(i18n.t("tax.bid_none", lang))
        elif own:
            notes.append(i18n.t("tax.bid_added", lang, taxes=taxes.rates_label(
                own, _tax_label, comma=lang == "fr")))
    elif taxes.vat_country(user.get("country")) and not taxes.own_vat_line(party):
        notes.append(i18n.t("tax.vat_missing", lang))
    if collected:
        notes.append(i18n.t("tax.bid_pst", lang, taxes=taxes.rates_label(
            collected, _tax_label, comma=lang == "fr")))
    return " ".join(notes)


# ---------------------------------------------------------------------------
# Authentification
# ---------------------------------------------------------------------------

@app.route("/inscription", methods=["GET", "POST"])
@security.rate_limit(per_minute=6, per_hour=40, methods=("POST",))
def register():
    mission = request.args.get("mission") == "1"
    target = _mission_target(request.args) if mission else {}
    if request.method == "POST":
        username = auth.normalize_username(request.form.get("username") or "")
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm") or ""
        full_name = (request.form.get("full_name") or "").strip()
        role = request.form.get("role") or "client"
        country = (request.form.get("country") or "").strip()
        city = (request.form.get("city") or "").strip()
        phone = (request.form.get("phone") or "").strip()
        # Adresse de secours du compte AubeMail (optionnelle). Sans elle, « mot
        # de passe oublie » ne peut rien envoyer : AubePilot n'a pas de reset a
        # lui, il renvoie vers AubeMail. Validee ici pour la forme, par AubeMail
        # pour le reste (jetable, deja partagee) AVANT toute creation.
        recovery_email = (request.form.get("recovery_email") or "").strip()[:254]
        if recovery_email and (
            not re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", recovery_email)
            or recovery_email.lower().endswith("@aubemail.com")
        ):
            flash(i18n.t("tpl.recovery_email_refused", getattr(g, "lang", i18n.DEFAULT)), "error")
            return _register_page(2)
        lat = _to_float(request.form.get("lat"))
        lng = _to_float(request.form.get("lng"))

        # Pas de position GPS fournie mais une ville / un pays -> on geocode pour
        # que le pilote apparaisse sur la carte (mise en relation mondiale, pas
        # seulement Montreal). Non bloquant : si le geocodage echoue, on ouvre
        # quand meme le compte (juste pas de marqueur tant que la position manque).
        if (lat is None or lng is None) and (city or country):
            try:
                _g = geocode.lookup(city or country, country,
                                    getattr(g, "lang", i18n.DEFAULT))
                if _g and _g.get("lat") is not None and _g.get("lng") is not None:
                    lat, lng = _g["lat"], _g["lng"]
            except Exception:
                pass

        if role not in ("client", "pilot", "both"):
            role = "client"
        kind = _profile_kind(request.form.get("kind")) or "pro"
        if not username or not password or not full_name:
            flash(i18n.t("fl.register_required", getattr(g, "lang", i18n.DEFAULT)), "error")
            return _register_page(2)
        # CGU art. 3 : majorite + acceptation des CGU et de la politique de
        # confidentialite, AVANT de creer quoi que ce soit (compte AubeMail compris).
        if request.form.get("accept_terms") != "1":
            flash(i18n.t("register.err_terms", getattr(g, "lang", i18n.DEFAULT)), "error")
            return _register_page(3)

        # L'identifiant devient un compte systeme + une adresse @aubemail.com :
        # AubeMail n'accepte que [A-Za-z0-9_]. On refuse donc ici, avec un message
        # clair, plutot que de laisser echouer le provisionnement plus loin (un
        # « sophie.tremblay » aurait ete accepte par le formulaire puis rejete).
        if not re.fullmatch(r"[a-z0-9_]{3,32}", username):
            flash(i18n.t("fl.username_rules_aubemail", getattr(g, "lang", i18n.DEFAULT)), "error")
            return _register_page(2)
        if password != confirm:
            flash(i18n.t("fl.passwords_mismatch", getattr(g, "lang", i18n.DEFAULT)), "error")
            return _register_page(2)
        if db.fetchone("SELECT 1 FROM users WHERE username=?", (username,)):
            flash(i18n.t("fl.username_taken", getattr(g, "lang", i18n.DEFAULT)), "error")
            return _register_page(2)

        # Inscriptions refusees depuis certains pays (cf. config).
        if country and country.strip().lower() in config.BLOCKED_REGISTRATION_COUNTRIES:
            log.warning("inscription refusee (pays bloque=%r) ip=%s", country, request.remote_addr)
            flash(i18n.t("fl.country_blocked", getattr(g, "lang", i18n.DEFAULT)), "error")
            return _register_page(2)

        # Anti-robot 1 : piege « honeypot ». Champ cache aux humains (hors
        # ecran, aria-hidden). Un robot qui remplit tous les champs le remplit
        # aussi -> on refuse en silence (le bot croit avoir reussi).
        if (request.form.get("website_confirm") or "").strip():
            log.warning("inscription honeypot declenchee ip=%s", request.remote_addr)
            return _register_page(3)

        # Anti-robot 2 : AubeCaptcha. Inerte tant qu'aucune sitekey/secret
        # n'est configuree (variables d'env) -> inscription inchangee. Une fois
        # les cles posees, un jeton valide resolu sur notre domaine est exige.
        if config.AUBECAPTCHA_SITEKEY and config.AUBECAPTCHA_SECRET:
            import aubecaptcha
            ok_cap, raison = aubecaptcha.verifier(
                request.form.get("aubecaptcha-token"),
                hote_attendu="pilot.aubeetoilee.com",
            )
            if not ok_cap:
                log.warning("aubecaptcha refuse a l'inscription : %s", raison)
                flash(i18n.t("register.captcha_failed", getattr(g, "lang", i18n.DEFAULT)), "error")
                return _register_page(3)

        # SECURITE : si l'identifiant correspond a un compte systeme AubeMail
        # (mot de passe gere par PAM, prod Linux), l'inscription ne doit PAS
        # provisionner un profil et ouvrir une session sans preuve que la
        # personne detient ce compte. Sinon, un attaquant reclame l'identite
        # AubeMail de quelqu'un d'autre (qui n'a pas encore de profil AubePilot)
        # et se retrouve connecte sous son nom. On EXIGE donc que le mot de
        # passe AubeMail fourni soit valide. (No-op en dev/macOS : pas de PAM.)
        existing_aubemail = auth.password_managed_by_aubemail(username)
        if existing_aubemail and not auth.authenticate(username, password):
            flash(i18n.t("fl.aubemail_account_exists", getattr(g, "lang", i18n.DEFAULT)), "error")
            return _register_page(2)

        # Une nouvelle identite cree d'abord un VRAI compte AubeMail : c'est
        # l'identite et le mot de passe partages de tout l'ecosysteme Aube (le
        # nom saisi devient le display_name / nom public). create_user detecte
        # ensuite le compte systeme et ne garde pas de mot de passe local. Si
        # AubeMail refuse (mdp < 8 car., trop faible, = identifiant) ou est
        # injoignable, on n'ouvre PAS de compte AubePilot orphelin. Inerte si
        # AUBE_INTERNAL_API_KEY absente (dev/tests) -> comportement local inchange.
        # Un compte PAM/AubeMail deja existant et authentifie ci-dessus ne doit
        # surtout pas etre reprovisionne : cela pourrait echouer ou modifier un
        # vrai compte alors que seule la creation du profil AubePilot est voulue.
        prov = None  # rempli si AubeMail provisionne le compte (codes de recuperation)
        if not config.ALLOW_LOCAL_ACCOUNTS and not existing_aubemail:
            import aubemail_client
            prov = aubemail_client.provision_account(
                username=username, password=password, display_name=full_name,
                source="aubepilot", lang=getattr(g, "lang", None),
                # Trace de la personne (pas du service) pour l alerte admin
                # et le journal des inscriptions cote AubeMail.
                client_ip=security.client_ip(),
                user_agent=request.user_agent.string,
                recovery_email=recovery_email or None,
            )
            if not prov["ok"] and prov.get("field") == "recovery_email":
                # Seule l'adresse de secours est refusee : rien n'a ete cree,
                # la personne corrige et renvoie le formulaire.
                log.info("inscription : secours refuse par AubeMail (%s) pour %r",
                         prov.get("reason"), username)
                flash(i18n.t("tpl.recovery_email_refused", getattr(g, "lang", i18n.DEFAULT)), "error")
                return _register_page(2)
            if not prov["ok"]:
                log.error("inscription REFUSEE : provision AubeMail KO (%s) pour %r",
                          prov.get("reason"), username)
                flash(i18n.t("fl.aubemail_provision_failed", getattr(g, "lang", i18n.DEFAULT)), "error")
                return _register_page(2)

        try:
            user_id = auth.create_user(
                username=username, password=password, full_name=full_name,
                role=role, country=country, city=city, phone=phone, lat=lat, lng=lng,
                kind=kind,
                # En prod le mot de passe vient du compte AubeMail existant ou
                # provisionne juste au-dessus. Ne jamais en conserver une copie
                # locale, meme si la propagation PAM prend quelques secondes.
                external_password=not config.ALLOW_LOCAL_ACCOUNTS,
            )
            db.execute(
                "UPDATE users SET terms_version=?, terms_accepted_at=datetime('now') WHERE id=?",
                (config.TERMS_VERSION, user_id),
            )
            from flask import session as flask_session
            _src = clean_signup_source(flask_session.pop(SIGNUP_SRC_KEY, None))
            if _src:
                db.execute("UPDATE users SET signup_source=? WHERE id=?", (_src, user_id))
            if role in ("pilot", "both") and kind in config.ORG_KINDS:
                # Une ORGANISATION (entreprise, ecole, boutique) s'affiche sous
                # sa raison sociale, pas sous un nom masque : on initialise avec
                # le nom saisi + les champs propres aux organismes (site web,
                # offres proposees), modifiables ensuite dans le profil.
                services.upsert_pilot_profile(
                    user_id,
                    # Nom de l'organisation saisi a part (depuis le 2026-10-05) ;
                    # le nom de la personne reste le repli.
                    business_name=(request.form.get("business_name") or "").strip()[:120] or full_name,
                    portfolio_url=(request.form.get("website") or "").strip()[:300] or None,
                    school_programs=(request.form.get("school_programs") or "").strip()[:2000] or None,
                )
            if role in ("pilot", "both"):
                site_preview.sync(user_id)
                _ping_index([f"/pilotes/{user_id}", "/pilotes"])
        except auth.AubeMailRequiredError:
            flash(i18n.t("fl.aubemail_account_missing", getattr(g, "lang", i18n.DEFAULT)), "error")
            return _register_page(2)
        except auth.InvalidUsernameError:
            # Filet : la route valide deja en amont, mais le garde-fou central
            # de create_user protege tous les autres chemins d'appel.
            flash(i18n.t("fl.username_rules", getattr(g, "lang", i18n.DEFAULT)), "error")
            return _register_page(2)
        token = auth.create_session(user_id, request.user_agent.string, request.remote_addr or "")
        # Codes de recuperation AubeMail rendus par la creation du compte : a
        # montrer UNE fois. Ils transitent par la session Flask (cookie signe,
        # quelques secondes, vides a l'affichage) jusqu'a /espace/codes-aubemail.
        codes = list((prov or {}).get("recovery_codes") or [])
        if codes:
            from flask import session as flask_session
            flask_session["aubemail_recovery_codes"] = codes[:20]
            flask_session["aubemail_recovery_email"] = recovery_email or ""
            flask_session["aubemail_recovery_verify_sent"] = bool(prov.get("recovery_verify_sent"))
            dest = url_for("aubemail_recovery_codes", mission=1 if mission else None, **target)
        else:
            dest = url_for("mission_create" if mission else "dashboard", **target)
        resp = make_response(redirect(dest))
        resp.set_cookie(SESSION_COOKIE_NAME, token, httponly=True, samesite="Lax",
                        secure=app.config.get("SESSION_COOKIE_SECURE", False),
                        max_age=auth.session_cookie_max_age(True))
        flash(i18n.t("fl.welcome", getattr(g, "lang", i18n.DEFAULT)), "success")
        return resp
    # Arrivee depuis un courriel ou une invitation : ?pays=BR preselectionne
    # le pays (la personne peut le changer). Code ISO2 inconnu : rien.
    preset = {}
    country = _country_from_iso(request.args.get("pays"))
    if not country and request.args.get("country") in COUNTRIES:
        country = request.args["country"]
    if country:
        preset["country"] = country
        preset["city"] = request.args.get("city", "").strip()[:100]
    return _register_page(1, preset=preset)


def _country_from_iso(code) -> str:
    """'br' / 'BR' -> 'Brésil' (nom tel que stocke, config.COUNTRIES), ou ''."""
    code = str(code or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{2}", code):
        return ""
    name = geoip.country_fr(code)
    return name if name in COUNTRIES else ""


@app.route("/espace/codes-aubemail")
@auth.login_required
def aubemail_recovery_codes():
    """Affiche UNE fois les codes de recuperation AubeMail recus a la creation
    du compte (puis les retire de la session). Sans codes en attente, renvoie
    au tableau de bord : la page n'est pas un endroit ou revenir les lire."""
    from flask import session as flask_session
    codes = flask_session.pop("aubemail_recovery_codes", None) or []
    email = flask_session.pop("aubemail_recovery_email", "") or ""
    verify_sent = bool(flask_session.pop("aubemail_recovery_verify_sent", False))
    dest = _mission_url() if request.args.get("mission") == "1" else url_for("dashboard")
    if not codes:
        return redirect(dest)
    resp = make_response(render_template(
        "aubemail_recovery_codes.html", codes=codes, recovery_email=email,
        verify_sent=verify_sent, continue_url=dest))
    # Jamais en cache : ce sont des secrets a usage unique.
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/connexion", methods=["GET", "POST"])
@security.rate_limit(per_minute=12, per_hour=120)
def login():
    next_url = security.safe_next(
        request.args.get("next") or request.form.get("next"),
        fallback=url_for("dashboard"),
    )
    if request.method == "POST":
        username = auth.normalize_username(request.form.get("username") or "")
        password = request.form.get("password") or ""
        if not auth.authenticate(username, password):
            flash(i18n.t("login.bad_credentials", g.lang), "error")
            return _login_page(next_url)
        # Si le compte AubeMail existe mais pas encore le profil AubePilot,
        # on le cree a la volee — cas d'un user qui se cree sur AubeMail
        # puis vient ici pour la 1ere fois.
        row = db.fetchone("SELECT id, deleted_at FROM users WHERE username=?", (username,))
        if row and row["deleted_at"]:
            flash(i18n.t("fl.account_deleted", getattr(g, "lang", i18n.DEFAULT)), "error")
            return _login_page(next_url)
        if not row:
            email = auth.normalize_email(username, None)
            cur = db.execute(
                "INSERT INTO users (username, email, full_name, role) "
                "VALUES (?, ?, ?, 'client')",
                (username, email, username),
            )
            row = {"id": cur.lastrowid}
        # Rotation de session : on nettoie tout etat anonyme (CSRF token, etc)
        # avant de poser la nouvelle session authentifiee. Defense anti session
        # fixation : un token CSRF qui aurait fuite avant le login devient
        # inutilisable.
        from flask import session as flask_session
        flask_session.clear()
        # Connexion automatique (case cochee par defaut) : session d'un an,
        # prolongee a chaque visite. Decochee (ordinateur partage) : cookie
        # sans duree, qui tombe avec le navigateur.
        remember = request.form.get("remember") == "1"
        token = auth.create_session(row["id"], request.user_agent.string, request.remote_addr or "",
                                    persistent=remember)
        resp = make_response(redirect(next_url))
        resp.set_cookie(SESSION_COOKIE_NAME, token, httponly=True, samesite="Lax",
                        secure=app.config.get("SESSION_COOKIE_SECURE", False),
                        max_age=auth.session_cookie_max_age(remember))
        return resp
    return _login_page(next_url)


@app.route("/deconnexion", methods=["POST", "GET"])
def logout():
    auth.revoke_session(request.cookies.get(SESSION_COOKIE_NAME))
    resp = make_response(redirect(url_for("index")))
    resp.delete_cookie(SESSION_COOKIE_NAME)
    return resp


# ---------------------------------------------------------------------------
# Espace utilisateur
# ---------------------------------------------------------------------------

# Carte de bienvenue des nouveaux pilotes, entreprises et écoles (Mon espace) :
# ce qu'ils peuvent faire ici, un lien par chose. Montrée les 14 premiers jours,
# jusqu'à « C'est noté » (cookie, pas de colonne en base). Demande de Nicolas du 2026-12-27.
WELCOME_COOKIE = "ap_bienvenue"
WELCOME_DAYS = 14


def _welcome_card(user):
    if request.cookies.get(WELCOME_COOKIE) == "vu":
        return None
    try:
        created = datetime.fromisoformat(str(user.get("created_at") or "")[:19])
    except ValueError:
        return None
    if datetime.now(timezone.utc).replace(tzinfo=None) - created > timedelta(days=WELCOME_DAYS):
        return None
    return {"payable": payments.country_is_payable(user.get("country") or ""),
            "verified": bool(user.get("is_verified")), "aubesite": config.AUBESITE_URL}


@app.route("/espace/bienvenue/fermer", methods=["POST"])
@auth.login_required
def welcome_close():
    resp = make_response(redirect(url_for("dashboard")))
    resp.set_cookie(WELCOME_COOKIE, "vu", max_age=365 * 86400, httponly=True, samesite="Lax",
                    secure=app.config.get("SESSION_COOKIE_SECURE", False))
    return resp


@app.route("/espace")
@auth.login_required
def dashboard():
    user = g.user
    is_pilot = user["role"] in ("pilot", "both")
    is_client = user["role"] in ("client", "both")
    return render_template(
        "dashboard.html",
        is_pilot=is_pilot,
        is_client=is_client,
        welcome=_welcome_card(user) if is_pilot else None,
        my_pilot_profile=services.get_pilot_profile(user["id"]) if is_pilot else None,
        my_missions=services.list_missions_by_client(user["id"]) if is_client else [],
        my_bids=services.list_missions_by_pilot(user["id"]) if is_pilot else [],
        my_requests=services.list_requests_for_pilot(user["id"]) if is_pilot else [],
        my_opportunities=services.opportunities_for_user(user, getattr(g, "lang", i18n.DEFAULT), limit=4) if is_pilot else [],
        my_bookings=services.list_bookings_for(user["id"]),
        unread=services.unread_count(user["id"]),
        admin_new_messages=(services.count_contact_messages("new")
                            if user.get("is_admin") else 0),
        admin_pending_certs=(services.count_certifications_pending()
                             if user.get("is_admin") else 0),
        admin_pending_insurances=(services.count_insurances_pending()
                                  if user.get("is_admin") else 0),
        admin_open_reports=(services.count_reports_open()
                            if user.get("is_admin") else 0),
        portfolio_count=len(services.list_portfolio_items(user["id"])) if is_pilot else 0,
        vis=services.pilot_visibility(user["id"]) if is_pilot else None,
        profile_views=services.profile_view_counts(user["id"]) if is_pilot else None,
        stats=(services.pilot_stats(user["id"], request.args.get("stats", "all"),
                                    getattr(g, "lang", i18n.DEFAULT))
               if is_pilot else None),
    )


# ---------------------------------------------------------------------------
# Parametres du compte
# ---------------------------------------------------------------------------

def _settings_context():
    uid = g.user["id"]
    user = dict(db.fetchone("SELECT * FROM users WHERE id=?", (uid,)) or g.user)
    return {
        "user": user,
        "is_pilot": user["role"] in ("pilot", "both"),
        "is_client": user["role"] in ("client", "both"),
        "name_locked": services.is_identity_locked(uid),
        "password_managed_elsewhere": auth.password_managed_by_aubemail(user["username"]),
        "sessions": services.list_sessions(uid, auth.current_sid()),
        "deletion_blockers": services.account_deletion_blockers(uid),
        "blocked_users": services.list_blocked_users(uid),
    }


# Retours des usagers : idées d'amélioration et problèmes, envoyés depuis
# l'espace. Rangés avec les messages de /contact (boîte /admin/messages, même
# réponse par courriel) ; l'usager retrouve ses envois et nos réponses ici.
FEEDBACK_KINDS = ("idea", "bug", "other")
FEEDBACK_LABELS_FR = {"idea": "Idée d'amélioration", "bug": "Problème rencontré", "other": "Autre commentaire"}


def _feedback_context(form: dict) -> dict:
    lang = getattr(g, "lang", i18n.DEFAULT)
    return {
        "kinds": [(k, i18n.t(f"fb.kind_{k}", lang)) for k in FEEDBACK_KINDS],
        "form": {"kind": form.get("kind") or "idea", "page": form.get("page") or "",
                 "message": form.get("message") or ""},
        "history": services.list_user_feedback(g.user["id"]),
        "kind_by_topic": {services.FEEDBACK_PREFIX + FEEDBACK_LABELS_FR[k]: i18n.t(f"fb.kind_{k}", lang)
                          for k in FEEDBACK_KINDS},
    }


@app.route("/espace/avis", methods=["GET"])
@auth.login_required
def feedback_page():
    return render_template("feedback.html", **_feedback_context(
        {"page": (request.args.get("page") or "")[:300]}))


@app.route("/espace/avis", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=3, per_hour=15)
def feedback_submit():
    lang = getattr(g, "lang", i18n.DEFAULT)
    user = g.user
    form = {k: (request.form.get(k) or "").strip() for k in ("kind", "page", "message")}
    errors = []
    if form["kind"] not in FEEDBACK_KINDS:
        errors.append(i18n.t("fb.err_kind", lang))
    if len(form["message"]) < 10:
        errors.append(i18n.t("fl.contact_err_short", lang))
    if len(form["message"]) > 5000:
        errors.append(i18n.t("fl.contact_err_long", lang))
    if errors:
        for e in errors:
            flash(e, "error")
        return render_template("feedback.html", **_feedback_context(form)), 400
    topic = services.FEEDBACK_PREFIX + FEEDBACK_LABELS_FR[form["kind"]]
    body = form["message"]
    if form["page"]:
        body += "\n\nPage : " + form["page"][:300]
    body += f"\n\nLangue du site : {lang} · rôle : {user['role']}"
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "")
    name = user.get("full_name") or user["username"]
    email = user.get("email") or ""
    msg_id = services.create_contact_message(name=name, email=email, topic=topic,
                                             body=body, user_id=user["id"], ip=ip)
    if mailer.send_contact_message(to=CONTACT_EMAIL, name=name, email=email, topic=topic,
                                   body=body, user={"id": user["id"], "username": user["username"]},
                                   ip=ip, async_=False):
        services.mark_contact_notified(msg_id)
    security.audit(user["id"], "feedback", target=str(msg_id), payload={"kind": form["kind"]})
    flash(i18n.t("fb.sent", lang), "success")
    return redirect(url_for("feedback_page"))


@app.route("/espace/parametres")
@auth.login_required
def settings():
    return render_template("settings.html", **_settings_context())


@app.route("/espace/parametres/compte", methods=["POST"])
@auth.login_required
def settings_account():
    lang = (request.form.get("lang") or "").strip()
    res = services.update_account(
        g.user["id"],
        full_name=request.form.get("full_name"),
        phone=request.form.get("phone"),
        country=request.form.get("country"),
        city=request.form.get("city"),
        lat=_to_float(request.form.get("lat")),
        lng=_to_float(request.form.get("lng")),
        lang=lang,
        accent=(request.form.get("accent") or "").strip(),
    )
    # Le message s'affiche sur la page suivante, déjà dans la langue choisie ici.
    flash_lang = lang if lang in i18n.SUPPORTED else getattr(g, "lang", i18n.DEFAULT)
    msg = i18n.t("fl.settings_saved", flash_lang)
    if res.get("certs_reset"):
        msg += " " + i18n.t("fl.settings_name_changed", flash_lang, n=res["certs_reset"])
    flash(msg, "success")
    resp = make_response(redirect(url_for("settings")))
    if lang in i18n.SUPPORTED:
        resp.set_cookie(i18n.COOKIE, lang, max_age=i18n.COOKIE_MAX_AGE, httponly=False, samesite="Lax")
    return resp


@app.route("/espace/parametres/notifications", methods=["POST"])
@auth.login_required
def settings_notifications():
    services.update_notification_prefs(
        g.user["id"], {k: _to_bool(request.form.get(k, "0")) for k in services.NOTIFY_KEYS},
    )
    flash(i18n.t("fl.notifications_saved", getattr(g, "lang", i18n.DEFAULT)), "success")
    return redirect(url_for("settings"))


@app.route("/espace/parametres/adresse-avis", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=3, per_hour=10)
def settings_notify_email():
    """Adresse facultative ou envoyer les avis (autre que celle du compte),
    active seulement apres le clic sur le lien envoye a cette adresse."""
    lang = getattr(g, "lang", i18n.DEFAULT)
    back = url_for("settings") + "#adresse-avis"
    email = (request.form.get("notify_email") or "").strip()
    if request.form.get("clear") or not email:
        mission_suivi.clear_notify_email(g.user["id"])
        flash(i18n.t("suivi.ne_cleared", lang), "info")
        return redirect(back)
    if email.lower() == (g.user.get("email") or "").lower():
        mission_suivi.clear_notify_email(g.user["id"])
        flash(i18n.t("suivi.ne_cleared", lang), "info")
        return redirect(back)
    try:
        token = mission_suivi.request_notify_email(g.user["id"], email)
    except ValueError:
        flash(i18n.t("suivi.ne_invalid", lang), "error")
        return redirect(back)
    mailer.send_notice(dict(g.user), to=email, pref=None,
                       subject_key="suivi.ne_mail_subject", title_key="suivi.ne_mail_title",
                       body_key="suivi.ne_mail_body", button_key="suivi.ne_mail_button",
                       link=f"/adresse-avis/{token}", email=email)
    flash(i18n.t("suivi.ne_sent", lang, email=email), "success")
    return redirect(back)


@app.route("/adresse-avis/<token>")
def notify_email_confirm(token):
    uid = mission_suivi.confirm_notify_email(token)
    lang = getattr(g, "lang", i18n.DEFAULT)
    if uid:
        flash(i18n.t("suivi.ne_confirmed", lang), "success")
    else:
        flash(i18n.t("suivi.ne_bad_link", lang), "error")
    return redirect(url_for("settings") + "#adresse-avis" if getattr(g, "user", None) else url_for("index"))


@app.route("/espace/parametres/mot-de-passe", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=5, per_hour=20)
def settings_password():
    new = request.form.get("new") or ""
    if new != (request.form.get("confirm") or ""):
        flash(i18n.t("fl.new_passwords_mismatch", getattr(g, "lang", i18n.DEFAULT)), "error")
        return redirect(url_for("settings"))
    ok, reason = auth.change_password(g.user["username"], request.form.get("current") or "", new)
    if ok:
        # Les autres appareils sont deconnectes ; celui-ci reste connecte.
        auth.revoke_all_sessions(g.user["id"], keep_sid=auth.current_sid())
        security.audit(g.user["id"], "password_changed")
        flash(i18n.t("fl.password_changed", getattr(g, "lang", i18n.DEFAULT)), "success")
    else:
        flash(i18n.t({"aubemail": "fl.password_on_aubemail",
                      "wrong": "fl.password_current_wrong",
                      "weak": "fl.password_too_short"}.get(reason, "fl.failed"),
                     getattr(g, "lang", i18n.DEFAULT)), "error")
    return redirect(url_for("settings"))


@app.route("/espace/parametres/sessions/deconnecter", methods=["POST"])
@auth.login_required
def settings_sessions_revoke():
    n = auth.revoke_all_sessions(g.user["id"], keep_sid=auth.current_sid())
    flash(i18n.t("fl.sessions_revoked", getattr(g, "lang", i18n.DEFAULT), n=n), "success")
    return redirect(url_for("settings"))


@app.route("/espace/parametres/export.json")
@auth.login_required
@security.rate_limit(per_minute=3, per_hour=10)
def settings_export():
    data = services.export_user_data(g.user["id"])
    security.audit(g.user["id"], "data_export")
    resp = jsonify(data)
    resp.headers["Content-Disposition"] = f'attachment; filename="aubepilot-{g.user["username"]}.json"'
    resp.headers["Cache-Control"] = "private, no-store"
    return resp


@app.route("/espace/parametres/supprimer", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=3, per_hour=10)
def settings_delete():
    if (request.form.get("confirm_word") or "").strip() != "SUPPRIMER":
        flash(i18n.t("fl.delete_confirm_word", getattr(g, "lang", i18n.DEFAULT), word="SUPPRIMER"), "error")
        return redirect(url_for("settings"))
    if not auth.password_managed_by_aubemail(g.user["username"]) and \
            not auth.authenticate(g.user["username"], request.form.get("password") or ""):
        flash(i18n.t("fl.password_wrong", getattr(g, "lang", i18n.DEFAULT)), "error")
        return redirect(url_for("settings"))
    res = services.delete_account(g.user["id"])
    if not res["ok"]:
        flash(i18n.t("fl.delete_blocked", getattr(g, "lang", i18n.DEFAULT), reasons=" ; ".join(res["blockers"])), "error")
        return redirect(url_for("settings"))
    resp = make_response(redirect(url_for("index")))
    resp.delete_cookie(SESSION_COOKIE_NAME)
    flash(i18n.t("fl.account_deleted_bye", getattr(g, "lang", i18n.DEFAULT)), "info")
    return resp


# ---------------------------------------------------------------------------
# Profil pilote (edition)
# ---------------------------------------------------------------------------

@app.route("/espace/pilote", methods=["GET", "POST"])
@auth.login_required
def pilot_edit():
    user = g.user
    if user["role"] not in ("pilot", "both"):
        # bascule de role si l'utilisateur veut devenir pilote
        if request.method == "POST" and request.form.get("become_pilot"):
            new_role = "both" if user["role"] == "client" else "pilot"
            db.execute("UPDATE users SET role=? WHERE id=?", (new_role, user["id"]))
            db.execute("INSERT OR IGNORE INTO pilot_profiles (user_id) VALUES (?)", (user["id"],))
            services.upsert_pilot_profile(user["id"], kind=_profile_kind(request.form.get("kind")) or "pro")
            return redirect(url_for("pilot_edit"))
        return render_template("pilot_become.html")

    if request.method == "POST":
        services.upsert_pilot_profile(
            user["id"],
            headline=(request.form.get("headline") or "").strip() or None,
            business_name=(request.form.get("business_name") or "").strip() or None,
            business_email=(request.form.get("business_email") or "").strip()[:160] or None,
            years_experience=_to_int(request.form.get("years_experience"), 0),
            hourly_rate=_to_float(request.form.get("hourly_rate")),
            daily_rate=_to_float(request.form.get("daily_rate")),
            currency=(request.form.get("currency") or DEFAULT_CURRENCY).upper(),
            travel_radius_km=_to_int(request.form.get("travel_radius_km"), 50),
            accepts_remote=1 if _to_bool(request.form.get("accepts_remote")) else 0,
            # L'assurance se depose a part (attestation + echeance + controle
            # admin) : voir pilot_insurance. Decocher la case retire seulement
            # la declaration ; le verdict, lui, se revoque cote admin.
            insurance=1 if _to_bool(request.form.get("insurance")) else 0,
            is_available=1 if _to_bool(request.form.get("is_available")) else 0,
            languages=(request.form.get("languages") or "").strip() or None,
            portfolio_url=(request.form.get("portfolio_url") or "").strip() or None,
            accepts_urgent=1 if _to_bool(request.form.get("accepts_urgent")) else 0,
            kind=_profile_kind(request.form.get("kind")) or "pro",
            school_programs=(request.form.get("school_programs") or "").strip()[:2000],
        )
        # Les listes a cases (specialites, livrables, liens, territoires) ne
        # sont reecrites que si le formulaire complet a ete envoye : un envoi
        # partiel ne doit jamais les vider (le 2026-09-10, le bloc des
        # specialites avait disparu du gabarit et chaque enregistrement les
        # effacait).
        full_form = bool(request.form.get("profile_form"))
        if full_form:
            services.set_pilot_specialties(user["id"], request.form.getlist("specialties"))
        countries = request.form.getlist("territory_country")
        regions = request.form.getlist("territory_region")
        if full_form:
            services.set_pilot_territories(
                user["id"],
                [{"country": c, "region": r} for c, r in zip(countries, regions) if c],
            )
        # bio + ville. Sans GPS explicite mais avec une ville/pays -> on geocode
        # pour apparaitre sur la carte (idem inscription). Non bloquant.
        _city = (request.form.get("city") or "").strip()
        _country = (request.form.get("country") or "").strip()
        _lat = _to_float(request.form.get("lat"))
        _lng = _to_float(request.form.get("lng"))
        if (_lat is None or _lng is None) and (_city or _country):
            try:
                _g = geocode.lookup(_city or _country, _country,
                                    getattr(g, "lang", i18n.DEFAULT))
                if _g and _g.get("lat") is not None and _g.get("lng") is not None:
                    _lat, _lng = _g["lat"], _g["lng"]
            except Exception:
                pass
        db.execute(
            "UPDATE users SET bio=?, city=?, country=?, lat=?, lng=?, phone=? WHERE id=?",
            (
                (request.form.get("bio") or "").strip() or None,
                _city or None,
                _country or None,
                _lat,
                _lng,
                (request.form.get("phone") or "").strip() or None,
                user["id"],
            ),
        )
        if full_form:
            services.set_pilot_deliverables(user["id"], request.form.getlist("deliverables"))
            services.set_pilot_links(user["id"], zip(request.form.getlist("link_kind"),
                                                     request.form.getlist("link_url")))
        site_preview.sync(user["id"])
        flash(i18n.t("fl.pilot_profile_saved", getattr(g, "lang", i18n.DEFAULT)), "success")
        _ping_index([f"/pilotes/{user['id']}", "/pilotes"])
        return redirect(url_for("pilot_edit"))

    profile = services.get_pilot_profile(user["id"])
    # Compte Stripe pas encore entierement actif : on relit son etat chez
    # Stripe a chaque ouverture (un appel, jusqu'a ce que tout soit vert).
    # Couvre le cas ou le webhook Connect n'est pas branche ou a ete manque.
    if (config.STRIPE_CONNECT_ENABLED and profile and profile.get("stripe_account_id")
            and not profile.get("stripe_payouts_enabled")):
        try:
            if services.sync_pilot_stripe_status(user["id"]):
                profile = services.get_pilot_profile(user["id"])
        except Exception as exc:
            log.warning("resync Stripe pilote %s : %s", user["id"], exc)
    return render_template(
        "pilot_edit.html",
        profile=profile,
        max_cover_mb=PHOTO_INPUT_MB, photo_accept=PHOTO_ACCEPT, photo_exts=",".join(sorted(PHOTO_EXT)),
        upload_refusals=[diagnostic.message(r, getattr(g, "lang", i18n.DEFAULT))
                         for r in diagnostic.recent_for_user(user["id"])],
        preset_covers=[(n, presets.cover_path(n)) for n in presets.COVERS],
        my_avatars=services.photo_history(user["id"], "avatar"),
        my_covers=services.photo_history(user["id"], "cover"),
        preset_avatars=[(n, presets.avatar_path(n)) for n in presets.avatars_for(profile.get("kind") if profile else None)],
        insurance_state=services.insurance_state(profile),
        vis=services.pilot_visibility(user["id"]),
        profile_views=services.profile_view_counts(user["id"]),
        portfolio=services.list_portfolio_items(user["id"]),
        identity_locked=services.has_verified_certifications(user["id"]),
        pending_name_change=services.has_pending_name_change(user["id"]),
    )


@app.route("/espace/pilote/taxes", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=10, per_hour=60)
def pilot_taxes():
    """Numeros de TPS/TVH et de TVQ du pilote inscrit (vides = petit
    fournisseur) : ses taxes s'ajoutent alors a ses prochains devis."""
    user = g.user
    if user["role"] not in ("pilot", "both"):
        abort(403)
    lang = getattr(g, "lang", i18n.DEFAULT)
    abroad = taxes.vat_country(user.get("country"))
    if abroad:
        try:
            number = taxes.normalize_vat(request.form.get("vat_number"), abroad)
            rate = taxes.normalize_vat_rate(request.form.get("vat_rate"), abroad) if number else None
        except ValueError as exc:
            flash(i18n.t(f"tax.err_{exc}", lang), "error")
            return redirect(url_for("pilot_edit") + "#taxes")
        services.set_pilot_vat(user["id"], number, rate, abroad)
        db.execute(
            "INSERT INTO audit_log (user_id, action, target, payload) VALUES (?, 'pilot_tax_numbers', ?, ?)",
            (user["id"], f"user:{user['id']}", json.dumps({"vat": number, "rate": rate, "country": abroad})),
        )
        flash(i18n.t("tax.saved", lang), "success")
        return redirect(url_for("pilot_edit") + "#taxes")
    try:
        gst = taxes.normalize_gst(request.form.get("gst_number"))
        qst = taxes.normalize_qst(request.form.get("qst_number"))
    except ValueError as exc:
        flash(i18n.t(f"tax.err_{exc}", lang), "error")
        return redirect(url_for("pilot_edit") + "#taxes")
    services.set_pilot_tax_numbers(user["id"], gst, qst)
    db.execute(
        "INSERT INTO audit_log (user_id, action, target, payload) VALUES (?, 'pilot_tax_numbers', ?, ?)",
        (user["id"], f"user:{user['id']}", json.dumps({"gst": gst, "qst": qst})),
    )
    flash(i18n.t("tax.saved", lang), "success")
    return redirect(url_for("pilot_edit") + "#taxes")


@app.route("/espace/pilote/certification", methods=["POST"])
@auth.login_required
def pilot_add_certification():
    user = g.user
    if user["role"] not in ("pilot", "both"):
        abort(403)
    doc_path = ""
    f = request.files.get("document")
    if f and f.filename:
        ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
        if ext in ALLOWED_DOC_EXT:
            safe = f"u{user['id']}_cert_{int(time.time())}.{ext}"
            f.save(os.path.join(UPLOAD_DIR, safe))
            doc_path = f"uploads/{safe}"
    else:
        # Un même document couvre souvent plusieurs catégories (A1/A3 et A2,
        # STS-01 et STS-02) : le pilote reprend un justificatif déjà envoyé,
        # seulement parmi SES brevets.
        try:
            reuse_id = int(request.form.get("reuse_document") or 0)
        except ValueError:
            reuse_id = 0
        if reuse_id:
            src = next((c for c in services.list_certifications(user["id"]) if c["id"] == reuse_id), None)
            if src and src.get("document_path"):
                doc_path = src["document_path"]
    services.add_certification(
        user["id"],
        authority=(request.form.get("authority") or "autre").strip(),
        title=(request.form.get("title") or "").strip(),
        reference=(request.form.get("reference") or "").strip(),
        issued_at=(request.form.get("issued_at") or "").strip(),
        expires_at=(request.form.get("expires_at") or "").strip(),
        document_path=doc_path,
    )
    flash(i18n.t("fl.certification_added", getattr(g, "lang", i18n.DEFAULT)), "success")
    return redirect(url_for("pilot_edit"))


@app.route("/espace/pilote/assurance", methods=["POST"])
@auth.login_required
def pilot_insurance():
    """Depot ou mise a jour de l'attestation RC pro. Tout nouveau document
    repasse en attente : un controle ne vaut que pour la piece controlee."""
    user = g.user
    if user["role"] not in ("pilot", "both"):
        abort(403)
    doc_path = ""
    f = request.files.get("document")
    if f and f.filename:
        ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
        if ext not in ALLOWED_DOC_EXT:
            flash(i18n.t("fl.insurance_bad_format", getattr(g, "lang", i18n.DEFAULT)), "error")
            return redirect(url_for("pilot_edit") + "#attestation")
        safe = f"u{user['id']}_rc_{int(time.time())}.{ext}"
        f.save(os.path.join(UPLOAD_DIR, safe))
        doc_path = f"uploads/{safe}"
    profile = services.get_pilot_profile(user["id"]) or {}
    if not doc_path and not profile.get("insurance_document_path"):
        flash(i18n.t("fl.insurance_missing", getattr(g, "lang", i18n.DEFAULT)), "error")
        return redirect(url_for("pilot_edit") + "#attestation")
    services.submit_insurance(
        user["id"],
        company=request.form.get("insurance_company") or "",
        policy=request.form.get("insurance_policy") or "",
        expires_at=request.form.get("insurance_expires_at") or "",
        document_path=doc_path,
    )
    flash(i18n.t("fl.insurance_received", getattr(g, "lang", i18n.DEFAULT)), "success")
    _ping_index([f"/pilotes/{user['id']}"])
    return redirect(url_for("pilot_edit") + "#attestation")


@app.route("/pilotes/<int:user_id>/assurance/document")
@auth.login_required
def pilot_insurance_document(user_id):
    """Meme cloisonnement que les brevets : l'admin, le pilote lui-meme, ou un
    client ayant une relation financee."""
    viewer_id = g.user["id"]
    if not (g.user.get("is_admin") or viewer_id == user_id
            or services.client_can_view_pilot_credentials(viewer_id, user_id)):
        abort(403)
    profile = services.get_pilot_profile(user_id)
    rel = (profile or {}).get("insurance_document_path") or ""
    if not rel.startswith("uploads/"):
        abort(404)
    resp = make_response(send_from_directory(UPLOAD_DIR, rel[len("uploads/"):],
                                             as_attachment=False))
    resp.headers["Cache-Control"] = "private, no-store, max-age=0"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    resp.headers["Content-Security-Policy"] = "frame-ancestors 'self'"
    resp.headers["Content-Disposition"] = "inline"
    return resp


@app.route("/espace/pilote/certification/<int:cert_id>/supprimer", methods=["POST"])
@auth.login_required
def pilot_delete_certification(cert_id):
    services.delete_certification(cert_id, g.user["id"])
    return redirect(url_for("pilot_edit"))


# ---------------------------------------------------------------------------
# Forfaits pilote (catalogue de packages)
# ---------------------------------------------------------------------------

@app.route("/espace/pilote/forfaits", methods=["GET", "POST"])
@auth.login_required
def pilot_packages():
    user = g.user
    if user["role"] not in ("pilot", "both"):
        abort(403)
    if request.method == "POST":
        title = (request.form.get("title") or "").strip()
        description = (request.form.get("description") or "").strip()
        # Prix a 0 = « sur devis » : le forfait decrit la prestation, le prix
        # se fixe dans le devis. Vide ou negatif : refuse.
        price = _to_float(request.form.get("price"))
        if not title or len(description) < 20 or price is None or price < 0:
            flash(i18n.t("fl.package_required", getattr(g, "lang", i18n.DEFAULT)), "error")
            return redirect(url_for("pilot_packages"))
        services.create_pilot_package(
            user["id"],
            title=title,
            description=description,
            price=price,
            currency=(request.form.get("currency") or DEFAULT_CURRENCY).upper(),
            mission_type=(request.form.get("mission_type") or "").strip() or None,
            duration_hours=_to_float(request.form.get("duration_hours")),
            deliverables=(request.form.get("deliverables") or "").strip(),
            capabilities=",".join(request.form.getlist("capabilities")),
            is_active=True,
            extra=forfaits.parse_form(request.form),
        )
        flash(i18n.t("fl.package_added", getattr(g, "lang", i18n.DEFAULT)), "success")
        return redirect(url_for("pilot_packages"))
    _prof = services.get_pilot_profile(user["id"])
    return render_template(
        "pilot_packages.html",
        packages=services.list_pilot_packages(user["id"]),
        is_school=bool(_prof and _prof.get("kind") == "school"),
    )


@app.route("/espace/pilote/forfaits/<int:package_id>/modifier", methods=["POST"])
@auth.login_required
def pilot_package_update(package_id):
    user = g.user
    fields = {
        "title": (request.form.get("title") or "").strip()[:160] or None,
        "description": (request.form.get("description") or "").strip()[:4000] or None,
        "price": _to_float(request.form.get("price")),
        "currency": (request.form.get("currency") or DEFAULT_CURRENCY).upper(),
        "mission_type": (request.form.get("mission_type") or "").strip() or None,
        "duration_hours": _to_float(request.form.get("duration_hours")),
        "deliverables": (request.form.get("deliverables") or "").strip()[:2000] or None,
        "capabilities": ",".join(request.form.getlist("capabilities")) or None,
    }
    fields = {k: v for k, v in fields.items() if v is not None}
    # Niveaux Standard / Premium, délai, retouches : un champ vidé retire le niveau.
    fields.update(forfaits.parse_form(request.form))
    services.update_pilot_package(package_id, user["id"], **fields)
    flash(i18n.t("fl.package_updated", getattr(g, "lang", i18n.DEFAULT)), "success")
    return redirect(url_for("pilot_packages"))


@app.route("/espace/pilote/forfaits/<int:package_id>/toggle", methods=["POST"])
@auth.login_required
def pilot_package_toggle(package_id):
    services.toggle_pilot_package(package_id, g.user["id"])
    return redirect(url_for("pilot_packages"))


@app.route("/espace/pilote/forfaits/<int:package_id>/supprimer", methods=["POST"])
@auth.login_required
def pilot_package_delete(package_id):
    services.delete_pilot_package(package_id, g.user["id"])
    flash(i18n.t("fl.package_deleted", getattr(g, "lang", i18n.DEFAULT)), "info")
    return redirect(url_for("pilot_packages"))


# ---------------------------------------------------------------------------
# Demande de changement de nom (verrouillage post-upload brevet)
# ---------------------------------------------------------------------------

@app.route("/profil/changer-nom", methods=["GET", "POST"])
@auth.login_required
def request_name_change():
    user = g.user
    if services.has_pending_name_change(user["id"]):
        flash(i18n.t("fl.name_change_pending", getattr(g, "lang", i18n.DEFAULT)), "info")
        return redirect(url_for("pilot_edit") if user["role"] in ("pilot", "both") else url_for("dashboard"))

    if request.method == "POST":
        requested = (request.form.get("requested_name") or "").strip()
        reason = (request.form.get("reason") or "").strip()
        if not requested or len(requested) < 3:
            flash(i18n.t("fl.name_too_short", getattr(g, "lang", i18n.DEFAULT)), "error")
            return render_template("name_change_request.html", current_name=user["full_name"])
        if requested == user["full_name"]:
            flash(i18n.t("fl.name_same", getattr(g, "lang", i18n.DEFAULT)), "error")
            return render_template("name_change_request.html", current_name=user["full_name"])

        justif_path = ""
        f = request.files.get("justif")
        if not f or not f.filename:
            flash(i18n.t("fl.name_proof_required", getattr(g, "lang", i18n.DEFAULT)), "error")
            return render_template("name_change_request.html", current_name=user["full_name"])
        ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
        if ext not in ALLOWED_DOC_EXT:
            flash(i18n.t("fl.format_refused", getattr(g, "lang", i18n.DEFAULT),
                         formats=", ".join(sorted(ALLOWED_DOC_EXT))), "error")
            return render_template("name_change_request.html", current_name=user["full_name"])
        safe = f"u{user['id']}_namechange_{int(time.time())}.{ext}"
        f.save(os.path.join(UPLOAD_DIR, safe))
        justif_path = f"uploads/{safe}"

        services.create_name_change_request(
            user_id=user["id"],
            current_name=user["full_name"],
            requested_name=requested,
            reason=reason,
            justif_path=justif_path,
        )
        flash(i18n.t("fl.name_change_sent", getattr(g, "lang", i18n.DEFAULT)), "success")
        return redirect(url_for("pilot_edit") if user["role"] in ("pilot", "both") else url_for("dashboard"))

    return render_template("name_change_request.html", current_name=user["full_name"])


@app.route("/admin/changements-nom")
@auth.admin_required
def admin_name_changes():
    return render_template(
        "admin_name_changes.html",
        requests=services.list_pending_name_changes(),
    )


@app.route("/admin/changements-nom/<int:req_id>/justif")
@auth.admin_required
def admin_name_change_justif(req_id):
    req = services.get_name_change_request(req_id)
    if not req or not req.get("justif_path"):
        abort(404)
    rel = req["justif_path"]
    if not rel.startswith("uploads/"):
        abort(404)
    filename = rel[len("uploads/"):]
    resp = make_response(send_from_directory(UPLOAD_DIR, filename, as_attachment=False))
    resp.headers["Cache-Control"] = "private, no-store, max-age=0"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    # Apercu integre dans /admin/certifications (iframe / img same-origin) :
    # les en-tetes globaux (DENY / frame-ancestors 'none') sont poses en
    # setdefault, on les remplace ici par une version same-origin.
    resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    resp.headers["Content-Security-Policy"] = "frame-ancestors 'self'"
    resp.headers["Content-Disposition"] = "inline"
    return resp


@app.route("/admin/changements-nom/<int:req_id>/approuver", methods=["POST"])
@auth.admin_required
def admin_approve_name_change(req_id):
    note = (request.form.get("note") or "").strip()
    if services.approve_name_change(req_id, g.user["id"], note):
        flash("Changement de nom valide.", "success")
    else:
        flash("Demande introuvable ou deja traitee.", "error")
    return redirect(url_for("admin_name_changes"))


@app.route("/admin/changements-nom/<int:req_id>/refuser", methods=["POST"])
@auth.admin_required
def admin_reject_name_change(req_id):
    note = (request.form.get("note") or "").strip()
    if services.reject_name_change(req_id, g.user["id"], note):
        flash("Demande refusee.", "success")
    else:
        flash("Demande introuvable ou deja traitee.", "error")
    return redirect(url_for("admin_name_changes"))


# ---------------------------------------------------------------------------
# Admin — verification des certifications pilote
# ---------------------------------------------------------------------------

# Ce que l'admin atteste avant de valider une attestation : on controle la
# PIECE contre le COMPTE, pas seulement le PDF.
INSURANCE_CHECKS = (
    ("check_name", "assuré identique au nom du compte"),
    ("check_scope", "responsabilité civile professionnelle couvrant l'activité drone"),
    ("check_dates", "attestation lisible et en cours de validité"),
)


@app.route("/admin/assurances")
@auth.admin_required
def admin_insurances():
    status = request.args.get("status", "pending")
    if status not in ("pending", "verified", "rejected", "all"):
        status = "pending"
    return render_template(
        "admin_assurances.html",
        rows=services.list_insurances_for_review(status),
        status=status,
        checks=INSURANCE_CHECKS,
        counts={s: len(services.list_insurances_for_review(s, limit=10000))
                for s in ("pending", "verified", "rejected")},
        seo=_NOINDEX,
    )


def _admin_review_insurance(user_id: int, decision: str, ok_msg: str):
    note = (request.form.get("note") or "").strip()
    back = url_for("admin_insurances", status=request.form.get("back") or "pending")
    if decision == "rejected" and len(note) < 3:
        flash("Indiquez le motif du refus (le pilote le verra).", "error")
        return redirect(back)
    if decision == "verified":
        missing = [label for key, label in INSURANCE_CHECKS
                   if not _to_bool(request.form.get(key))]
        if missing:
            flash("Vérification refusée : cochez chaque contrôle ("
                  + " ; ".join(missing) + ").", "error")
            return redirect(back)
        note = "contrôles : assuré ✓ portée ✓ validité ✓" + (f" — {note}" if note else "")
    res = services.review_insurance(user_id, g.user["id"], decision, note)
    if not res:
        flash("Profil introuvable.", "error")
    else:
        extra = (" Badge « RC pro » actif." if res["state"]["is_valid"]
                 else " (Attestation échue : badge non activé.)" if decision == "verified"
                 else " Badge retiré.")
        flash(ok_msg + extra, "success" if decision == "verified" else "info")
    return redirect(back)


@app.route("/admin/assurances/<int:user_id>/verifier", methods=["POST"])
@auth.admin_required
def admin_verify_insurance(user_id):
    return _admin_review_insurance(user_id, "verified", "Attestation vérifiée.")


@app.route("/admin/assurances/<int:user_id>/refuser", methods=["POST"])
@auth.admin_required
def admin_reject_insurance(user_id):
    return _admin_review_insurance(user_id, "rejected", "Attestation refusée, pilote prévenu.")


@app.route("/admin/assurances/<int:user_id>/devalider", methods=["POST"])
@auth.admin_required
def admin_unverify_insurance(user_id):
    return _admin_review_insurance(user_id, "pending", "Attestation remise en attente.")


@app.route("/admin/stripe")
@auth.admin_required
def admin_stripe():
    """Ou en est Stripe : mode, compte, Connect, webhooks, solde et part sous
    sequestre, et la liste de ce qui reste a faire dans le dashboard. Aucune
    cle affichee. Seule action : retirer la commission vers la banque."""
    d = payments.diagnostics()
    reserve = services.escrow_reserve()
    return render_template("admin_stripe.html", d=d, reserve=reserve,
                           withdrawable=services.withdrawable(d.get("balance") or {}, reserve, services.payout_buffer()),
                           auto_payout={"enabled": config.AUTO_PAYOUT_ENABLED, "min": config.AUTO_PAYOUT_MIN,
                                        "buffer": services.payout_buffer()},
                           platform_country=config.STRIPE_PLATFORM_COUNTRY,
                           tax_summary=services.tax_summary(),
                           pst_exposure=services.pst_exposure(), seo=_NOINDEX)


@app.route("/admin/stripe/retirer", methods=["POST"])
@auth.admin_required
def admin_stripe_payout():
    """Retire vers la banque de la plateforme tout ou partie de ce qui n'est
    pas sous sequestre. Le montant est reborne cote serveur."""
    cur = (request.form.get("currency") or "CAD").upper()
    try:
        asked = float(request.form.get("amount") or 0)
    except ValueError:
        asked = 0.0
    d = payments.diagnostics()
    cap = services.withdrawable(d.get("balance") or {}, services.escrow_reserve(),
                                services.payout_buffer()).get(cur, 0.0)
    amount = round(min(asked, cap), 2) if asked > 0 else cap
    if amount <= 0:
        flash("Aucune commission disponible pour le moment.", "info")
        return redirect(url_for("admin_stripe"))
    po = None if d.get("account_mismatch") else services.pay_commission(amount, cur, user_id=g.user["id"])
    if po:
        flash(f"Retrait de {amount:.2f} {cur} demandé ({po}). Arrivée en banque sous quelques jours.", "success")
    else:
        flash("Retrait non confirmé. Vérifiez son état dans Stripe avant toute nouvelle tentative.", "error")
    return redirect(url_for("admin_stripe"))


@app.route("/admin/visites")
@auth.admin_required
def admin_visits():
    """D'ou viennent les visiteurs. Pages vues par pays, pas de visiteurs
    uniques : rien ne permet de les distinguer, et c'est voulu."""
    days = _to_int(request.args.get("jours"), 30) or 30
    days = min(max(days, 1), 365)
    kind = {"1": "bot", "doute": "unsure"}.get(request.args.get("robots"), "human")
    lang = getattr(g, "lang", i18n.DEFAULT)
    rows = services.visits_by_country(days, kind=kind)
    for r in rows:
        nom_fr = geoip.country_fr(r["country"])
        r["name"] = i18n.country_name(nom_fr, lang)
        r["flag"] = geoip.flag(r["country"]) if r["country"] != "??" else "🌐"
        if r["country"] == "??":
            r["name"] = "Non localisé"
    return render_template(
        "admin_visites.html", rows=rows, days=days, kind=kind,
        daily=services.visits_daily(days, kind=kind),
        totals=services.visits_totals(days),
        pages=services.visits_by_page(days, kind=kind),
        referrers=services.visits_by_referrer(days),
        top_profiles=services.most_viewed_profiles(days),
        signups=services.signups_by_source(days),
        daily_detail=services.visits_daily_detail(days),
        country_name=lambda code: i18n.country_name(geoip.country_fr(code), lang),
        flag=geoip.flag,
        geoip_ok=geoip.available(),
        confirmed_since=db.get_setting("visits_confirmed_since"),
        seo=_NOINDEX,
    )


@app.route("/admin/visites.csv")
@auth.admin_required
def admin_visits_csv():
    """Export brut jour x pays x type, pour un tableur. Memes garanties : ce
    sont des compteurs, il n'y a rien de personnel dedans."""
    import csv
    import io
    days = min(max(_to_int(request.args.get("jours"), 30) or 30, 1), 365)
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(["jour", "pays", "nom", "type", "pages_vues"])
    for r in services.visits_export_rows(days):
        w.writerow([r["day"], r["country"], geoip.country_fr(r["country"]) if r["country"] != "??" else "Non localisé",
                    {"human": "visiteur", "unsure": "non confirme"}.get(r["kind"], "robot"), r["views"]])
    resp = make_response("\ufeff" + out.getvalue())          # BOM : Excel lit l'UTF-8
    resp.headers["Content-Type"] = "text/csv; charset=utf-8"
    resp.headers["Content-Disposition"] = f'attachment; filename="aubepilot-visites-{days}j.csv"'
    return resp


@app.route("/admin/messages")
@auth.admin_required
def admin_messages():
    status = request.args.get("status", "new")
    if status not in ("new", "replied", "archived", "all"):
        status = "new"
    return render_template(
        "admin_messages.html",
        messages=services.list_contact_messages(status),
        status=status,
        counts={st: services.count_contact_messages(st)
                for st in ("new", "replied", "archived")},
    )


@app.route("/admin/messages/<int:msg_id>/repondre", methods=["POST"])
@auth.admin_required
def admin_message_reply(msg_id):
    result = services.reply_contact_message(
        msg_id, g.user["id"], request.form.get("reply") or "",
    )
    if not result["ok"]:
        flash(result.get("reason") or "Réponse impossible.", "error")
    elif result["sent"]:
        flash("Réponse envoyée par courriel.", "success")
    else:
        flash("Réponse enregistrée, mais le courriel n'est PAS parti (SMTP "
              "indisponible) : utilisez le bouton « Envoyer depuis ma messagerie ».",
              "error")
    return redirect(url_for("admin_messages",
                            status="replied" if result["ok"] else "new"))


@app.route("/admin/messages/<int:msg_id>/statut", methods=["POST"])
@auth.admin_required
def admin_message_status(msg_id):
    status = request.form.get("status") or ""
    try:
        ok = services.set_contact_status(msg_id, status)
    except ValueError:
        ok = False
    flash("Statut mis à jour." if ok else "Message introuvable.", "success" if ok else "error")
    return redirect(url_for("admin_messages", status=request.form.get("back") or "new"))


@app.route("/admin/certifications")
@auth.admin_required
def admin_certifications():
    status = request.args.get("status", "pending")
    if status not in ("pending", "verified", "rejected", "all"):
        status = "pending"
    certs = services.list_certifications_for_review(status)
    return render_template(
        "admin_certifications.html",
        certifications=certs,
        twins=services.certification_document_twins(certs, UPLOAD_DIR),
        status=status,
        verify_hints=LICENCE_VERIFY_HINTS,
        counts={
            "pending": services.count_certifications_pending(),
            "verified": len(services.list_certifications_for_review("verified", limit=10000)),
            "rejected": len(services.list_certifications_for_review("rejected", limit=10000)),
        },
    )


# Controles que l'admin doit attester avant de verifier un brevet : on
# verifie le DOCUMENT contre le COMPTE (nom identique), pas seulement le PDF.
VERIFY_CHECKS = (
    ("check_name", "nom du document identique au nom du compte"),
    ("check_number", "autorité, intitulé et numéro identiques au document"),
    ("check_valid", "document lisible, authentique et en cours de validité"),
)


def _admin_review(cert_id: int, decision: str, ok_msg: str):
    note = (request.form.get("note") or "").strip()
    if decision == "rejected" and len(note) < 3:
        flash("Indiquez le motif du refus (le pilote le verra).", "error")
        return redirect(url_for("admin_certifications", status="pending") + f"#cert-{cert_id}")
    if decision == "verified":
        missing = [label for key, label in VERIFY_CHECKS if not _to_bool(request.form.get(key))]
        if missing:
            flash("Vérification refusée : cochez chaque contrôle (" + " ; ".join(missing) + ").", "error")
            return redirect(url_for("admin_certifications", status="pending") + f"#cert-{cert_id}")
        note = ("contrôles : nom ✓ numéro ✓ validité ✓" + (f" — {note}" if note else ""))
    res = services.review_certification(cert_id, g.user["id"], decision, note)
    if not res:
        flash("Brevet introuvable.", "error")
    else:
        extra = " Badge « vérifié » actif sur le profil." if res["profile_verified"] else \
            (" Le profil n'a plus de brevet vérifié valide : badge retiré."
             if decision != "verified" else " (Brevet expiré : badge profil non activé.)")
        flash(ok_msg + extra, "success" if decision == "verified" else "info")
    return redirect(url_for("admin_certifications",
                            status=request.form.get("back") or "pending"))


@app.route("/admin/certifications/<int:cert_id>/verifier", methods=["POST"])
@auth.admin_required
def admin_verify_certification(cert_id):
    return _admin_review(cert_id, "verified", "Brevet vérifié.")


@app.route("/admin/certifications/<int:cert_id>/refuser", methods=["POST"])
@auth.admin_required
def admin_reject_certification(cert_id):
    return _admin_review(cert_id, "rejected", "Justificatif refusé, pilote prévenu.")


@app.route("/admin/certifications/<int:cert_id>/devalider", methods=["POST"])
@auth.admin_required
def admin_unverify_certification(cert_id):
    return _admin_review(cert_id, "pending", "Brevet remis en attente.")


# ---------------------------------------------------------------------------
# Telechargement du brevet (gating client legitime)
# ---------------------------------------------------------------------------

@app.route("/pilotes/<int:user_id>/brevets/<int:cert_id>/document")
@auth.login_required
def pilot_certification_document(user_id, cert_id):
    viewer_id = g.user["id"]
    is_admin = bool(g.user.get("is_admin"))
    if not is_admin and not services.client_can_view_pilot_credentials(viewer_id, user_id):
        abort(403)
    cert = services.get_certification(cert_id)
    if not cert or cert["pilot_user_id"] != user_id or not cert.get("document_path"):
        abort(404)
    rel = cert["document_path"]
    if not rel.startswith("uploads/"):
        abort(404)
    filename = rel[len("uploads/"):]
    resp = make_response(send_from_directory(UPLOAD_DIR, filename, as_attachment=False))
    resp.headers["Cache-Control"] = "private, no-store, max-age=0"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    # Apercu integre dans /admin/certifications (iframe / img same-origin) :
    # les en-tetes globaux (DENY / frame-ancestors 'none') sont poses en
    # setdefault, on les remplace ici par une version same-origin.
    resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    resp.headers["Content-Security-Policy"] = "frame-ancestors 'self'"
    resp.headers["Content-Disposition"] = "inline"
    return resp


_DRONE_PHOTO_EXT = {"png", "jpg", "jpeg", "webp"}


def _save_drone_photo(user_id: int) -> str:
    """Enregistre la photo envoyee dans le champ `photo` (image seulement) et
    retourne son chemin `uploads/...`, ou "" si rien d'exploitable."""
    f = request.files.get("photo")
    if not (f and f.filename):
        return ""
    ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
    if ext not in _DRONE_PHOTO_EXT:
        return ""
    safe = f"u{user_id}_drone_{int(time.time())}_{secrets.token_hex(3)}.{ext}"
    f.save(os.path.join(UPLOAD_DIR, safe))
    return f"uploads/{safe}"


@app.route("/espace/pilote/drone", methods=["POST"])
@auth.login_required
def pilot_add_drone():
    user = g.user
    if user["role"] not in ("pilot", "both"):
        abort(403)
    photo_path = _save_drone_photo(user["id"])
    services.add_drone(
        user["id"],
        category=request.form.get("category") or "loisir",
        brand=(request.form.get("brand") or "").strip(),
        model=(request.form.get("model") or "").strip(),
        serial_number=(request.form.get("serial_number") or "").strip(),
        weight_g=_to_int(request.form.get("weight_g")),
        max_payload_g=_to_int(request.form.get("max_payload_g")),
        flight_time_min=_to_int(request.form.get("flight_time_min")),
        capabilities=request.form.getlist("capabilities"),
        notes=(request.form.get("notes") or "").strip(),
        photo_path=photo_path,
    )
    flash(i18n.t("fl.drone_added", getattr(g, "lang", i18n.DEFAULT)), "success")
    return redirect(url_for("pilot_edit"))


@app.route("/espace/pilote/drone/<int:drone_id>/photo", methods=["POST"])
@auth.login_required
def pilot_drone_photo(drone_id):
    """Ajoute ou remplace la photo d'un appareil deja declare."""
    photo_path = _save_drone_photo(g.user["id"])
    if not photo_path:
        flash(i18n.t("fl.drone_photo_pick", getattr(g, "lang", i18n.DEFAULT)), "error")
    elif services.set_drone_photo(drone_id, g.user["id"], photo_path):
        flash(i18n.t("fl.drone_photo_updated", getattr(g, "lang", i18n.DEFAULT)), "success")
    else:
        abort(403)
    return redirect(url_for("pilot_edit") + "#t-flotte")


@app.route("/espace/pilote/drone/<int:drone_id>/supprimer", methods=["POST"])
@auth.login_required
def pilot_delete_drone(drone_id):
    services.delete_drone(drone_id, g.user["id"])
    return redirect(url_for("pilot_edit"))


# ---------------------------------------------------------------------------
# Avatar pilote (photo de profil)
# ---------------------------------------------------------------------------

# Photos de profil et de couverture : une photo prise au téléphone pèse
# souvent 5 à 12 Mo et arrive couchée (orientation EXIF). Avant le
# 2026-12-19 on refusait au-delà de 5 Mo (profil) / 8 Mo (couverture) : des
# pilotes abandonnaient sans photo. On accepte donc jusqu'à PHOTO_INPUT_MB,
# on redresse, on réduit (côté le plus long PHOTO_MAX_SIDE) et on enregistre
# en JPEG (PNG si l'image a de la transparence, pour les logos).
# 2026-12-21 : 50 Mo (photos de drone et d'appareil reflex). Ce qui est garde
# sur le disque reste petit : l'image est reduite puis recompressee.
PHOTO_INPUT_MB = 50
PHOTO_MAX_SIDE = {"avatar": 1200, "cover": 2400, "projet": 1600}
try:  # photos HEIC/HEIF (iPhone, certains Android) si la bibliothèque est là
    import pillow_heif  # type: ignore
    pillow_heif.register_heif_opener()
    PHOTO_EXT = set(ALLOWED_AVATAR_EXT) | {"heic", "heif"}
except Exception:  # noqa: BLE001
    PHOTO_EXT = set(ALLOWED_AVATAR_EXT)
# Types offerts par le selecteur de fichiers (sans HEIC, le Mac grise les photos d'iPhone).
PHOTO_ACCEPT = ",".join(["image/jpeg", "image/png", "image/webp"]
                        + (["image/heic", "image/heif", ".heic", ".heif"] if "heic" in PHOTO_EXT else []))


def _upload_refused(place: str, f_or_name, reason: str, *, ext: str = "", size=None, **detail) -> str:
    """Note un envoi refuse (diagnostic.py) et rend le message precis a
    afficher : nom du fichier, poids, motif et quoi faire."""
    import json as _json
    name = getattr(f_or_name, "filename", None) or str(f_or_name or "")
    lang = getattr(g, "lang", i18n.DEFAULT)
    uid = g.user["id"] if getattr(g, "user", None) else None
    row = {"filename": name, "ext": ext, "size_bytes": size, "reason": reason,
           "detail": _json.dumps({k: v for k, v in detail.items()}, ensure_ascii=False)}
    diagnostic.record(uid, place, filename=name, ext=ext, size=size, reason=reason,
                      detail=row["detail"], user_agent=request.headers.get("User-Agent", ""))
    log.warning("envoi refuse u%s %s : %s (.%s, %s) %s", uid, place, reason, ext, size, detail)
    return diagnostic.message(row, lang)


def _reduce_image(stream, out_base: str, max_side: int):
    """Redresse (EXIF), reduit (cote le plus long max_side) et enregistre une
    image en JPEG (PNG si transparence). out_base : chemin relatif a UPLOAD_DIR,
    sans extension. Rend (chemin relatif, mime, taille) ; leve si illisible."""
    from PIL import Image, ImageOps
    with Image.open(stream) as im:
        im = ImageOps.exif_transpose(im)
        im.thumbnail((max_side, max_side))
        alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
        rel = out_base + (".png" if alpha else ".jpg")
        out = os.path.join(UPLOAD_DIR, rel)
        if alpha:
            im.convert("RGBA").save(out, "PNG", optimize=True)
        else:
            im.convert("RGB").save(out, "JPEG", quality=86, optimize=True, progressive=True)
    return rel, ("image/png" if alpha else "image/jpeg"), os.path.getsize(out)


def _store_photo(f, kind: str, user_id: int):
    """Enregistre la photo `f` (FileStorage) et renvoie (chemin relatif, None)
    ou (None, code d'erreur : 'format' | 'size')."""
    ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
    f.stream.seek(0, os.SEEK_END)
    size = f.stream.tell()
    f.stream.seek(0)
    # Refus notes dans le journal : avant le 2026-12-21 ils ne laissaient aucune
    # trace et on ne savait pas pourquoi un pilote n'arrivait pas a mettre sa photo.
    if ext not in PHOTO_EXT:
        return None, "format"
    if size > PHOTO_INPUT_MB * 1024 * 1024:
        return None, "size"
    stamp = int(time.time())
    try:
        from PIL import Image, ImageOps
        with Image.open(f.stream) as im:
            im = ImageOps.exif_transpose(im)
            im.thumbnail((PHOTO_MAX_SIDE[kind],) * 2)
            alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
            name = f"{kind}_u{user_id}_{stamp}.{'png' if alpha else 'jpg'}"
            out = os.path.join(UPLOAD_DIR, name)
            if alpha:
                im.convert("RGBA").save(out, "PNG", optimize=True)
            else:
                im.convert("RGB").save(out, "JPEG", quality=85, optimize=True, progressive=True)
        return f"uploads/{name}", None
    except Exception:  # noqa: BLE001 - fichier illisible par Pillow
        log.warning("photo %s illisible pour u%s (%s)", kind, user_id, ext, exc_info=True)
        return None, "unreadable"


def _photo_refusal(f, place: str, err: str) -> str:
    f.stream.seek(0, os.SEEK_END)
    size = f.stream.tell()
    f.stream.seek(0)
    ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
    return _upload_refused(place, f, err, ext=ext, size=size, mb=PHOTO_INPUT_MB,
                           formats=", ".join(e.upper() for e in sorted(PHOTO_EXT)))


@app.route("/espace/pilote/avatar", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=15, per_hour=60)
def pilot_upload_avatar():
    user = g.user
    lang = getattr(g, "lang", i18n.DEFAULT)
    f = request.files.get("avatar")
    if not f or not f.filename:
        flash(i18n.t("fl.avatar_no_file", lang), "error")
        return redirect(url_for("pilot_edit"))
    rel, err = _store_photo(f, "avatar", user["id"])
    if err:
        flash(_photo_refusal(f, "avatar", err), "error")
        return redirect(url_for("pilot_edit") + "#photo-profil")
    services.clear_user_avatar(user["id"])   # l'ancienne reste dans « Mes photos »
    services.set_user_avatar(user["id"], rel)
    services.trim_photo_history(user["id"], "avatar")
    flash(i18n.t("fl.avatar_updated", lang), "success")
    return redirect(url_for("pilot_edit"))


@app.route("/espace/pilote/avatar/aubemail", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=5, per_hour=20)
def pilot_avatar_from_aubemail():
    """Copie la photo du compte AubeMail comme photo de fiche, seulement quand
    la personne le demande : elle devient une photo locale comme une autre et
    ne change plus si la photo AubeMail change ensuite."""
    import aubemail_client
    lang = getattr(g, "lang", i18n.DEFAULT)
    got = aubemail_client.fetch_avatar(g.user["username"], MAX_AVATAR_MB * 1024 * 1024)
    if not got:
        flash(i18n.t("preset.aubemail_none", lang), "error")
        return redirect(url_for("pilot_edit"))
    data, ext = got
    services.clear_user_avatar(g.user["id"])   # l'ancienne reste dans « Mes photos »
    safe = f"avatar_u{g.user['id']}_{int(time.time())}.{ext}"
    with open(os.path.join(UPLOAD_DIR, safe), "wb") as fh:
        fh.write(data)
    services.set_user_avatar(g.user["id"], f"uploads/{safe}")
    services.trim_photo_history(g.user["id"], "avatar")
    flash(i18n.t("fl.avatar_updated", lang), "success")
    return redirect(url_for("pilot_edit"))


@app.route("/espace/pilote/avatar/supprimer", methods=["POST"])
@auth.login_required
def pilot_delete_avatar():
    services.clear_user_avatar(g.user["id"])   # l'ancienne reste dans « Mes photos »
    flash(i18n.t("fl.avatar_removed", getattr(g, "lang", i18n.DEFAULT)), "info")
    return redirect(url_for("pilot_edit"))


# ---------------------------------------------------------------------------
# Image de couverture (bandeau paysage en haut de la fiche publique)
# ---------------------------------------------------------------------------

def _remove_upload(rel) -> None:
    """Efface du disque un chemin `uploads/...` (silencieux s'il manque)."""
    if rel and rel.startswith("uploads/"):
        try:
            os.remove(os.path.join(UPLOAD_DIR, rel[len("uploads/"):]))
        except OSError:
            pass
        thumbs.remove(rel)


@app.route("/espace/pilote/couverture", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=15, per_hour=60)
def pilot_upload_cover():
    user = g.user
    lang = getattr(g, "lang", i18n.DEFAULT)
    f = request.files.get("cover")
    if not f or not f.filename:
        flash(i18n.t("cover.no_file", lang), "error")
        return redirect(url_for("pilot_edit"))
    rel, err = _store_photo(f, "cover", user["id"])
    if err:
        flash(_photo_refusal(f, "cover", err), "error")
        return redirect(url_for("pilot_edit") + "#t-medias")
    services.clear_user_cover(user["id"])   # l'ancienne reste dans « Mes photos »
    services.set_user_cover(user["id"], rel)
    services.trim_photo_history(user["id"], "cover")
    flash(i18n.t("cover.updated", lang), "success")
    return redirect(url_for("pilot_edit"))


@app.route("/espace/pilote/couverture/supprimer", methods=["POST"])
@auth.login_required
def pilot_delete_cover():
    services.clear_user_cover(g.user["id"])   # l'ancienne reste dans « Mes photos »
    flash(i18n.t("cover.removed", getattr(g, "lang", i18n.DEFAULT)), "info")
    return redirect(url_for("pilot_edit"))


@app.route("/espace/pilote/couverture/modele", methods=["POST"])
@auth.login_required
def pilot_choose_cover():
    """Couverture toute faite (presets.py) a la place d'une photo televersee."""
    path = presets.valid_cover(request.form.get("preset") or "")
    if path:
        services.clear_user_cover(g.user["id"])   # l'ancienne reste dans « Mes photos »
        services.set_user_cover(g.user["id"], path)
        flash(i18n.t("preset.saved", getattr(g, "lang", i18n.DEFAULT)), "success")
    return redirect(url_for("pilot_edit") + "#couverture")


@app.route("/espace/pilote/avatar/modele", methods=["POST"])
@auth.login_required
def pilot_choose_avatar():
    """Avatar tout fait : icones du metier pour une personne, batiments pour
    une entreprise, une ecole ou une boutique (presets.avatars_for)."""
    prof = services.get_pilot_profile(g.user["id"]) or {}
    path = presets.valid_avatar(request.form.get("preset") or "", prof.get("kind"))
    if path:
        services.clear_user_avatar(g.user["id"])   # l'ancienne reste dans « Mes photos »
        services.set_user_avatar(g.user["id"], path)
        flash(i18n.t("preset.saved", getattr(g, "lang", i18n.DEFAULT)), "success")
    return redirect(url_for("pilot_edit"))


@app.route("/espace/pilote/photos/<kind>/remettre", methods=["POST"])
@auth.login_required
def pilot_photo_reuse(kind):
    """Remet une photo de « Mes photos » (photo de profil ou couverture)."""
    if kind not in services.PHOTO_KINDS:
        abort(404)
    rel = services.own_photo(g.user["id"], kind, request.form.get("photo") or "")
    if rel:
        (services.set_user_avatar if kind == "avatar" else services.set_user_cover)(g.user["id"], rel)
        flash(i18n.t("preset.saved", getattr(g, "lang", i18n.DEFAULT)), "success")
    return redirect(url_for("pilot_edit") + ("#couverture" if kind == "cover" else ""))


@app.route("/espace/pilote/photos/<kind>/supprimer", methods=["POST"])
@auth.login_required
def pilot_photo_delete(kind):
    """Supprime pour de bon une photo de « Mes photos » (seul moyen de l'effacer)."""
    if kind not in services.PHOTO_KINDS:
        abort(404)
    if services.delete_own_photo(g.user["id"], kind, request.form.get("photo") or ""):
        flash(i18n.t("preset.photo_deleted", getattr(g, "lang", i18n.DEFAULT)), "info")
    return redirect(url_for("pilot_edit") + ("#couverture" if kind == "cover" else ""))


# Avatars et media portfolio servis depuis /media/<path>. Stockes
# physiquement dans data/uploads/ (avec UPLOAD_DIR).
# Types "actifs" refuses par /media : un SVG ou un HTML uploade comme avatar
# ou item de portfolio pourrait executer du script dans l'origine du site
# (XSS stocke). Les images / videos / PDF legitimes passent.
_MEDIA_BLOCKED_EXT = {"svg", "svgz", "html", "htm", "xhtml", "xml", "js", "mjs"}

# /media est PUBLIC (aucune authentification). On n'y sert donc QUE des medias
# publics par nature : avatars, images de couverture, photos de drone, pieces
# du portfolio (le showreel affiche sur les fiches) et logos des partenaires.
# Tout le reste est refuse en dur.
# Les fichiers PRIVES vivent dans le meme UPLOAD_DIR mais ont chacun leur route
# authentifiee avec controle du proprietaire, et ne doivent JAMAIS passer ici :
#   - u<id>_cert_*         documents de brevet   -> pilot_certification_document
#   - u<id>_namechange_*   pieces d'identite      -> admin_name_change_justif
#   - booking_<id>/*       livrables payants      -> booking_deliverable_download
# Sans cette liste blanche, /media/u1_cert_....pdf servait la piece d'identite
# d'un pilote a n'importe quel visiteur (contournement total du controle).
_MEDIA_PUBLIC_RE = re.compile(
    r"^(?:avatar_[^/]+|cover_u\d+_[^/]+|u\d+_drone_[^/]+|portfolio_u\d+/[^/]+|partner_\d+_[^/]+"
    r"|orglogo_u\d+_[^/]+|projet_u\d+_[^/]+|site_u\d+_[0-9a-f]{16}\.webp|feed_u\d+/[^/]+)$"   # site : apercu du site web ; orglogo : logo d'entreprise des offres d'emploi (job_posts.py)
)


@app.route("/media/<path:filename>")
def media_file(filename):
    # Pas de traversee de chemin : send_from_directory gere deja
    # le ".." ; on accepte uniquement sous-dossiers connus.
    if ".." in filename or filename.startswith("/"):
        abort(404)
    # Liste blanche des medias publics : refuse cert / namechange / livrables.
    if not _MEDIA_PUBLIC_RE.match(filename):
        abort(404)
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext in _MEDIA_BLOCKED_EXT:
        abort(404)
    resp = make_response(send_from_directory(UPLOAD_DIR, filename))
    # Chaque envoi recoit un nom neuf (horodate) : le contenu d'une adresse ne
    # change jamais, le navigateur peut le garder un an.
    resp.headers["Cache-Control"] = _MEDIA_CACHE
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Content-Disposition"] = "inline"
    return resp


_MEDIA_CACHE = "public, max-age=31536000, immutable"


@app.route("/media/w<int:width>/<path:filename>")
def media_thumb(width, filename):
    """Copie WebP reduite d'une image publique (thumbs.py). Memes gardes que
    /media ; sans Pillow ou sur un fichier illisible, renvoie a l'original."""
    if not filename.endswith(".webp"):
        abort(404)
    name = filename[:-len(".webp")]
    if ".." in name or name.startswith("/") or not _MEDIA_PUBLIC_RE.match(name):
        abort(404)
    if width not in thumbs.WIDTHS or not thumbs.is_raster(name):
        abort(404)
    if not os.path.isfile(os.path.join(UPLOAD_DIR, name)):
        abort(404)
    path = thumbs.ensure(name, width)
    if not path:
        return redirect(url_for("media_file", filename=name))
    resp = make_response(send_from_directory(os.path.dirname(path), os.path.basename(path),
                                             mimetype="image/webp"))
    resp.headers["Cache-Control"] = _MEDIA_CACHE
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Content-Disposition"] = "inline"
    return resp


@app.route("/media/poster/<path:filename>")
def media_poster(filename):
    """Image d'apercu JPEG d'une video publique (videos.py). Memes gardes que
    /media. 404 si la video n'existe pas ou n'a pas pu etre lue."""
    if ".." in filename or filename.startswith("/") or not _MEDIA_PUBLIC_RE.match(filename):
        abort(404)
    if not videos.is_video(filename):
        abort(404)
    path = videos.ensure_poster(filename)
    if not path:
        abort(404)
    resp = make_response(send_from_directory(os.path.dirname(path), os.path.basename(path),
                                             mimetype="image/jpeg"))
    resp.headers["Cache-Control"] = _MEDIA_CACHE
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@app.route("/media/light/<path:filename>")
def media_light(filename):
    """Version allegee (720p) d'une video publique ; tant qu'elle n'est pas
    prete, on lance sa fabrication et on renvoie a l'original."""
    if ".." in filename or filename.startswith("/") or not _MEDIA_PUBLIC_RE.match(filename):
        abort(404)
    if not videos.is_video(filename) or not os.path.isfile(os.path.join(UPLOAD_DIR, filename)):
        abort(404)
    path = videos.light_ready(filename)
    if not path:
        videos.schedule_light(filename)
        resp = redirect(url_for("media_file", filename=filename))
        resp.headers["Cache-Control"] = "no-store"
        return resp
    resp = make_response(send_from_directory(os.path.dirname(path), os.path.basename(path),
                                             mimetype="video/mp4", conditional=True))
    resp.headers["Cache-Control"] = "public, max-age=86400"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@app.template_global()
def thumb_ok(rel):
    """Vrai si on sait fabriquer une miniature de ce fichier (photo)."""
    return bool(rel) and thumbs.is_raster(rel)


@app.template_global()
def video_poster(rel):
    """Adresse de l'image d'apercu d'une video publique."""
    return url_for("media_poster", filename=rel) if rel else ""


@app.template_global()
def video_src(rel):
    """Adresse de lecture d'une video publique : version allegee si prete."""
    return url_for("media_light", filename=rel) if rel else ""


def _ensure_web_video(stored_rel, fallback_mime="application/octet-stream"):
    """Garantit une video lisible dans TOUS les navigateurs.

    .mp4/.m4v/.webm sont deja web-compatibles. Le .mov (QuickTime) ne se lit
    pas dans Chrome/Firefox : on le reconditionne en .mp4. Les videos de
    telephone etant en H.264/AAC, c'est un simple remux (-c copy +faststart) :
    quasi instantane, sans re-encodage ni perte. Si ffmpeg manque ou echoue
    (codec exotique type ProRes/HEVC), on garde l'original.

    Retourne (stored_rel, mime_type).
    """
    ext = stored_rel.rsplit(".", 1)[-1].lower() if "." in stored_rel else ""
    web_mimes = {"mp4": "video/mp4", "m4v": "video/mp4", "webm": "video/webm"}
    if ext in web_mimes:
        return stored_rel, web_mimes[ext]
    if ext != "mov":
        return stored_rel, fallback_mime
    import shutil
    import subprocess
    if not shutil.which("ffmpeg"):
        return stored_rel, "video/quicktime"
    src = os.path.join(UPLOAD_DIR, stored_rel)
    dst_rel = stored_rel[:-4] + ".mp4"
    dst = os.path.join(UPLOAD_DIR, dst_rel)
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", src, "-c", "copy",
             "-movflags", "+faststart", dst],
            check=True, capture_output=True, timeout=180,
        )
    except Exception as exc:
        app.logger.warning("remux video %s -> mp4 echoue: %s", stored_rel, exc)
        try:
            os.remove(dst)
        except OSError:
            pass
        return stored_rel, "video/quicktime"
    try:
        os.remove(src)
    except OSError:
        pass
    return dst_rel, "video/mp4"


# ---------------------------------------------------------------------------
# Portfolio pilote (showreel photos + videos)
# ---------------------------------------------------------------------------

PORTFOLIO_IMG_SIDE = 3000


def _save_portfolio_file(user, f, *, title="", description="", default_title=False, album_id=None):
    """Enregistre une piece du portfolio. Retourne None, ou le motif du refus :
    (cle fl.portfolio_*, variables du texte), a completer du nom du fichier."""
    ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
    f.stream.seek(0, os.SEEK_END)
    size = f.stream.tell()
    f.stream.seek(0)
    if ext not in ALLOWED_PORTFOLIO_EXT:
        return _upload_refused("portfolio", f, "format", ext=ext, size=size,
                               formats=", ".join(e.upper() for e in sorted(ALLOWED_PORTFOLIO_EXT)))
    kind = services.portfolio_kind_from_ext(ext)
    if kind == "video" and not PUBLIC_VIDEOS_ENABLED:
        diagnostic.record(user["id"], "portfolio", filename=f.filename, ext=ext, size=size, reason="video",
                          detail="videos suspendues")
        return f"{f.filename} : " + i18n.t("video.paused", getattr(g, "lang", i18n.DEFAULT))
    if (kind == "video" and MAX_PORTFOLIO_VIDEOS
            and services.count_portfolio_items(user["id"], "video") >= MAX_PORTFOLIO_VIDEOS):
        return i18n.t("fl.portfolio_video_cap", getattr(g, "lang", i18n.DEFAULT),
                      name=f.filename, max=MAX_PORTFOLIO_VIDEOS)
    limit_mb = PHOTO_INPUT_MB if kind == "image" else MAX_PORTFOLIO_MB
    if size > limit_mb * 1024 * 1024:
        return _upload_refused("portfolio", f, "size", ext=ext, size=size, mb=limit_mb)
    safe_base = "".join(c for c in f.filename if c.isalnum() or c in "._-")[:80] or "file"
    folder = f"portfolio_u{user['id']}"
    os.makedirs(os.path.join(UPLOAD_DIR, folder), exist_ok=True)
    stored = f"{folder}/{int(time.time())}_{secrets.token_hex(3)}_{safe_base}"
    mime = f.mimetype or "application/octet-stream"
    if kind == "image":
        # Photos (2026-12-21) : redressees et reduites (3000 px) au lieu d'etre
        # gardees telles quelles (4 Mo en moyenne) ; HEIC d'iPhone en JPEG,
        # lisible dans tous les navigateurs.
        try:
            stored, mime, size = _reduce_image(f.stream, stored.rsplit(".", 1)[0], PORTFOLIO_IMG_SIDE)
        except Exception:  # noqa: BLE001
            log.warning("photo de portfolio illisible u%s (%s)", user["id"], ext, exc_info=True)
            return _upload_refused("portfolio", f, "unreadable", ext=ext, size=size)
    else:
        f.save(os.path.join(UPLOAD_DIR, stored))
    if kind == "video":
        # .mov -> .mp4 (remux sans perte), puis apercu + version allegee.
        stored, mime = _ensure_web_video(stored, mime)
        try:
            size = os.path.getsize(os.path.join(UPLOAD_DIR, stored))
        except OSError:
            pass
        videos.prepare(stored)
    if not title and default_title:
        title = f.filename.rsplit(".", 1)[0].replace("_", " ")[:120]
    services.add_portfolio_item(
        pilot_user_id=user["id"], title=title, description=description, kind=kind,
        original_filename=f.filename, stored_filename=stored, mime_type=mime, size_bytes=size,
        album_id=album_id,
    )
    return None


@app.route("/espace/pilote/portfolio", methods=["GET", "POST"])
@auth.login_required
def pilot_portfolio():
    user = g.user
    if user["role"] not in ("pilot", "both"):
        abort(403)

    if request.method == "POST":
        # Plusieurs fichiers d'un coup (glisser-deposer) : le titre et la
        # description vont au premier ; les suivants prennent le nom du fichier
        # comme titre, modifiable ensuite.
        files = [f for f in request.files.getlist("file") if f and f.filename]
        if not files:
            flash(i18n.t("fl.no_file_selected", getattr(g, "lang", i18n.DEFAULT)), "error")
            return redirect(url_for("pilot_portfolio"))
        added, refused = 0, []
        album_id = albums.named(user["id"], request.form.get("album"))
        for idx, f in enumerate(files[:20]):
            err = _save_portfolio_file(user, f, album_id=album_id,
                                       title=(request.form.get("title") or "").strip() if idx == 0 else "",
                                       description=(request.form.get("description") or "").strip() if idx == 0 else "",
                                       default_title=len(files) > 1)
            if err:
                refused.append(err)
            else:
                added += 1
        if added:
            flash(i18n.t("fl.portfolio_added", getattr(g, "lang", i18n.DEFAULT), n=added), "success")
        for msg in refused[:5]:
            flash(msg, "error")
        albums.drop_if_empty(album_id, user["id"])
        albums.arrange(user["id"])
        return redirect(url_for("pilot_portfolio"))

    items = services.list_portfolio_items(user["id"])
    my_albums = _own_albums(user, items)
    return render_template(
        "pilot_portfolio.html",
        items=items, albums=my_albums, album_names={a["id"]: a["title_shown"] for a in my_albums},
        upload_refusals=[diagnostic.message(r, getattr(g, "lang", i18n.DEFAULT))
                         for r in diagnostic.recent_for_user(user["id"])],
        max_mb=MAX_PORTFOLIO_MB,
        max_videos=MAX_PORTFOLIO_VIDEOS,
        video_count=services.count_portfolio_items(user["id"], "video"),
    )


def _own_albums(user, items):
    """Les albums du pilote avec le nom qu'il lit : le sien tel quel, ou celui
    d'un album rangé tout seul et sans titre."""
    lang = getattr(g, "lang", i18n.DEFAULT)
    return albums.localize(albums.for_pilot(user["id"], items), lang, lang)


@app.route("/espace/pilote/albums/nouveau", methods=["GET", "POST"], endpoint="album_new")
@app.route("/espace/pilote/albums/<int:album_id>/modifier", methods=["GET", "POST"], endpoint="album_edit")
@auth.login_required
def album_form(album_id=None):
    """Créer ou modifier un album : un nom, un mot, des photos à cocher."""
    user, lang = g.user, getattr(g, "lang", i18n.DEFAULT)
    if user["role"] not in ("pilot", "both"):
        abort(403)
    album = albums.get(album_id, user["id"]) if album_id else None
    if album_id and not album:
        abort(404)
    form, picked = album or {"title": "", "description": ""}, set()
    if request.method == "POST":
        form = {k: request.form.get(k) or "" for k in ("title", "description")}
        picked = {int(i) for i in request.form.getlist("items") if i.isdigit()}
        saved = albums.save(user["id"], form["title"], form["description"], picked, album_id)
        if saved:
            albums.arrange(user["id"])
            flash(i18n.t("album.saved", lang), "success")
            _ping_index([f"/pilotes/{user['id']}/albums/{saved}", "/realisations"])
            return redirect(url_for("album_page", user_id=user["id"], album_id=saved))
        flash(i18n.t("album.need", lang), "error")
    items = services.list_portfolio_items(user["id"])
    names = {a["id"]: a["title_shown"] for a in _own_albums(user, items)}
    if album:
        album["title_shown"] = names[album_id]
        if request.method == "GET":
            picked = {it["id"] for it in items if it["album_id"] == album_id}
            form = {**album, "title": names[album_id]}
    return render_template(
        "album_edit.html", album=album, items=items, picked=picked,
        form={k: form.get(k) or "" for k in ("title", "description")},
        names=names,
    )


@app.route("/espace/pilote/albums/<int:album_id>/supprimer", methods=["POST"])
@auth.login_required
def album_delete(album_id):
    if not albums.delete(album_id, g.user["id"]):
        abort(404)
    albums.arrange(g.user["id"])
    flash(i18n.t("album.deleted", getattr(g, "lang", i18n.DEFAULT)), "info")
    return redirect(url_for("pilot_portfolio"))


@app.route("/espace/pilote/portfolio/<int:item_id>/modifier", methods=["POST"])
@auth.login_required
def pilot_portfolio_update(item_id):
    services.update_portfolio_item(
        item_id, g.user["id"],
        title=(request.form.get("title") or "").strip(),
        description=(request.form.get("description") or "").strip(),
    )
    albums.arrange(g.user["id"])      # le nom d'un album automatique vient des titres
    flash(i18n.t("fl.portfolio_updated", getattr(g, "lang", i18n.DEFAULT)), "success")
    return redirect(url_for("pilot_portfolio"))


@app.route("/espace/pilote/portfolio/<int:item_id>/deplacer", methods=["POST"])
@auth.login_required
def pilot_portfolio_move(item_id):
    """Ordre du portfolio : monter, descendre, ou mettre a la une (1re place,
    qui sert aussi d'apercu sur la fiche et l'annuaire)."""
    direction = request.form.get("sens") or ""
    if direction not in ("haut", "bas", "une"):
        abort(400)
    services.move_portfolio_item(item_id, g.user["id"], direction)
    if request.headers.get("X-Requested-With") == "fetch":
        return jsonify({"ok": True})
    return redirect(url_for("pilot_portfolio") + f"#item-{item_id}")


@app.route("/espace/pilote/portfolio/<int:item_id>/partager", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=4, per_hour=30)
def pilot_portfolio_share(item_id):
    """Publie une realisation dans le fil, avec le meme fichier (pas de copie).
    Retirer la publication ne touche pas au portfolio."""
    it = services.get_portfolio_item(item_id)
    if not it or it["pilot_user_id"] != g.user["id"] or not feed.can_post(g.user):
        abort(404)
    body = "\n\n".join(x for x in ((it.get("title") or "").strip(), (it.get("description") or "").strip()) if x)
    pid = feed.create_post(g.user["id"], body,
                           medias=[(it["stored_filename"], it["kind"], it.get("mime_type"))])
    flash(i18n.t("plus.shared_feed", getattr(g, "lang", i18n.DEFAULT)), "success")
    return redirect(url_for("feed_index") + f"#post-{pid}")


@app.route("/espace/pilote/portfolio/<int:item_id>/supprimer", methods=["POST"])
@auth.login_required
def pilot_portfolio_delete(item_id):
    item = services.delete_portfolio_item(item_id, g.user["id"])
    if item:
        albums.arrange(g.user["id"])
        try:
            os.remove(os.path.join(UPLOAD_DIR, item["stored_filename"]))
        except OSError:
            pass
        thumbs.remove(item["stored_filename"])
        if item.get("thumb_filename"):
            try:
                os.remove(os.path.join(UPLOAD_DIR, item["thumb_filename"]))
            except OSError:
                pass
        flash(i18n.t("fl.portfolio_removed", getattr(g, "lang", i18n.DEFAULT)), "info")
    return redirect(url_for("pilot_portfolio"))


# ---------------------------------------------------------------------------
# Missions client
# ---------------------------------------------------------------------------

def _pilot_unpayable(pilot_id) -> bool:
    """Pilote dans un pays ou Stripe ne verse pas (2026-11-19) : pas de
    demande adressee ni de forfait, on s'ecrit par la messagerie."""
    if not (pilot_id and config.STRIPE_CONNECT_ENABLED):
        return False
    prof = services.get_pilot_profile(pilot_id)
    return bool(prof) and not payments.country_is_payable(prof.get("country") or "")


def _mission_location():
    """Un point choisi prime. Sinon, chercher la ville, jamais l'adresse privée."""
    lat, lng = request.form.get("lat"), request.form.get("lng")
    city = request.form.get("city", "").strip()
    if lat or lng or not city:
        return lat, lng
    country = request.form.get("country", "").strip()
    region = request.form.get("region", "").strip()
    query = ", ".join(filter(None, (city, region)))[:geocode.MAX_QUERY_LEN]
    try:
        point = geocode.lookup(query, country, getattr(g, "lang", i18n.DEFAULT))
        # lookup peut réessayer sans pays. Éviter alors une ville homonyme.
        if point and (not country or not point.get("country") or any(
                point["country"].casefold() == i18n.country_name(country, lang).casefold()
                for lang in i18n.SUPPORTED)):
            return point["lat"], point["lng"]
    except Exception:
        log.warning("Localisation de mission indisponible")
    return None, None


@app.route("/missions/nouvelle", methods=["GET", "POST"])
@auth.login_required(return_to=_mission_url)
def mission_create():
    posting = request.method == "POST"
    target = _mission_target(request.args)
    if posting:
        submitted = _mission_target(request.form, posting=True)
        if any(submitted.get(key) != value for key, value in target.items()):
            abort(400)
        target = submitted
    pkg_arg = target.get("package")
    pkg = services.get_pilot_package(pkg_arg) if pkg_arg else None
    targeted_pilot_id = target.get("pilot")
    if posting and request.form.get("visibility") == "private" and not (targeted_pilot_id or pkg_arg):
        abort(400)
    if pkg_arg:
        if not pkg or not pkg["is_active"] or (targeted_pilot_id and targeted_pilot_id != pkg["pilot_user_id"]):
            abort(404)
        targeted_pilot_id = pkg["pilot_user_id"]
    target_pilot = services.get_pilot_profile(targeted_pilot_id) if targeted_pilot_id else None
    if targeted_pilot_id and (not target_pilot or target_pilot.get("deleted_at")
                              or target_pilot["role"] not in ("pilot", "both")):
        abort(404)
    if _pilot_unpayable(targeted_pilot_id):
        flash(i18n.t("pay.pilot_country_off_msg", getattr(g, "lang", i18n.DEFAULT)), "info")
        return redirect(url_for("pilot_message", user_id=targeted_pilot_id))
    if posting:
        # Demande adressee a un pilote : privee par defaut (lui seul la voit),
        # sauf si le client choisit de l'ouvrir aussi aux autres pilotes.
        is_private = bool(targeted_pilot_id) and request.form.get("visibility") != "open"
        try:
            lat, lng = _mission_location()
            mission_id = services.create_mission(
                g.user["id"],
                title=(request.form.get("title") or "").strip(),
                description=(request.form.get("description") or "").strip(),
                mission_type=request.form.get("mission_type") or "autre",
                country=(request.form.get("country") or "").strip(),
                region=(request.form.get("region") or "").strip(),
                city=(request.form.get("city") or "").strip(),
                lat=lat, lng=lng, from_package_id=pkg_arg,
                targeted_pilot_id=targeted_pilot_id, is_private=is_private,
                address=(request.form.get("address") or "").strip(),
                budget_min=request.form.get("budget_min"),
                budget_max=request.form.get("budget_max"),
                currency=(request.form.get("currency") or DEFAULT_CURRENCY).upper(),
                duration_hours=request.form.get("duration_hours"),
                start_date=(request.form.get("start_date") or "").strip() or None,
                end_date=(request.form.get("end_date") or "").strip() or None,
                is_urgent=_to_bool(request.form.get("is_urgent")),
                requires_insurance=_to_bool(request.form.get("requires_insurance")),
                requires_certifications=request.form.getlist("requires_certifications"),
                requires_capabilities=request.form.getlist("requires_capabilities"),
            )
        except ValueError as exc:
            flash(i18n.t("fl.mission_invalid", getattr(g, "lang", i18n.DEFAULT), error=exc), "error")
            return render_template("mission_create.html", form=request.form,
                                   target_pilot=target_pilot, prefill_package=pkg)
        mission_suivi.set_details(
            mission_id,
            flight_requirements=request.form.get("flight_requirements") or "",
            drone_provider=request.form.get("drone_provider") or "",
            travel_paid_by=request.form.get("travel_paid_by") or "",
            pilots_needed=request.form.get("pilots_needed") or 1)
        # Pilote vise : courriel de demande directe, comme promis sur le
        # formulaire. Diffusion aux pilotes du rayon seulement si la mission
        # est ouverte (pas de pilote vise, ou client qui a choisi d'ouvrir).
        try:
            import mailer
            full = services.get_mission(mission_id)
            if full and not is_private:
                autotranslate.warm_mission(full)
            if full and targeted_pilot_id:
                pilot = db.fetchone(
                    "SELECT id, email, full_name FROM users "
                    "WHERE id=? AND deleted_at IS NULL AND role IN ('pilot', 'both')",
                    (targeted_pilot_id,))
                if pilot and pilot["id"] != g.user["id"] \
                        and not services.is_blocked_between(g.user["id"], pilot["id"]):
                    mailer.send_mission_request(dict(pilot), full, pkg)
            if full and not is_private:
                recipients = [r for r in services.pilots_for_mission_alert(
                    full, exclude_user_id=g.user["id"]) if r.get("id") != targeted_pilot_id]
                mailer.send_mission_alerts(recipients, full)
        except Exception as exc:
            log.warning("alertes mission %s echouees: %s", mission_id, exc)
        if is_private:
            flash(i18n.t("fl.request_sent_to_pilot", getattr(g, "lang", i18n.DEFAULT)), "success")
        else:
            flash(i18n.t("fl.mission_published", getattr(g, "lang", i18n.DEFAULT)), "success")
            _ping_index([f"/missions/{mission_id}", "/missions"])
        return redirect(url_for("mission_detail", mission_id=mission_id))
    form_prefill = {"currency": _currency_for_country(g.user.get("country"))}
    chosen = None
    if pkg:
        # Niveau choisi sur la page du service (forfaits.py) : son prix et ce
        # qu'il ajoute passent dans la demande.
        chosen = forfaits.tier(pkg, _mission_tier(request.args) or "basic") or forfaits.tier(pkg, "basic")
        _lang = getattr(g, "lang", i18n.DEFAULT)
        extra = ""
        if chosen and chosen["key"] != "basic":
            extra = "\n\n" + i18n.t("svc.tier_line", _lang, tier=i18n.t("svc.tier_" + chosen["key"], _lang))
            if chosen["description"]["text"]:
                extra += "\n" + chosen["description"]["text"]
        if chosen and chosen.get("delivery_days"):
            extra += "\n" + i18n.t("svc.delivery", _lang, n=chosen["delivery_days"])
        if chosen and chosen.get("revisions"):
            extra += "\n" + i18n.t("svc.revisions", _lang, n=chosen["revisions"])
        price = chosen["price"] if chosen else pkg["price"]
        form_prefill = {
            "title": pkg["title"],
            "description": pkg["description"]
                + (f"\n\nLivrables : {pkg['deliverables']}" if pkg.get("deliverables") else "") + extra,
            "mission_type": pkg.get("mission_type") or "autre",
            "duration_hours": pkg.get("duration_hours") or "",
            # Forfait « sur devis » (prix 0) : budget laisse vide.
            "budget_min": _money(price) if price else "",
            "budget_max": _money(price) if price else "",
            "currency": pkg["currency"],
            "requires_capabilities": (pkg.get("capabilities") or "").split(","),
        }
    return render_template(
        "mission_create.html",
        form=form_prefill,
        target_pilot=target_pilot,
        prefill_package=pkg,
        prefill_tier=chosen,
    )


@app.route("/missions/<int:mission_id>/cloturer", methods=["POST"])
@auth.login_required
def mission_close(mission_id):
    """Le client ferme sa mission : « J'ai trouve mon pilote » (outcome=found,
    pilote choisi facultatif) ou « Annuler » (outcome=cancelled, ancien
    formulaire sans outcome). Plus personne ne peut ensuite lui ecrire sur
    cette mission ; les pilotes qui avaient repondu sont prevenus."""
    lang = getattr(g, "lang", i18n.DEFAULT)
    m = db.fetchone("SELECT client_user_id, status FROM missions WHERE id=?", (mission_id,))
    if not m or m["client_user_id"] != g.user["id"]:
        abort(403)
    if m["status"] != "open":
        flash(i18n.t("fl.mission_close_only_open", lang), "error")
        return redirect(url_for("mission_detail", mission_id=mission_id))
    outcome = request.form.get("outcome") or "cancelled"
    chosen = _to_int(request.form.get("chosen_pilot_id")) or None
    try:
        mission = mission_suivi.close(mission_id, g.user["id"], outcome, chosen)
    except ValueError:
        flash(i18n.t("fl.failed", lang), "error")
        return redirect(url_for("mission_detail", mission_id=mission_id))
    _notify_mission_closed(mission, chosen_pilot_id=chosen,
                           reason="found" if outcome == "found" else "cancelled")
    flash(i18n.t("suivi.fl_found" if outcome == "found" else "fl.mission_cancelled", lang), "info")
    return redirect(url_for("mission_detail", mission_id=mission_id))


@app.route("/missions/<int:mission_id>/rouvrir", methods=["POST"])
@auth.login_required
def mission_reopen(mission_id):
    if mission_suivi.reopen(mission_id, g.user["id"]):
        flash(i18n.t("suivi.fl_reopened", getattr(g, "lang", i18n.DEFAULT)), "success")
    else:
        flash(i18n.t("fl.failed", getattr(g, "lang", i18n.DEFAULT)), "error")
    return redirect(url_for("mission_detail", mission_id=mission_id))


def _notify_mission_closed(mission: dict, *, chosen_pilot_id=None, reason: str = "found",
                           skip_pilot_id=None) -> int:
    """Previent chaque pilote qui avait repondu : le pilote choisi recoit
    « vous avez ete choisi », les autres « la mission est pourvue » (ou
    annulee). Ne leve jamais."""
    sent = 0
    try:
        link = f"/missions/{mission['id']}"
        for p in mission_suivi.participants(mission["id"]):
            if skip_pilot_id and p["id"] == skip_pilot_id:
                continue   # deja prevenu autrement (devis accepte)
            if chosen_pilot_id and p["id"] == chosen_pilot_id:
                keys = ("suivi.mail_chosen_subject", "suivi.mail_chosen_title", "suivi.mail_chosen_body")
            elif reason == "cancelled":
                keys = ("suivi.mail_cancelled_subject", "suivi.mail_cancelled_title", "suivi.mail_cancelled_body")
            else:
                keys = ("suivi.mail_filled_subject", "suivi.mail_filled_title", "suivi.mail_filled_body")
            if mailer.send_notice(p, subject_key=keys[0], title_key=keys[1], body_key=keys[2],
                                  link=link, button_key="suivi.see_mission", title=mission["title"]):
                sent += 1
    except Exception as exc:  # un avis rate ne bloque pas la fermeture
        log.warning("avis de fermeture de la mission %s : %s", mission.get("id"), exc)
    return sent


@app.route("/missions/<int:mission_id>/questions", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=5, per_hour=30)
def mission_question_ask(mission_id):
    """Question publique d'un pilote sur une mission ouverte a tous : visible
    de tous, le client y repond une fois pour tout le monde."""
    lang = getattr(g, "lang", i18n.DEFAULT)
    back = url_for("mission_detail", mission_id=mission_id) + "#questions"
    m = db.fetchone("SELECT id, title, client_user_id FROM missions WHERE id=?", (mission_id,))
    if not m:
        abort(404)
    if services.is_blocked_between(g.user["id"], m["client_user_id"]):
        flash(i18n.t("block.closed", lang), "error")
        return redirect(back)
    body = (request.form.get("body") or "").strip()
    ok, reason = services.message_passes_filter(body, False)
    if not ok:
        flash(reason or i18n.t("fl.message_blocked", lang), "error")
        return redirect(back)
    try:
        mission_suivi.ask(mission_id, g.user["id"], body)
    except ValueError as exc:
        flash(i18n.t({"short": "suivi.q_short", "closed": "suivi.thread_closed",
                      "too_many": "suivi.q_too_many"}.get(str(exc), "fl.failed"), lang), "error")
        return redirect(back)
    client = db.fetchone("SELECT id, email, full_name, username FROM users WHERE id=?", (m["client_user_id"],))
    if client:
        mailer.send_notice(dict(client), subject_key="suivi.mail_q_subject", title_key="suivi.mail_q_title",
                           body_key="suivi.mail_q_body", link=f"/missions/{mission_id}#questions",
                           button_key="suivi.answer_button", quote=body[:600], title=m["title"])
    flash(i18n.t("suivi.q_sent", lang), "success")
    return redirect(back)


@app.route("/missions/<int:mission_id>/questions/<int:question_id>/repondre", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=10, per_hour=100)
def mission_question_answer(mission_id, question_id):
    lang = getattr(g, "lang", i18n.DEFAULT)
    back = url_for("mission_detail", mission_id=mission_id) + "#questions"
    text = (request.form.get("answer") or "").strip()
    ok, reason = services.message_passes_filter(text, False)
    if not ok:
        flash(reason or i18n.t("fl.message_blocked", lang), "error")
        return redirect(back)
    try:
        q = mission_suivi.answer(question_id, g.user["id"], text)
    except ValueError:
        flash(i18n.t("fl.failed", lang), "error")
        return redirect(back)
    if not q or q["mission_id"] != mission_id:
        abort(403)
    asker = db.fetchone("SELECT id, email, full_name, username FROM users WHERE id=?", (q["asker_user_id"],))
    m = db.fetchone("SELECT title FROM missions WHERE id=?", (mission_id,))
    if asker and m:
        mailer.send_notice(dict(asker), subject_key="suivi.mail_a_subject", title_key="suivi.mail_a_title",
                           body_key="suivi.mail_a_body", link=f"/missions/{mission_id}#questions",
                           button_key="suivi.see_mission", quote=text[:600], title=m["title"])
    flash(i18n.t("suivi.a_saved", lang), "success")
    return redirect(back)


# ---------------------------------------------------------------------------
# Encheres
# ---------------------------------------------------------------------------

@app.route("/missions/<int:mission_id>/enchere", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=20, per_hour=100)
def bid_place(mission_id):
    if g.user["role"] not in ("pilot", "both"):
        flash(i18n.t("fl.bid_pilots_only", getattr(g, "lang", i18n.DEFAULT)), "error")
        return redirect(url_for("mission_detail", mission_id=mission_id))
    _m = db.fetchone("SELECT client_user_id, is_private, targeted_pilot_id FROM missions WHERE id=?",
                     (mission_id,))
    if _m and _m["is_private"] and _m["targeted_pilot_id"] != g.user["id"]:
        abort(404)   # demande reservee a un autre pilote
    if _m and services.is_blocked_between(g.user["id"], _m["client_user_id"]):
        flash(i18n.t("block.bid_refused", getattr(g, "lang", i18n.DEFAULT)), "error")
        return redirect(url_for("mission_detail", mission_id=mission_id))
    price = _to_float(request.form.get("price"))
    if not price or price <= 0:
        flash(i18n.t("fl.bid_price_invalid", getattr(g, "lang", i18n.DEFAULT)), "error")
        return redirect(url_for("mission_detail", mission_id=mission_id))
    description = (request.form.get("description") or "").strip()[:5000]
    # Devis minimal obligatoire : description >= 30 caracteres. Le pilote
    # ne peut pas lacher un prix sec, le client doit pouvoir comparer.
    if len(description) < 30:
        flash(i18n.t("fl.bid_description_short", getattr(g, "lang", i18n.DEFAULT)), "error")
        return redirect(url_for("mission_detail", mission_id=mission_id))
    try:
        services.place_bid(
            mission_id, g.user["id"],
            price=price,
            currency=(request.form.get("currency") or DEFAULT_CURRENCY).upper(),
            eta_hours=_to_float(request.form.get("eta_hours")),
            message=(request.form.get("message") or "").strip(),
            description=description,
            deliverables=(request.form.get("deliverables") or "").strip()[:2000],
            terms=(request.form.get("terms") or "").strip()[:2000],
            lang=getattr(g, "lang", i18n.DEFAULT),
            own_vat=_own_vat_choice(),
        )
    except (LookupError, ValueError) as exc:
        flash(str(exc), "error")
        return redirect(url_for("mission_detail", mission_id=mission_id))
    flash(i18n.t("fl.bid_sent", getattr(g, "lang", i18n.DEFAULT)), "success")
    return redirect(url_for("mission_detail", mission_id=mission_id))


@app.route("/encheres/<int:bid_id>/retirer", methods=["POST"])
@auth.login_required
def bid_withdraw(bid_id):
    services.withdraw_bid(bid_id, g.user["id"])
    return redirect(request.referrer or url_for("dashboard"))


@app.route("/missions/<int:mission_id>/accepter/<int:bid_id>", methods=["POST"])
@auth.login_required
def bid_accept(mission_id, bid_id):
    try:
        booking_id = services.accept_bid(mission_id, bid_id, g.user["id"],
                                         lang=getattr(g, "lang", i18n.DEFAULT))
    except (LookupError, ValueError) as exc:
        flash(str(exc), "error")
        return redirect(url_for("mission_detail", mission_id=mission_id))
    # Les autres pilotes qui avaient repondu savent que la mission est pourvue.
    _bk = db.fetchone("SELECT pilot_user_id FROM bookings WHERE id=?", (booking_id,))
    _m = db.fetchone("SELECT * FROM missions WHERE id=?", (mission_id,))
    if _bk and _m and _m["status"] != "open":   # equipe complete (plusieurs pilotes : apres le dernier)
        _notify_mission_closed(dict(_m), reason="found", skip_pilot_id=_bk["pilot_user_id"])
    flash(i18n.t("fl.bid_accepted", getattr(g, "lang", i18n.DEFAULT)), "success")
    return redirect(url_for("booking_detail", booking_id=booking_id))


@app.route("/missions/<int:mission_id>/refuser/<int:bid_id>", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=20, per_hour=100)
def bid_reject(mission_id, bid_id):
    """Le client refuse un devis. La mission reste ouverte, le pilote
    peut alors reviser et resoumettre un nouveau devis."""
    reason = (request.form.get("reason") or "").strip()
    if services.reject_bid(mission_id, bid_id, g.user["id"], reason=reason):
        flash(i18n.t("fl.bid_rejected", getattr(g, "lang", i18n.DEFAULT)), "info")
    else:
        flash(i18n.t("fl.bid_reject_failed", getattr(g, "lang", i18n.DEFAULT)), "error")
    return redirect(url_for("mission_detail", mission_id=mission_id))


# ---------------------------------------------------------------------------
# Bookings
# ---------------------------------------------------------------------------

@app.route("/reservations/<int:booking_id>")
@auth.login_required
def booking_detail(booking_id):
    booking = services.get_booking(booking_id)
    if not booking:
        abort(404)
    if g.user["id"] not in (booking["client_user_id"], booking["pilot_user_id"]):
        abort(403)
    peer_id = booking["pilot_user_id"] if g.user["id"] == booking["client_user_id"] else booking["client_user_id"]
    is_client_view = g.user["id"] == booking["client_user_id"]
    cancellable = booking["status"] in ("pending_payment", "funded", "in_progress")
    cancellation_preview = (
        services.compute_cancellation_fee(booking)
        if is_client_view and cancellable else None
    )
    return render_template(
        "booking_detail.html",
        booking=booking,
        peer_id=peer_id,
        thread=services.thread(booking["mission_id"], g.user["id"], peer_id),
        cancellation_preview=cancellation_preview,
        pilot_can_cancel=(not is_client_view) and cancellable,
        is_client_view=is_client_view,
        deliverables=services.list_deliverables(booking_id),
        deliverables_locked=bool(booking["delivery_file_id"]) or booking["status"] in DELIVERABLES_LOCKED,
        can_preview=lambda name: thumbs.is_raster(name) or videos.is_video(name),
        payment_expires_on=services.payment_expiry_date(booking),
        max_deliverable_mb=MAX_DELIVERABLE_MB,
        push_home={"aubedrive": f"{config.AUBEDRIVE_URL}/app",
                   "aubephotos": f"{config.AUBEPHOTOS_URL}/app"},
    )


@app.route("/reservations/<int:booking_id>/devis.pdf")
@auth.login_required
def booking_devis_pdf(booking_id):
    booking = services.get_booking(booking_id)
    if not booking:
        abort(404)
    if g.user["id"] not in (booking["client_user_id"], booking["pilot_user_id"]):
        abort(403)
    # Coordonnees du pilote (courriel, telephone, site) : revelees au client
    # seulement une fois la reservation payee (CGU art. 12), comme sur la fiche.
    if not services.has_funded_relation(g.user["id"], booking["pilot_user_id"]):
        booking = dict(booking, pilot_email=None, pilot_phone=None, pilot_portfolio_url=None)
    import pdfgen
    pdf = pdfgen.devis_pdf(booking, _mission_label(booking.get("mission_type") or ""))
    resp = make_response(pdf)
    resp.headers["Content-Type"] = "application/pdf"
    resp.headers["Content-Disposition"] = (
        f'attachment; filename="devis-AP-{booking_id}.pdf"'
    )
    return resp


@app.route("/reservations/<int:booking_id>/statut", methods=["POST"])
@auth.login_required
def booking_status(booking_id):
    status = request.form.get("status") or ""
    try:
        services.update_booking_status(booking_id, status, g.user["id"])
    except ValueError as exc:
        flash(str(exc), "error")
    return redirect(url_for("booking_detail", booking_id=booking_id))


@app.route("/reservations/<int:booking_id>/annuler", methods=["POST"])
@auth.login_required
def booking_cancel_client(booking_id):
    """Annulation initiee par le client : applique la regle de preavis
    (LATE_CANCELLATION_HOURS) et retient une part du devis pour le pilote
    en cas d'annulation tardive (LATE_CANCELLATION_FEE_PCT, defaut 25%)."""
    reason = (request.form.get("reason") or "").strip()
    result = services.cancel_booking_by_client(
        booking_id, g.user["id"], reason=reason,
    )
    if not result.get("ok"):
        flash(result.get("reason") or i18n.t("fl.cancel_refused", getattr(g, "lang", i18n.DEFAULT)), "error")
        return redirect(url_for("booking_detail", booking_id=booking_id))
    if not result.get("paid"):
        flash(i18n.t("fl.booking_cancelled_unpaid", getattr(g, "lang", i18n.DEFAULT)), "success")
        return redirect(url_for("booking_detail", booking_id=booking_id))
    refund = f"{result['refund_amount']:.2f}"
    if result["fee_amount"] > 0:
        # Une phrase entière par cas : part du pilote (annulation tardive ou
        # dédommagement), puis ce qui revient au client.
        flash(i18n.t("fl.booking_cancelled_late" if result["is_late"] else "fl.booking_cancelled_fee",
                     getattr(g, "lang", i18n.DEFAULT),
                     amount=f"{result['fee_amount']:.2f}", refund=refund), "info")
    else:
        flash(i18n.t("fl.booking_cancelled_refund", getattr(g, "lang", i18n.DEFAULT), refund=refund), "success")
    return redirect(url_for("booking_detail", booking_id=booking_id))


@app.route("/reservations/<int:booking_id>/annuler-pilote", methods=["POST"])
@auth.login_required
def booking_cancel_pilot(booking_id):
    """Desistement du pilote : remboursement integral du client, devis retire,
    mission remise en ligne. Jamais de frais pour le client."""
    reason = (request.form.get("reason") or "").strip()
    result = services.cancel_booking_by_pilot(booking_id, g.user["id"], reason=reason)
    if not result.get("ok"):
        flash(result.get("reason") or i18n.t("fl.withdraw_refused", getattr(g, "lang", i18n.DEFAULT)), "error")
        return redirect(url_for("booking_detail", booking_id=booking_id))
    if result.get("paid"):
        flash(i18n.t("fl.withdrawn_refunded", getattr(g, "lang", i18n.DEFAULT),
                     refund=f"{result['refund_amount']:.2f}"), "info")
    else:
        flash(i18n.t("fl.withdrawn", getattr(g, "lang", i18n.DEFAULT)), "info")
    return redirect(url_for("booking_detail", booking_id=booking_id))


@app.route("/reservations/<int:booking_id>/avis", methods=["POST"])
@auth.login_required
def booking_review(booking_id):
    booking = services.get_booking(booking_id)
    if not booking:
        abort(404)
    if g.user["id"] not in (booking["client_user_id"], booking["pilot_user_id"]):
        abort(403)
    if booking["status"] != "completed":
        flash(i18n.t("fl.review_after_completion", getattr(g, "lang", i18n.DEFAULT)), "error")
        return redirect(url_for("booking_detail", booking_id=booking_id))
    target = booking["pilot_user_id"] if g.user["id"] == booking["client_user_id"] else booking["client_user_id"]
    try:
        services.add_review(
            booking_id=booking_id,
            author_user_id=g.user["id"],
            target_user_id=target,
            rating=_to_int(request.form.get("rating"), 5) or 5,
            comment=(request.form.get("comment") or "").strip(),
        )
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("booking_detail", booking_id=booking_id))
    flash(i18n.t("fl.review_thanks", getattr(g, "lang", i18n.DEFAULT)), "success")
    return redirect(url_for("booking_detail", booking_id=booking_id))


# ---------------------------------------------------------------------------
# Livrables booking (upload pilote, download client+pilote, push Aube)
# ---------------------------------------------------------------------------

def _deliverable_dir(booking_id: int) -> str:
    """Sous-dossier dedie a une booking : data/uploads/booking_<id>/."""
    p = os.path.join(UPLOAD_DIR, f"booking_{booking_id}")
    os.makedirs(p, exist_ok=True)
    return p


@app.route("/reservations/<int:booking_id>/livrables", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=20, per_hour=200)
def booking_deliverable_upload(booking_id):
    booking = services.get_booking(booking_id)
    if not booking:
        abort(404)
    # Seul le pilote attribue peut uploader. Le client telecharge ensuite.
    if g.user["id"] != booking["pilot_user_id"]:
        abort(403)
    if booking["status"] not in ("funded", "in_progress", "completed"):
        flash(i18n.t("fl.deliverables_after_funding", getattr(g, "lang", i18n.DEFAULT)), "error")
        return redirect(url_for("booking_detail", booking_id=booking_id))

    files = [f for f in request.files.getlist("file") if f and f.filename]
    back = url_for("booking_detail", booking_id=booking_id) + "#livrables"
    if len(files) > 50:
        flash(i18n.t("bk.delivery_limit", g.lang), "error")
        return redirect(back)
    if not files:
        flash(i18n.t("fl.no_file_selected", getattr(g, "lang", i18n.DEFAULT)), "error")
        return redirect(back)
    label = (request.form.get("label") or "").strip()
    batch, refused = [], []
    for f in files:
        ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
        if ext not in ALLOWED_DELIVERABLE_EXT:
            refused.append(i18n.t("fl.deliverable_bad_format", getattr(g, "lang", i18n.DEFAULT), name=f.filename))
            continue
        # Taille : Flask MAX_CONTENT_LENGTH garde un filet global, on veut un
        # message metier propre ici.
        f.stream.seek(0, os.SEEK_END)
        size = f.stream.tell()
        f.stream.seek(0)
        if not size:
            refused.append(i18n.t("bk.delivery_missing", g.lang))
            continue
        if size > MAX_DELIVERABLE_MB * 1024 * 1024:
            refused.append(i18n.t("fl.deliverable_too_big", getattr(g, "lang", i18n.DEFAULT),
                                  name=f.filename, mb=MAX_DELIVERABLE_MB))
            continue
        safe_base = "".join(c for c in f.filename if c.isalnum() or c in "._-")[:80] or "file"
        stored = f"booking_{booking_id}/{int(time.time())}_{secrets.token_hex(12)}_{safe_base}"
        batch.append(dict(
            label=label if len(files) == 1 else "",
            original_filename=f.filename, stored_filename=stored,
            mime_type=f.mimetype or "application/octet-stream",
            size_bytes=size, kind=services.deliverable_kind_from_ext(ext),
        ))
    if batch and not refused:
        saved = []
        version = None
        try:
            for upload, item in zip(files, batch):
                path = os.path.join(UPLOAD_DIR, item["stored_filename"])
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "xb") as stream:
                    saved.append(path)
                    upload.save(stream)
            version = services.add_deliverables(
                booking_id=booking_id, uploaded_by_user_id=g.user["id"], files=batch,
                expected_delivery=(booking["status"], booking["delivery_file_id"], booking["delivered_at"]),
            )
        finally:
            if not version:
                for path in saved:
                    os.unlink(path)
        if not version:
            flash(i18n.t("bk.delivery_retry", g.lang), "error")
            return redirect(back)
        for item in batch:
            stored = item["stored_filename"]
            if videos.is_video(stored):
                videos.ensure_poster(stored)
        flash(i18n.t("fl.deliverables_uploaded", g.lang, n=len(batch)), "success")
    if refused:
        flash(i18n.t("bk.delivery_rejected", g.lang), "error")
    for msg in refused[:5]:
        flash(msg, "error")
    return redirect(back)


# Statuts ou un livrable ne peut plus etre retire par le pilote.
DELIVERABLES_LOCKED = ("completed", "disputed", "refunded")


def _can_access_deliverable(booking: dict, user_id: int) -> bool:
    return user_id in (booking["pilot_user_id"], booking["client_user_id"])


@app.route("/reservations/<int:booking_id>/livrables/<int:deliv_id>/apercu")
@auth.login_required
def booking_deliverable_preview(booking_id, deliv_id):
    """Miniature privee d'un livrable (photo reduite ou image d'une video),
    reservee au client et au pilote de la reservation."""
    booking = services.get_booking(booking_id)
    d = services.get_deliverable(deliv_id)
    if not booking or not d or d["booking_id"] != booking_id:
        abort(404)
    if not _can_access_deliverable(booking, g.user["id"]):
        abort(403)
    name = d["stored_filename"]
    if thumbs.is_raster(name):
        path, mime = thumbs.ensure(name, 320), "image/webp"
    elif videos.is_video(name):
        path, mime = videos.ensure_poster(name), "image/jpeg"
    else:
        abort(404)
    if not path:
        abort(404)
    resp = make_response(send_from_directory(os.path.dirname(path), os.path.basename(path), mimetype=mime))
    resp.headers["Cache-Control"] = "private, max-age=86400"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@app.route("/reservations/<int:booking_id>/livrables.zip")
@auth.login_required
@security.rate_limit(per_minute=4, per_hour=30)
def booking_deliverables_zip(booking_id):
    """Tous les livrables en une archive, fabriquee a la volee (sans
    compression : photos et videos sont deja compressees ; sans fichier
    temporaire, meme pour plusieurs Go)."""
    booking = services.get_booking(booking_id)
    if not booking:
        abort(404)
    if not _can_access_deliverable(booking, g.user["id"]):
        abort(403)
    items = [d for d in services.list_deliverables(booking_id)
             if os.path.isfile(os.path.join(UPLOAD_DIR, d["stored_filename"]))]
    if not items:
        abort(404)
    import zipstream_lite
    resp = Response(stream_with_context(zipstream_lite.stream(
        [(os.path.join(UPLOAD_DIR, d["stored_filename"]), d["original_filename"]) for d in items])),
        mimetype="application/zip")
    resp.headers["Content-Disposition"] = f'attachment; filename="livrables-AP-{booking_id}.zip"'
    resp.headers["Cache-Control"] = "private, no-store, max-age=0"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@app.route("/reservations/<int:booking_id>/livrables/<int:deliv_id>/download")
@auth.login_required
def booking_deliverable_download(booking_id, deliv_id):
    booking = services.get_booking(booking_id)
    d = services.get_deliverable(deliv_id)
    if not booking or not d or d["booking_id"] != booking_id:
        abort(404)
    if not _can_access_deliverable(booking, g.user["id"]):
        abort(403)
    resp = make_response(send_from_directory(
        UPLOAD_DIR, d["stored_filename"],
        as_attachment=True, download_name=d["original_filename"],
    ))
    resp.headers["Cache-Control"] = "private, no-store, max-age=0"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@app.route("/reservations/<int:booking_id>/livrables/<int:deliv_id>/supprimer",
           methods=["POST"])
@auth.login_required
def booking_deliverable_delete(booking_id, deliv_id):
    booking = services.get_booking(booking_id)
    if not booking:
        abort(404)
    if g.user["id"] != booking["pilot_user_id"]:
        abort(403)
    if booking["status"] in DELIVERABLES_LOCKED:
        # Mission soldee (ou en litige) : les livrables sont la preuve de la
        # livraison et ce que le client a paye. Plus de suppression.
        flash(i18n.t("fl.deliverables_locked", getattr(g, "lang", i18n.DEFAULT)), "error")
        return redirect(url_for("booking_detail", booking_id=booking_id) + "#livrables")
    d = services.delete_deliverable(deliv_id, g.user["id"])
    if d:
        try:
            os.remove(os.path.join(UPLOAD_DIR, d["stored_filename"]))
        except OSError:
            pass
        flash(i18n.t("fl.deliverable_deleted", getattr(g, "lang", i18n.DEFAULT)), "info")
    else:
        flash(i18n.t("fl.deliverable_not_found", getattr(g, "lang", i18n.DEFAULT)), "error")
    return redirect(url_for("booking_detail", booking_id=booking_id))


@app.route("/reservations/<int:booking_id>/livrables/<int:deliv_id>/envoyer/<service>",
           methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=10, per_hour=60)
def booking_deliverable_push(booking_id, deliv_id, service):
    if service not in ("aubedrive", "aubephotos"):
        abort(404)
    booking = services.get_booking(booking_id)
    d = services.get_deliverable(deliv_id)
    if not booking or not d or d["booking_id"] != booking_id:
        abort(404)
    # Seul le client (proprietaire des livrables) peut pousser sur SON
    # AubeDrive / AubePhotos. Le pilote n'a pas a copier dans le drive
    # du client.
    if g.user["id"] != booking["client_user_id"]:
        abort(403)
    # Courriel AubeMail du client (clef d'identite cross-services Aube)
    client = db.fetchone("SELECT username, email FROM users WHERE id=?",
                         (booking["client_user_id"],))
    if not client:
        abort(404)
    email = client["email"] or f"{client['username']}@{config.EMAIL_DOMAIN}"

    if service == "aubedrive":
        result = aube_push.push_to_aubedrive(d, email, booking_id)
    else:
        result = aube_push.push_to_aubephotos(d, email, booking_id)

    lang = getattr(g, "lang", i18n.DEFAULT)
    name = aube_push.SERVICE_NAMES[service]
    if result["ok"]:
        services.mark_deliverable_pushed(deliv_id, service, result["url"])
        flash(Markup('{} <a href="{}" target="_blank" rel="noopener">{} ↗</a>').format(
            i18n.t("push.sent", lang, name=d["label"] or d["original_filename"], service=name),
            result["url"], i18n.t("push.open", lang, service=name)), "success")
    else:
        code = result["code"] if result["code"] in aube_push.SHOWN_ERRORS else "down"
        flash(i18n.t(f"push.err_{code}", lang, service=name, email=email), "error")
    return redirect(url_for("booking_detail", booking_id=booking_id))


# ---------------------------------------------------------------------------
# Bloquer une personne, signaler un contenu (exigence Google Play pour le
# contenu genere par les utilisateurs), et leur examen par l'admin.
# ---------------------------------------------------------------------------

def _back(fallback_endpoint: str = "dashboard", **kw):
    return redirect(security.safe_next(request.form.get("next") or request.referrer,
                                       fallback=url_for(fallback_endpoint, **kw)))


@app.route("/bloquer/<int:user_id>", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=20, per_hour=200)
def block_user(user_id):
    if services.block_user(g.user["id"], user_id):
        flash(i18n.t("block.done", getattr(g, "lang", i18n.DEFAULT)), "success")
    return _back()


@app.route("/debloquer/<int:user_id>", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=20, per_hour=200)
def unblock_user(user_id):
    services.unblock_user(g.user["id"], user_id)
    flash(i18n.t("block.undone", getattr(g, "lang", i18n.DEFAULT)), "success")
    return _back("settings")


@app.route("/signaler", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=6, per_hour=40)
def report_content():
    """Signalement d'un profil, d'une mission ou d'une conversation : trace
    en base + courriel a l'equipe, qui tranche depuis /admin/signalements."""
    lang = getattr(g, "lang", i18n.DEFAULT)
    target_type = (request.form.get("target_type") or "").strip()
    target_id = _to_int(request.form.get("target_id"))
    reason = (request.form.get("reason") or "").strip()
    details = (request.form.get("details") or "").strip()[:2000]
    if target_type not in services.REPORT_TARGETS or not target_id or reason not in services.REPORT_REASONS:
        abort(400)
    # Personne visee : le profil lui-meme, l'auteur de la mission, ou
    # l'interlocuteur du fil (passe par le formulaire, verifie ci-dessous).
    target_user_id = None
    label = ""
    if target_type == "user":
        row = db.fetchone("SELECT id, username FROM users WHERE id=? AND deleted_at IS NULL", (target_id,))
        if not row:
            abort(404)
        target_user_id, label = row["id"], f"profil @{row['username']}"
    elif target_type == "mission":
        m = db.fetchone("SELECT id, title, client_user_id FROM missions WHERE id=?", (target_id,))
        if not m:
            abort(404)
        target_user_id, label = m["client_user_id"], f"mission #{m['id']} « {m['title']} »"
    elif target_type == "post":   # publication du fil (feed.py)
        fp = feed.raw_post(target_id)
        if not fp:
            abort(404)
        target_user_id, label = fp["author_user_id"], f"publication du fil #{fp['id']}"
    elif target_type == "comment":
        fc = feed.raw_comment(target_id)
        if not fc:
            abort(404)
        target_user_id, label = fc["author_user_id"], f"commentaire #{fc['id']} (publication #{fc['post_id']})"
    elif target_type == "job":   # offre d'emploi déposée par une entreprise
        post = job_posts.get(target_id)
        if not post:
            abort(404)
        target_user_id, label = post.get("posted_by"), f"offre d'emploi #{post['id']} « {post['title_fr']} »"
    elif target_type == "project":   # projet partagé (projects.py)
        shared = projects.get(target_id)
        if not projects.is_public(shared):
            abort(404)
        target_user_id, label = shared["owner_id"], f"projet #{shared['id']} « {shared['title']} »"
    else:  # thread : target_id = mission, peer_id = interlocuteur
        peer_id = _to_int(request.form.get("peer_id"))
        if not peer_id or not services.can_message(target_id, g.user["id"], peer_id):
            abort(403)
        target_user_id, label = peer_id, f"conversation mission #{target_id}"
    if target_user_id == g.user["id"]:
        abort(400)
    rid = services.create_report(reporter_id=g.user["id"], target_type=target_type, target_id=target_id,
                                 target_user_id=target_user_id, reason=reason, details=details)
    if rid is None:
        flash(i18n.t("report.already", lang), "error")
        return _back()
    try:
        mailer.send(
            to=config.CONTACT_EMAIL,
            subject=f"[Signalement #{rid}] {reason} — {label}",
            template="report_new",
            context={"report_id": rid, "reason": reason, "label": label, "details": details,
                     "reporter": g.user, "target_user_id": target_user_id,
                     "admin_url": url_for("admin_reports", _external=True)},
        )
    except Exception as exc:  # le courriel ne doit jamais bloquer le signalement
        log.warning("courriel de signalement #%s non envoye : %s", rid, exc)
    flash(i18n.t("report.sent", lang), "success")
    return _back()


@app.route("/api/diagnostic/envoi", methods=["POST"])
@security.rate_limit(per_minute=10, per_hour=60)
def diagnostic_upload_report():
    """static/js/upload.js signale ici un envoi qui a echoue dans le navigateur
    (connexion coupee, delai, erreur du serveur, fichier refuse avant l'envoi) :
    ces echecs n'arrivent jamais jusqu'aux routes d'envoi."""
    import json as _json
    data = request.get_json(silent=True) or {}
    uid = g.user["id"] if getattr(g, "user", None) else None
    files = data.get("files") if isinstance(data.get("files"), list) else [data]
    for it in files[:20]:
        if not isinstance(it, dict):
            continue
        name = str(it.get("name") or "")[:200]
        detail = {k: it.get(k) for k in ("pct", "code", "mb", "formats") if it.get(k) is not None}
        try:
            size = int(it.get("size")) if it.get("size") is not None else None
        except (TypeError, ValueError):
            size = None
        diagnostic.record(uid, str(data.get("place") or "autre"), filename=name,
                          ext=name.rsplit(".", 1)[-1] if "." in name else "", size=size,
                          reason=str(it.get("reason") or data.get("reason") or "server"),
                          detail=_json.dumps(detail, ensure_ascii=False),
                          user_agent=request.headers.get("User-Agent", ""), side="browser")
    return ("", 204)


@app.route("/admin/diagnostic")
@auth.admin_required
def admin_diagnostic():
    lang = getattr(g, "lang", i18n.DEFAULT)
    rows = diagnostic.recent(200)
    for r in rows:
        r["message"] = diagnostic.message(r, lang)
    return render_template("admin_diagnostic.html", rows=rows, summary=diagnostic.summary(30),
                           crashes=diagnostic.recent_crashes(50), seo=_NOINDEX)


@app.route("/admin/signalements")
@auth.admin_required
def admin_reports():
    status = request.args.get("statut") or "open"
    if status not in ("open", "handled", "dismissed"):
        status = "open"
    return render_template("admin_reports.html", reports=services.list_reports(status),
                           status=status, open_count=services.count_reports_open())


@app.route("/admin/signalements/<int:report_id>/statut", methods=["POST"])
@auth.admin_required
def admin_report_status(report_id):
    services.set_report_status(report_id, request.form.get("status") or "handled")
    return redirect(url_for("admin_reports"))


@app.route("/messages")
@auth.login_required
def messages_inbox():
    """Boite de reception : toutes les conversations du compte."""
    return render_template("messages.html", conversations=services.list_conversations(g.user["id"]),
                           conv=None, thread=[], seo=_NOINDEX)


@app.route("/messages/<int:mission_id>/<int:peer_id>")
@auth.login_required
def messages_thread(mission_id, peer_id):
    """Une conversation (mission x interlocuteur), en bulles, avec la liste a
    cote sur grand ecran. Ouverte aussi depuis la mission ou la reservation."""
    user = g.user
    if peer_id == user["id"]:
        abort(403)
    can_write = services.can_message(mission_id, user["id"], peer_id)
    # Mission fermee (2026-12-21) : l'historique reste lisible, sans reponse.
    if not can_write and not db.fetchone(
            "SELECT 1 FROM messages WHERE mission_id=? AND ((sender_user_id=? AND recipient_user_id=?) "
            "OR (sender_user_id=? AND recipient_user_id=?)) LIMIT 1",
            (mission_id, user["id"], peer_id, peer_id, user["id"])):
        abort(403)
    peer = db.fetchone("SELECT id, full_name, username, avatar_path FROM users WHERE id=?", (peer_id,))
    mission = services.get_mission(mission_id)
    if not peer or not mission:
        abort(404)
    booking = db.fetchone(
        "SELECT id, status FROM bookings WHERE mission_id=? AND client_user_id IN (?, ?) "
        "AND pilot_user_id IN (?, ?) ORDER BY id DESC LIMIT 1",
        (mission_id, user["id"], peer_id, user["id"], peer_id),
    )
    conv = {
        "kind": "mission",
        "mission_id": mission_id, "mission_title": mission["title"], "mission_status": mission["status"],
        "peer_id": peer["id"], "peer_name": peer["full_name"] or peer["username"],
        "peer_avatar": peer["avatar_path"], "peer_is_client": mission["client_user_id"] == peer["id"],
        "booking_id": booking["id"] if booking else None,
        "booking_status": booking["status"] if booking else None,
        "funded": services.thread_is_funded(mission_id, user["id"], peer_id),
        "peer_funded": services.thread_is_funded(mission_id, user["id"], peer_id),
        "blocked_by_me": services.has_blocked(user["id"], peer_id),
        "blocked_me": services.has_blocked(peer_id, user["id"]),
        "mission_closed": not can_write,
    }
    conv["contacts_ok"] = conv["funded"] or services.contacts_allowed(
        user["id"] if conv["peer_is_client"] else peer_id)
    # Le fil d'abord (il marque les messages lus), la liste ensuite : la
    # pastille de la conversation ouverte disparait tout de suite.
    thread = services.thread(mission_id, user["id"], peer_id)
    return render_template("messages.html", conversations=services.list_conversations(user["id"]),
                           conv=conv, thread=thread, seo=_NOINDEX)


# Pieces jointes de la messagerie : privees (hors /media), servies seulement
# aux deux personnes du fil. Avant paiement, photos et PDF seulement.
_MSG_ATT_MAX_MB = 25
_MSG_ATT_EXT = {"jpg", "jpeg", "png", "webp", "heic", "heif", "pdf", "kml", "kmz", "geojson", "gpx",
                "dxf", "dwg", "zip", "docx", "xlsx", "csv", "txt"}
_MSG_ATT_EXT_PREPAY = {"jpg", "jpeg", "png", "webp", "heic", "heif", "pdf", "kml", "kmz", "geojson", "gpx"}
# Photos (2026-12-21) : jusqu'a 50 Mo comme les photos de profil, puis reduites
# (cote le plus long 2560 px, JPEG) : lisibles partout, HEIC d'iPhone compris,
# et le disque ne garde que quelques centaines de Ko.
_MSG_IMG_EXT = {"jpg", "jpeg", "png", "webp", "heic", "heif"}
_MSG_IMG_MAX_MB = 50
_MSG_IMG_SIDE = 2560


def _save_message_attachment(user_id, f, funded):
    """Enregistre la piece jointe d'un message. Retourne (dict, None) ou
    (None, motif du refus) ; (None, None) s'il n'y a pas de fichier."""
    if not f or not f.filename:
        return None, None
    ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
    allowed = _MSG_ATT_EXT if funded else _MSG_ATT_EXT_PREPAY
    f.stream.seek(0, os.SEEK_END)
    size = f.stream.tell()
    f.stream.seek(0)
    if ext not in allowed:
        return None, _upload_refused("message", f, "format", ext=ext, size=size,
                                     formats=", ".join(e.upper() for e in sorted(allowed)))
    is_img = ext in _MSG_IMG_EXT
    limit = _MSG_IMG_MAX_MB if is_img else _MSG_ATT_MAX_MB
    if size > limit * 1024 * 1024:
        return None, _upload_refused("message", f, "size", ext=ext, size=size, mb=limit)
    safe_base = "".join(c for c in f.filename if c.isalnum() or c in "._-")[:80] or "fichier"
    folder = f"msg_u{user_id}"
    os.makedirs(os.path.join(UPLOAD_DIR, folder), exist_ok=True)
    stored = f"{folder}/{int(time.time())}_{secrets.token_hex(4)}_{safe_base}"
    if is_img:
        try:
            stored, mime, new_size = _reduce_image(f.stream, stored.rsplit(".", 1)[0], _MSG_IMG_SIDE)
            name = f.filename[:200]
            if not name.lower().endswith(stored[-4:]):
                name = name.rsplit(".", 1)[0][:195] + stored[-4:]
            return {"path": stored, "name": name, "mime": mime, "size": new_size}, None
        except Exception:  # noqa: BLE001
            log.warning("piece jointe image illisible pour u%s (.%s)", user_id, ext, exc_info=True)
            return None, _upload_refused("message", f, "unreadable", ext=ext, size=size)
    f.save(os.path.join(UPLOAD_DIR, stored))
    return {"path": stored, "name": f.filename[:200], "mime": f.mimetype or "application/octet-stream",
            "size": size}, None


def _message_parties(kind, m):
    if kind == "m":
        return (m["sender_user_id"], m["recipient_user_id"])
    return (m["client_user_id"], m["pilot_user_id"])


@app.route("/messages/piece/<kind>/<int:msg_id>")
@auth.login_required
def message_attachment(kind, msg_id):
    m = services.get_message(kind, msg_id)
    if not m or not m.get("attachment_path"):
        abort(404)
    if g.user["id"] not in _message_parties(kind, m):
        abort(403)
    name = m["attachment_path"]
    if request.args.get("apercu") == "1" and thumbs.is_raster(name):
        path = thumbs.ensure(name, 640)
        if path:
            resp = make_response(send_from_directory(os.path.dirname(path), os.path.basename(path),
                                                     mimetype="image/webp"))
            resp.headers["Cache-Control"] = "private, max-age=86400"
            resp.headers["X-Content-Type-Options"] = "nosniff"
            return resp
    inline = thumbs.is_raster(name) or name.lower().endswith(".pdf")
    resp = make_response(send_from_directory(UPLOAD_DIR, name, as_attachment=not inline,
                                             download_name=m.get("attachment_name") or os.path.basename(name)))
    resp.headers["Cache-Control"] = "private, max-age=0"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    if inline:
        resp.headers["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"
    return resp


def _att_json(kind, m):
    if not m.get("attachment_path"):
        return None
    return {"url": url_for("message_attachment", kind=kind, msg_id=m["id"]),
            "name": m.get("attachment_name") or "", "image": thumbs.is_raster(m["attachment_path"])}


@app.route("/api/messages/<int:mission_id>/<int:peer_id>")
@auth.login_required
@security.rate_limit(per_minute=60, per_hour=1500)
def messages_poll(mission_id, peer_id):
    """Nouveaux messages depuis `after` (identifiant), pour rafraichir une
    conversation ouverte sans recharger la page."""
    user = g.user
    if peer_id == user["id"] or not services.can_message(mission_id, user["id"], peer_id):
        abort(403)
    after = _to_int(request.args.get("after")) or 0
    rows = services.thread_after(mission_id, user["id"], peer_id, after)
    return jsonify({"messages": [
        {"id": m["id"], "mine": m["sender_user_id"] == user["id"], "body": m["body"], "at": m["created_at"],
         "att": _att_json("m", m)}
        for m in rows
    ], "unread": services.unread_count(user["id"])})


@app.route("/missions/<int:mission_id>/messages", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=30, per_hour=300)
def mission_message(mission_id):
    peer = _to_int(request.form.get("peer_id"))
    body = (request.form.get("body") or "").strip()
    upload = request.files.get("attachment")
    if peer and (body or (upload and upload.filename)):
        # Autorisation : seuls le client de la mission et un pilote ayant
        # depose un devis dessus peuvent echanger (anti-spam / anti-tiers).
        if not (services.can_message(mission_id, g.user["id"], peer)
                or services.can_write_first(mission_id, g.user["id"], peer)):
            _st = db.fetchone("SELECT status FROM missions WHERE id=?", (mission_id,))
            if _st and _st["status"] != "open":
                flash(i18n.t("suivi.thread_closed", getattr(g, "lang", i18n.DEFAULT)), "error")
                return redirect(url_for("mission_detail", mission_id=mission_id))
            abort(403)
        if services.is_blocked_between(g.user["id"], peer):
            flash(i18n.t("block.closed", getattr(g, "lang", i18n.DEFAULT)), "error")
            return redirect(request.referrer or url_for("messages_inbox"))
        # Filtre anti-bypass : avant que la mission ne soit fundee, on bloque
        # les coordonnees externes (email, tel, whatsapp, etc).
        booking = db.fetchone(
            "SELECT status FROM bookings WHERE mission_id=? "
            "AND (client_user_id=? OR pilot_user_id=?) ORDER BY id DESC LIMIT 1",
            (mission_id, g.user["id"], g.user["id"]),
        )
        funded = booking and booking["status"] in (
            "funded", "in_progress", "completed", "disputed"
        )
        client = db.fetchone("SELECT client_user_id FROM missions WHERE id=?", (mission_id,))["client_user_id"]
        contacts_ok = bool(funded) or services.contacts_allowed(peer if g.user["id"] == client else g.user["id"])
        ok, reason = services.message_passes_filter(body, contacts_ok) if body else (True, None)
        if not ok:
            flash(reason or i18n.t("fl.message_blocked", getattr(g, "lang", i18n.DEFAULT)), "error")
            return redirect(request.referrer or url_for("dashboard"))
        att, err = _save_message_attachment(g.user["id"], upload, bool(funded))
        if err:
            flash(err, "error")
            return redirect(request.referrer or url_for("dashboard"))
        services.send_message(
            mission_id=mission_id,
            sender_user_id=g.user["id"],
            recipient_user_id=peer,
            body=body,
            attachment=att,
        )
    return redirect(request.referrer or url_for("dashboard"))


# ---------------------------------------------------------------------------
# Premier contact : message direct au pilote depuis sa fiche, avant tout devis
# ---------------------------------------------------------------------------
# Comme sur Fiverr : « Envoyer un message » sur la fiche ouvre un fil
# (client, pilote) sans formulaire de mission. Le pilote repond, puis propose
# un devis depuis la conversation (contact_quote) : la demande privee et le
# devis sont crees d'un coup au nom du client, et le fil bascule sous la
# mission (services.propose_quote_from_contact).

def _contact_conv(client_id, pilot_id, user):
    """Contexte du fil « premier contact » pour messages.html, ou None si
    l'utilisateur n'en fait pas partie (ou si le pilote n'a rien recu)."""
    if not user or user["id"] not in (client_id, pilot_id) \
            or not services.can_open_contact(client_id, pilot_id, user["id"]):
        return None
    peer_id = pilot_id if user["id"] == client_id else client_id
    peer = db.fetchone("SELECT id, full_name, username, avatar_path FROM users WHERE id=?", (peer_id,))
    if not peer:
        return None
    funded = services.pair_is_funded(client_id, pilot_id)
    return {
        "kind": "contact", "client_id": client_id, "pilot_id": pilot_id,
        "mission_id": None, "mission_title": None, "mission_status": None,
        "peer_id": peer["id"], "peer_name": peer["full_name"] or peer["username"],
        "peer_avatar": peer["avatar_path"], "peer_is_client": peer_id == client_id,
        "booking_id": None, "booking_status": None,
        "funded": funded, "contacts_ok": (funded or services.contacts_allowed(pilot_id)
                                          or job_posts.recruiting_pair(client_id, pilot_id)),
        "peer_funded": funded, "i_am_pilot": user["id"] == pilot_id,
        "blocked_by_me": services.has_blocked(user["id"], peer_id),
        "blocked_me": services.has_blocked(peer_id, user["id"]),
    }


@app.route("/pilotes/<int:user_id>/message")
@auth.login_required
def pilot_message(user_id):
    """Bouton « Envoyer un message » de la fiche : ouvre (ou rouvre) la
    conversation directe entre le visiteur connecte et ce pilote. Si un devis
    en est deja sorti et reste ouvert, la conversation vit sous la mission."""
    if not services.contact_pilot_ok(g.user["id"], user_id):
        abort(404)
    if not services.contact_thread_exists(g.user["id"], user_id):
        mission_id = services.latest_contact_mission(g.user["id"], user_id, open_only=True)
        if mission_id:
            return redirect(url_for("messages_thread", mission_id=mission_id, peer_id=user_id))
    return redirect(url_for("contact_thread", client_id=g.user["id"], pilot_id=user_id))


@app.route("/messages/contact/<int:client_id>/<int:pilot_id>")
@auth.login_required
def contact_thread(client_id, pilot_id):
    conv = _contact_conv(client_id, pilot_id, g.user)
    if not conv:
        abort(404 if g.user["id"] == client_id else 403)
    thread = services.contact_thread(client_id, pilot_id, g.user["id"])
    return render_template("messages.html", conversations=services.list_conversations(g.user["id"]),
                           conv=conv, thread=thread, seo=_NOINDEX)


@app.route("/messages/contact/<int:client_id>/<int:pilot_id>", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=30, per_hour=300)
def contact_message(client_id, pilot_id):
    conv = _contact_conv(client_id, pilot_id, g.user)
    if not conv:
        abort(404 if g.user["id"] == client_id else 403)
    lang = getattr(g, "lang", i18n.DEFAULT)
    body = (request.form.get("body") or "").strip()[:4000]
    upload = request.files.get("attachment")
    back = redirect(url_for("contact_thread", client_id=client_id, pilot_id=pilot_id))
    if not body and not (upload and upload.filename):
        return back
    if services.is_blocked_between(g.user["id"], conv["peer_id"]):
        flash(i18n.t("block.closed", lang), "error")
        return back
    # Meme filtre que les fils de mission : pas de coordonnees externes tant
    # qu'aucune reservation payee ne lie les deux personnes, sauf avec un
    # pilote que Stripe ne peut pas payer (services.contacts_allowed).
    ok, reason = services.message_passes_filter(body, conv["contacts_ok"]) if body else (True, None)
    if not ok:
        flash(reason or i18n.t("fl.message_blocked", lang), "error")
        return back
    att, err = _save_message_attachment(g.user["id"], upload, conv["funded"])
    if err:
        flash(err, "error")
        return back
    services.send_contact_message(client_id=client_id, pilot_id=pilot_id,
                                  sender_id=g.user["id"], body=body, attachment=att)
    return back


@app.route("/api/messages/contact/<int:client_id>/<int:pilot_id>")
@auth.login_required
@security.rate_limit(per_minute=60, per_hour=1500)
def contact_poll(client_id, pilot_id):
    """Nouveaux messages du fil direct. Quand le pilote vient de proposer un
    devis, le fil a bascule sous la mission : on renvoie l'adresse du
    nouveau fil (`redirect`) pour que la page ouverte y aille d'elle-meme."""
    user = g.user
    after = _to_int(request.args.get("after")) or 0
    if user["id"] in (client_id, pilot_id) and after \
            and not services.contact_thread_exists(client_id, pilot_id):
        mission_id = services.latest_contact_mission(client_id, pilot_id)
        if mission_id:
            peer = pilot_id if user["id"] == client_id else client_id
            return jsonify({"messages": [], "unread": services.unread_count(user["id"]),
                            "redirect": url_for("messages_thread", mission_id=mission_id, peer_id=peer)})
    conv = _contact_conv(client_id, pilot_id, user)
    if not conv:
        abort(403)
    rows = services.contact_thread_after(client_id, pilot_id, user["id"], after)
    return jsonify({"messages": [
        {"id": m["id"], "mine": m["sender_user_id"] == user["id"], "body": m["body"], "at": m["created_at"],
         "att": _att_json("d", m)}
        for m in rows
    ], "unread": services.unread_count(user["id"])})


@app.route("/messages/contact/<int:client_id>/<int:pilot_id>/devis", methods=["GET", "POST"])
@auth.login_required
@security.rate_limit(per_minute=10, per_hour=60)
def contact_quote(client_id, pilot_id):
    """Le pilote propose un devis depuis la conversation : demande privee au
    nom du client + devis, en un formulaire."""
    user = g.user
    if user["id"] != pilot_id or user["role"] not in ("pilot", "both"):
        abort(403)
    conv = _contact_conv(client_id, pilot_id, user)
    if not conv:
        abort(403)
    lang = getattr(g, "lang", i18n.DEFAULT)
    client = db.fetchone("SELECT id, full_name, username, country, city FROM users WHERE id=?", (client_id,))
    if not client:
        abort(404)
    packages = services.list_pilot_packages(pilot_id, only_active=True)
    form = request.form if request.method == "POST" else {}
    if request.method == "POST":
        currency = (form.get("currency") or DEFAULT_CURRENCY).upper()
        mission = {
            "title": (form.get("title") or "").strip()[:120],
            "description": (form.get("need") or "").strip()[:5000],
            "mission_type": form.get("mission_type") or "autre",
            "country": (form.get("country") or "").strip() or (client["country"] or ""),
            "region": (form.get("region") or "").strip()[:120],
            "city": (form.get("city") or "").strip()[:120],
            "currency": currency,
            "duration_hours": _to_float(form.get("duration_hours")),
            "start_date": (form.get("start_date") or "").strip() or None,
            "end_date": (form.get("end_date") or "").strip() or None,
            "from_package_id": _to_int(form.get("from_package_id")),
        }
        bid = {
            "price": _to_float(form.get("price")), "currency": currency,
            "eta_hours": _to_float(form.get("eta_hours")),
            "message": (form.get("message") or "").strip()[:2000],
            "description": (form.get("description") or "").strip()[:5000],
            "deliverables": (form.get("deliverables") or "").strip()[:2000],
            "terms": (form.get("terms") or "").strip()[:2000],
            "own_vat": _own_vat_choice(),
        }
        try:
            mission_id = services.propose_quote_from_contact(client_id, pilot_id, mission=mission,
                                                             bid=bid, lang=lang)
        except (LookupError, ValueError) as exc:
            flash(str(exc), "error")
        else:
            flash(i18n.t("contact.quote_sent", lang), "success")
            return redirect(url_for("messages_thread", mission_id=mission_id, peer_id=client_id))
    return render_template(
        "contact_quote.html", conv=conv, client=dict(client), packages=packages, form=form,
        thread=services.contact_thread(client_id, pilot_id, user["id"])[-6:], seo=_NOINDEX,
        default_currency=_currency_for_country(user.get("country")),
        # Lieu pas encore choisi : estimation d'apres le client, recalculee au depot.
        bid_tax_note=_bid_tax_note(user, {"country": client["country"], "city": client["city"]},
                                   client={"country": client["country"], "city": client["city"]}),
        vat_choice=_vat_choice(user, {"country": client["country"]}, client=dict(client), place_unknown=True),
    )


def _currency_for_country(country) -> str:
    """Devise proposee par defaut d'apres le pays du compte (nom en clair)."""
    c = (country or "").strip().lower()
    for needle, cur in (("canada", "CAD"), ("états-unis", "USD"), ("etats-unis", "USD"), ("united states", "USD"),
                        ("maroc", "MAD"), ("tunisie", "TND"), ("algérie", "DZD"), ("algerie", "DZD"),
                        ("suisse", "CHF"), ("sénégal", "XOF"), ("senegal", "XOF"), ("côte d'ivoire", "XOF")):
        if needle in c:
            return cur
    return DEFAULT_CURRENCY


# ---------------------------------------------------------------------------
# Stripe Connect — onboarding pilote
# ---------------------------------------------------------------------------

@app.route("/espace/pilote/stripe", methods=["GET", "POST"])
@auth.login_required
def stripe_onboard():
    user = g.user
    if user["role"] not in ("pilot", "both"):
        abort(403)
    if not config.STRIPE_CONNECT_ENABLED:
        # Connect pas encore actif cote plateforme : on n'envoie personne vers un
        # onboarding qui echouerait. Message clair, paiement en direct pour l'instant.
        flash(i18n.t("fl.stripe_direct_for_now", getattr(g, "lang", i18n.DEFAULT)), "info")
        return redirect(url_for("pilot_edit"))
    profile = services.get_pilot_profile(user["id"])
    account_id = profile.get("stripe_account_id") if profile else None
    try:
        if not account_id:
            account_id, url = payments.create_pilot_account(
                user, save_account=services.set_pilot_stripe_account)
        else:
            url = payments.fresh_onboarding_link(account_id)
    except payments.StripeCountryUnsupportedError:
        # Pays non supporte par Stripe Connect : on ne cree pas de compte
        # casse. Le pilote peut proposer des devis, mais aucun outil de
        # versement manuel n'existe : ni devis ni paiement, messagerie seulement.
        # Cf. payments.country_is_payable / bandeau base.html.
        flash(i18n.t("fl.stripe_country_unsupported", getattr(g, "lang", i18n.DEFAULT)), "info")
        return redirect(url_for("pilot_edit"))
    except Exception as exc:
        # Ex. Connect pas encore active sur le compte Stripe -> message clair
        # au lieu d'un 500. Cf. dashboard.stripe.com/connect.
        log.error("stripe onboarding failed for user=%s : %s", user["id"], exc)
        flash(i18n.t("fl.stripe_onboarding_unavailable", getattr(g, "lang", i18n.DEFAULT)), "error")
        return redirect(url_for("pilot_edit"))
    return redirect(url)


@app.route("/espace/pilote/stripe/versements")
@auth.login_required
def stripe_dashboard():
    """Ouvre le tableau de bord Stripe Express du pilote : ou en est son argent
    (en attente, disponible, verse a sa banque). Demande du 2026-10-18 apres
    le 1er paiement reel : « comment savoir que ca a ete vire »."""
    user = g.user
    if user["role"] not in ("pilot", "both"):
        abort(403)
    lang = getattr(g, "lang", i18n.DEFAULT)
    profile = services.get_pilot_profile(user["id"])
    account_id = profile.get("stripe_account_id") if profile else None
    if not account_id:
        return redirect(url_for("stripe_onboard"))
    try:
        url = payments.express_dashboard_link(account_id)
    except Exception as exc:
        # Onboarding pas termine : Stripe refuse le lien direct. La page de
        # connexion par courriel de Stripe marche dans tous les cas.
        log.warning("stripe login link failed for user=%s : %s", user["id"], exc)
        return redirect(payments.EXPRESS_LOGIN_URL)
    if not url:
        flash(i18n.t("pay.dashboard_demo", lang), "info")
        return redirect(url_for("pilot_edit"))
    return redirect(url)


@app.route("/stripe/return")
@auth.login_required
def stripe_return():
    user = g.user
    profile = services.get_pilot_profile(user["id"])
    if profile and profile.get("stripe_account_id"):
        st = payments.get_pilot_status(profile["stripe_account_id"])
        services.update_pilot_stripe_status(
            user["id"], st["charges_enabled"], st["payouts_enabled"]
        )
        if st["payouts_enabled"]:
            flash(i18n.t("fl.stripe_activated", getattr(g, "lang", i18n.DEFAULT)), "success")
        else:
            flash(i18n.t("fl.stripe_pending", getattr(g, "lang", i18n.DEFAULT)), "info")
    return redirect(url_for("pilot_edit"))


@app.route("/stripe/fake-onboarding/<account_id>")
@auth.login_required
def stripe_fake_onboarding(account_id):
    """Page interne qui simule l'onboarding Stripe en mode FAKE."""
    if not payments.is_fake():
        abort(404)
    return render_template("stripe_fake_onboarding.html", account_id=account_id)


# ---------------------------------------------------------------------------
# Stripe — paiement client
# ---------------------------------------------------------------------------

@app.route("/reservations/<int:booking_id>/payer", methods=["GET", "POST"])
@auth.login_required
@security.rate_limit(per_minute=10, per_hour=50)
def booking_pay(booking_id):
    booking = services.get_booking(booking_id)
    if not booking or booking["client_user_id"] != g.user["id"]:
        abort(403)
    if booking["status"] != "pending_payment":
        flash(i18n.t("fl.booking_not_payable_status", getattr(g, "lang", i18n.DEFAULT),
                     status=booking["status"]), "info")
        return redirect(url_for("booking_detail", booking_id=booking_id))
    if config.PAYMENTS_PAUSED:
        flash(i18n.t("pay.paused_p", getattr(g, "lang", i18n.DEFAULT)), "info")
        return redirect(url_for("booking_detail", booking_id=booking_id))
    if not payments.is_available():
        flash(i18n.t("fl.payment_temporarily_unavailable", getattr(g, "lang", i18n.DEFAULT)), "error")
        return redirect(url_for("booking_detail", booking_id=booking_id))

    if not config.STRIPE_CONNECT_ENABLED:
        # Connect ferme cote plateforme : ce n'est pas au pilote qu'il faut le
        # reprocher, et lui envoyer un courriel « finalisez Stripe » serait lui
        # demander l'impossible.
        flash(i18n.t("fl.payment_not_open", getattr(g, "lang", i18n.DEFAULT)), "info")
        return redirect(url_for("booking_detail", booking_id=booking_id))

    # Pilote dans un pays ou Stripe ne verse pas depuis le Canada : aucun
    # paiement en ligne. Le client est renvoye vers la conversation avec le
    # pilote (messagerie de la plateforme), sans courriel « finalisez Stripe »
    # au pilote, qui ne pourrait pas le faire.
    pilot_profile = services.get_pilot_profile(booking["pilot_user_id"]) or {}
    if not payments.country_is_payable(pilot_profile.get("country") or ""):
        flash(i18n.t("pay.pilot_country_off", getattr(g, "lang", i18n.DEFAULT)), "info")
        if booking.get("mission_id"):
            return redirect(url_for("messages_thread", mission_id=booking["mission_id"],
                                    peer_id=booking["pilot_user_id"]))
        return redirect(url_for("booking_detail", booking_id=booking_id))

    pilot_acc = pilot_profile.get("stripe_account_id")
    if pilot_acc and not payments.is_fake():
        services.sync_pilot_stripe_status(booking["pilot_user_id"])
    # Compte cree mais versements bloques par Stripe (verification en
    # attente) : on n'encaisse pas un argent qu'on ne pourrait pas verser.
    if services.pilot_payment_state(services.get_pilot_profile(booking["pilot_user_id"])) != "ok":
        flash(i18n.t("fl.pilot_stripe_incomplete", getattr(g, "lang", i18n.DEFAULT)), "error")
        try:
            import mailer
            pilot = db.fetchone(
                "SELECT id, email, full_name FROM users WHERE id=?",
                (booking["pilot_user_id"],),
            )
            if pilot:
                mailer.send_pilot_stripe_required(
                    pilot=dict(pilot),
                    mission={"id": booking.get("mission_id"),
                             "title": booking.get("mission_title", "Mission AubePilot"),
                             "city": booking.get("city")},
                    booking=booking,
                    client={"id": g.user["id"], "full_name": g.user["full_name"]},
                )
        except Exception as exc:
            log.warning("email pilot_stripe_required failed for booking=%s : %s",
                        booking_id, exc)
        return redirect(url_for("booking_detail", booking_id=booking_id))

    # Taxes du pilote inscrit et TVP percue par la plateforme : une ligne
    # chacune sur le recu, avec le nom et le numero de qui la percoit.
    def _collector(l):
        if l.get("by") == "platform":
            return config.PLATFORM_LEGAL_NAME
        return booking.get("pilot_business_name") or booking.get("pilot_name") or ""
    tax_lines = [{"name": f"{i18n.t('tax.' + l['code'], 'fr')} ({_pct(l['rate'])} %) · "
                          f"{_collector(l)} n° {l.get('number') or ''}".replace("  ", " "),
                  "amount": l["amount"]}
                 for l in taxes.loads(booking.get("taxes"))]
    try:
        url = services.start_checkout(
            booking_id, pilot_acc, mission_title=booking.get("mission_title", "Mission AubePilot"),
            client_email=g.user["email"], tax_lines=tax_lines)
    except Exception as exc:
        log.warning("Checkout réservation %s indisponible (%s)", booking_id, type(exc).__name__)
        flash(i18n.t("fl.payment_unavailable", getattr(g, "lang", i18n.DEFAULT)), "error")
        return redirect(url_for("booking_detail", booking_id=booking_id))
    return redirect(url)


@app.route("/reservations/<int:booking_id>/regle-en-direct", methods=["POST"])
@auth.login_required
def booking_settle_offline(booking_id):
    """Le client declare avoir paye le pilote en direct. Ouvert seulement tant
    que Connect est ferme : sinon ce serait une porte de sortie permanente
    pour eviter la commission."""
    if config.STRIPE_CONNECT_ENABLED:
        abort(404)
    booking = services.get_booking(booking_id)
    if not booking or booking["client_user_id"] != g.user["id"]:
        abort(403)
    if services.mark_booking_settled_offline(booking_id, g.user["id"]):
        flash(i18n.t("fl.settled_offline", getattr(g, "lang", i18n.DEFAULT)), "success")
    else:
        flash(i18n.t("fl.booking_not_pending_payment", getattr(g, "lang", i18n.DEFAULT)), "info")
    return redirect(url_for("booking_detail", booking_id=booking_id))


# ---------------------------------------------------------------------------
# Collectes « Soutenez ce pilote »
# ---------------------------------------------------------------------------

def _campaign_can_open(profile) -> bool:
    """Un pilote peut ecrire et publier une collecte des que son brevet est
    verifie : c'est la garantie donnee a ceux qui donnent. Elle parait sur sa
    fiche tout de suite, meme si l'argent ne peut pas encore circuler."""
    return bool(profile and profile.get("is_verified"))


def _contributions_open_for(profile) -> bool:
    """Les contributions en ligne, elles, attendent que le pilote puisse etre
    paye (Connect ouvert cote plateforme + versements actifs sur son compte) :
    on n'encaisse pas un soutien qu'on ne saurait pas reverser. Fermees aussi
    quand les paiements sont en pause."""
    return bool(config.STRIPE_CONNECT_ENABLED and not config.PAYMENTS_PAUSED and profile
                and profile.get("stripe_payouts_enabled") and payments.is_available())


@app.route("/espace/pilote/collecte", methods=["GET", "POST"])
@auth.login_required
def pilot_campaign():
    user = g.user
    if user["role"] not in ("pilot", "both"):
        abort(403)
    profile = services.get_pilot_profile(user["id"])
    campaign = services.active_campaign_for(user["id"])
    can_open = _campaign_can_open(profile)
    if request.method == "POST":
        action = request.form.get("action") or "save"
        if action == "close" and campaign:
            services.close_campaign(campaign["id"], user["id"])
            flash(i18n.t("fl.campaign_closed", getattr(g, "lang", i18n.DEFAULT)), "info")
            return redirect(url_for("pilot_campaign"))
        if not can_open and not campaign:
            flash(i18n.t("fl.campaign_needs_licence", getattr(g, "lang", i18n.DEFAULT)), "error")
            return redirect(url_for("pilot_campaign"))
        champs = dict(title=request.form.get("title") or "", equipment=request.form.get("equipment") or "",
                      reason=request.form.get("reason") or "", goal_amount=request.form.get("goal_amount"))
        erreurs = services.validate_campaign(**champs)
        if erreurs:
            _lang = getattr(g, "lang", i18n.DEFAULT)
            libelles = {"title": i18n.t("fl.campaign_need_title", _lang),
                        "equipment": i18n.t("fl.campaign_need_equipment", _lang),
                        "reason": i18n.t("fl.campaign_need_reason", _lang),
                        "goal": i18n.t("fl.campaign_need_goal", _lang, min=int(config.CAMPAIGN_GOAL_MIN),
                                       max=int(config.CAMPAIGN_GOAL_MAX))}
            flash(i18n.t("fl.campaign_missing", _lang, items=", ".join(libelles[e] for e in erreurs)), "error")
            return redirect(url_for("pilot_campaign"))
        if campaign:
            services.update_campaign(campaign["id"], user["id"], **champs)
            flash(i18n.t("fl.campaign_updated", getattr(g, "lang", i18n.DEFAULT)), "success")
        else:
            services.create_campaign(user["id"], currency=(profile or {}).get("p_currency") or "CAD", **champs)
            flash(i18n.t("fl.campaign_opened", getattr(g, "lang", i18n.DEFAULT)), "success")
            _ping_index([f"/pilotes/{user['id']}"])
        return redirect(url_for("pilot_campaign"))
    return render_template(
        "pilot_campaign.html", profile=profile, campaign=campaign, can_open=can_open,
        contributions_open=_contributions_open_for(profile),
        connect_enabled=bool(config.STRIPE_CONNECT_ENABLED),
        contributions=services.list_contributions(campaign["id"]) if campaign else [],
        goal_min=int(config.CAMPAIGN_GOAL_MIN), goal_max=int(config.CAMPAIGN_GOAL_MAX),
        fee_pct=config.CAMPAIGN_FEE_PCT,
    )


@app.route("/pilotes/<int:user_id>/soutenir", methods=["POST"])
@security.rate_limit(per_minute=10, per_hour=60)
def campaign_contribute(user_id):
    """Le soutien choisit un montant ; on cree la contribution puis on l'envoie
    payer chez Stripe. Pas besoin de compte : un soutien peut etre anonyme."""
    campaign = services.active_campaign_for(user_id)
    if not campaign:
        abort(404)
    if not _contributions_open_for(services.get_pilot_profile(user_id)):
        flash(i18n.t("fl.contributions_closed", getattr(g, "lang", i18n.DEFAULT)), "error")
        return redirect(url_for("pilot_detail", user_id=user_id) + "#soutenir")
    # Un montant libre saisi l'emporte sur le bouton coche
    amount = _to_float(request.form.get("amount_other")) or _to_float(request.form.get("amount"))
    if amount is None or not (config.CONTRIBUTION_MIN <= amount <= config.CONTRIBUTION_MAX):
        flash(i18n.t("fl.contribution_amount_range", getattr(g, "lang", i18n.DEFAULT),
                     min=int(config.CONTRIBUTION_MIN), max=int(config.CONTRIBUTION_MAX),
                     currency=campaign["currency"]), "error")
        return redirect(url_for("pilot_detail", user_id=user_id) + "#soutenir")
    u = getattr(g, "user", None)
    cid = services.create_contribution(
        campaign["id"], amount=amount, currency=campaign["currency"],
        supporter_user_id=u["id"] if u else None,
        supporter_name=(request.form.get("supporter_name") or (u["full_name"] if u else "")),
        supporter_email=(request.form.get("supporter_email") or (u["email"] if u else "")),
        message=request.form.get("message") or "",
        is_public=not _to_bool(request.form.get("anonymous")),
    )
    if not cid:
        flash(i18n.t("fl.contribution_failed", getattr(g, "lang", i18n.DEFAULT)), "error")
        return redirect(url_for("pilot_detail", user_id=user_id) + "#soutenir")
    try:
        session_id, url = payments.create_contribution_session(
            contribution_id=cid, amount=amount, currency=campaign["currency"],
            campaign_title=campaign["title"],
            pilot_name=campaign["pilot_full_name"],
            return_path=url_for("pilot_detail", user_id=user_id),
            supporter_email=(u["email"] if u else (request.form.get("supporter_email") or None)),
        )
    except Exception as exc:
        log.warning("Checkout collecte indisponible (%s)", type(exc).__name__)
        flash(i18n.t("fl.payment_unavailable", getattr(g, "lang", i18n.DEFAULT)), "error")
        return redirect(url_for("pilot_detail", user_id=user_id) + "#soutenir")
    services.attach_contribution_session(cid, session_id)
    return redirect(url)


@app.route("/stripe/fake-contribution/<int:contribution_id>", methods=["GET", "POST"])
def stripe_fake_contribution(contribution_id):
    """Paiement simule d'une contribution, en mode FAKE seulement."""
    if not payments.is_fake():
        abort(404)
    c = services.get_contribution(contribution_id)
    if not c:
        abort(404)
    camp = services.get_campaign(c["campaign_id"])
    if request.method == "POST":
        services.mark_contribution_paid(contribution_id, payment_intent_id=f"pi_fake_contrib_{contribution_id}")
        flash("Contribution simulée reçue. Merci pour ce pilote.", "success")
        return redirect(url_for("pilot_detail", user_id=camp["pilot_user_id"]) + "?soutien=merci")
    return render_template("stripe_fake_contribution.html", contribution=c, campaign=camp)


@app.route("/stripe/fake-checkout/<int:booking_id>", methods=["GET", "POST"])
@auth.login_required
def stripe_fake_checkout(booking_id):
    """Page de paiement simulé en mode FAKE."""
    if not payments.is_fake():
        abort(404)
    booking = services.get_booking(booking_id)
    if not booking or booking["client_user_id"] != g.user["id"]:
        abort(403)
    if request.method == "POST":
        # Simule un paiement réussi
        changed = services.mark_booking_funded(
            booking_id,
            payment_intent_id=f"pi_fake_{booking_id}",
        )
        if changed:
            flash("Paiement simulé reçu. Mission financée.", "success")
        else:
            flash("Cette réservation n'est plus payable.", "error")
        return redirect(url_for("booking_detail", booking_id=booking_id))
    return render_template("stripe_fake_checkout.html", booking=booking)


@app.route("/stripe/webhook", methods=["POST"])
def stripe_webhook():
    """Evenements du compte plateforme (paiements, remboursements)."""
    return _stripe_webhook(payments.webhook_secret())


@app.route("/stripe/webhook/connect", methods=["POST"])
def stripe_webhook_connect():
    """Evenements des comptes pilotes (account.updated) : Stripe ne les livre
    qu'a un endpoint « Connect », qui a son propre secret de signature (env,
    ou base si c'est l'app qui a cree le webhook)."""
    secret = payments.connect_webhook_secret()
    if not secret:
        abort(404)
    return _stripe_webhook(secret)


def _stripe_webhook(secret):
    # En mode FAKE (demo sans cle), le financement passe par
    # /stripe/fake-checkout, jamais par ce webhook : on refuse tout POST ici
    # pour qu'un tiers ne puisse pas forger un evenement non signe marquant
    # une reservation comme 'funded' sans paiement reel.
    if payments.is_fake():
        abort(404)
    if not payments.is_available():
        abort(404)
    payload = request.data
    signature = request.headers.get("Stripe-Signature", "")
    event = payments.parse_webhook(payload, signature, secret)
    if not event:
        return ("bad signature", 400)

    # parse_webhook rend toujours un dict (payments._plain) : depuis
    # stripe-python 15 l'objet du SDK n'est plus un dict et n'a plus de .get().
    etype = event.get("type")
    obj = (event.get("data") or {}).get("object") or {}
    meta = obj.get("metadata") or {}

    if "livemode" in event and bool(event["livemode"]) != payments.is_live():
        return ("mode ignored", 200)
    if event.get("account") and etype != "account.updated":
        return ("account ignored", 200)
    if etype == "checkout.session.completed":
        bid = meta.get("booking_id")
        contrib_id = meta.get("contribution_id")
        pi_id = obj.get("payment_intent")
        session_id = obj.get("id")
        payment_status = obj.get("payment_status")
        amount_total = obj.get("amount_total")
        currency = obj.get("currency")
        if contrib_id:
            # Contribution a une collecte : memes controles de coherence qu'une
            # reservation (session attendue, statut paye, montant et devise).
            try:
                contrib = services.get_contribution(int(contrib_id))
            except (TypeError, ValueError):
                contrib = None
            expected = int(round(float(contrib["amount"]) * 100)) if contrib else None
            if (contrib and contrib.get("stripe_session_id") == str(session_id)
                    and payment_status == "paid" and amount_total == expected
                    and str(currency or "").upper() == str(contrib["currency"]).upper() and pi_id):
                services.mark_contribution_paid(int(contrib_id), payment_intent_id=str(pi_id))
            else:
                log.error("webhook contribution ignore: donnees incoherentes contribution=%r session=%r",
                          contrib_id, session_id)
        elif bid:
            try:
                booking = services.get_booking(int(bid))
            except (TypeError, ValueError):
                booking = None
            # Prix + taxes du pilote, ligne par ligne comme la session Checkout.
            expected_cents = services.booking_amount_cents(booking) if booking else None
            valid = bool(
                booking
                and booking.get("stripe_session_id") == str(session_id)
                and payment_status == "paid"
                and amount_total == expected_cents
                and str(currency or "").upper() == str(booking["currency"]).upper()
                and pi_id
            )
            if valid:
                changed = services.mark_booking_funded(int(bid), payment_intent_id=str(pi_id))
                if not changed:
                    latest = services.get_booking(int(bid))
                    # Une annulation a pu prendre son verrou juste avant le
                    # webhook. Demander un retry Stripe plutot que d'acquitter
                    # definitivement un paiement reel encore non enregistre.
                    if (latest and latest["status"] == "pending_payment"
                            and latest.get("payment_action")):
                        return ("booking busy", 409)
            else:
                log.error(
                    "webhook checkout ignore: donnees incoherentes booking=%r session=%r",
                    bid, session_id,
                )

    elif etype == "account.updated":
        acc_id = obj.get("id")
        status = payments.pilot_status(obj)
        ce, pe = status["charges_enabled"], status["payouts_enabled"]
        if acc_id:
            row = db.fetchone(
                "SELECT user_id FROM pilot_profiles WHERE stripe_account_id=?",
                (acc_id,),
            )
            if row:
                services.update_pilot_stripe_status(row["user_id"], ce, pe)

    elif etype == "charge.refunded":
        pi_id = obj.get("payment_intent")
        if pi_id and bool(obj.get("refunded")):
            services.mark_booking_fully_refunded(str(pi_id))

    elif etype == "charge.dispute.created":
        # Contestation bancaire du client : on gele la reservation (litige),
        # ni auto-liberation ni validation tant que Stripe n'a pas tranche.
        pi_id = obj.get("payment_intent")
        if pi_id:
            services.mark_booking_disputed_by_stripe(str(pi_id), str(obj.get("reason") or ""))
    return ("ok", 200)


# ---------------------------------------------------------------------------
# Confirmation client / dispute / refund
# ---------------------------------------------------------------------------

@app.post("/reservations/<int:booking_id>/correction")
@auth.login_required
def booking_revision(booking_id):
    if not services.request_revision(booking_id, g.user["id"], request.form.get("version", type=int),
                                     request.form.get("note", "")):
        flash(i18n.t("fl.validate_failed", g.lang), "error")
    return redirect(url_for("booking_detail", booking_id=booking_id))


@app.route("/reservations/<int:booking_id>/valider", methods=["POST"])
@auth.login_required
def booking_confirm(booking_id):
    version = request.form.get("version", type=int)
    current = services.get_booking(booking_id)
    if not current or current["client_user_id"] != g.user["id"]:
        abort(403)
    if not current["settled_offline"] and (not current["delivered_at"] or current["delivery_file_id"] != version):
        flash(i18n.t("fl.validate_failed", g.lang), "error")
        return redirect(url_for("booking_detail", booking_id=booking_id))
    if services.confirm_completion(booking_id, g.user["id"], version=version):
        flash(i18n.t("fl.mission_validated", getattr(g, "lang", i18n.DEFAULT)), "success")
        return redirect(url_for("booking_detail", booking_id=booking_id))
    booking = services.get_booking(booking_id)
    if (booking and booking["client_user_id"] == g.user["id"]
            and booking["status"] in ("funded", "in_progress")):
        # Droits et statut corrects : c'est le virement au pilote qui a
        # echoue (Stripe indisponible, compte pilote incomplet). Rien n'est
        # perdu, les fonds restent sous sequestre ; l'auto-liberation rejouera.
        log.error("validation booking=%s : virement au pilote non effectue", booking_id)
        flash(i18n.t("fl.transfer_refused", getattr(g, "lang", i18n.DEFAULT)), "error")
    else:
        flash(i18n.t("fl.validate_failed", getattr(g, "lang", i18n.DEFAULT)), "error")
    return redirect(url_for("booking_detail", booking_id=booking_id))


@app.route("/reservations/<int:booking_id>/dispute", methods=["POST"])
@auth.login_required
def booking_dispute_open(booking_id):
    reason = (request.form.get("reason") or "").strip()
    if services.open_dispute(booking_id, g.user["id"], reason):
        flash(i18n.t("fl.dispute_opened", getattr(g, "lang", i18n.DEFAULT)), "info")
    else:
        flash(i18n.t("fl.dispute_failed", getattr(g, "lang", i18n.DEFAULT)), "error")
    return redirect(url_for("booking_detail", booking_id=booking_id))


@app.route("/admin/reservations/<int:booking_id>/refund", methods=["POST"])
@auth.admin_required
def admin_refund(booking_id):
    if (request.form.get("amount") or "").strip():
        flash("Les remboursements partiels sont désactivés : utilisez le remboursement intégral.", "error")
    elif services.refund_booking(booking_id, amount=None, admin_user=g.user["id"]):
        flash("Remboursement intégral effectué.", "success")
    else:
        flash("Refund échoué.", "error")
    return redirect(url_for("booking_detail", booking_id=booking_id))


@app.route("/admin/reservations/<int:booking_id>/liberer", methods=["POST"])
@auth.admin_required
def admin_release(booking_id):
    """Litige tranche en faveur du pilote : sa part lui est viree, la mission
    est cloturee. Meme chemin money-safe que la validation client."""
    if services.resolve_dispute_for_pilot(booking_id, g.user["id"]):
        flash("Litige tranché : le pilote a été payé, la mission est terminée.", "success")
    else:
        flash("Impossible de clôturer ce litige (statut, compte pilote ou virement refusé).", "error")
    return redirect(url_for("booking_detail", booking_id=booking_id))


@app.route("/admin/disputes")
@auth.admin_required
def admin_disputes():
    rows = db.fetchall(
        "SELECT b.*, m.title AS mission_title, "
        "       cu.full_name AS client_name, pu.full_name AS pilot_name "
        "FROM bookings b "
        "JOIN missions m ON m.id=b.mission_id "
        "JOIN users cu ON cu.id=b.client_user_id "
        "JOIN users pu ON pu.id=b.pilot_user_id "
        "WHERE b.status='disputed' ORDER BY b.id DESC"
    )
    return render_template("admin_disputes.html", disputes=[dict(r) for r in rows])


# ---------------------------------------------------------------------------
# API JSON
# ---------------------------------------------------------------------------

# Limite anti-DoS sur les endpoints de listing
API_MAX_LIMIT = 100


def _api_limit(default: int) -> int:
    return min(max(_to_int(request.args.get("limit"), default) or default, 1), API_MAX_LIMIT)


@app.route("/api/geocode")
@security.rate_limit(per_minute=30, per_hour=300)
def api_geocode():
    """Code postal / adresse / ville -> coordonnees (cache serveur).
    Utilise par les formulaires de recherche et l'app mobile."""
    q = (request.args.get("q") or "").strip()
    if len(q) < 2:
        return jsonify({"error": "q requis"}), 400
    geo = geocode.lookup(q[:geocode.MAX_QUERY_LEN],
                         (request.args.get("country") or "").strip(),
                         getattr(g, "lang", i18n.DEFAULT))
    if not geo:
        return jsonify({"found": False, "q": q})
    return jsonify({"found": True, "q": q, **geo})


@app.route("/api/pilotes")
@security.rate_limit(per_minute=60, per_hour=600)
def api_pilots():
    country = request.args.get("country", "").strip()
    geo = _resolve_near(country)
    pilots = services.search_pilots(
        country=country,
        city=request.args.get("city", "").strip(),
        mission_type=request.args.get("mission_type", "").strip(),
        capability=request.args.get("capability", "").strip(),
        text=request.args.get("q", "").strip(),
        lat=geo["lat"], lng=geo["lng"], radius_km=geo["radius_km"],
        strict_radius=geo["near_only"],
        min_rating=_to_float(request.args.get("min_rating"), 0) or 0,
        only_available=_to_bool(request.args.get("only_available", "1")),
        only_verified=_to_bool(request.args.get("only_verified", "0")),
        only_insured=_to_bool(request.args.get("only_insured", "0")),
        authority=request.args.get("authority", "").strip(),
        kind=_profile_kind(request.args.get("kind")),
        limit=_api_limit(50),
    )
    return jsonify({
        "count": len(pilots), "pilots": [_public_pilot_json(p) for p in pilots],
        "near": {"query": geo["near"], "label": geo["near_label"],
                 "lat": geo["lat"], "lng": geo["lng"],
                 "radius_km": geo["radius_km"], "found": not geo["near_error"]},
    })


@app.route("/api/missions")
@security.rate_limit(per_minute=60, per_hour=600)
def api_missions():
    country = request.args.get("country", "").strip()
    geo = _resolve_near(country)
    missions = services.search_missions(
        country=country,
        city=request.args.get("city", "").strip(),
        mission_type=request.args.get("mission_type", "").strip(),
        status=request.args.get("status", "open"),
        lat=geo["lat"], lng=geo["lng"], radius_km=geo["radius_km"],
        strict_radius=geo["near_only"],
        only_urgent=_to_bool(request.args.get("only_urgent", "0")),
        limit=_api_limit(100),
    )
    return jsonify({
        "count": len(missions), "missions": [_public_mission_json(m) for m in missions],
        "near": {"query": geo["near"], "label": geo["near_label"],
                 "lat": geo["lat"], "lng": geo["lng"],
                 "radius_km": geo["radius_km"], "found": not geo["near_error"]},
    })


@app.route("/api/stats")
@security.rate_limit(per_minute=60, per_hour=600)
def api_stats():
    return jsonify(services.public_stats())


# ---------------------------------------------------------------------------
# Erreurs
# ---------------------------------------------------------------------------

_NOINDEX = {"robots": "noindex, nofollow"}


@app.errorhandler(404)
def _404(_e):
    return render_template("error.html", seo=_NOINDEX, code=404,
                           message=i18n.t("fl.err_not_found", getattr(g, "lang", i18n.DEFAULT))), 404


@app.errorhandler(403)
def _403(_e):
    return render_template("error.html", seo=_NOINDEX, code=403,
                           message=i18n.t("fl.err_forbidden", getattr(g, "lang", i18n.DEFAULT))), 403


@app.errorhandler(500)
def _500(e):
    """Plantage : la personne voit une page claire, l'equipe recoit le
    diagnostic (diagnostic.record_crash, puis courriel groupe)."""
    orig = getattr(e, "original_exception", None) or e
    diagnostic.record_crash(
        orig, method=request.method, path=request.full_path.rstrip("?"), endpoint=request.endpoint or "",
        user_id=(g.user["id"] if getattr(g, "user", None) else None),
        user_agent=request.headers.get("User-Agent", ""))
    try:
        return render_template("error.html", seo=_NOINDEX, code=500,
                               message=i18n.t("fl.err_server", getattr(g, "lang", i18n.DEFAULT))), 500
    except Exception:  # noqa: BLE001 - le gabarit lui-meme peut etre en cause
        return ("Erreur du serveur. L'équipe a été prévenue. / Server error. The team has been notified.", 500)


@app.errorhandler(413)
def _413(_e):
    # MAX_CONTENT_LENGTH = max(MAX_UPLOAD_MB, MAX_DELIVERABLE_MB) : on affiche
    # le vrai plafond global, pas l'ancien 10 Mo trompeur. Les routes (portfolio
    # 200 Mo, livrables 1 Go) renvoient deja leur propre message plus precis.
    return render_template("error.html", seo=_NOINDEX, code=413,
                           message=i18n.t("fl.err_too_large", getattr(g, "lang", i18n.DEFAULT),
                                          mb=MAX_DELIVERABLE_MB)), 413


@app.context_processor
def _inject_announcement():
    """Annonce de la plateforme (feed.current_announcement) pour le bandeau de
    base.html : titre traduit dans la langue de la page quand la traduction est
    en cache (sinon l'original, la traduction part au fil de fond)."""
    from flask import has_request_context
    if not has_request_context() or request.endpoint in (None, "static"):
        return {"announcement": None}
    try:
        ann = feed.current_announcement()
    except Exception:   # base pas encore migrée : jamais de page cassée pour un bandeau
        return {"announcement": None}
    if not ann:
        return {"announcement": None}
    item = {"title": ann["title"], "src_lang": ann["lang"]}
    autotranslate.localize_titles([item], getattr(g, "lang", i18n.DEFAULT))
    return {"announcement": {"id": ann["id"], "title": item["title_shown"], "lang": item["title_lang"],
                             "url": url_for("feed_post", post_id=ann["id"])}}


@app.context_processor
def _inject_payments():
    """Expose des helpers paiement pour les templates."""
    return {
        "auto_release_days": AUTO_RELEASE_DAYS,
    }


# ---------------------------------------------------------------------------
# Une URL par langue : /en/..., /es/..., pour chaque page publique
# ---------------------------------------------------------------------------

def _english_auth_alias(endpoint: str):
    """/login, /signup… : les adresses que tapent les visiteurs anglophones.
    Redirige vers la vraie page dans la langue du visiteur (cookie, puis
    navigateur) ; un navigateur sans preference connue recoit l'anglais,
    puisqu'il a tape une adresse en anglais. La chaine de requete suit
    (?role=pilot, ?next=…)."""
    lang = i18n.resolve_lang()
    if lang == i18n.DEFAULT and request.cookies.get(i18n.COOKIE) != i18n.DEFAULT:
        lang = "en"
    target = url_for(endpoint, lang=lang)
    if request.query_string:
        target += "?" + request.query_string.decode("utf-8", "ignore")
    return redirect(target, code=302)


for _path in ("/login", "/log-in", "/signin", "/sign-in"):
    app.add_url_rule(_path, "alias" + _path.replace("/", "_").replace("-", "_"),
                     lambda: _english_auth_alias("login"))
for _path in ("/signup", "/sign-up", "/register", "/join"):
    app.add_url_rule(_path, "alias" + _path.replace("/", "_").replace("-", "_"),
                     lambda: _english_auth_alias("register"))


# ---------------------------------------------------------------------------
# Fil des pilotes (/fil, 2026-11-20) : publications, j'aime, commentaires.
# Lecture publique ; publier = pilotes ; aimer/commenter = tout compte.
# ---------------------------------------------------------------------------

_FEED_IMG_EXT = {"jpg", "jpeg", "png", "webp", "heic"}


def _feed_ext(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""


def _save_feed_media(user_id: int, f):
    """Enregistre la photo ou la video jointe. (chemin, type, mime) ou
    ValueError('format'|'size')."""
    ext = _feed_ext(f.filename)
    if ext not in ALLOWED_PORTFOLIO_EXT:
        raise ValueError("format")
    f.stream.seek(0, os.SEEK_END)
    size = f.stream.tell()
    f.stream.seek(0)
    if size > MAX_PORTFOLIO_MB * 1024 * 1024:
        raise ValueError("size")
    kind = "image" if ext in _FEED_IMG_EXT else "video"
    safe_base = "".join(c for c in f.filename if c.isalnum() or c in "._-")[:80] or "file"
    folder = f"feed_u{user_id}"
    os.makedirs(os.path.join(UPLOAD_DIR, folder), exist_ok=True)
    stored = f"{folder}/{int(time.time())}_{secrets.token_hex(3)}_{safe_base}"
    f.save(os.path.join(UPLOAD_DIR, stored))
    mime = f.mimetype or "application/octet-stream"
    if kind == "video":
        stored, mime = _ensure_web_video(stored, mime)
        videos.prepare(stored)
    return stored, kind, mime


def _remove_feed_media(path):
    # Seuls les fichiers propres au fil : une realisation partagee depuis le
    # portfolio reste dans le portfolio quand on retire la publication.
    if not path or not path.startswith("feed_u"):
        return
    try:
        os.remove(os.path.join(UPLOAD_DIR, path))
    except OSError:
        pass
    thumbs.remove(path)


@app.route("/fil", methods=["GET", "POST"])
@security.rate_limit(per_minute=4, per_hour=30, methods=("POST",))
def feed_index():
    lang = getattr(g, "lang", i18n.DEFAULT)
    viewer = getattr(g, "user", None)
    if request.method == "POST":
        if not viewer:
            return redirect(url_for("login", next=url_for("feed_index")))
        if not feed.can_post(viewer):
            abort(403)
        body = (request.form.get("body") or "").strip()
        medias = []
        files = [f for f in request.files.getlist("media") if f and f.filename][:feed.MEDIA_MAX]
        # Plafond des videos du fil (place disque), verifie AVANT d'ecrire quoi
        # que ce soit : la publication est refusee entiere, rien a moitie.
        new_videos = sum(1 for f in files if _feed_ext(f.filename) in ALLOWED_PORTFOLIO_EXT
                         and _feed_ext(f.filename) not in _FEED_IMG_EXT)
        if new_videos and not PUBLIC_VIDEOS_ENABLED:
            flash(i18n.t("video.paused", lang), "error")
            return redirect(url_for("feed_index"))
        if (new_videos and MAX_FEED_VIDEOS
                and feed.count_active_videos(viewer["id"]) + new_videos > MAX_FEED_VIDEOS):
            flash(i18n.t("feed.err_video_cap", lang, max=MAX_FEED_VIDEOS), "error")
            return redirect(url_for("feed_index"))
        for f in files:
            try:
                medias.append(_save_feed_media(viewer["id"], f))
            except ValueError as exc:
                for m in medias:   # rien a moitie : on retire ce qui etait deja enregistre
                    _remove_feed_media(m[0])
                key = "feed.err_size" if str(exc) == "size" else "feed.err_format"
                flash(i18n.t(key, lang, mb=MAX_PORTFOLIO_MB), "error")
                return redirect(url_for("feed_index"))
        try:
            announce = bool(viewer.get("is_admin")) and request.form.get("annonce") == "1"
            pid = feed.create_post(viewer["id"], body, medias=medias, announce=announce)
        except ValueError:
            flash(i18n.t("feed.err_empty", lang), "error")
            return redirect(url_for("feed_index"))
        flash(i18n.t("ann.made" if announce else "feed.posted", lang), "success")
        return redirect(url_for("feed_index") + f"#post-{pid}")
    media_only = request.args.get("medias") == "1"
    following = bool(viewer) and request.args.get("abonnements") == "1"
    author = services.get_user(_to_int(request.args.get("auteur"))) if request.args.get("auteur") else None
    before = _to_int(request.args.get("avant"))
    posts = feed.list_posts(viewer["id"] if viewer else None, before_id=before, media_only=media_only,
                            author_id=author["id"] if author else None,
                            following_of=viewer["id"] if following else None,
                            limit=feed.PAGE + 1)
    more = len(posts) > feed.PAGE
    posts = posts[:feed.PAGE]
    pinned = None
    if not (media_only or following or author or before):
        ann = feed.current_announcement()
        pinned = feed.get_post(ann["id"], viewer["id"] if viewer else None) if ann else None
        if pinned:
            autotranslate.localize_fields([pinned], ("body",), lang, src_lang=ann["lang"])
            posts = [p for p in posts if p["id"] != pinned["id"]]
    return render_template("feed.html", posts=posts, media_only=media_only, following=following,
                           author=author, pinned=pinned,
                           next_before=posts[-1]["id"] if (more and posts) else None,
                           can_post=feed.can_post(viewer), max_mb=MAX_PORTFOLIO_MB,
                           media_max=feed.MEDIA_MAX, video_max=MAX_FEED_VIDEOS,
                           video_used=(feed.count_active_videos(viewer["id"])
                                       if feed.can_post(viewer) and MAX_FEED_VIDEOS else 0))


@app.route("/fil/<int:post_id>")
def feed_post(post_id):
    viewer = getattr(g, "user", None)
    post = feed.get_post(post_id, viewer["id"] if viewer else None)
    if not post:
        abort(404)
    ann = feed.current_announcement()
    if ann and ann["id"] == post["id"]:
        post["is_announcement"] = True
        autotranslate.localize_fields([post], ("body",), getattr(g, "lang", i18n.DEFAULT), src_lang=ann["lang"])
    return render_template("feed_post.html", post=post)


@app.route("/fil/<int:post_id>/annonce", methods=["POST"])
@auth.login_required
def feed_announce(post_id):
    """Admin : faire d'une de ses publications l'annonce de la plateforme, ou la retirer."""
    if not g.user.get("is_admin"):
        abort(403)
    p = feed.raw_post(post_id)
    if not p or p["author_user_id"] != g.user["id"]:
        abort(404)
    on = request.form.get("on") == "1"
    feed.set_announcement(post_id, on)
    flash(i18n.t("ann.made" if on else "ann.removed", getattr(g, "lang", i18n.DEFAULT)), "success")
    return redirect(url_for("feed_post", post_id=post_id))


@app.route("/fil/<int:post_id>/aimer", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=40, per_hour=400)
def feed_like(post_id):
    """J'aime ou une autre reaction (champ reaction, feed.REACTIONS)."""
    try:
        r = feed.react(post_id, g.user["id"], request.form.get("reaction") or "like")
    except LookupError:
        abort(404)
    except PermissionError:
        abort(403)
    if request.headers.get("X-Requested-With") == "fetch":
        return jsonify({"liked": r["reaction"] is not None, "likes": r["total"],
                        "reaction": r["reaction"], "top": r["top"]})
    return _back("feed_index")


@app.route("/fil/<int:post_id>/commenter", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=8, per_hour=120)
def feed_comment(post_id):
    lang = getattr(g, "lang", i18n.DEFAULT)
    try:
        cid = feed.add_comment(post_id, g.user["id"], request.form.get("body") or "")
    except LookupError:
        abort(404)
    except PermissionError:
        flash(i18n.t("feed.err_blocked", lang), "error")
        return _back("feed_index")
    except ValueError:
        return _back("feed_index")
    post = feed.raw_post(post_id)
    if post and post["author_user_id"] != g.user["id"]:
        author = services.get_user(post["author_user_id"])
        if author:
            mailer.send_feed_comment(author, g.user, post_id, request.form.get("body") or "")
    nxt = security.safe_next(request.form.get("next"), fallback=url_for("feed_post", post_id=post_id))
    return redirect(nxt.split("#")[0] + f"#comment-{cid}")


@app.route("/fil/<int:post_id>/supprimer", methods=["POST"])
@auth.login_required
def feed_delete(post_id):
    paths = feed.post_media_paths(post_id)
    p = feed.delete_post(post_id, g.user)
    if not p:
        abort(403)
    for path in paths:
        _remove_feed_media(path)
    flash(i18n.t("feed.deleted", getattr(g, "lang", i18n.DEFAULT)), "info")
    return redirect(url_for("feed_index"))


@app.route("/fil/suivre/<int:user_id>", methods=["POST"])
@auth.login_required
@security.rate_limit(per_minute=30, per_hour=300)
def feed_follow(user_id):
    target = services.get_user(user_id)
    if not target or target.get("deleted_at"):
        abort(404)
    try:
        on = feed.toggle_follow(g.user["id"], user_id)
    except ValueError:
        abort(400)
    except PermissionError:
        abort(403)
    if request.headers.get("X-Requested-With") == "fetch":
        return jsonify({"following": on, "followers": feed.follower_count(user_id)})
    return _back("feed_index")


@app.route("/fil/notifications")
@auth.login_required
def feed_notifications():
    items = feed.list_notifications(g.user["id"])
    unread = {n["id"] for n in items if not n["read_at"]}
    feed.mark_notifications_read(g.user["id"])
    return render_template("feed_notifications.html", items=items, unread=unread,
                           seo=_NOINDEX)


@app.route("/fil/commentaire/<int:comment_id>/supprimer", methods=["POST"])
@auth.login_required
def feed_comment_delete(comment_id):
    if not feed.delete_comment(comment_id, g.user):
        abort(403)
    return _back("feed_index")


@app.route("/fr/", defaults={"rest": ""})
@app.route("/fr/<path:rest>")
def french_prefix_redirect(rest):
    """Le francais vit a la racine (/pays, /inscription) ; un lien ecrit avec
    /fr/ (courriel, invitation) y est renvoye pour de bon, requete comprise."""
    target = "/" + rest.lstrip("/\\")      # jamais « //autre-site » (redirection ouverte)
    if request.query_string:
        target += "?" + request.query_string.decode("latin-1")
    return redirect(target, code=301)


def _register_lang_routes():
    """Double chaque regle publique avec un prefixe <lang> (hors langue par
    defaut, qui garde la racine). Meme vue, memes methodes : les formulaires
    (connexion, contact) postent sur l'URL de leur langue."""
    for rule in list(app.url_map.iter_rules()):
        if rule.endpoint not in LANG_ENDPOINTS or "lang" in rule.arguments:
            continue
        # Codes entre guillemets : « zh-hant » n'est pas un argument nu valide pour any().
        codes = ",".join(repr(c) for c in endpoint_langs(rule.endpoint) if c != i18n.DEFAULT)
        prefix = f"/<any({codes}):lang>"
        app.add_url_rule(
            prefix + rule.rule, endpoint=rule.endpoint,
            view_func=app.view_functions[rule.endpoint],
            methods=sorted(rule.methods - {"HEAD", "OPTIONS"}),
        )


projects_web.register(app, pages=_pages, store_photo=_store_photo)   # avant les routes par langue
_register_lang_routes()

# AubeBeacon : ingestion de telemetrie des balises (/api/v1/telemetry), pages
# de l'espace pilote (/espace/pilote/aubebeacon) et lecture pour la carte.
# Hors LANG_ENDPOINTS (espace prive), donc apres les routes par langue.
beacon.register(app)


# ---------------------------------------------------------------------------
# CLI / run
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    if not db.schema_ready():
        bootstrap_db()
    app.run(host=HOST, port=PORT, debug=os.environ.get("FLASK_DEBUG", "1") == "1")
