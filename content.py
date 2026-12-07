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
}

FAQ_CATEGORIES = [
    ("clients",   {"fr": "Pour les clients",        "en": "For clients"}),
    ("pilots",    {"fr": "Pour les pilotes",        "en": "For pilots"}),
    ("payment",   {"fr": "Paiement & sécurité",     "en": "Payment & safety"}),
    ("platform",  {"fr": "La plateforme",           "en": "The platform"}),
]

# (id, catégorie, question fr/en, réponse fr/en, en_vedette_sur_l_accueil)
_FAQ = [
    ("find", "clients", True,
     {"fr": "Comment trouver un pilote près de chez moi ?",
      "en": "How do I find a drone pilot near me?"},
     {"fr": "Tapez un code postal, une adresse ou une ville dans la recherche, "
            "choisissez une spécialité si besoin : les pilotes s'affichent sur la "
            "carte et dans la liste, du plus proche au plus éloigné. Chaque profil "
            "montre les brevets, l'assurance, la flotte, les avis et le portfolio.",
      "en": "Type a postal code, an address or a city in the search box, pick a "
            "specialty if needed: pilots appear on the map and in the list, nearest "
            "first. Each profile shows licences, insurance, fleet, reviews and "
            "portfolio."}),
    ("cost", "clients", True,
     {"fr": "Combien ça coûte d'utiliser AubePilot ?",
      "en": "How much does AubePilot cost?"},
     {"fr": "Chercher un pilote, publier une mission et recevoir des devis est "
            "gratuit, sans abonnement. Une commission de {fee} % est incluse dans "
            "le prix affiché et n'est prélevée que lorsqu'une mission est confirmée "
            "et payée : elle finance le paiement sous séquestre, la médiation, "
            "l'hébergement des livrables et le support. Elle est dégressive pour "
            "les binômes qui retravaillent ensemble : {tier2_fee} % à partir de la "
            "{tier2_from}e mission terminée entre les mêmes parties, {tier3_fee} % à "
            "partir de la {tier3_from}e.",
      "en": "Searching for a pilot, posting a mission and receiving quotes is free, "
            "with no subscription. A {fee}% fee is included in the displayed price "
            "and only charged when a mission is confirmed and paid: it funds escrow "
            "payment, mediation, deliverable hosting and support. It decreases for "
            "pairs who work together again: {tier2_fee}% from the {tier2_from}th "
            "completed mission between the same parties, {tier3_fee}% from the "
            "{tier3_from}th."}),
    ("payment", "payment", True,
     {"fr": "Comment se passe le paiement ?",
      "en": "How does payment work?"},
     {"fr": "Vous acceptez un devis, puis vous payez 100 % du montant, qui reste "
            "sous séquestre sur le compte de paiement d'AubePilot, chez Stripe. Le pilote ne touche les fonds ({pilot_share} % "
            "du prix) qu'après votre validation de la livraison, ou automatiquement "
            "{auto_release_days} jours après la livraison si vous ne répondez pas. "
            "Aucun acompte versé au pilote avant la mission.",
      "en": "You accept a quote, then pay 100% of the amount, which is held in "
            "escrow on AubePilot's payment account, with Stripe. The pilot only receives the funds ({pilot_share}% of "
            "the price) once you validate the delivery, or automatically "
            "{auto_release_days} days after delivery if you don't respond. No "
            "deposit is paid to the pilot before the mission."}),
    ("dispute", "payment", False,
     {"fr": "Que se passe-t-il si la mission se passe mal ?",
      "en": "What if the mission goes wrong?"},
     {"fr": "Tant que les fonds sont sous séquestre, vous pouvez ouvrir un litige "
            "depuis la réservation. Notre équipe examine les échanges et les "
            "livrables, puis verse sa part au pilote ou rembourse intégralement le "
            "client si la prestation n'a pas été réalisée comme convenu.",
      "en": "While funds are in escrow you can open a dispute from the booking. "
            "Our team reviews the exchanges and deliverables, then either pays the "
            "pilot their share or fully refunds the client if the service was not "
            "delivered as agreed."}),
    ("cancel", "payment", False,
     {"fr": "Puis-je annuler une mission réservée ?",
      "en": "Can I cancel a booked mission?"},
     {"fr": "Oui. Avant paiement, l'annulation est libre, et jusqu'à {grace_hours} h "
            "après le paiement vous êtes remboursé intégralement. Passé ce délai, le "
            "pilote, dont la date était réservée, reçoit {service_fee} % du devis (max "
            "{service_fee_cap} dans la devise de la mission), ou {late_fee} % si vous "
            "annulez à moins de {late_hours} h de la mission ; les deux ne se cumulent "
            "pas. AubePilot ne garde rien sur une annulation, et le reste vous est "
            "toujours remboursé. Si c'est le pilote qui se désiste, vous êtes "
            "remboursé à 100 % et la mission est remise en ligne.",
      "en": "Yes. Before payment, cancellation is free, and up to {grace_hours} h "
            "after payment you get a full refund. After that, the pilot, whose date "
            "was reserved, receives {service_fee}% of the quote (max "
            "{service_fee_cap} in the mission currency), or {late_fee}% if you cancel "
            "less than {late_hours} h before the mission; the two are not added "
            "together. AubePilot keeps nothing on a cancellation, and the rest is "
            "always refunded. If the pilot withdraws, you are refunded 100% and the "
            "mission goes back online."}),
    ("verified", "clients", True,
     {"fr": "Qu'est-ce qu'un profil « vérifié » ?",
      "en": "What is a “verified” profile?"},
     {"fr": "Le pilote a téléversé le justificatif de son brevet (DGAC, EASA, "
            "Transport Canada, FAA, ASECNA…) et notre équipe l'a contrôlé "
            "manuellement. Le badge apparaît sur le brevet et sur le profil ; si le "
            "pilote change ensuite de nom, ses brevets repassent en vérification. "
            "L'assurance responsabilité civile "
            "professionnelle suit le même chemin : le badge « RC pro » ne s'affiche "
            "qu'après contrôle de l'attestation, et tombe à son échéance. Vous pouvez "
            "filtrer la recherche sur l'un comme sur l'autre.",
      "en": "The pilot uploaded proof of their licence (DGAC, EASA, Transport "
            "Canada, FAA, ASECNA…) and our team checked it manually. The badge "
            "appears on the licence and on the profile; if the pilot later changes "
            "their name, their licences go back to review. Professional liability "
            "insurance follows the same path: the "
            "\u201cInsured\u201d badge only appears once the certificate has been "
            "checked, and drops at its expiry date. You can filter the search on "
            "either one."}),
    ("urgent", "clients", False,
     {"fr": "Puis-je publier une mission urgente ?",
      "en": "Can I post an urgent mission?"},
     {"fr": "Oui. Cochez « urgent » à la publication : la mission est mise en "
            "avant et les pilotes disponibles dans le rayon reçoivent une alerte "
            "par courriel. Vous pouvez aussi cibler directement un pilote depuis "
            "son profil ou réserver l'un de ses forfaits à prix fixe.",
      "en": "Yes. Tick “urgent” when posting: the mission is highlighted and "
            "available pilots within range receive an email alert. You can also "
            "target a pilot directly from their profile or book one of their "
            "fixed-price packages."}),
    ("appear", "pilots", True,
     {"fr": "Je suis pilote. Comment apparaître sur la carte ?",
      "en": "I'm a pilot. How do I appear on the map?"},
     {"fr": "Créez votre compte (deux minutes), renseignez votre base "
            "d'opération, votre rayon, vos spécialités et vos tarifs, puis ajoutez "
            "vos brevets et vos drones. Vous apparaissez aussitôt sur la carte et "
            "dans les recherches, du plus proche au plus éloigné ; votre position "
            "est arrondie à une centaine de mètres, jamais votre adresse exacte. Un "
            "brevet vérifié vous vaut le badge et vous garde dans les résultats des "
            "clients qui filtrent sur les profils vérifiés.",
      "en": "Create your account (two minutes), fill in your home base, range, "
            "specialties and rates, then add your licences and drones. You appear "
            "right away on the map and in searches, nearest first; your position "
            "is rounded to about a hundred metres, never your exact address. A "
            "verified licence earns you the badge and keeps you in the results of "
            "clients who filter on verified profiles."}),
    ("licences", "pilots", False,
     {"fr": "Quelles certifications sont acceptées ?",
      "en": "Which certifications are accepted?"},
     {"fr": "Toutes les autorités : DGAC et EASA (A1/A3, A2, STS), Transport "
            "Canada (opérations de base, avancées, BVLOS), FAA Part 107, CAA UK, "
            "OFAC, ASECNA, DGAC Maroc, ANAC Tunisie, CASA, JCAB, CAAC et plus de "
            "vingt autres. Vous joignez le justificatif PDF ; il n'est visible que "
            "des clients qui ouvrent une demande de mission avec vous.",
      "en": "All authorities: DGAC and EASA (A1/A3, A2, STS), Transport Canada "
            "(basic, advanced, BVLOS), FAA Part 107, CAA UK, FOCA, ASECNA, DGAC "
            "Morocco, ANAC Tunisia, CASA, JCAB, CAAC and twenty more. You attach "
            "the PDF proof; only clients who open a mission request with you can "
            "see it."}),
    ("paid", "pilots", False,
     {"fr": "Comment suis-je payé ?",
      "en": "How do I get paid?"},
     {"fr": "Vous activez vos paiements en quelques minutes (Stripe Connect, "
            "vérification d'identité incluse). Dès que le client valide la "
            "livraison, {pilot_share} % du prix part automatiquement vers votre "
            "compte bancaire. Dans les pays que Stripe ne couvre pas encore, le "
            "paiement en ligne d'une mission n'est pas encore possible.",
      "en": "You activate payouts in a few minutes (Stripe Connect, identity "
            "check included). As soon as the client validates delivery, "
            "{pilot_share}% of the price is automatically transferred to your bank "
            "account. In countries Stripe does not cover yet, online payment for a "
            "mission is not available yet."}),
    ("packages", "pilots", False,
     {"fr": "Puis-je proposer des forfaits à prix fixe ?",
      "en": "Can I offer fixed-price packages?"},
     {"fr": "Oui. Depuis votre espace, créez des forfaits (ex. « Immobilier — "
            "20 photos + vidéo 60 s ») avec prix, durée et livrables. Les clients "
            "les réservent directement depuis votre profil, sans passer par un "
            "appel d'offres.",
      "en": "Yes. From your dashboard, create packages (e.g. “Real estate — 20 "
            "photos + 60 s video”) with price, duration and deliverables. Clients "
            "book them straight from your profile, with no bidding round."}),
    ("deliver", "pilots", False,
     {"fr": "Comment livrer mes fichiers au client ?",
      "en": "How do I deliver files to the client?"},
     {"fr": "Directement sur la réservation : photos, vidéos 4K, RAW, "
            "orthophotos, nuages de points (LAS/LAZ), PDF… jusqu'à 1 Go par "
            "fichier. Le client télécharge, valide, et vos fonds sont libérés. Le "
            "devis accepté est aussi exportable en PDF à votre marque.",
      "en": "Straight from the booking: photos, 4K video, RAW, orthophotos, point "
            "clouds (LAS/LAZ), PDFs… up to 1 GB per file. The client downloads, "
            "validates, and your funds are released. The accepted quote can also "
            "be exported as a branded PDF."}),
    ("where", "platform", False,
     {"fr": "Dans quels pays AubePilot fonctionne-t-elle ?",
      "en": "Which countries does AubePilot cover?"},
     {"fr": "Partout. La recherche par code postal ou adresse fonctionne dans le "
            "monde entier, les brevets de toutes les autorités sont acceptés et "
            "les paiements sous séquestre sont disponibles dans plus de 45 pays "
            "(Canada, France, États-Unis, Royaume-Uni, Europe, Inde, Brésil…).",
      "en": "Everywhere. Postal code and address search works worldwide, licences "
            "from every authority are accepted and escrow payments are available "
            "in more than 45 countries (Canada, France, USA, UK, Europe, India, Brazil…)."}),
    ("bilingual", "platform", False,
     {"fr": "AubePilot est-elle bilingue ? Existe-t-il une application ?",
      "en": "Is AubePilot bilingual? Is there an app?"},
     {"fr": "Oui : tout le site et les courriels existent en français et en "
            "anglais, avec un thème jour et un thème nuit. AubePilot s'installe "
            "aussi comme application (Android et écran d'accueil iPhone) et "
            "fonctionne hors connexion pour vos pages récentes.",
      "en": "Yes: the whole site and all emails exist in French and English, with "
            "a day and a night theme. AubePilot also installs as an app (Android "
            "and iPhone home screen) and works offline for your recent pages."}),
    ("privacy", "platform", False,
     {"fr": "Que faites-vous de mes données ?",
      "en": "What do you do with my data?"},
     {"fr": "Le minimum : aucun traceur publicitaire, aucun outil d'analyse "
            "tiers. Les positions des pilotes sont arrondies sur la carte (une "
            "centaine de mètres, jamais l'adresse exacte), "
            "les coordonnées directes ne sont échangées qu'après le paiement "
            "d'une mission, et les justificatifs de brevet restent "
            "privés. Conformité Loi 25 (Québec) et RGPD.",
      "en": "The minimum: no ad trackers, no third-party analytics. Pilot positions "
            "are rounded on the map (about a hundred metres, never the exact "
            "address), direct contact details are only exchanged "
            "after a mission is paid, and licence proofs stay private. "
            "Compliant with Quebec's Law 25 and the GDPR."}),
]


def faq(lang: str = "fr", featured_only: bool = False) -> list:
    """Liste de dicts {id, category, question, answer} dans la langue voulue."""
    lang = "en" if lang == "en" else "fr"
    out = []
    for fid, cat, featured, q, a in _FAQ:
        if featured_only and not featured:
            continue
        out.append({
            "id": fid, "category": cat, "featured": featured,
            "question": q[lang],
            "answer": a[lang].format(**_FMT),
        })
    return out


def faq_categories(lang: str = "fr") -> list:
    lang = "en" if lang == "en" else "fr"
    return [(code, labels[lang]) for code, labels in FAQ_CATEGORIES]


# ---------------------------------------------------------------------------
# Nouveautés : ce qui a changé POUR LES PILOTES ET LES CLIENTS, du plus récent
# au plus ancien. Une entrée = une fonction qu'on peut aller voir sur le site.
# Jamais de cuisine interne (serveur, clés, données, sécurité, outils
# d'administration) : c'est une page pour les utilisateurs, pas un journal
# technique. Trois langues, comme la FAQ ; ailleurs la page reste en français.
# ---------------------------------------------------------------------------

UPDATES_LANGS = ("fr", "en", "es")

_UPDATES = [
    ("2026-12", {"fr": "Décembre 2026", "en": "December 2026", "es": "Diciembre de 2026"}, [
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


# ---------------------------------------------------------------------------
# Page « Part 107 » (/part-107) : les États-Unis ont leur vocabulaire (ZIP
# code, Remote Pilot Certificate, FAA Airmen registry) ; on le parle. Trois
# langues, comme les nouveautés ; ailleurs la page reste en français.
# ---------------------------------------------------------------------------

PART107_LANGS = ("fr", "en", "es")

_PART107 = {
    "en": {
        "eyebrow": "United States · FAA Part 107",
        "h1": "Part 107 drone pilots, visible to the whole world.",
        "lead": "AubePilot lists FAA-certified remote pilots next to pilots from every other country, in one "
                "directory and on one map. Clients search by ZIP code and compare quotes; pilots get found, "
                "contacted and reviewed in one place.",
        "cta_pilot": "List my Part 107 certificate",
        "cta_find": "Find a Part 107 pilot",
        "blocks": [
            ("A Part 107 badge that means something",
             "Upload your Remote Pilot Certificate; our team checks it against the FAA Airmen registry before "
             "the badge appears on your page. Clients can filter to verified pilots only."),
            ("ZIP code search, coast to coast",
             "90210, 10001, 73301: a ZIP code, an address or a city, and pilots appear from nearest to "
             "farthest, on the map and in the list."),
            ("One platform, worldwide",
             "Quotes, missions, messaging, reviews and portfolio, in 44 languages. A pilot in Texas and a "
             "client in Québec work the same way."),
        ],
        "pilots_h": "Pilots listed in the United States",
        "empty": "No U.S. pilot is listed yet. Be the first in your state: your page goes live as soon as you "
                 "sign up, and the Part 107 badge appears once your certificate is checked.",
        "note": "Commercial drone operations in the United States require an FAA Remote Pilot Certificate "
                "(14 CFR Part 107). AubePilot shows the badge only after checking the certificate; recreational "
                "flyers are welcome too, listed as such.",
    },
    "fr": {
        "eyebrow": "États-Unis · FAA Part 107",
        "h1": "Les pilotes Part 107, visibles du monde entier.",
        "lead": "AubePilot présente les pilotes certifiés par la FAA à côté des pilotes de tous les autres pays, "
                "dans un seul annuaire et sur une seule carte. Les clients cherchent par code ZIP et comparent les "
                "devis ; les pilotes sont trouvés, contactés et notés au même endroit.",
        "cta_pilot": "Inscrire mon brevet Part 107",
        "cta_find": "Trouver un pilote Part 107",
        "blocks": [
            ("Un badge Part 107 qui veut dire quelque chose",
             "Téléversez votre Remote Pilot Certificate ; notre équipe le contrôle dans le registre FAA Airmen "
             "avant que le badge apparaisse sur votre fiche. Les clients peuvent ne voir que les pilotes vérifiés."),
            ("Recherche par code ZIP, d'une côte à l'autre",
             "90210, 10001, 73301 : un code ZIP, une adresse ou une ville, et les pilotes s'affichent du plus "
             "proche au plus loin, sur la carte et dans la liste."),
            ("Une seule plateforme, mondiale",
             "Devis, missions, messagerie, avis et portfolio, en 44 langues. Un pilote au Texas et un client au "
             "Québec travaillent de la même façon."),
        ],
        "pilots_h": "Pilotes inscrits aux États-Unis",
        "empty": "Aucun pilote américain inscrit pour le moment. Soyez le premier de votre État : votre fiche est "
                 "en ligne dès l'inscription, et le badge Part 107 apparaît une fois votre brevet contrôlé.",
        "note": "Aux États-Unis, l'usage commercial d'un drone exige un Remote Pilot Certificate de la FAA "
                "(14 CFR Part 107). AubePilot n'affiche le badge qu'après contrôle du certificat ; les pilotes "
                "récréatifs sont les bienvenus aussi, présentés comme tels.",
    },
    "es": {
        "eyebrow": "Estados Unidos · FAA Part 107",
        "h1": "Pilotos Part 107, visibles en todo el mundo.",
        "lead": "AubePilot presenta a los pilotos certificados por la FAA junto a los pilotos de todos los demás "
                "países, en un solo directorio y en un solo mapa. Los clientes buscan por código ZIP y comparan "
                "presupuestos; los pilotos son encontrados, contactados y valorados en el mismo lugar.",
        "cta_pilot": "Inscribir mi licencia Part 107",
        "cta_find": "Encontrar un piloto Part 107",
        "blocks": [
            ("Una insignia Part 107 que significa algo",
             "Suba su Remote Pilot Certificate; nuestro equipo lo comprueba en el registro FAA Airmen antes de "
             "que la insignia aparezca en su ficha. Los clientes pueden ver solo pilotos verificados."),
            ("Búsqueda por código ZIP, de costa a costa",
             "90210, 10001, 73301: un código ZIP, una dirección o una ciudad, y los pilotos aparecen del más "
             "cercano al más lejano, en el mapa y en la lista."),
            ("Una sola plataforma, mundial",
             "Presupuestos, misiones, mensajería, reseñas y portafolio, en 44 idiomas. Un piloto en Texas y un "
             "cliente en Quebec trabajan de la misma manera."),
        ],
        "pilots_h": "Pilotos inscritos en Estados Unidos",
        "empty": "Todavía no hay ningún piloto estadounidense inscrito. Sea el primero de su estado: su ficha "
                 "está en línea desde la inscripción, y la insignia Part 107 aparece una vez comprobada su licencia.",
        "note": "En Estados Unidos, el uso comercial de un dron exige un Remote Pilot Certificate de la FAA "
                "(14 CFR Part 107). AubePilot muestra la insignia solo tras comprobar el certificado; los pilotos "
                "recreativos también son bienvenidos, presentados como tales.",
    },
}

# Nom du pays tel qu'il est stocke en base (liste francaise de config.COUNTRIES).
PART107_COUNTRY = "États-Unis"


def part107(lang: str = "fr") -> dict:
    return _PART107[lang if lang in PART107_LANGS else "fr"]
