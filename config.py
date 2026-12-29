"""Configuration AubePilot.

Marketplace souveraine type Uber pour pilotes de drone et
clients qui publient des missions. Auth PAM partagee avec les autres
services Aube. SQLite local pour demarrer ; PostgreSQL possible plus tard.
"""
import os

PORT = int(os.environ.get("AUBEPILOT_PORT", "5034"))
HOST = os.environ.get("AUBEPILOT_HOST", "0.0.0.0")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# Toutes les donnees runtime (DB, uploads, mail dev) vivent dans data/
# pour separer code (versionne) et etat (gitignore).
DATA_DIR = os.environ.get("AUBEPILOT_DATA", os.path.join(BASE_DIR, "data"))
DB_PATH = os.path.join(DATA_DIR, "aubepilot.db")
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
MAIL_DUMP_DIR = os.path.join(DATA_DIR, "mail")

# URL publique du site (utilisee dans les emails et metas)
SITE_URL = os.environ.get("SITE_URL", f"http://localhost:{PORT}")

# Jeton de verification Google Search Console (methode "balise HTML").
# Colle ici la valeur "content" donnee par Google -> la balise meta apparait
# automatiquement dans le <head>, la verification devient instantanee.
GOOGLE_SITE_VERIFICATION = os.environ.get("GOOGLE_SITE_VERIFICATION", "")
# Baidu (站长平台 ziyuan.baidu.com) : jeton de la balise <meta name="baidu-site-verification">.
BAIDU_SITE_VERIFICATION = os.environ.get("BAIDU_SITE_VERIFICATION", "")

# App Android (App Links) : sert /.well-known/assetlinks.json pour que les
# liens https://pilot.aubeetoilee.com s'ouvrent directement dans l'app mobile.
# Empreintes par defaut : la cle d'importation Play (mobile/cles, APK et AAB
# depuis la 1.5.0) puis le certificat DEBUG local (APK 1.4.1 et avant, a
# retirer quand plus personne ne l'utilise). Une fois l'app sur Play, ajouter
# l'empreinte « Cle de signature de l'application » de la Play Console.
# Surcharge possible par ANDROID_CERT_SHA256 (empreintes separees par virgules).
ANDROID_PACKAGE = os.environ.get("ANDROID_PACKAGE", "com.aubeetoilee.aubepilot")
ANDROID_CERT_SHA256 = [
    f.strip().upper() for f in os.environ.get(
        "ANDROID_CERT_SHA256",
        "66:B8:84:07:3B:08:3D:C5:3A:D2:80:09:1F:B4:05:80:43:8F:E9:72:A9:8E:"
        "B0:3F:52:0F:A6:A4:3E:52:0C:2D,"
        "D4:F7:87:FE:6B:A8:3D:76:04:A1:9E:FF:EF:27:24:E4:73:8E:BE:ED:"
        "F8:E8:85:93:97:DC:9C:D4:10:15:5C:CC,"
        # Cle de signature de Google Play (l'app installee depuis Play)
        "3E:66:A3:50:DA:AD:A4:6A:98:1E:F2:29:E0:84:85:A8:26:18:0F:3A:"
        "03:42:B1:57:52:4C:18:6D:C1:61:51:EF",
    ).split(",") if f.strip()
]

# App iOS (liens universels) : sert /.well-known/apple-app-site-association
# pour que les liens https://pilot.aubeetoilee.com ouvrent l'app iPhone.
# Identifiant = equipe Apple (Team ID) + bundle id de mobile/ios. Surcharge
# possible par IOS_APP_IDS (identifiants separes par virgules).
IOS_APP_IDS = [
    a.strip() for a in os.environ.get(
        "IOS_APP_IDS", "A78LGGU44D.com.aubeetoilee.aubepilot",
    ).split(",") if a.strip()
]

for _d in (DATA_DIR, UPLOAD_DIR, MAIL_DUMP_DIR):
    os.makedirs(_d, exist_ok=True)

SECRET_KEY = os.environ.get("AUBEPILOT_SECRET", "change-me-in-prod-aubepilot-2026")
# La validation de production (refuse la cle par defaut hors dev) est faite
# dans security.assert_production_ready() au demarrage de l'app.
SESSION_COOKIE_NAME = "aubepilot_sid"
# Connexion automatique (case cochee par defaut a la connexion) : 30 jours,
# prolonges a chaque visite (glissant : seul un mois sans aucune visite
# redemande le mot de passe ; un an jugé trop long par le user le 2026-09-20,
# 14 j = Django/GitHub, 30 j = « se souvenir de moi » usuel). Sans la case :
# la session tombe avec le navigateur (cookie sans duree) et expire en base
# apres SESSION_SHORT_HOURS d'inactivite.
SESSION_LIFETIME_DAYS = 30
SESSION_SHORT_HOURS = 24

EMAIL_DOMAIN = "aubemail.com"

# Inscription mondiale : par defaut, AubePilot est OUVERT a tout pilote, ou
# qu'il soit — la route provisionne son identite centrale AubeMail avant le
# profil local. Mettre AUBEPILOT_REQUIRE_AUBEMAIL=1 pour exiger un compte
# AubeMail/PAM prealable (mode ecosysteme strict).
REQUIRE_AUBEMAIL = os.environ.get(
    "AUBEPILOT_REQUIRE_AUBEMAIL", "0",
).strip().lower() in ("1", "true", "yes", "on")

# Meteo sur la carte (conditions Open-Meteo + radar RainViewer) : eteinte
# depuis le 2026-09-20 (« pour l'instant on ne s'en sert pas »). Le code reste ;
# AUBEPILOT_METEO_ENABLED=1 pour la rallumer (bouton, bulles, API, CSP, politique).
METEO_ENABLED = os.environ.get("AUBEPILOT_METEO_ENABLED", "0").strip().lower() in ("1", "true", "yes", "on")

# Titres des realisations traduits dans la langue du visiteur (MyMemory, cf.
# autotranslate.py ; mentionne dans la politique de confidentialite, section 11).
# AUBEPILOT_AUTO_TRANSLATE=0 : titres d'origine partout.
AUTO_TRANSLATE_ENABLED = os.environ.get("AUBEPILOT_AUTO_TRANSLATE", "1").strip().lower() in ("1", "true", "yes", "on")
MYMEMORY_URL = os.environ.get("AUBEPILOT_MYMEMORY_URL", "https://api.mymemory.translated.net/get").strip()
# Moteur de traduction (translate_provider.py) : « mymemory » par defaut ; un
# moteur maison (Argos / LibreTranslate) s'y branchera sous un autre nom.
TRANSLATE_PROVIDER = os.environ.get("AUBEPILOT_TRANSLATE_PROVIDER", "mymemory").strip().lower() or "mymemory"

# Fichiers
MAX_UPLOAD_MB = 10
ALLOWED_DOC_EXT = {"pdf", "png", "jpg", "jpeg", "webp"}

# Avatar pilote (photo de profil) : max 5 Mo, images uniquement.
MAX_AVATAR_MB = 5
ALLOWED_AVATAR_EXT = {"jpg", "jpeg", "png", "webp"}

# Image de couverture (bandeau paysage de la fiche) : une photo aerienne
# pese plus qu'un portrait, on tolere 8 Mo.
MAX_COVER_MB = 8

# Portfolio pilote (showreel public : photos + videos) :
# 500 Mo max par piece depuis le 2026-12-12 (avant 1 Go) : les videos
# publiques sont limitees a 60 s puis recompressees (videos.compact),
# formats etendus aux videos. Surchargable via env.
MAX_PORTFOLIO_MB = int(os.environ.get("AUBEPILOT_MAX_PORTFOLIO_MB", "500"))
ALLOWED_PORTFOLIO_EXT = {
    "jpg", "jpeg", "png", "webp", "heic", "heif",
    "mp4", "mov", "webm", "m4v",
}
# Photos illimitees ; videos plafonnees (hebergement lourd) : 2, decision du
# 2026-12-06 (37 Go libres sur un disque partage, videos de 100 Mo a 1 Go).
# 0 = illimite. Surchargable via env pour ajuster sans toucher au code.
MAX_PORTFOLIO_VIDEOS = int(os.environ.get("AUBEPILOT_MAX_PORTFOLIO_VIDEOS", "2"))
# Fil /fil : videos actives par compte (publications non supprimees, fichiers
# propres au fil ; une realisation partagee depuis le portfolio n'occupe pas de
# place en plus et ne compte pas). Supprimer la publication libere la place.
# 3, decision du 2026-12-07 (meme raison que le portfolio). 0 = illimite.
MAX_FEED_VIDEOS = int(os.environ.get("AUBEPILOT_MAX_FEED_VIDEOS", "3"))

# Ajout de videos publiques (portfolio et fil) : COUPE pour tout le monde depuis
# le 2026-12-16 (decision de Nicolas, en attendant plus de place sur les
# serveurs). Les videos deja en ligne restent ; les livrables prives d'une
# reservation ne sont pas touches. AUBEPILOT_PUBLIC_VIDEOS=1 pour rouvrir.
PUBLIC_VIDEOS_ENABLED = os.environ.get("AUBEPILOT_PUBLIC_VIDEOS", "0").strip().lower() in ("1", "true", "yes", "on")

# Livrables booking : limite specifique (videos & rushs lourds)
MAX_DELIVERABLE_MB = int(os.environ.get("AUBEPILOT_MAX_DELIVERABLE_MB", "1024"))
ALLOWED_DELIVERABLE_EXT = {
    # photos
    "jpg", "jpeg", "png", "webp", "heic", "tif", "tiff",
    # raw photo
    "raw", "dng", "cr2", "cr3", "nef", "arw", "rw2", "orf",
    # video
    "mp4", "mov", "mkv", "avi", "m4v",
    # archives / docs / data
    "zip", "7z", "tar", "gz", "pdf", "txt", "csv",
    # geomatique / mapping
    "las", "laz", "obj", "ply", "tiff", "kml", "kmz", "geojson",
}

# Integrations cross-service Aube (push livrables vers AubeDrive / AubePhotos).
# URLs configurables via env pour dev/prod.
AUBEDRIVE_URL = os.environ.get("AUBEDRIVE_URL", "https://drive.aubeetoilee.com")
AUBEPHOTOS_URL = os.environ.get("AUBEPHOTOS_URL", "https://photos.aubeetoilee.com")
# Adresse des appels serveur-a-serveur (aube_push.py). En prod, la boucle
# locale (http://127.0.0.1:5011 et :5035) : nginx limite AubeDrive a 55 Mo.
AUBEDRIVE_INTERNAL_URL = os.environ.get("AUBEDRIVE_INTERNAL_URL", AUBEDRIVE_URL)
AUBEPHOTOS_INTERNAL_URL = os.environ.get("AUBEPHOTOS_INTERNAL_URL", AUBEPHOTOS_URL)
# Secret partage par AubeDrive et AubePhotos (leur AUBE_INTERNAL_SECRET), en
# en-tete X-Internal-Secret. Distinct de AUBE_INTERNAL_API_KEY (AubeMail).
AUBE_INTERNAL_SECRET = os.environ.get("AUBE_INTERNAL_SECRET", "")
# AubeCrew = gestion de flotte / equipage / logbook pour les pilotes
AUBECREW_URL = os.environ.get("AUBECREW_URL", "https://crew.aubeetoilee.com")
# Le Hangar (hangar.py) : fermé partout tant que Nicolas ne l'a pas ouvert.
HANGAR_ENABLED = os.environ.get("AUBEPILOT_HANGAR", "0").strip().lower() in ("1", "true", "yes", "on")
# Aperçu du site web sur la fiche (site_preview.py) : Chrome sans fenêtre qui fait
# l'image. Sur le Mac de développement, celui des Applications ; ailleurs, rien tant
# qu'AUBEPILOT_CHROME ne le dit pas (l'aperçu attend alors scripts/apercus_sites.py).
_MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
SITE_PREVIEW_CHROME = os.environ.get("AUBEPILOT_CHROME", _MAC_CHROME if os.path.exists(_MAC_CHROME) else "").strip()
AUBEAPP_URL = os.environ.get("AUBEAPP_URL", "https://app.aubeetoilee.com")
AUBESITE_URL = os.environ.get("AUBESITE_URL", "https://site.aubeetoilee.com")
AUBEDESIGN_URL = os.environ.get("AUBEDESIGN_URL", "https://design.aubeetoilee.com")
# Outils du pilote montrés dans le hangar, dans l'ordre du travail : (code du texte
# hgr.tool_*, nom, adresse). Seulement ceux où tout compte peut entrer : AubeCockpit
# et AubePcb sont réservés à une liste de comptes.
HANGAR_TOOLS = (
    ("design", "AubeDesign", AUBEDESIGN_URL),
    ("fusion", "AubeFusion", os.environ.get("AUBEFUSION_URL", "https://fusion.aubeetoilee.com")),
    ("sig", "AubeSIG", os.environ.get("AUBESIG_URL", "https://sig.aubeetoilee.com")),
    ("inspect", "AubeInspect", os.environ.get("AUBEINSPECT_URL", "https://inspect.aubeetoilee.com")),
    ("training", "AubeTraining", os.environ.get("AUBETRAINING_URL", "https://training.aubeetoilee.com")),
)
# AubeMail = identite centrale de l'ecosysteme. L'avatar y est unifie :
# API publique GET {AUBEMAIL_URL}/aubemail/api/avatar/<username> -> {avatar_url}.
# AubePilot affiche cette photo (source de verite) plutot qu'une copie locale.
AUBEMAIL_URL = os.environ.get("AUBEMAIL_URL", "https://aubemail.com")
# Cle partagee server-to-server : si presente, ajoutee en header
# X-Aube-Internal-Key. Sinon, on tente sans (les services Aube peuvent
# autoriser via verification du username en clair).
AUBE_INTERNAL_API_KEY = os.environ.get("AUBE_INTERNAL_API_KEY", "")
# Comptes AubePilot SANS identite AubeMail : reserve au dev/tests.
# Absent en production -> provisionnement OBLIGATOIRE, donc plus jamais de
# compte orphelin cree en silence quand la cle interne manque.
ALLOW_LOCAL_ACCOUNTS = os.environ.get("AUBE_ALLOW_LOCAL_ACCOUNTS", "") == "1"

# Identite partagee : acces LECTURE a la base AubeMail pour verifier un mot de
# passe (bcrypt) quand le compte systeme PAM est desynchronise (compte recree,
# mot de passe verrouille...). Sans cette URL, le comportement reste inchange.
AUBEMAIL_DB_URL = os.environ.get("AUBEMAIL_DB_URL", "").strip()

# AubeCaptcha (anti-robot ecosysteme). Tant que la SITEKEY/le SECRET ne sont
# pas fournis (variables d'env), le widget ne s'affiche pas et la verification
# est ignoree -> inscription inchangee. Creez le site sur
# https://captcha.aubeetoilee.com/tableau-de-bord pour obtenir les cles.
AUBECAPTCHA_URL = os.environ.get("AUBECAPTCHA_URL", "https://captcha.aubeetoilee.com").rstrip("/")
AUBECAPTCHA_SITEKEY = os.environ.get("AUBECAPTCHA_SITEKEY", "")
AUBECAPTCHA_SECRET = os.environ.get("AUBECAPTCHA_SECRET", "")

# Domaine racine de l'ecosysteme : chaque service vit sur <slug>.<ROOT_DOMAIN>.
ROOT_DOMAIN = os.environ.get("AUBE_ROOT_DOMAIN", "aubeetoilee.com")

# Service courant (cette app) : utilise pour la base canonique SEO.
CURRENT_SERVICE_SLUG = "pilot"

# Devises supportees par defaut
CURRENCIES = ["EUR", "CAD", "USD", "MAD", "TND", "DZD", "XOF", "CHF"]
DEFAULT_CURRENCY = "EUR"

# Recherche geo : rayon par defaut (km)
DEFAULT_SEARCH_RADIUS_KM = 50
MAX_SEARCH_RADIUS_KM = 500

# Commission plateforme (pourcent), calculee a l'acceptation du devis et
# DEGRESSIVE selon le nombre de missions deja terminees (completed) entre le
# MEME client et le MEME pilote : recompense la fidelite plateforme et enleve
# l'interet de « traiter en direct » une fois qu'on se connait.
#   (missions terminees avant celle-ci, taux applique)
#   0-2  -> 20 %   (missions 1 a 3)
#   3-8  -> 15 %   (missions 4 a 9)
#   9+   -> 10 %   (missions 10 et au-dela)
# 2026-08-28 : 30 % -> 20 % (choix Nicolas apres analyse concurrence : a 30 %,
# la commission valait la peine d'etre contournee).
PLATFORM_FEE_TIERS = [(0, 20.0), (3, 15.0), (9, 10.0)]
PLATFORM_FEE_PCT = PLATFORM_FEE_TIERS[0][1]     # taux de base (1re mission), affiche partout
# Prix minimum d'un devis, par devise (2026-12-17). Stripe facture a la
# plateforme, en plus des 2,9 % + 0,30 du paiement, environ 2,30 $ (2 $ + taxes)
# par pilote et par mois ou il recoit un versement, et 0,25 % + 0,25 $ par
# versement. Un essai a 2 $ a mis le solde a -2,55 $. A 60 $, la commission
# couvre ces frais meme au palier de 10 % (paiement par carte canadienne).
MIN_QUOTE_PRICE = {"CAD": 60, "USD": 45, "EUR": 40, "CHF": 40,
                   "MAD": 450, "TND": 140, "DZD": 6000, "XOF": 25000}
# Frais Connect d'un pilote actif pour un mois, garde chez Stripe avant retrait.
CONNECT_MONTHLY_COST = 4.0
# Part reversee au pilote (derivee : l'affichage ne doit JAMAIS coder "80 %" en dur).
PILOT_SHARE_PCT = 100.0 - PLATFORM_FEE_PCT

# Taxes de vente (voir taxes.py). L'editeur, L'Aube Etoilee inc., est inscrit
# aux fichiers de la TPS/TVH et de la TVQ : sa commission est taxable pour un
# pilote etabli au Canada, TAXES COMPRISES dans le taux ci-dessus (comme les
# frais Stripe), detaxee pour un pilote a l'etranger. Les taxes des pilotes
# inscrits s'ajoutent a leur devis et leur sont reversees en entier.
PLATFORM_LEGAL_NAME = "L'Aube Étoilée inc."
PLATFORM_GST_NUMBER = os.environ.get("AUBEPILOT_GST_NUMBER", "713093946 RT0001")
PLATFORM_QST_NUMBER = os.environ.get("AUBEPILOT_QST_NUMBER", "1230658818 TQ0001")
# TVP / TVD percue par AubePilot comme plateforme (taxes.py, point 3) : vide
# tant que L'Aube Etoilee n'est pas inscrite dans la province, et rien n'y
# est alors percu. Formats : C.-B. « PST-1234-5678 », Sask. numero de
# permis de vendeur, Manitoba numero de TVD a 7 chiffres.
PLATFORM_PST_NUMBERS = {
    "BC": os.environ.get("AUBEPILOT_PST_BC", "").strip(),
    "SK": os.environ.get("AUBEPILOT_PST_SK", "").strip(),
    "MB": os.environ.get("AUBEPILOT_RST_MB", "").strip(),
}

# Annulation par le CLIENT apres paiement (CGU v2.2 art. 14.1) : tout ce
# qui est retenu va au PILOTE, AubePilot ne garde rien. Fenetre de grace de
# CANCELLATION_GRACE_HOURS apres le paiement : remboursement integral. Ensuite,
# le pilote est dedommage de CANCELLATION_PILOT_FEE_PCT (plafonne a
# CANCELLATION_PILOT_FEE_CAP), ou de LATE_CANCELLATION_FEE_PCT si l'annulation
# arrive a moins de LATE_CANCELLATION_HOURS de la mission. Les deux ne se
# cumulent pas. Le pilote qui se desiste ne coute jamais rien au client.
LATE_CANCELLATION_HOURS = 24
LATE_CANCELLATION_FEE_PCT = 25.0

CANCELLATION_GRACE_HOURS = 2

# Version des CGU acceptee a l'inscription (users.terms_version). A changer
# avec templates/legal_terms.html.
TERMS_VERSION = "2.2"

# Adresse postale de l'exploitant (mentions legales, CGU art. 30, politique de
# confidentialite, pied de page). Donnee par Nicolas le 2026-12-07.
COMPANY_NAME = "L'Aube Étoilée inc."
COMPANY_ADDRESS = "8877 rue Lajeunesse, Montréal (Québec) H2M 1R8, Canada"

CANCELLATION_PILOT_FEE_PCT = 10.0

# Collectes « Soutenez ce pilote » : un pilote verifie explique quel materiel
# il veut financer et pourquoi ; chaque contribution lui est versee des
# qu'elle est payee (financement souple, pas de tout-ou-rien), moins la part
# de la plateforme ci-dessous, TOUT COMPRIS : les frais Stripe (2,9 % + 0,30
# par paiement au Canada, plus pour une carte etrangere) sont dedans, le
# pilote ne voit qu'un seul taux. C'est le tarif du marche : Ulule et
# KissKissBankBank prennent 8 % TTC frais inclus, Kickstarter et Indiegogo
# 5 % + 3 a 5 % de frais, Patreon de 8 a 12 % plus les frais. A 1 % on
# perdait de l'argent sur chaque contribution ; a 5 % il restait ~2 %.
CAMPAIGN_FEE_PCT = float(os.environ.get("AUBEPILOT_CAMPAIGN_FEE_PCT", "8.0"))
CAMPAIGN_GOAL_MIN, CAMPAIGN_GOAL_MAX = 200.0, 50000.0
# Minimum 10 : sous ce montant, les 0,30 fixes de Stripe mangent la part.
CONTRIBUTION_MIN, CONTRIBUTION_MAX = 10.0, 5000.0
CONTRIBUTION_PRESETS = (20, 50, 100, 250)
CANCELLATION_PILOT_FEE_CAP = 150.0   # plafond, en unites de la devise de la mission

# Statuts
MISSION_STATUS = ("open", "assigned", "in_progress", "done", "cancelled", "filled")
BID_STATUS = ("pending", "accepted", "rejected", "withdrawn")
BOOKING_STATUS = (
    "pending_payment",  # bid accepte, en attente paiement client
    "funded",           # client a paye, fonds en escrow plateforme
    "in_progress",      # pilote en operation
    "completed",        # client a valide, fonds libérés au pilote
    "cancelled",        # annulee avant paiement
    "disputed",         # mediation en cours
    "refunded",         # remboursee au client
)

# Types de missions (FR) — calque sur l'offre reelle des marches francais
# (DGAC) et canadien (Transport Canada). Les codes restent stables : seuls
# les libelles peuvent etre traduits via i18n. Backward-compat conservee
# pour photo / video / immobilier / mariage / evenement / mapping / 3d /
# inspection / agriculture / btp / surveillance / livraison / recherche /
# formation / autre.
MISSION_TYPES = [
    # ----- Médias & cinéma -----
    ("photo",          "Photographie aérienne"),
    ("video",          "Vidéo aérienne / clip"),
    ("cinema",         "Cinéma & FPV (cascades, racing)"),
    ("reportage",      "Reportage / documentaire"),
    ("mariage",        "Mariage / événement privé"),
    ("evenement",      "Événement public / sport"),

    # ----- Immobilier & patrimoine -----
    ("immobilier",     "Immobilier résidentiel & commercial"),
    ("patrimoine",     "Patrimoine & monuments historiques"),

    # ----- Cartographie & mesure -----
    ("mapping",        "Cartographie / orthophoto (RTK / PPK)"),
    ("3d",             "Modélisation 3D / photogrammétrie"),
    ("topographie",    "Topographie & levés de terrain"),
    ("volumes",        "Mesure de volumes (stocks, carrières)"),

    # ----- Inspection technique -----
    ("inspection",     "Inspection technique (général)"),
    ("toiture",        "Inspection toiture & façade"),
    ("ouvrage_art",    "Inspection ouvrages d'art (ponts, viaducs)"),
    ("eolienne",       "Inspection éolienne"),
    ("photovoltaique", "Inspection panneaux solaires"),
    ("ligne_ht",       "Inspection lignes électriques HT"),
    ("pipeline",       "Inspection pipelines / oléoducs"),
    ("ferroviaire",    "Inspection ferroviaire"),
    ("industriel",     "Inspection industrielle (silos, cheminées)"),
    ("thermographie",  "Thermographie énergétique / bâtiment"),

    # ----- Construction & BTP -----
    ("btp",            "BTP / suivi de chantier"),

    # ----- Agriculture & foresterie -----
    ("agriculture",    "Agriculture (NDVI, suivi parcelle)"),
    ("epandage",       "Pulvérisation & épandage agricole"),
    ("foresterie",     "Foresterie & inventaire forestier"),
    ("feux_foret",     "Détection / suivi feux de forêt"),

    # ----- Sécurité & urgence -----
    ("surveillance",   "Surveillance / sécurité privée"),
    ("sdis",           "Sécurité civile / SDIS / pompiers"),
    ("recherche",      "Recherche & sauvetage (SAR)"),
    ("sinistre",       "Constat d'assurance / sinistre"),

    # ----- Environnement -----
    ("environnement",  "Suivi environnemental / pollution"),

    # ----- Logistique & autres -----
    ("livraison",      "Livraison (charges légères)"),
    ("formation",      "Formation / accompagnement vol"),
    ("autre",          "Autre / sur mesure"),
]

# Groupes pour l'affichage en optgroup / sections de chips
MISSION_TYPE_GROUPS = [
    ("Médias & cinéma",          ["photo", "video", "cinema", "reportage", "mariage", "evenement"]),
    ("Immobilier & patrimoine",  ["immobilier", "patrimoine"]),
    ("Cartographie & mesure",    ["mapping", "3d", "topographie", "volumes"]),
    ("Inspection technique",     ["inspection", "toiture", "ouvrage_art", "eolienne",
                                  "photovoltaique", "ligne_ht", "pipeline", "ferroviaire",
                                  "industriel", "thermographie"]),
    ("Construction & BTP",       ["btp"]),
    ("Agriculture & foresterie", ["agriculture", "epandage", "foresterie", "feux_foret"]),
    ("Sécurité & urgence",       ["surveillance", "sdis", "recherche", "sinistre"]),
    ("Environnement",            ["environnement"]),
    ("Logistique & autres",      ["livraison", "formation", "autre"]),
]

# Types de profil dans l'annuaire (onglets Tous / Pro / Recreatif / Ecoles).
# Pas de « boutique » : choix Nicolas (2026-08-29).
PROFILE_KINDS = [
    ("pro",          "Pilote professionnel"),
    ("recreational", "Pilote récréatif"),
    ("company",      "Entreprise de services"),
    ("school",       "École de formation"),
    ("shop",         "Boutique / réparation"),
]
# Organisations (par opposition aux personnes) : nom affiche en clair et
# coordonnees publiques, car une entreprise VEUT etre identifiee. Une boutique
# ne fait pas de missions : sa fiche est un annuaire, sans devis ni flotte.
ORG_KINDS = ("company", "school", "shop")
NO_MISSION_KINDS = ("shop",)
PROFILE_KIND_CODES = tuple(k for k, _ in PROFILE_KINDS)

# Types de drones (catalogue). Libelles traduits sous la cle
# `dronecat.<code>` ; ce francais est le repli et la reference. Les exemples de
# modeles restent entre parentheses, apres une espace : les gabarits coupent la.
DRONE_CATEGORIES = [
    ("micro",        "Micro / sous 250 g"),
    ("loisir",       "Loisir / FPV"),
    ("pro_camera",   "Pro camera (Mavic 3 Pro, Air 3, Inspire)"),
    ("cinema",       "Cinema (Inspire 3, Alta X, FreeFly)"),
    ("rtk",          "Cartographie RTK (P4 RTK, M350, WingtraOne)"),
    ("agri",         "Agriculture (T40, AGRAS, MG-1)"),
    ("inspection",   "Inspection (M30T, M350 + L2/H20T)"),
    ("livraison",    "Livraison cargo"),
    ("vtol",         "VTOL longue endurance"),
]

# Capacites optionnelles d'un drone
DRONE_CAPABILITIES = [
    "camera_4k", "camera_6k", "camera_8k",
    "thermique", "lidar", "rtk", "multispectrale",
    "zoom_optique", "haut_parleur", "projecteur",
    "largage", "epandage",
]

# Libelles lisibles des capacites (au lieu du code brut « camera_4k »).
# Traduits sous la cle `cap.<code>` (translations/) ; ce francais est le repli
# et la reference. « LiDAR » et « RTK / PPK » sont des sigles : pas de cle.
DRONE_CAPABILITY_LABELS = {
    "camera_4k":      "Caméra 4K",
    "camera_6k":      "Caméra 6K",
    "camera_8k":      "Caméra 8K",
    "thermique":      "Caméra thermique",
    "multispectrale": "Caméra multispectrale",
    "zoom_optique":   "Zoom optique",
    "lidar":          "LiDAR",
    "rtk":            "RTK / PPK",
    "haut_parleur":   "Haut-parleur",
    "projecteur":     "Projecteur / éclairage",
    "largage":        "Largage de charge",
    "epandage":       "Épandage / pulvérisation",
}

# Regroupement des capacites pour l'affichage en sections de chips.
# ---------------------------------------------------------------------------
# Livrables : ce que le CLIENT recoit, pas ce que le drone embarque.
#
# Les capacites ci-dessous (DRONE_CAPABILITY_*) decrivent le materiel : un
# client cherche rarement « LiDAR », il cherche « nuage de points ». Les
# libelles sont traduits dans i18n._T sous la cle `deliverable.<code>`.
# ---------------------------------------------------------------------------
DELIVERABLES = [
    "photos_hd", "photos_raw", "video_4k", "video_montee", "panorama_360",
    "visite_virtuelle", "orthophoto", "modele_3d", "nuage_points", "mnt",
    "rapport_inspection", "rapport_thermique", "ndvi", "timelapse", "cloud",
]
DELIVERABLE_GROUPS = [
    ("Images & vidéo", ["photos_hd", "photos_raw", "video_4k", "video_montee",
                        "panorama_360", "visite_virtuelle", "timelapse"]),
    ("Mesure & 3D", ["orthophoto", "modele_3d", "nuage_points", "mnt", "ndvi"]),
    ("Rapports & remise", ["rapport_inspection", "rapport_thermique", "cloud"]),
]
# Titre du groupe -> cle de traduction `delgroup.<code>`.
DELIVERABLE_GROUP_KEYS = {
    "Images & vidéo": "media",
    "Mesure & 3D": "survey",
    "Rapports & remise": "reports",
}

# ---------------------------------------------------------------------------
# Liens professionnels d'un pilote : preuves qui existent HORS de la
# plateforme (site, avis Google, reseaux). Pour un pilote individuel, ils
# revelent son identite : ils suivent donc la meme regle que portfolio_url
# (visibles pour une organisation, sinon apres une mission payee).
# Libelles traduits sous la cle `linkkind.<code>` quand ce n'est pas un nom de
# reseau (website, google, other).
# ---------------------------------------------------------------------------
PILOT_LINK_KINDS = [
    ("website", "Site web"),
    ("google", "Avis Google"),
    ("linkedin", "LinkedIn"),
    ("instagram", "Instagram"),
    ("youtube", "YouTube"),
    ("facebook", "Facebook"),
    ("vimeo", "Vimeo"),
    ("other", "Autre"),
]
PILOT_LINK_KIND_CODES = [k for k, _ in PILOT_LINK_KINDS]
MAX_PILOT_LINKS = 8

DRONE_CAPABILITY_GROUPS = [
    ("Caméra & imagerie",          ["camera_4k", "camera_6k", "camera_8k",
                                    "thermique", "multispectrale", "zoom_optique"]),
    ("Capteurs & mesure",          ["lidar", "rtk"]),
    ("Charge utile & équipements", ["haut_parleur", "projecteur", "largage", "epandage"]),
]
# Titre du groupe -> cle de traduction `cap.group.<code>`.
DRONE_CAPABILITY_GROUP_KEYS = {
    "Caméra & imagerie": "camera",
    "Capteurs & mesure": "sensors",
    "Charge utile & équipements": "payload",
}

# Marques de drones connues (catalogue indicatif, non exhaustif)
DRONE_BRANDS = [
    "DJI", "Autel Robotics", "Parrot", "Skydio", "Yuneec",
    "FreeFly", "Wingtra", "senseFly", "PowerVision", "Holy Stone",
    "Hubsan", "Walkera", "Aurelia", "Quantum Systems", "Vantage Robotics",
    "Anduril", "Insitu", "AeroVironment", "Teal Drones", "Inspired Flight",
    "iFlight", "GEPRC", "BetaFPV", "EMAX", "TBS",
]

# Modeles populaires par marque (catalogue indicatif).
# Si la marque/modele n'apparait pas, c'est un build custom et la description
# devient obligatoire.
DRONE_MODELS_BY_BRAND = {
    "DJI": [
        "Mavic 3 Pro", "Mavic 3", "Mavic 3 Classic", "Mavic 3 Thermal", "Mavic 3 Enterprise",
        "Mini 4 Pro", "Mini 3 Pro", "Mini 3", "Mini 2 SE",
        "Air 3", "Air 2S",
        "Phantom 4 Pro V2", "Phantom 4 RTK", "Phantom 4 Multispectral",
        "Inspire 3", "Inspire 2",
        "Matrice 30", "Matrice 30T", "Matrice 300 RTK", "Matrice 350 RTK", "Matrice 600 Pro",
        "Avata 2", "Avata", "FPV",
        "Agras T40", "Agras T30", "Agras T20P", "Agras T10", "Agras MG-1P",
    ],
    "Autel Robotics": [
        "EVO Lite+", "EVO II Pro V3", "EVO II Dual 640T",
        "EVO Max 4T", "Dragonfish Standard", "Dragonfish Pro",
    ],
    "Parrot": [
        "Anafi", "Anafi USA", "Anafi Ai", "Anafi Thermal", "Bebop 2",
    ],
    "Skydio": [
        "Skydio 2+", "Skydio X10", "Skydio X10D", "Skydio X2D",
    ],
    "Yuneec": [
        "H520E", "Typhoon H Plus", "Mantis G",
    ],
    "FreeFly": [
        "Alta X", "Alta 8 Pro", "Astro",
    ],
    "Wingtra": [
        "WingtraOne GEN II",
    ],
    "senseFly": [
        "eBee X", "eBee Ag", "eBee Geo",
    ],
    "PowerVision": [
        "PowerEgg X",
    ],
    "Holy Stone": [
        "HS720", "HS720E", "HS900",
    ],
    "Hubsan": [
        "Zino Mini Pro", "Zino 2+", "Zino Pro+",
    ],
    "Walkera": [
        "Voyager 5",
    ],
    "Quantum Systems": [
        "Trinity F90+", "Trinity Pro", "Vector",
    ],
    "Vantage Robotics": [
        "Vesper",
    ],
    "Insitu": [
        "Integrator", "ScanEagle",
    ],
    "AeroVironment": [
        "Quantix Mapper", "Puma 3 AE", "JUMP 20",
    ],
    "Teal Drones": [
        "Teal 2",
    ],
    "Inspired Flight": [
        "IF800", "IF1200",
    ],
}

# Autorites de certification (catalogue indicatif, monde entier).
# Libelles traduits sous la cle `autho.<code>` (code en minuscules, espace ->
# tiret bas : autho.transport_canada) ; ce francais est le repli et la reference.
LICENCE_AUTHORITIES = [
    # Europe
    ("EASA",     "EASA - A1/A2/A3 / STS (UE)"),
    ("DGAC",     "DGAC (France)"),
    ("CAA_UK",   "CAA (Royaume-Uni)"),
    ("OFAC",     "OFAC / FOCA (Suisse)"),
    ("LBA_DE",   "LBA (Allemagne)"),
    ("ENAC_IT",  "ENAC (Italie)"),
    ("AESA_ES",  "AESA (Espagne)"),
    # Amerique du Nord
    ("Transport Canada", "Transport Canada (avance / de base)"),
    ("FAA",      "FAA Part 107 (USA)"),
    # Amerique latine
    ("ANAC_BR",     "ANAC (Bresil)"),
    ("DGAC_CL",     "DGAC (Chili)"),
    ("AFAC_MX",     "AFAC (Mexique)"),
    ("ANAC_AR",     "ANAC (Argentine)"),
    ("Aerocivil_CO","Aerocivil (Colombie)"),
    ("DGAC_PE",     "DGAC (Perou)"),
    # Maghreb / Afrique
    ("DGAC_MA",  "DGAC Maroc"),
    ("ANAC_TN",  "ANAC Tunisie"),
    ("DACM_DZ",  "DACM Algerie"),
    ("ASECNA",   "ASECNA (Afrique de l'Ouest)"),
    ("SACAA_ZA", "SACAA (Afrique du Sud)"),
    ("NCAA_NG",  "NCAA (Nigeria)"),
    ("KCAA_KE",  "KCAA (Kenya)"),
    ("ECAA_EG",  "ECAA (Egypte)"),
    # Russie / CEI
    ("Rosaviatsia", "Rosaviatsia (Russie)"),
    # Asie-Pacifique
    ("CAAC",     "CAAC (Chine)"),
    ("JCAB",     "JCAB (Japon)"),
    ("KOCA",     "KOCA / MOLIT (Coree du Sud)"),
    ("CASA",     "CASA (Australie)"),
    ("CAANZ",    "CAA (Nouvelle-Zelande)"),
    ("DGCA_IN",  "DGCA (Inde)"),
    ("CAAS_SG",  "CAAS (Singapour)"),
    ("CAAP_PH",  "CAAP (Philippines)"),
    ("DGCA_ID",  "DGCA (Indonesie)"),
    ("CAAT_TH",  "CAAT (Thailande)"),
    ("CAAM_MY",  "CAAM (Malaisie)"),
    ("CAAV_VN",  "CAAV (Vietnam)"),
    ("PCAA_PK",  "PCAA (Pakistan)"),
    ("CAA_TW",   "CAA (Taiwan)"),
    # Moyen-Orient
    ("GCAA_AE",  "GCAA (Emirats arabes unis)"),
    ("GACA_SA",  "GACA (Arabie saoudite)"),
    ("CAAI_IL",  "CAAI (Israel)"),
    ("SHGM_TR",  "SHGM (Turquie)"),
    ("QCAA_QA",  "QCAA (Qatar)"),
    # Generique
    ("autre",    "Autre / declarative"),
]

# Regroupement des autorites par region, pour l'affichage en sections de chips.
LICENCE_AUTHORITY_GROUPS = [
    ("Europe",             ["EASA", "DGAC", "CAA_UK", "OFAC", "LBA_DE", "ENAC_IT", "AESA_ES"]),
    ("Amérique du Nord",   ["Transport Canada", "FAA"]),
    ("Amérique latine",    ["ANAC_BR", "DGAC_CL", "AFAC_MX", "ANAC_AR", "Aerocivil_CO", "DGAC_PE"]),
    ("Maghreb & Afrique",  ["DGAC_MA", "ANAC_TN", "DACM_DZ", "ASECNA", "SACAA_ZA", "NCAA_NG", "KCAA_KE", "ECAA_EG"]),
    ("Russie & CEI",       ["Rosaviatsia"]),
    ("Asie-Pacifique",     ["CAAC", "JCAB", "KOCA", "CASA", "CAANZ", "DGCA_IN", "CAAS_SG", "CAAP_PH", "DGCA_ID", "CAAT_TH", "CAAM_MY", "CAAV_VN", "PCAA_PK", "CAA_TW"]),
    ("Moyen-Orient",       ["GCAA_AE", "GACA_SA", "CAAI_IL", "SHGM_TR", "QCAA_QA"]),
    ("Autre",              ["autre"]),
]
# Titre du groupe -> cle de traduction `autho.group.<code>`.
LICENCE_AUTHORITY_GROUP_KEYS = {
    "Europe": "europe",
    "Amérique du Nord": "north_america",
    "Amérique latine": "latin_america",
    "Maghreb & Afrique": "africa",
    "Russie & CEI": "russia_cis",
    "Asie-Pacifique": "asia_pacific",
    "Moyen-Orient": "middle_east",
    "Autre": "other",
}

# Aide a la verification manuelle des justificatifs (back-office) : pour
# chaque autorite, comment controler l'authenticite. (url, conseil) ; url vide
# = pas de registre public, on s'appuie sur le document + une capture du
# portail officiel du pilote en cas de doute.
LICENCE_VERIFY_HINTS = {
    "Transport Canada": ("", "Pas de registre public. Le certificat de pilote (opérations de base / avancées) "
                             "est un PDF émis par le Portail de gestion des drones : vérifier le nom, le numéro "
                             "de certificat et la date d'émission ; en cas de doute, demander une capture "
                             "d'écran du portail (connecté) au pilote."),
    "FAA": ("https://amsrvs.registry.faa.gov/airmeninquiry/", "Registre public FAA Airmen Inquiry : "
            "chercher le nom, vérifier « Remote Pilot » et la date."),
    "DGAC": ("", "Pas de registre public. Le certificat A1/A3, A2 ou STS vient d'AlphaTango : demander "
                 "une capture de la page AlphaTango si le PDF ne suffit pas."),
    "EASA": ("", "Certificat émis par l'autorité nationale (AlphaTango, LBA, ENAC…) : vérifier nom, "
                 "numéro d'opérateur/pilote, autorité émettrice et validité."),
    "CAA_UK": ("", "GVC / A2 CofC émis par un organisme agréé (RAE) : vérifier le nom, le numéro et la "
                   "validité (GVC : 5 ans)."),
    "CASA": ("https://www.casa.gov.au/drones/drone-registration", "RePL : vérifier le numéro ARN et le nom ; "
             "le ReOC est consultable dans la liste publique CASA."),
    "DGCA_IN": ("https://digitalsky.dgca.gov.in/", "Remote Pilot Certificate (RPC) émis par la DGCA via "
                "DigitalSky après formation dans une école agréée (RPTO). Pas de registre public : vérifier "
                "le nom, le numéro RPC, l'école émettrice, la catégorie (Small / Medium), la sous-catégorie "
                "(Rotorcraft / Aeroplane / Hybrid) et la validité (10 ans). En cas de doute, demander une "
                "capture de la page RPC du compte DigitalSky du pilote."),
}

# Catalogue indicatif des intitules de brevet par autorite. Le pilote peut
# choisir une option suggeree (datalist) ou taper un intitule libre.
# Cle = code autorite, valeur = liste d'intitules pretablis.
LICENCE_TITLES_BY_AUTHORITY = {
    "DGAC": [
        "Categorie Ouverte A1/A3",
        "Categorie Ouverte A2",
        "Scenario STS-01 (vue directe urbain)",
        "Scenario STS-02 (hors vue, hors urbain)",
        "Scenario S1 (legacy <2024)",
        "Scenario S2 (legacy)",
        "Scenario S3 (legacy)",
        "Scenario S4 (legacy hors vue)",
        "Brevet theorique telepilote DGAC",
    ],
    "EASA": [
        "Categorie Ouverte A1/A3",
        "Categorie Ouverte A2 (CATS)",
        "Scenario standard STS-01",
        "Scenario standard STS-02",
        "Categorie Specifique - LUC",
        "Categorie Certifiee",
    ],
    "Transport Canada": [
        "Operations de base (RPAS)",
        "Operations avancees (RPAS)",
        "Operations en vol au-dela visibilite directe (BVLOS)",
        "Pilote certifie operations specialisees",
    ],
    "FAA": [
        "Part 107 - Remote Pilot Certificate",
        "Part 107 - Waiver / sUAS specifique",
        "Part 61 - Manned + sUAS endorsement",
    ],
    "DGAC_MA": [
        "Telepilote scenarios S1-S2-S3",
        "Telepilote scenario S4 (hors vue)",
        "Operateur drone professionnel - DGAC Maroc",
    ],
    "ANAC_TN": [
        "Telepilote categorie A (loisir)",
        "Telepilote categorie B (professionnel)",
        "Operateur drone agree ANAC",
    ],
    "DACM_DZ": [
        "Telepilote loisir",
        "Telepilote professionnel",
        "Operateur drone certifie DACM",
    ],
    "ASECNA": [
        "Telepilote ASECNA categorie standard",
        "Telepilote ASECNA categorie specifique",
        "Operateur certifie ASECNA",
    ],
    "OFAC": [
        "Categorie Ouverte A1/A3",
        "Categorie Ouverte A2",
        "Categorie Specifique (LUC)",
    ],
    "CAA_UK": [
        "A2 CofC (A2 Certificate of Competency)",
        "GVC (General VLOS Certificate)",
        "Operational Authorisation (PDRA)",
        "BVLOS Operational Authorisation",
    ],
    "LBA_DE": [
        "EU-Kompetenznachweis A1/A3",
        "EU-Fernpilotenzeugnis A2",
        "STS-DE-01 / STS-DE-02",
        "Spezielle Betriebsgenehmigung (LUC)",
    ],
    "ENAC_IT": [
        "Attestato pilota A1/A3",
        "Attestato pilota A2",
        "Scenario standard STS-IT-01",
        "Autorizzazione LUC",
    ],
    "AESA_ES": [
        "Curso A1/A3 (categoria abierta)",
        "Curso A2 (categoria abierta)",
        "Escenario estandar STS-ES",
        "Certificado LUC",
    ],
    "ANAC_BR": [
        "Piloto remoto Classe 3 (RPA <25 kg, VLOS)",
        "Piloto remoto Classe 2 (25-150 kg)",
        "Piloto remoto Classe 1 (>150 kg)",
        "Codigo ANAC RPA",
    ],
    "DGCA_CL": [
        "Operador remoto categoria abierta",
        "Operador remoto categoria especifica",
    ],
    "SACAA_ZA": [
        "RPL (Remote Pilot Licence)",
        "ROC (RPAS Operator Certificate)",
        "BVLOS Authorisation",
    ],
    "Rosaviatsia": [
        "Vneshnij pilot - kategoriya A (do 30 kg)",
        "Vneshnij pilot - kategoriya B (BVLOS / >30 kg)",
        "Sertifikat ekspluatanta BVS",
    ],
    "CAAC": [
        "AOPA-China multirotor (sub-7 kg)",
        "AOPA-China multirotor (7-25 kg)",
        "AOPA-China BVLOS / large UAV",
        "UTC Trainer rating",
    ],
    "JCAB": [
        "JCAB Level 1 - basic skill",
        "JCAB Level 2 - DID / nuit / BVLOS",
        "JCAB Level 3 - ops habites",
        "JCAB Level 4 - urbain / habites",
    ],
    "KOCA": [
        "Telepilote categorie 1 (<2 kg)",
        "Telepilote categorie 2 (2-7 kg)",
        "Telepilote categorie 3 (7-25 kg)",
        "Telepilote categorie 4 (>25 kg)",
    ],
    "CASA": [
        "RePL (Remote Pilot Licence)",
        "ReOC (Remote Operator's Certificate)",
        "BVLOS Approval",
        "Excluded category - sub-2 kg commercial",
    ],
    "CAANZ": [
        "Part 101 - sub-25 kg unmanned",
        "Part 102 - certified UAV operations",
        "BVLOS Authorisation",
    ],
    # Drone Rules 2021 : Remote Pilot Certificate (RPC) delivre par la DGCA
    # via DigitalSky apres une formation dans une ecole agreee (RPTO). Le
    # certificat precise la categorie (small 2-25 kg, medium 25-150 kg) et la
    # sous-categorie (rotorcraft, aeroplane, hybrid).
    "DGCA_IN": [
        "Remote Pilot Certificate (RPC) - Small, Rotorcraft",
        "Remote Pilot Certificate (RPC) - Small, Aeroplane",
        "Remote Pilot Certificate (RPC) - Small, Hybrid",
        "Remote Pilot Certificate (RPC) - Medium, Rotorcraft",
        "Remote Pilot Certificate (RPC) - Medium, Aeroplane",
        "Remote Pilot Certificate (RPC) - Medium, Hybrid",
        "Remote Pilot Certificate (RPC) - Small & Medium",
        "Remote Pilot Instructor (RPI)",
    ],
    "CAAS_SG": [
        "UAPL (Unmanned Aircraft Pilot Licence)",
        "Operator Permit (OP)",
        "Activity Permit",
    ],
    "GCAA_AE": [
        "UAS Pilot - Class A (sub-7 kg)",
        "UAS Pilot - Class B (7-25 kg)",
        "Commercial Operator Authorization",
    ],
    "GACA_SA": [
        "UAS pilot certificate - Cat 1 (sub-7 kg)",
        "UAS pilot certificate - Cat 2 (7-25 kg)",
        "Commercial UAS operator licence",
    ],
    "CAAI_IL": [
        "Commercial UAV Operator Licence",
        "Recreational UAV Permit",
    ],
    "autre": [
        "Brevet theorique pilote (PPL/CPL)",
        "Formation interne entreprise",
        "Autodidacte declare",
    ],
}

# --- Stripe Connect ---------------------------------------------------------
# Le mode de paiement simule n'est autorise que sur localhost, ou lorsqu'il est
# explicitement active avec AUBEPILOT_ALLOW_FAKE_PAYMENTS=1. Une installation
# publique sans cle Stripe reste disponible, mais les actions financieres sont
# desactivees (fail closed) : aucun paiement ne peut etre marque comme effectue.
# En prod, poser ces 3 variables d'env :
#   STRIPE_SECRET_KEY=sk_live_...
#   STRIPE_PUBLISHABLE_KEY=pk_live_...
#   STRIPE_WEBHOOK_SECRET=whsec_...
# Pays du compte plateforme (ISO2). Un pilote d'un AUTRE pays recoit un compte
# Connect « recipient » (cross-border payouts) : accord de service recipient
# + capacite transfers seule. Doit correspondre au compte Stripe LIVE.
STRIPE_PLATFORM_COUNTRY = os.environ.get("STRIPE_PLATFORM_COUNTRY", "CA").strip().upper() or "CA"
# Identifiant (acct_...) du compte Stripe attendu. Facultatif, pas secret :
# la page /admin/stripe previent si les cles repondent pour un autre compte
# (plusieurs comptes Stripe coexistent chez le meme proprietaire).
STRIPE_ACCOUNT_ID      = os.environ.get("STRIPE_ACCOUNT_ID", "").strip()
STRIPE_SECRET_KEY      = os.environ.get("STRIPE_SECRET_KEY", "").strip()
STRIPE_PUBLISHABLE_KEY = os.environ.get("STRIPE_PUBLISHABLE_KEY", "").strip()
STRIPE_WEBHOOK_SECRET  = os.environ.get("STRIPE_WEBHOOK_SECRET", "").strip()
# Second webhook, « Connect » (evenements des comptes pilotes : account.updated),
# livre sur /stripe/webhook/connect. Sans lui, l'app ne voit pas passer
# l'activation des virements d'un pilote (rattrapee par la resynchronisation).
STRIPE_CONNECT_WEBHOOK_SECRET = os.environ.get("STRIPE_CONNECT_WEBHOOK_SECRET", "").strip()
STRIPE_LIVE_MODE       = STRIPE_SECRET_KEY.startswith("sk_live_")
_ALLOW_FAKE_PAYMENTS_RAW = os.environ.get("AUBEPILOT_ALLOW_FAKE_PAYMENTS")
if _ALLOW_FAKE_PAYMENTS_RAW is None:
    _site_url_lower = SITE_URL.strip().lower()
    ALLOW_FAKE_PAYMENTS = (
        _site_url_lower.startswith("http://localhost")
        or _site_url_lower.startswith("http://127.0.0.1")
        or _site_url_lower.startswith("http://[::1]")
    )
else:
    ALLOW_FAKE_PAYMENTS = _ALLOW_FAKE_PAYMENTS_RAW.strip().lower() in (
        "1", "true", "yes", "on",
    )
STRIPE_FAKE_MODE = not STRIPE_SECRET_KEY and ALLOW_FAKE_PAYMENTS
STRIPE_PAYMENTS_ENABLED = bool(STRIPE_SECRET_KEY) or STRIPE_FAKE_MODE

# Versements automatiques via Stripe Connect. Tant que Connect n'est pas active
# en mode reel sur le compte plateforme, on masque l'onboarding pilote et on
# affiche « paiement en direct avec le client ». Passer a "1" quand Connect est
# pret cote Stripe : l'UI d'encaissement Stripe reapparait, aucun autre change.
STRIPE_CONNECT_ENABLED = os.environ.get("STRIPE_CONNECT_ENABLED", "").strip().lower() in ("1", "true", "yes", "on")

# Interrupteur : devis, acceptation de devis, paiement des reservations et
# collectes suspendus (2026-10-18, le temps de valider les taxes du Quebec).
# Les versements deja dus aux pilotes et les remboursements continuent.
# Animations decoratives (drone du bandeau, drone au survol des cartes,
# 2026-11-19). AUBEPILOT_ANIMATIONS=0 les coupe pour tout le site ; chaque
# visiteur peut aussi les couper pour lui (bouton du pied de page).
ANIMATIONS_ENABLED = os.environ.get("AUBEPILOT_ANIMATIONS", "1").strip().lower() not in ("0", "false", "no", "off")
PAYMENTS_PAUSED = os.environ.get("AUBEPILOT_PAYMENTS_PAUSED", "").strip().lower() in ("1", "true", "yes", "on")

# Auto-libération si le client n'a pas validé après ce delai (jours)
AUTO_RELEASE_DAYS = int(os.environ.get("AUBEPILOT_AUTO_RELEASE_DAYS", "7"))

# Retrait automatique de la commission vers la banque de la plateforme (cron
# de nuit). Le calendrier de versement Stripe doit etre MANUEL (sinon Stripe
# vide tout le solde, sequestre compris) : c'est l'app qui retire ce qui lui
# appartient = solde disponible - sequestre - marge. Rien en dessous du minimum.
AUTO_PAYOUT_ENABLED = os.environ.get("AUBEPILOT_AUTO_PAYOUT", "1").strip().lower() in ("1", "true", "yes", "on")
AUTO_PAYOUT_MIN = float(os.environ.get("AUBEPILOT_AUTO_PAYOUT_MIN", "20"))
# Marge conservee chez Stripe : frais non rembourses lors d'un remboursement,
# litige, arrondis de change. Evite un solde negatif debite sur la banque.
AUTO_PAYOUT_BUFFER = float(os.environ.get("AUBEPILOT_AUTO_PAYOUT_BUFFER", "50"))

# Filtre anti-bypass : regex bloquees dans la messagerie avant `funded`
MESSAGE_BANNED_PATTERNS = [
    r"[\w._%+-]+@[\w.-]+\.[A-Za-z]{2,}",          # email
    r"(?:\+\d{1,3}[\s.-]?)?(?:\(\d{1,4}\)[\s.-]?)?\d{2,4}(?:[\s.-]?\d{2,4}){2,4}",  # tel
    r"\b(?:whatsapp|telegram|signal|wechat|instagram|insta|messenger|fb)\b",
    r"\b(?:wa\.me|t\.me|m\.me|ig|@\w{3,})\b",
]

# Contact public : destinataire du formulaire /contact (et de la FAQ).
# Par defaut la boite RPRP deja publiee dans le pied de page ; surchargable.
CONTACT_EMAIL = os.environ.get("AUBEPILOT_CONTACT_EMAIL", "support@aubemail.com").strip()
# Delai de reponse annonce sur la page contact (heures ouvrables)
CONTACT_REPLY_HOURS = int(os.environ.get("AUBEPILOT_CONTACT_REPLY_HOURS", "24"))

# Compteur de visites public : nombre de base ajoute au cumul reel, pour montrer
# l'ampleur des le lancement (ex. 21 000). Configurable via l'env.
SITE_VISIT_BASE = int(os.environ.get("AUBEPILOT_VISIT_BASE", "21000") or "21000")

# Pays dont les inscriptions sont refusees (comparaison au champ « pays » du
# formulaire, insensible a la casse). Variantes courantes de la Russie couvertes ;
# modifiable via l'env AUBEPILOT_BLOCKED_COUNTRIES (separees par des virgules).
BLOCKED_REGISTRATION_COUNTRIES = {
    c.strip().lower() for c in os.environ.get(
        "AUBEPILOT_BLOCKED_COUNTRIES",
        "russie,russia,россия,rußland,russland,russian federation,fédération de russie,federation de russie",
    ).split(",") if c.strip()
}

# Reseaux sociaux : affiches dans le pied de page + `sameAs` schema.org
# uniquement s'ils sont renseignes (aucun lien mort par defaut).
SOCIAL_LINKS = [
    (name, url) for name, url in (
        ("LinkedIn",  os.environ.get("AUBEPILOT_SOCIAL_LINKEDIN", "").strip()),
        ("Instagram", os.environ.get("AUBEPILOT_SOCIAL_INSTAGRAM", "").strip()),
        ("Facebook",  os.environ.get("AUBEPILOT_SOCIAL_FACEBOOK", "").strip()),
        ("YouTube",   os.environ.get("AUBEPILOT_SOCIAL_YOUTUBE", "").strip()),
    ) if url
]

# Rayons proposes dans les recherches « autour de » (km)
SEARCH_RADIUS_CHOICES = [25, 50, 100, 250, 500]

# Pays vedettes pour le selecteur (le reste reste libre)
# Pays mis EN TETE des listes (marches principaux) : on garde le choix rapide
# pour la majorite des inscrits, sans limiter les autres. « Québec » a ete
# retire : c'est une province, pas un pays.
FEATURED_COUNTRIES = [
    "Canada", "France", "Belgique", "Suisse", "États-Unis", "Luxembourg",
    "Maroc", "Algérie", "Tunisie", "Sénégal", "Côte d'Ivoire",
]

# Liste COMPLETE des pays (francais, ordre alphabetique). Un pilote ou un client
# peut venir de n'importe ou : la liste doit etre exhaustive, sinon il ne peut
# pas s'inscrire correctement (et n'apparait pas sur la carte).
COUNTRIES = [
    "Afghanistan", "Afrique du Sud", "Albanie", "Algérie", "Allemagne",
    "Andorre", "Angola", "Anguilla", "Antigua-et-Barbuda", "Arabie saoudite",
    "Argentine", "Arménie", "Aruba", "Australie", "Autriche", "Azerbaïdjan",
    "Bahamas", "Bahreïn", "Bangladesh", "Barbade", "Belgique", "Belize",
    "Bénin", "Bermudes", "Bhoutan", "Biélorussie", "Birmanie", "Bolivie",
    "Bosnie-Herzégovine", "Botswana", "Brésil", "Brunei", "Bulgarie",
    "Burkina Faso", "Burundi", "Cambodge", "Cameroun", "Canada", "Cap-Vert",
    "Chili", "Chine", "Chypre", "Colombie", "Comores", "Congo", "Congo (RDC)",
    "Corée du Nord", "Corée du Sud", "Costa Rica", "Côte d'Ivoire", "Croatie",
    "Cuba", "Curaçao", "Danemark", "Djibouti", "Dominique", "Égypte",
    "Émirats arabes unis", "Équateur", "Érythrée", "Espagne", "Estonie",
    "Eswatini", "États-Unis", "Éthiopie", "Fidji", "Finlande", "France",
    "Gabon", "Gambie", "Géorgie", "Ghana", "Gibraltar", "Grèce", "Grenade",
    "Groenland", "Guadeloupe", "Guam", "Guatemala", "Guernesey", "Guinée",
    "Guinée équatoriale", "Guinée-Bissau", "Guyana", "Guyane française",
    "Haïti", "Honduras", "Hong Kong", "Hongrie", "Île Christmas", "Île de Man",
    "Île Norfolk", "Îles Åland", "Îles Caïmans", "Îles Cocos", "Îles Cook",
    "Îles Féroé", "Îles Malouines", "Îles Mariannes du Nord", "Îles Marshall",
    "Îles Pitcairn", "Îles Salomon", "Îles Turques-et-Caïques",
    "Îles Vierges britanniques", "Îles Vierges des États-Unis", "Inde",
    "Indonésie", "Irak", "Iran", "Irlande", "Islande", "Israël", "Italie",
    "Jamaïque", "Japon", "Jersey", "Jordanie", "Kazakhstan", "Kenya",
    "Kirghizistan", "Kiribati", "Kosovo", "Koweït", "La Réunion", "Laos",
    "Lesotho", "Lettonie", "Liban", "Liberia", "Libye", "Liechtenstein",
    "Lituanie", "Luxembourg", "Macao", "Macédoine du Nord", "Madagascar",
    "Malaisie", "Malawi", "Maldives", "Mali", "Malte", "Maroc", "Martinique",
    "Maurice", "Mauritanie", "Mayotte", "Mexique", "Micronésie", "Moldavie",
    "Monaco", "Mongolie", "Monténégro", "Montserrat", "Mozambique", "Namibie",
    "Nauru", "Népal", "Nicaragua", "Niger", "Nigeria", "Niue", "Norvège",
    "Nouvelle-Calédonie", "Nouvelle-Zélande", "Oman", "Ouganda", "Ouzbékistan",
    "Pakistan", "Palaos", "Palestine", "Panama", "Papouasie-Nouvelle-Guinée",
    "Paraguay", "Pays-Bas", "Pays-Bas caribéens", "Pérou", "Philippines",
    "Pologne", "Polynésie française", "Porto Rico", "Portugal", "Qatar",
    "République centrafricaine", "République dominicaine",
    "République tchèque", "Roumanie", "Royaume-Uni", "Russie", "Rwanda",
    "Saint-Barthélemy", "Saint-Christophe-et-Niévès", "Saint-Marin",
    "Saint-Martin", "Saint-Martin (partie néerlandaise)",
    "Saint-Pierre-et-Miquelon", "Saint-Vincent-et-les-Grenadines",
    "Sainte-Hélène", "Sainte-Lucie", "Salvador", "Samoa", "Samoa américaines",
    "São Tomé-et-Principe", "Sénégal", "Serbie", "Seychelles", "Sierra Leone",
    "Singapour", "Slovaquie", "Slovénie", "Somalie", "Soudan", "Soudan du Sud",
    "Sri Lanka", "Suède", "Suisse", "Suriname", "Syrie", "Tadjikistan",
    "Taïwan", "Tanzanie", "Tchad", "Thaïlande", "Timor oriental", "Togo",
    "Tokelau", "Tonga", "Trinité-et-Tobago", "Tunisie", "Turkménistan",
    "Turquie", "Tuvalu", "Ukraine", "Uruguay", "Vanuatu", "Vatican",
    "Venezuela", "Viêt Nam", "Wallis-et-Futuna", "Yémen", "Zambie", "Zimbabwe",
]


# ---------------------------------------------------------------------------
# AubeBeacon : balises de télémétrie posées sur les drones (cf. beacon/).
# Tout est surchargeable par variable d'environnement ; les valeurs sont
# celles de la V1 (télémétrie seule, aucune commande vers le drone).
# ---------------------------------------------------------------------------

def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


# Silence depuis le dernier paquet accepté : ONLINE en deçà de BEACON_ONLINE_S,
# DEGRADED jusqu'à BEACON_DEGRADED_S, OFFLINE (« signal perdu ») au-delà.
BEACON_ONLINE_S = _env_int("AUBEBEACON_ONLINE_S", 10)
BEACON_DEGRADED_S = _env_int("AUBEBEACON_DEGRADED_S", 30)
# Une session de vol sans nouvelle position depuis ce délai est abandonnée
# (ABORTED) : la balise a coupé sans annoncer d'atterrissage.
BEACON_FLIGHT_ABORT_AFTER_S = _env_int("AUBEBEACON_FLIGHT_ABORT_AFTER_S", 900)
# Cadences annoncées à la balise dans la réponse (ms) ; elle les applique
# selon son état (vol / prêt / posé). La configuration reste côté serveur
# pour pouvoir l'ajuster sans reflasher.
BEACON_INTERVAL_FLYING_MS = _env_int("AUBEBEACON_INTERVAL_FLYING_MS", 2000)
BEACON_INTERVAL_READY_MS = _env_int("AUBEBEACON_INTERVAL_READY_MS", 10000)
BEACON_INTERVAL_LANDED_MS = _env_int("AUBEBEACON_INTERVAL_LANDED_MS", 30000)
# Taille maximale acceptée du corps JSON (un paquet / un lot rejoué) et
# nombre de paquets par lot : au-delà, 413 sans lire le reste.
BEACON_MAX_BODY_BYTES = 16 * 1024
BEACON_MAX_BATCH_BYTES = 96 * 1024
BEACON_MAX_BATCH = 50
# Plafond de paquets acceptés par balise et par minute (un rejeu de file
# hors connexion envoie des lots, d'où la marge au-dessus des 30/min du vol).
BEACON_DEVICE_RATE_PER_MIN = _env_int("AUBEBEACON_DEVICE_RATE_PER_MIN", 180)
# Valeurs aberrantes : vitesse annoncée au-delà de ce plafond = paquet refusé ;
# saut implicite entre deux points au-delà de BEACON_JUMP_SPEED_MPS = point
# gardé mais marqué « jump » et écarté des statistiques et des traces.
BEACON_MAX_SPEED_MPS = 120.0
BEACON_JUMP_SPEED_MPS = 150.0
# Trace d'un vol pour l'affichage : simplification Douglas-Peucker (mètres)
# puis plafond de points envoyés au navigateur.
BEACON_TRACK_EPSILON_M = 2.0
BEACON_TRACK_MAX_POINTS = 800
# Hub temps réel (AubeBeacon/server/websocket) : adresse locale où AubePilot
# publie, secret partagé (vide = pas de temps réel, la carte se rabat sur le
# sondage), adresse publique du WebSocket annoncée au navigateur (vide =
# wss://<hôte de la page>/ws/beacon).
BEACON_HUB_URL = os.environ.get("AUBEBEACON_HUB_URL", "http://127.0.0.1:5137").rstrip("/")
BEACON_HUB_SECRET = os.environ.get("AUBEBEACON_HUB_SECRET", "").strip()
BEACON_HUB_PUBLIC_URL = os.environ.get("AUBEBEACON_HUB_PUBLIC_URL", "").strip()
BEACON_TICKET_TTL_S = 60
# Visibilité : tant que le module physique n'existe pas, AubeBeacon n'apparaît
# que pour les administrateurs et les comptes listés (usernames séparés par
# des virgules). Pour les autres, pages, liens et API n'existent pas (404).
# AUBEBEACON_PUBLIC=1 ouvre la fonction à tous les pilotes.
BEACON_PUBLIC = os.environ.get("AUBEBEACON_PUBLIC", "0").strip().lower() in ("1", "true", "yes", "on")
BEACON_ALLOWED_USERS = {u.strip().lower() for u in os.environ.get("AUBEBEACON_USERS", "").split(",") if u.strip()}

# ---------------------------------------------------------------------------
# AubeLink : liaison de données drone-sol (serveur OVH, joint par WireGuard,
# cf. beacon/aubelink.py). AubeLink tient seul l'association balise ↔ drone
# AubeLink ; AubePilot n'appelle que trois routes, au nom du propriétaire de
# la balise (X-Acting-User). URL ou clé vide = fonction inerte : aucun appel,
# aucun panneau, aucun lien. Le client relit ces valeurs à chaque appel
# (`config.AUBELINK_*`), jamais par `from config import`.
# ---------------------------------------------------------------------------
AUBELINK_URL = os.environ.get("AUBELINK_URL", "").strip().rstrip("/")
AUBELINK_KEY = os.environ.get("AUBELINK_KEY", "").strip()          # alp_<id>_<secret>, jamais journalisée
AUBELINK_PUBLIC_URL = os.environ.get("AUBELINK_PUBLIC_URL", "").strip().rstrip("/")  # vide = pas de lien « Ouvrir »
# Délai d'un appel (ms) ; durée de vie d'une lecture réussie (s) ; pause après
# une panne (injoignable, 5xx) et cache négatif d'un refus 403 / 404 (s).
AUBELINK_TIMEOUT_MS = _env_int("AUBELINK_TIMEOUT_MS", 2500)
AUBELINK_CACHE_S = _env_int("AUBELINK_CACHE_S", 15)
AUBELINK_FAIL_CACHE_S = _env_int("AUBELINK_FAIL_CACHE_S", 30)
