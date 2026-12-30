"""Contenus éditoriaux bilingues partagés entre pages, accueil et SEO.

- FAQ : une seule source de vérité pour la page /faq, l'aperçu de l'accueil et
  les données structurées FAQPage (rich results Google). Les réponses citent
  les vraies règles de la plateforme (commission, séquestre, auto-libération,
  annulation) via des placeholders formatés depuis config — jamais de chiffre
  codé en dur qui divergerait du code.
"""
from config import (
    AUTO_RELEASE_DAYS,
    CANCELLATION_GRACE_HOURS,
    CANCELLATION_PILOT_FEE_CAP,
    CANCELLATION_PILOT_FEE_PCT,
    LATE_CANCELLATION_FEE_PCT,
    LATE_CANCELLATION_HOURS,
    PILOT_SHARE_PCT,
    PLATFORM_FEE_PCT,
    PLATFORM_FEE_TIERS,
)
import i18n

_FMT = {
    "fee": int(PLATFORM_FEE_PCT),
    "pilot_share": int(PILOT_SHARE_PCT),
    "auto_release_days": AUTO_RELEASE_DAYS,
    "late_hours": LATE_CANCELLATION_HOURS,
    "late_fee": int(LATE_CANCELLATION_FEE_PCT),
    "grace_hours": CANCELLATION_GRACE_HOURS,
    "service_fee": int(CANCELLATION_PILOT_FEE_PCT),
    "service_fee_cap": int(CANCELLATION_PILOT_FEE_CAP),
    # paliers degressifs (missions terminees entre les memes parties)
    "tier2_from": PLATFORM_FEE_TIERS[1][0] + 1 if len(PLATFORM_FEE_TIERS) > 1 else 0,
    "tier2_fee": int(PLATFORM_FEE_TIERS[1][1]) if len(PLATFORM_FEE_TIERS) > 1 else int(PLATFORM_FEE_PCT),
    "tier3_from": PLATFORM_FEE_TIERS[2][0] + 1 if len(PLATFORM_FEE_TIERS) > 2 else 0,
    "tier3_fee": int(PLATFORM_FEE_TIERS[2][1]) if len(PLATFORM_FEE_TIERS) > 2 else int(PLATFORM_FEE_PCT),
    # nombre de langues du site : la FAQ le cite, il suit i18n.SUPPORTED
    "lang_count": len(i18n.SUPPORTED),
}

# Catégories de la FAQ : libellés sous les clés faqcat.<code> (translations/).
FAQ_CATEGORIES = ("clients", "pilots", "payment", "platform")

# (id, catégorie, en vedette sur l'accueil). La question et la réponse sont
# sous les clés faq.<id>.q et faq.<id>.a (translations/), dans toutes les
# langues du site ; les réponses reçoivent les variables de _FMT ({fee},
# {pilot_share}, {auto_release_days}…).
_FAQ = [
    ("find", "clients", True),
    ("cost", "clients", True),
    ("payment", "payment", True),
    ("dispute", "payment", False),
    ("cancel", "payment", False),
    ("verified", "clients", True),
    ("urgent", "clients", False),
    ("appear", "pilots", True),
    ("licences", "pilots", False),
    ("paid", "pilots", False),
    ("packages", "pilots", False),
    ("deliver", "pilots", False),
    ("where", "platform", False),
    ("bilingual", "platform", False),
    ("privacy", "platform", False),
]


def faq(lang: str = "fr", featured_only: bool = False) -> list:
    """Liste de dicts {id, category, question, answer} dans la langue voulue
    (repli sur le français tant qu'une langue n'est pas traduite)."""
    out = []
    for fid, cat, featured in _FAQ:
        if featured_only and not featured:
            continue
        out.append({
            "id": fid, "category": cat, "featured": featured,
            "question": i18n.t(f"faq.{fid}.q", lang),
            "answer": i18n.t(f"faq.{fid}.a", lang, **_FMT),
        })
    return out


def faq_categories(lang: str = "fr") -> list:
    return [(code, i18n.t(f"faqcat.{code}", lang)) for code in FAQ_CATEGORIES]


# ---------------------------------------------------------------------------
# Nouveautés : ce qui a changé POUR LES PILOTES ET LES CLIENTS, du plus récent
# au plus ancien. Une entrée = une fonction qu'on peut aller voir sur le site.
# Jamais de cuisine interne (serveur, clés, données, sécurité, outils
# d'administration) : c'est une page pour les utilisateurs, pas un journal
# technique. Trois langues (fr, en, es) ; ailleurs la page reste en français.
# ---------------------------------------------------------------------------

UPDATES_LANGS = ("fr", "en", "es")

# Version du site affichee dans le pied de page et en tete de /nouveautes :
# la date de la derniere mise a jour visible. A changer avec chaque nouvelle
# entree ci-dessous.
VERSION = "2026.12.29"
VERSION_DATE = "2026-12-29"

_UPDATES = [
    ("2026-12", {"fr": "Décembre 2026", "en": "December 2026", "es": "Diciembre de 2026"}, [
        {"fr": "Projets de drones partagés : publiez un châssis, une station sol, des réglages ou du code avec vos fichiers. "
               "Chaque version reste, les changements se lisent ligne par ligne et les modèles STL se voient en 3D. Les "
               "autres mettent une étoile, posent une question ou repartent d'une copie si votre licence le permet.",
         "en": "Shared drone projects: publish an airframe, a ground station, settings or code with your files. Every "
               "version stays, changes read line by line and STL models open in 3D. Others can star a project, ask a "
               "question or start from a copy when your licence allows it.",
         "es": "Proyectos de drones compartidos: publique un chasis, una estación de tierra, ajustes o código con sus "
               "archivos. Cada versión se conserva, los cambios se leen línea por línea y los modelos STL se ven en 3D. "
               "Los demás pueden dar una estrella, hacer una pregunta o partir de una copia si su licencia lo permite."},
        {"fr": "Recruter un pilote est gratuit : l'employeur publie son offre, invite des pilotes de son pays et reçoit "
               "les candidatures dans sa messagerie, avec la fiche de chacun. Le pilote postule en un geste. La liste "
               "des emplois et des appels d'offres est refaite : votre pays d'abord, salaire et date en évidence.",
         "en": "Hiring a pilot is free: employers post an opening, invite pilots in their country and get applications in "
               "their messages, with each pilot's profile. Pilots apply in one step. The list of jobs and tenders has "
               "been redone: your country first, with salary and date easy to spot.",
         "es": "Contratar a un piloto es gratis: la empresa publica su oferta, invita a pilotos de su país y recibe las "
               "candidaturas en sus mensajes, con el perfil de cada uno. El piloto se postula en un solo paso. La lista "
               "de empleos y licitaciones es nueva: su país primero, con el salario y la fecha a la vista."},
        {"fr": "Les prix des pilotes se lisent dans la monnaie de votre pays, au taux du jour. Le devis et le paiement "
               "restent dans la monnaie du pilote.",
         "en": "Pilot prices are shown in your country's currency at today's rate. The quote and the payment stay in the "
               "pilot's currency.",
         "es": "Los precios de los pilotos se muestran en la moneda de su país, al cambio del día. El presupuesto y el "
               "pago siguen en la moneda del piloto."},
        {"fr": "Des albums pour ses réalisations : un pilote regroupe les photos et vidéos d'un même chantier, et la "
               "galerie comme sa fiche montrent un album bien rangé au lieu de photos en vrac. Les photos "
               "envoyées ensemble se rangent toutes seules ; le nom et les photos se changent dans Mon portfolio.",
         "en": "Albums for your work: a pilot groups the photos and videos of one job, and the gallery and the profile "
               "show one tidy album instead of scattered photos. Photos uploaded together are "
               "arranged automatically; change the name and the photos in My portfolio.",
         "es": "Álbumes para sus trabajos: un piloto agrupa las fotos y los vídeos de un mismo trabajo, y la galería y "
               "su perfil muestran un álbum ordenado en lugar de fotos sueltas. Las fotos subidas "
               "juntas se ordenan solas; el nombre y las fotos se cambian en Mi portafolio."},
        {"fr": "Plus d'appels d'offres et d'emplois : les portails publics de l'Espagne, du Brésil, des Pays-Bas, de la "
               "Pologne et de la Suisse, la Banque mondiale et le PNUD s'ajoutent, avec quinze employeurs du drone de plus.",
         "en": "More tenders and jobs: the public portals of Spain, Brazil, the Netherlands, Poland and Switzerland, the "
               "World Bank and UNDP are now included, along with fifteen more drone employers.",
         "es": "Más licitaciones y empleos: se suman los portales públicos de España, Brasil, Países Bajos, Polonia y "
               "Suiza, el Banco Mundial y el PNUD, además de quince empleadores más del sector de los drones."},
        {"fr": "Le Hangar : chaque pilote, entreprise et école a maintenant son hangar en 3D, à son nom. On y "
               "choisit le décor, on y voit ses drones, on y range ses projets, et on peut l'ouvrir au public pour se "
               "faire connaître (dans Mon espace). Les comptes vérifiés y reçoivent le forfait Pro d'AubeSite "
               "pour leur site web. Les autres outils Aube arrivent bientôt.",
         "en": "The Hangar: every pilot, company and school now has a 3D hangar in their name. Choose the look, see "
               "your drones, keep your projects there, and open it to the public to get known (in My space). "
               "Verified accounts get AubeSite's Pro plan there for their website. The other Aube tools are coming soon.",
         "es": "El Hangar: cada piloto, empresa y escuela tiene ahora su hangar en 3D, a su nombre. Elija la decoración, "
               "vea sus drones, guarde sus proyectos y ábralo al público para darse a conocer (en Mi "
               "espacio). Las cuentas verificadas reciben ahí el plan Pro de AubeSite para su sitio web. Las demás "
               "herramientas de Aube llegan pronto."},
        {"fr": "Le site se lit maintenant en 72 langues : gujarati, kannada, malayalam, yoruba, igbo, somali et zoulou s'ajoutent. Et plus aucun texte resté en "
               "anglais en chinois (simplifié et traditionnel), espagnol, arabe, hindi, ourdou, bengali, russe, "
               "ukrainien, turc, portugais, allemand, italien et swahili.",
         "en": "The site now reads in 72 languages: Gujarati, Kannada, Malayalam, Yoruba, Igbo, Somali and Zulu are new. And no more text left in English in "
               "Chinese (simplified and traditional), Spanish, Arabic, Hindi, Urdu, Bengali, Russian, Ukrainian, "
               "Turkish, Portuguese, German, Italian and Swahili.",
         "es": "El sitio se lee ahora en 72 idiomas: se suman guyaratí, canarés, malayalam, yoruba, igbo, somalí y zulú. Y ya no queda texto en inglés en "
               "chino (simplificado y tradicional), español, árabe, hindi, urdu, bengalí, ruso, ucraniano, "
               "turco, portugués, alemán, italiano y suajili."},
        {"fr": "Inscription depuis n'importe quel pays : la liste compte maintenant 241 pays et territoires "
               "(Hong Kong, Taïwan, Kosovo, Porto Rico, La Réunion, Guadeloupe, Martinique, Nouvelle-Calédonie…), et "
               "le choix de l'indicatif téléphonique les a tous (le Niger, le Tchad, le Mali… y manquaient) et se "
               "cale sur le pays choisi. Le site est aussi entièrement traduit en haoussa.",
         "en": "Sign up from any country: the list now has 241 countries and territories (Hong Kong, Taiwan, "
               "Kosovo, Puerto Rico, Réunion, Guadeloupe, Martinique, New Caledonia…), and the phone code list has "
               "them all (Niger, Chad, Mali… were missing) and follows the country you choose. The site is also fully "
               "translated into Hausa.",
         "es": "Inscripción desde cualquier país: la lista tiene ahora 241 países y territorios (Hong Kong, Taiwán, "
               "Kosovo, Puerto Rico, Reunión, Guadalupe, Martinica, Nueva Caledonia…), y la lista de prefijos "
               "telefónicos los tiene todos (faltaban Níger, Chad, Malí…) y se ajusta al país elegido. El sitio también "
               "está traducido por completo al hausa."},
        {"fr": "Comparer des pilotes : touchez « Comparer » sur les cartes, puis voyez jusqu'à quatre pilotes côte à "
               "côte (brevets et assurance vérifiés ou seulement déclarés, avis, tarifs, matériel). Le lien se partage. "
               "La liste des pilotes se trie aussi : vérifiés d'abord, meilleures notes ou connectés récemment.",
         "en": "Compare pilots: tap \"Compare\" on the cards, then see up to four pilots side by side (certificates and "
               "insurance verified or only declared, reviews, rates, equipment). The link can be shared. The pilot list "
               "can also be sorted: verified first, top rated or recently active.",
         "es": "Comparar pilotos: toque «Comparar» en las tarjetas y vea hasta cuatro pilotos lado a lado (licencias y "
               "seguro verificados o solo declarados, opiniones, tarifas, equipo). El enlace se puede compartir. La "
               "lista de pilotos también se ordena: verificados primero, mejor valorados o conectados recientemente."},
        {"fr": "Ajouter des photos à ses réalisations va plus vite : les photos sont allégées avant l'envoi, ce qui "
               "passe même sur une connexion lente. Si un fichier est refusé, le message donne son nom, son poids, "
               "la raison exacte (format, taille, image abîmée, connexion coupée) et quoi faire.",
         "en": "Adding photos to your work is faster: photos are made lighter before sending, so it works even on a "
               "slow connection. If a file is refused, the message gives its name, its size, the exact reason "
               "(format, size, damaged image, lost connection) and what to do.",
         "es": "Agregar fotos a sus trabajos es más rápido: las fotos se aligeran antes del envío, lo que funciona "
               "incluso con una conexión lenta. Si se rechaza un archivo, el mensaje indica su nombre, su peso, el "
               "motivo exacto (formato, tamaño, imagen dañada, conexión cortada) y qué hacer."},
        {"fr": "Le client peut fermer sa mission d'un clic : « J'ai trouvé mon pilote » ou « Annuler ». Les pilotes "
               "qui avaient répondu sont prévenus, et plus personne ne peut lui écrire ni lui envoyer de devis pour "
               "cette mission. Il peut la rouvrir à tout moment.",
         "en": "Clients can close their mission in one click: \"I found my pilot\" or \"Cancel\". The pilots who "
               "responded are notified, and no one can write or send a quote for that mission anymore. It can be "
               "reopened at any time.",
         "es": "El cliente puede cerrar su misión con un clic: «Encontré a mi piloto» o «Cancelar». Se avisa a los "
               "pilotos que respondieron y ya nadie puede escribirle ni enviarle presupuestos para esa misión. "
               "Puede reabrirla cuando quiera."},
        {"fr": "Une mission peut chercher plusieurs pilotes : le client indique combien, et la mission reste ouverte "
               "jusqu'à ce que l'équipe soit complète.",
         "en": "A mission can look for several pilots: the client says how many, and the mission stays open until "
               "the team is complete.",
         "es": "Una misión puede buscar varios pilotos: el cliente indica cuántos y la misión sigue abierta hasta "
               "completar el equipo."},
        {"fr": "Questions publiques sur chaque mission : un pilote pose sa question, le client répond une fois pour "
               "tout le monde. La page montre aussi quand le client est venu pour la dernière fois et combien de "
               "pilotes ont répondu.",
         "en": "Public questions on every mission: a pilot asks, the client answers once for everyone. The page also "
               "shows when the client last visited and how many pilots responded.",
         "es": "Preguntas públicas en cada misión: un piloto pregunta y el cliente responde una sola vez para todos. "
               "La página muestra también cuándo vino el cliente por última vez y cuántos pilotos respondieron."},
        {"fr": "Nouveaux détails sur la mission : qui fournit le drone, qui paie le déplacement et les exigences de "
               "vol. Un client qui laisse des pilotes sans réponse reçoit un rappel.",
         "en": "New mission details: who provides the drone, who pays for travel and the flight requirements. A client "
               "who leaves pilots without an answer gets a reminder.",
         "es": "Nuevos detalles de la misión: quién aporta el dron, quién paga el desplazamiento y los requisitos de "
               "vuelo. El cliente que deja pilotos sin respuesta recibe un recordatorio."},
        {"fr": "Photos de profil et de couverture : jusqu'à 50 Mo, et les photos HEIC des iPhone sont acceptées. "
               "Les avis peuvent aussi partir à une autre adresse courriel que celle du compte (Paramètres).",
         "en": "Profile and cover photos: up to 50 MB, and iPhone HEIC photos are accepted. Notifications can also go "
               "to another email address than the account's (Settings).",
         "es": "Fotos de perfil y de portada: hasta 50 MB, y se aceptan las fotos HEIC de iPhone. Los avisos también "
               "pueden ir a otra dirección de correo distinta de la de la cuenta (Ajustes)."},
        {"fr": "Vingt nouvelles langues : serbe, malais, catalan, albanais, macédonien, islandais, afrikaans, "
               "géorgien, kazakh, télougou, marathi, pendjabi, tadjik, ouzbek, kirghize, turkmène, pachto, azéri, "
               "mongol et arménien. Le site se lit maintenant en 64 langues.",
         "en": "Twenty new languages: Serbian, Malay, Catalan, Albanian, Macedonian, Icelandic, Afrikaans, Georgian, "
               "Kazakh, Telugu, Marathi, Punjabi, Tajik, Uzbek, Kyrgyz, Turkmen, Pashto, Azerbaijani, Mongolian and "
               "Armenian. The site now reads in 64 languages.",
         "es": "Veinte idiomas nuevos: serbio, malayo, catalán, albanés, macedonio, islandés, afrikáans, georgiano, "
               "kazajo, telugu, maratí, panyabí, tayiko, uzbeko, kirguís, turcomano, pastún, azerí, mongol y "
               "armenio. El sitio se lee ahora en 64 idiomas."},
        {"fr": "La page d'une réservation, la page d'une mission et son formulaire de devis, la FAQ, les messages "
               "affichés après chaque action et les listes d'équipements et d'autorités de l'aviation s'affichent "
               "maintenant dans votre langue, comme le reste du site.",
         "en": "A booking's page, a mission's page and its quote form, the FAQ, the messages shown after each action "
               "and the lists of equipment and aviation authorities now appear in your language, like the rest of "
               "the site.",
         "es": "La página de una reserva, la página de una misión y su formulario de presupuesto, las preguntas "
               "frecuentes, los mensajes que aparecen tras cada acción y las listas de equipos y de autoridades de "
               "aviación se muestran ahora en su idioma, como el resto del sitio."},
        {"fr": "Treize nouvelles langues : suédois, tchèque, hongrois, danois, finnois, norvégien, slovaque, "
               "bulgare, croate, slovène, lituanien, letton et estonien. Le site se lit maintenant en 44 langues, "
               "chaque page avec sa propre adresse.",
         "en": "Thirteen new languages: Swedish, Czech, Hungarian, Danish, Finnish, Norwegian, Slovak, Bulgarian, "
               "Croatian, Slovenian, Lithuanian, Latvian and Estonian. The site now reads in 44 languages, each "
               "page with its own address.",
         "es": "Trece idiomas nuevos: sueco, checo, húngaro, danés, finés, noruego, eslovaco, búlgaro, croata, "
               "esloveno, lituano, letón y estonio. El sitio se lee ahora en 44 idiomas, cada página con su "
               "propia dirección."},
        {"fr": "Nouvelle page « Pays couverts » : la carte du monde et la liste des pays où des pilotes sont "
               "inscrits, avec leur nombre et un lien vers les pilotes de chaque pays.",
         "en": "New \"Countries covered\" page: a world map and the list of countries where pilots are "
               "registered, with how many and a link to each country's pilots.",
         "es": "Nueva página «Países cubiertos»: el mapa del mundo y la lista de los países con pilotos "
               "registrados, con su número y un enlace a los pilotos de cada país."},
        {"fr": "La présentation des pilotes et leurs forfaits s'affichent dans votre langue, traduits "
               "automatiquement depuis celle du pilote, avec la mention « Traduit automatiquement » et l'original "
               "à un clic.",
         "en": "Pilot introductions and packages now show in your language, translated automatically from the "
               "pilot's, marked \"Automatically translated\" with the original one click away.",
         "es": "La presentación de los pilotos y sus paquetes aparecen en su idioma, traducidos automáticamente "
               "del idioma del piloto, con la mención «Traducido automáticamente» y el original a un clic."},
    ]),
    ("2026-10", {"fr": "Octobre 2026", "en": "October 2026", "es": "Octubre de 2026"}, [
        {"fr": "Les titres des réalisations s'affichent dans votre langue, traduits automatiquement depuis celle "
               "du pilote, dans la galerie, à l'accueil et sur les fiches. Le titre d'origine reste visible au survol.",
         "en": "Gallery titles now show in your language, translated automatically from the pilot's, in the "
               "gallery, on the home page and on pilot profiles. The original title shows on hover.",
         "es": "Los títulos de los trabajos aparecen en su idioma, traducidos automáticamente del idioma del piloto, "
               "en la galería, en la portada y en las fichas. El título original sigue visible al pasar el cursor."},
        {"fr": "Pilotes au Canada inscrits à la TPS/TVH ou à la TVQ : indiquez vos numéros dans votre profil. "
               "Vos taxes s'ajoutent à vos devis selon la province du client (celle du bien pour une inspection), figurent sur le devis PDF et le "
               "reçu avec vos numéros, et vous sont versées en entier avec votre paiement.",
         "en": "Pilots in Canada registered for GST/HST or QST: enter your numbers in your profile. Your taxes are "
               "added to your quotes according to the client's province (the property's for an inspection), appear on the PDF quote and the receipt "
               "with your numbers, and are paid to you in full with your payout.",
         "es": "Pilotos en Canadá inscritos en la GST/HST o la QST: indiquen sus números en su perfil. Sus impuestos "
               "se añaden a sus presupuestos según la provincia del cliente (la del inmueble en una inspección), figuran en el presupuesto PDF y en el "
               "recibo con sus números, y se les abonan íntegramente con su pago."},
        {"fr": "Pilotes : « Mes statistiques » dans votre espace. Visites de votre fiche semaine par semaine, leur pays et leur provenance (Google, Facebook, recherche "
               "AubePilot, lien direct...), "
               "demandes reçues, part des visites qui deviennent une demande, devis acceptés, mandats payés avec "
               "leur valeur et votre part après commission, types de travaux. Sur 30 jours, 12 mois ou depuis le "
               "début, tiré de l'activité réelle sur le site : rien à remplir à la main.",
         "en": "Pilots: \"My statistics\" in your dashboard. Weekly visits to your profile, their country and where they come from (Google, Facebook, AubePilot "
               "search, direct link...), requests received, "
               "share of visits that turn into a request, accepted quotes, paid contracts with their value and "
               "your share after commission, types of work. Over 30 days, 12 months or all time, drawn from real "
               "activity on the site: nothing to fill in by hand.",
         "es": "Pilotos: « Mis estadísticas » en su espacio. Visitas a su ficha semana a semana, su país y su origen (Google, Facebook, búsqueda en AubePilot, "
               "enlace directo...), solicitudes "
               "recibidas, parte de las visitas que se convierten en solicitud, presupuestos aceptados, contratos "
               "pagados con su valor y su parte tras la comisión, tipos de trabajo. En 30 días, 12 meses o desde "
               "el inicio, a partir de la actividad real en el sitio: nada que rellenar a mano."},
    ]),
    ("2026-09",{"fr": "Septembre 2026", "en": "September 2026", "es": "Septiembre de 2026"}, [
        {"fr": "Entreprises et écoles : publiez gratuitement vos offres d'emploi drone, avec votre logo. Chaque "
               "offre est vérifiée avant sa mise en ligne, puis paraît en tête de la page Emplois.",
         "en": "Companies and schools: post your drone job offers for free, with your logo. Each offer is checked "
               "before it goes live, then appears at the top of the Jobs page.",
         "es": "Empresas y escuelas: publiquen gratis sus ofertas de empleo de dron, con su logotipo. Cada oferta "
               "se revisa antes de publicarse y luego aparece en lo alto de la página Empleos."},
        {"fr": "Page Part 107 pour les États-Unis : recherche par code ZIP, brevet FAA contrôlé dans le "
               "registre officiel, puce « FAA Part 107 » sur les fiches.",
         "en": "Part 107 page for the United States: ZIP code search, FAA certificate checked against the "
               "official registry, \"FAA Part 107\" chip on pilot cards.",
         "es": "Página Part 107 para Estados Unidos: búsqueda por código ZIP, licencia FAA comprobada en el "
               "registro oficial, etiqueta « FAA Part 107 » en las fichas."},
        {"fr": "Les listes de pays s'affichent dans votre langue et dans son ordre alphabétique, sur toutes les "
               "pages.",
         "en": "Country lists now show in your language, in its alphabetical order, on every page.",
         "es": "Las listas de países aparecen en su idioma y en su orden alfabético, en todas las páginas."},
        {"fr": "Emplois dans le drone : les offres pour pilotes, télépilotes et techniciens, reprises chaque nuit "
               "des services publics de l'emploi et de flux officiels, par pays et par province, avec un lien vers "
               "l'offre d'origine. Gratuit, dans le même courriel hebdomadaire que les appels d'offres.",
         "en": "Drone jobs: offers for pilots, remote pilots and technicians, collected nightly from public "
               "employment services and official feeds, by country and province, with a link to the original "
               "posting. Free, in the same weekly email as the tenders.",
         "es": "Empleos en el dron: las ofertas para pilotos, telepilotos y técnicos, recogidas cada noche de los "
               "servicios públicos de empleo y de flujos oficiales, por país y provincia, con enlace a la oferta "
               "original. Gratis, en el mismo correo semanal que las licitaciones."},
        {"fr": "Appels d'offres et contrats drone : les avis publics pour les pros du drone, repris chaque nuit "
               "de neuf portails officiels (Canada, Québec, Union européenne, France, Royaume-Uni, Australie, "
               "Nouvelle-Zélande, Colombie, États-Unis), par pays, province et spécialité, avec la date de clôture "
               "et un lien vérifié vers l'avis. Gratuit ; les pilotes inscrits reçoivent les nouveautés de leur pays "
               "chaque semaine.",
         "en": "Drone tenders and contracts: public notices for drone professionals, collected nightly from nine "
               "official portals (Canada, Québec, European Union, France, United Kingdom, Australia, New Zealand, "
               "Colombia, United States), by country, province and specialty, with closing date and a verified link "
               "to the notice. Free; registered pilots get their country's new notices every week.",
         "es": "Licitaciones y contratos de dron: los avisos públicos para profesionales del dron, recogidos cada "
               "noche de nueve portales oficiales (Canadá, Quebec, Unión Europea, Francia, Reino Unido, Australia, "
               "Nueva Zelanda, Colombia, Estados Unidos), por país, provincia y especialidad, con fecha de cierre y "
               "enlace verificado al aviso. Gratis; los pilotos inscritos reciben las novedades de su país cada semana."},
        {"fr": "Le site se lit en 31 langues, chaque page avec sa propre adresse : français, anglais, "
               "espagnol, portugais, allemand, néerlandais, italien, roumain, grec, polonais, arabe, "
               "hébreu, persan, russe, ukrainien, turc, hindi, népalais, tamoul, ourdou, bengali, "
               "thaï, chinois, japonais, coréen, vietnamien, indonésien, filipino, swahili, "
               "amharique et haoussa.",
         "en": "The site now reads in 31 languages, each page with its own address: French, English, "
               "Spanish, Portuguese, German, Dutch, Italian, Romanian, Greek, Polish, Arabic, Hebrew, "
               "Persian, Russian, Ukrainian, Turkish, Hindi, Nepali, Tamil, Urdu, Bengali, Thai, "
               "Chinese, Japanese, Korean, Vietnamese, Indonesian, Filipino, Swahili, Amharic "
               "and Hausa.",
         "es": "El sitio se lee en 31 idiomas, cada página con su propia dirección: francés, inglés, "
               "español, portugués, alemán, neerlandés, italiano, rumano, griego, polaco, árabe, "
               "hebreo, persa, ruso, ucraniano, turco, hindi, nepalí, tamil, urdu, bengalí, "
               "tailandés, chino, japonés, coreano, vietnamita, indonesio, filipino, suajili, "
               "amárico y hausa."},
        {"fr": "Carte : trafic aérien en direct autour de la zone et vue satellite.",
         "en": "Map: live air traffic around the area and a satellite view.",
         "es": "Mapa: tráfico aéreo en directo alrededor de la zona y vista satélite."},
        {"fr": "Repères de confiance sur chaque fiche pilote : membre depuis, délai de réponse habituel, "
               "missions livrées.",
         "en": "Trust markers on every pilot page: member since, usual response time, missions delivered.",
         "es": "Señales de confianza en cada ficha de piloto: miembro desde, tiempo de respuesta habitual, "
               "misiones entregadas."},
        {"fr": "Assurance responsabilité civile : le badge « RC pro » n'apparaît qu'une fois l'attestation "
               "vérifiée par l'équipe.",
         "en": "Liability insurance: the \"Pro liability\" badge only appears once the certificate has been "
               "checked by the team.",
         "es": "Seguro de responsabilidad civil: la insignia « RC pro » solo aparece cuando el equipo ha "
               "verificado el certificado."},
        {"fr": "Les pilotes voient combien de fois leur fiche a été consultée (7 et 30 jours) et ce qui "
               "leur manque pour être mieux trouvés.",
         "en": "Pilots see how many times their page was viewed (7 and 30 days) and what they still need "
               "to add to be found more easily.",
         "es": "Los pilotos ven cuántas veces se consultó su ficha (7 y 30 días) y qué les falta para que "
               "los encuentren mejor."},
        {"fr": "Partage de la fiche pilote en un clic, avec un visuel prêt pour les réseaux sociaux.",
         "en": "Share a pilot page in one click, with a preview image ready for social networks.",
         "es": "Compartir la ficha de piloto en un clic, con una imagen lista para las redes sociales."},
        {"fr": "Fiche pilote plus complète : livrables proposés, présence professionnelle (site, réseaux), "
               "spécialités regroupées par thème.",
         "en": "Fuller pilot page: deliverables offered, professional presence (website, social links), "
               "specialties grouped by theme.",
         "es": "Ficha de piloto más completa: entregables ofrecidos, presencia profesional (sitio web, "
               "redes), especialidades agrupadas por tema."},
        {"fr": "« Soutenez ce pilote » : un pilote peut présenter un drone ou un équipement à financer et "
               "recevoir des contributions.",
         "en": "\"Support this pilot\": a pilot can present a drone or equipment to fund and receive "
               "contributions.",
         "es": "« Apoye a este piloto »: un piloto puede presentar un dron o un equipo por financiar y "
               "recibir aportaciones."},
        {"fr": "Six palettes de couleurs au choix dans le compte (Aube, Ambre, Émeraude, Corail, Azur, "
               "Ardoise), en plus du mode nuit.",
         "en": "Six colour palettes to choose from in your account (Dawn, Amber, Emerald, Coral, Azure, "
               "Slate), on top of night mode.",
         "es": "Seis paletas de colores a elegir en la cuenta (Amanecer, Ámbar, Esmeralda, Coral, Azur, "
               "Pizarra), además del modo noche."},
        {"fr": "Annuaire : deux nouvelles catégories, entreprises de services et boutiques, à côté des "
               "pilotes et des écoles.",
         "en": "Directory: two new categories, service companies and shops, alongside pilots and schools.",
         "es": "Directorio: dos categorías nuevas, empresas de servicios y tiendas, junto a pilotos y "
               "escuelas."},
        {"fr": "Pays : liste complète des 195 pays à l'inscription et dans la recherche ; la ville est "
               "placée sur la carte automatiquement.",
         "en": "Countries: the full list of 195 countries at sign-up and in search; the city is placed on "
               "the map automatically.",
         "es": "Países: lista completa de los 195 países al registrarse y en la búsqueda; la ciudad se "
               "sitúa en el mapa automáticamente."},
        {"fr": "Connexion : bouton pour afficher le mot de passe, lien « mot de passe oublié », numéro de "
               "téléphone avec l'indicatif du pays.",
         "en": "Sign-in: show-password button, \"forgot password\" link, phone number with country code.",
         "es": "Inicio de sesión: botón para mostrar la contraseña, enlace « contraseña olvidada », "
               "teléfono con el prefijo del país."},
        {"fr": "Fiche école : courriel et téléphone de contact affichés, page « Formations et tarifs ».",
         "en": "School page: contact email and phone shown, \"Courses and prices\" page.",
         "es": "Ficha de escuela: correo y teléfono de contacto visibles, página « Formaciones y tarifas »."},
    ]),
    ("2026-08", {"fr": "Août 2026", "en": "August 2026", "es": "Agosto de 2026"}, [
        {"fr": "Recherche par code postal partout dans le monde, et filtre « pilotes certifiés ».",
         "en": "Search by postal code anywhere in the world, plus a \"certified pilots\" filter.",
         "es": "Búsqueda por código postal en todo el mundo, y filtro « pilotos certificados »."},
        {"fr": "Commission dégressive pour les pilotes : {fee} % sur les premières missions avec un client, "
               "{tier2_fee} % à partir de la mission {tier2_from}, {tier3_fee} % à partir de la mission "
               "{tier3_from}.",
         "en": "Sliding commission for pilots: {fee}% on the first missions with a client, {tier2_fee}% "
               "from mission {tier2_from}, {tier3_fee}% from mission {tier3_from}.",
         "es": "Comisión decreciente para los pilotos: {fee} % en las primeras misiones con un cliente, "
               "{tier2_fee} % a partir de la misión {tier2_from}, {tier3_fee} % a partir de la misión "
               "{tier3_from}."},
        {"fr": "Écoles de pilotage : page publique des écoles et inscription des organismes de formation.",
         "en": "Flight schools: public schools page and sign-up for training organisations.",
         "es": "Escuelas de pilotaje: página pública de escuelas e inscripción de organismos de formación."},
        {"fr": "Types de profil : pilote professionnel, pilote récréatif ou école, chacun avec sa fiche "
               "adaptée.",
         "en": "Profile types: professional pilot, recreational pilot or school, each with its own kind of "
               "page.",
         "es": "Tipos de perfil: piloto profesional, piloto recreativo o escuela, cada uno con su ficha "
               "adaptada."},
        {"fr": "FAQ complète et formulaire de contact.",
         "en": "Full FAQ and contact form.",
         "es": "FAQ completa y formulario de contacto."},
        {"fr": "On reste connecté : la session se prolonge tant qu'on revient, plus besoin de se "
               "reconnecter sans cesse.",
         "en": "You stay signed in: the session extends as long as you keep coming back, no more constant "
               "re-login.",
         "es": "La sesión se mantiene: se prolonga mientras vuelva, sin tener que iniciar sesión una y "
               "otra vez."},
        {"fr": "Carte : épingles regroupées façon annuaire, icônes distinctes pour pilotes, écoles et "
               "missions.",
         "en": "Map: clustered pins, distinct icons for pilots, schools and missions.",
         "es": "Mapa: marcadores agrupados, iconos distintos para pilotos, escuelas y misiones."},
    ]),
    ("2026-06", {"fr": "Juin 2026", "en": "June 2026", "es": "Junio de 2026"}, [
        {"fr": "Carte interactive sur les pages Pilotes et Missions.",
         "en": "Interactive map on the Pilots and Missions pages.",
         "es": "Mapa interactivo en las páginas Pilotos y Misiones."},
        {"fr": "Ouverture aux pilotes du monde entier, États-Unis compris.",
         "en": "Open to pilots worldwide, United States included.",
         "es": "Abierto a pilotos de todo el mundo, Estados Unidos incluido."},
        {"fr": "Portfolio : vidéos en HD lisibles partout, photos et réalisations sur la fiche.",
         "en": "Portfolio: HD videos that play everywhere, photos and past work on the page.",
         "es": "Portafolio: vídeos en HD que se ven en cualquier dispositivo, fotos y trabajos en la ficha."},
        {"fr": "Une seule photo de profil pour tout l'écosystème Aube, et une pastille « mon compte » dans "
               "l'en-tête.",
         "en": "One profile photo across the whole Aube ecosystem, and a \"my account\" chip in the header.",
         "es": "Una sola foto de perfil para todo el ecosistema Aube, y una pastilla « mi cuenta » en la "
               "cabecera."},
    ]),
    ("2026-05", {"fr": "Mai 2026 · lancement", "en": "May 2026 · launch", "es": "Mayo de 2026 · lanzamiento"}, [
        {"fr": "Annuaire de pilotes avec brevets, spécialités, rayon d'action et disponibilité.",
         "en": "Pilot directory with licences, specialties, operating radius and availability.",
         "es": "Directorio de pilotos con licencias, especialidades, radio de acción y disponibilidad."},
        {"fr": "Les clients publient des missions, les pilotes répondent avec un devis.",
         "en": "Clients post missions, pilots reply with a quote.",
         "es": "Los clientes publican misiones, los pilotos responden con un presupuesto."},
        {"fr": "Devis détaillé exportable en PDF, forfaits et livrables proposés par le pilote.",
         "en": "Detailed quote exportable as PDF, packages and deliverables offered by the pilot.",
         "es": "Presupuesto detallado exportable en PDF, paquetes y entregables ofrecidos por el piloto."},
        {"fr": "Avis laissés par les clients après une mission réalisée.",
         "en": "Reviews left by clients after a completed mission.",
         "es": "Reseñas de los clientes tras una misión realizada."},
        {"fr": "Alerte par courriel aux pilotes quand une mission est publiée dans leur rayon.",
         "en": "Email alert to pilots when a mission is posted within their radius.",
         "es": "Aviso por correo a los pilotos cuando se publica una misión en su radio."},
        {"fr": "Catalogue de brevets pré-rempli selon l'autorité (Transport Canada, FAA, EASA et d'autres).",
         "en": "Licence catalogue pre-filled by authority (Transport Canada, FAA, EASA and others).",
         "es": "Catálogo de licencias precargado según la autoridad (Transport Canada, FAA, EASA y otras)."},
    ]),
]


def updates(lang: str = "fr") -> list:
    """[{month, title, items}] du plus récent au plus ancien, dans la langue
    voulue (français si la page n'y existe pas)."""
    lang = lang if lang in UPDATES_LANGS else "fr"
    return [{"month": month, "title": title[lang], "items": [i[lang].format(**_FMT) for i in items]}
            for month, title, items in _UPDATES]


