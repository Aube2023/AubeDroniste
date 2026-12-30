# Architecture AubePilot

Document destiné aux développeurs qui reprennent ou étendent le projet.
Pour le déploiement opérationnel, voir [`deploy/README.md`](deploy/README.md).

---

## Arborescence

```
AubePilot/
├── app.py                 Point d'entree Flask : routes, hooks, errors
├── config.py              Constantes + chemins (DATA_DIR, etc.) — env vars
├── db.py                  Connexion SQLite par requete + haversine_km
├── auth.py                PAM (Linux) + fallback dev + sessions itsdangerous
├── i18n.py                Traductions 9 langues, resolve_lang via cookie
├── mailer.py              SMTP + fallback dump local (data/mail/*.eml)
├── services.py            Logique metier (pilotes, missions, encheres, bookings…)
├── beacon/                AubeBeacon : balises, telemetrie, vols, temps reel (voir section)
├── schema.sql             14 tables SQLite, foreign keys, index, WAL
├── wsgi.py                Entry point gunicorn
├── pyrightconfig.json
├── requirements.txt
├── run.sh                 dev local (venv + seed + flask debug)
├── README.md              Vue produit + comment lancer
├── ARCHITECTURE.md        ← vous etes ici
│
├── data/                  GITIGNORE — etat runtime
│   ├── aubepilot.db    SQLite (cree au boot si absent)
│   ├── uploads/           justificatifs brevets + photos drones
│   └── mail/              dump des emails en mode dev (.eml)
│
├── scripts/
│   ├── seed.py            Comptes + missions de demo (mdp `demo`)
│   └── send_test_email.py Envoi de test : welcome / new_bid / etc.
│
├── tests/
│   ├── conftest.py        Isole DATA_DIR dans /tmp pour les tests
│   └── test_smoke.py      Status codes, lang switch, API, mailer dump
│
├── deploy/
│   ├── README.md          Procedure prod complete
│   ├── nginx.conf.example reverse proxy + SSL
│   ├── aubepilot.service systemd unit
│   └── pam.example        notes sur l'auth PAM partagee
│
├── templates/
│   ├── base.html          layout + header/footer ecosysteme
│   ├── index.html         landing
│   ├── pilots_search.html / pilot_detail.html / pilot_edit.html / pilot_become.html
│   ├── missions_search.html / mission_detail.html / mission_create.html
│   ├── booking_detail.html
│   ├── dashboard.html / login.html / register.html / error.html
│   └── emails/
│       ├── _layout.html         layout commun (table-based, inline CSS)
│       ├── welcome.{html,txt}
│       ├── new_bid.{html,txt}
│       ├── bid_accepted.{html,txt}
│       └── new_message.{html,txt}
│
└── static/
    ├── css/style.css      ~1500 lignes, themes clair + sombre via CSS vars
    ├── js/app.js          geoloc + theme toggle + zone storage
    └── img/logo.svg
```

---

## Flux principaux

### Inscription
1. `POST /inscription` → `app.register`
2. `auth.create_user` → INSERT users + INSERT pilot_profiles si role pilot
3. `mailer.send_welcome` (async) → email bilingue FR + EN
4. session creee → cookie `aubepilot_sid`
5. redirect `/espace`

### Cycle d'une mission
1. Client publie : `POST /missions/nouvelle` → `services.create_mission`
2. Pilote enchérit : `POST /missions/<id>/enchere` → `services.place_bid`
   - Si nouvelle enchere (pas un update) → `mailer.send_new_bid` au client
3. Client accepte : `POST /missions/<id>/accepter/<bid_id>` → `services.accept_bid`
   - Crée `bookings` row, calcule `platform_fee` (commission dégressive, taux figé dans `platform_fee_pct`)
   - Reject les autres encheres
   - Mission passe en `assigned`
   - `mailer.send_bid_accepted` au pilote
4. Messagerie : `POST /missions/<id>/messages` → `services.send_message`
   - Si pas de message non-lu recent (5 min) → `mailer.send_new_message` au destinataire
   - Premier contact (2026-09-27, comme Fiverr) : « Envoyer un message » sur la fiche
     pilote ouvre un fil (client, pilote) SANS mission, table `direct_messages`
     (`/messages/contact/<client>/<pilote>`, `services.contact_*`). Le pilote y a un
     bouton « Proposer un devis » (`/…/devis`, `services.propose_quote_from_contact`) :
     demande privee creee au nom du client (`missions.from_contact=1`, reservee au
     pilote) + devis (`place_bid`), puis les messages basculent dans `messages` sous
     la mission. Le sondage JSON du fil direct renvoie alors `redirect`.
5. Booking → `completed` (côté client ou pilote)
6. Avis bidirectionnel via `/reservations/<id>/avis`

---

## i18n

- Module `i18n.py` — table de traductions à plat (`_T = {key: {fr, en, es, ru, hi, uk, tr, ur, bn}}`)
- `g.lang` est résolu au `before_request` (cookie `aube_lang` → `Accept-Language` → `fr`)
- Templates utilisent `{{ t('key') }}` (injecté via `context_processor`)
- Sélecteur dans `base.html` → `GET /lang/<code>` pose le cookie
- `i18n.RTL` liste les écritures droite-à-gauche (ourdou) ; `lang_dir()` alimente `<html dir>`, le CSS suit avec les propriétés logiques (`border-inline-start`, `inset-inline-end`…)
- **Une URL par langue** (référencement) : le français reste à la racine (`/pilotes/5`), les autres langues sont préfixées (`/en/pilotes/5`). `app.LANG_ENDPOINTS` liste les pages publiques concernées ; `_register_lang_routes()` double chaque règle avec `/<lang>`, `_push_lang` (url_defaults) fait produire le préfixe par `url_for`, `_pull_lang` (url_value_preprocessor) le retire des arguments de vue. Priorité : préfixe d'URL > cookie > préférence du compte > `Accept-Language`. Une URL nue visitée avec une langue **choisie** (cookie ou compte) redirige en 302 vers sa version préfixée ; jamais sur la seule foi d'`Accept-Language` (un robot doit trouver la page, pas une redirection). `base.html` émet canonical + `hreflang` pour toutes les langues + `x-default` (fr) + `og:locale`.
- Titres et descriptions : `seo._S` (même forme que `_T`), accès par `seo._s(lang, clé, city=, country=)` qui fournit `{place}` et, pour le français, `{in_place}` avec la bonne préposition (`i18n.fr_in_country` : « au Maroc », « en France », « aux Pays-Bas »). Noms de pays traduits : `geodata/country_names.json` + `i18n.country_name()`.
- Pages d'atterrissage de l'annuaire : `/pilotes/pays/<pays>[/<ville>]` et `/pilotes/specialite/<code>` (`services.landing_*`, `templates/pilots_landing.html`, bloc `_directory_hub.html`). Indexables seulement avec au moins un pilote (sinon `noindex`), listées au sitemap dans ce cas.
- Sitemap : `seo.render_sitemap()` sort chaque chemin dans chaque langue avec ses alternates `xhtml:link` (format hreflang des sitemaps).
- IndexNow : clé dérivée du secret (`seo.INDEXNOW_KEY`, servie sur `/<clé>.txt`), `seo.indexnow_ping()` en arrière-plan à l'inscription d'un pilote, à la sauvegarde du profil et à la publication d'une mission ; actif seulement si `SITE_URL` est en HTTPS.
- Emails : **bilingues empilés** (FR puis EN dans le même message) — pas de logique de préférence par destinataire à gérer

Pour ajouter une nouvelle clé : éditer `i18n.py` `_T = {...}`, avec une entrée par langue de `SUPPORTED`
(une langue manquante retombe sur le français).
Pas de fallback de fichier YAML — tout est en Python pour la simplicité.

---

## Auth

- Production Linux : `pam.authenticate(username, password, "login")` via `python-pam`
- Dev macOS : fallback SHA-256 + sel dans `.dev_passwords` (chmod 600, gitignore)
- **Ne jamais reset un mot de passe PAM** — partage avec tous les services Aube
- Sessions stockées en DB (table `sessions`) + cookie httpOnly signé itsdangerous
- 30 jours d'expiration, hôte renvoie `last_seen_at`

---

## Mailer

- `mailer.send(to, subject, template, context)` — rend `{template}.html` + `.txt`
- Si `SMTP_HOST` vide → dump dans `data/mail/<ts>-<recipient>.eml`
- Sinon → SMTP avec STARTTLS optionnel
- **Ne lève jamais d'exception** : on log, on retourne False, le flux métier continue
- Envoi asynchrone par défaut (thread daemon) pour ne pas bloquer la requête HTTP
- Templates emails bilingues FR + EN dans le même message

Helpers :
- `send_welcome(user)`
- `send_new_bid(client, mission, bid, pilot)`
- `send_bid_accepted(pilot, mission, booking, client)`
- `send_new_message(recipient, sender, mission, body)`

Tester : `python scripts/send_test_email.py welcome demo@aubemail.com`

---

## Base de données

**SQLite WAL** par défaut. Migration vers PostgreSQL :
1. Remplacer `INTEGER PRIMARY KEY AUTOINCREMENT` par `SERIAL PRIMARY KEY` dans `schema.sql`
2. Adapter `db.py:_connect` pour `psycopg2.connect`
3. Ajuster les `ON CONFLICT` (Postgres a la même syntaxe, OK)
4. Lancer une migration via `scripts/migrate_to_postgres.py` (à écrire)

Commission plateforme dégressive : `config.py:PLATFORM_FEE_TIERS` (20/15/10 % selon les missions terminées entre les mêmes parties, `services.platform_fee_pct_for`). Calculée à `accept_bid`, stockée dans `bookings.platform_fee` + `platform_fee_pct` (`services.booking_fee_pct` déduit le taux des anciens bookings).

---

## CSS / Thèmes

`static/css/style.css` utilise des **CSS variables** dans `:root` (clair par défaut)
et `[data-theme="dark"]` pour basculer.

- FOUC prévenu par un script inline dans `<head>` qui lit `localStorage['aube-theme']`
- Toggle dans la topbar via `app.js:toggleTheme()`
- Couleurs métier : amber `#b87519` (signal pro), teal `#1e6f5e` (success), red `#b1382c` (urgent/error)

Composants éditoriaux clés :
- `.flightbook-hero` — fiche pilote
- `.cockpit-banner` — dashboard
- `.notam-strip` — métriques landing
- `.mission-brief` / `.country-tile` / `.fleet-card` / `.patch`

---

## Paiements (Stripe Connect Express)

`payments.py` est une couche fine au-dessus du SDK Stripe officiel. Elle
fonctionne en deux modes :

- **FAKE** (par défaut, sans clé) : tous les appels Stripe sont simulés.
  L'onboarding redirige vers `/stripe/fake-onboarding/<id>`, le paiement
  vers `/stripe/fake-checkout/<booking>`. Permet de tester le flow de
  bout en bout sans configurer Stripe.
- **TEST / LIVE** (avec `STRIPE_SECRET_KEY`) : appels réels au SDK Stripe.

### Modèle métier : escrow

```
1. Client accepte une enchère     → bookings.status = pending_payment
2. Client paie (Stripe Checkout)  → bookings.status = funded
   (webhook checkout.session.completed)
3. Pilote livre, client valide    → Stripe.Transfer(prix − commission) vers pilote
   (POST /reservations/<id>/valider) → bookings.status = completed
4. Auto-release J+7               → idem si client absent
   (cron scripts/release_stale_bookings.py)
```

### Commission

`config.py:PLATFORM_FEE_TIERS = [(0, 20.0), (3, 15.0), (9, 10.0)]` : le taux
dépend du nombre de missions déjà `completed` entre le client et le pilote
(`services.completed_missions_between`). `PLATFORM_FEE_PCT` = taux de base
(affichage). Le taux est figé sur le booking (`platform_fee_pct`) ; le
`Transfer` au pilote utilise `agreed_price - platform_fee`.

### Annulation (anti-contournement)

Le trou « payer → contact révélé → annuler → traiter en direct » est fermé :
`services.compute_cancellation_fee` retient, si le client a payé et hors
fenêtre de grâce (`CANCELLATION_GRACE_HOURS`), des frais de service
(`CANCELLATION_SERVICE_FEE_PCT`, plafond `CANCELLATION_SERVICE_FEE_CAP`), plus
le dédommagement pilote si préavis < `LATE_CANCELLATION_HOURS`. Le
dédommagement est viré immédiatement (`release_to_pilot(kind="cancel-compensation")`,
clé d'idempotence distincte). `cancel_booking_by_pilot` : remboursement
intégral, devis `withdrawn`, mission `open`, courriel `booking_cancelled_by_pilot`.

### Onboarding pilote

Compte Express avec la capacite `transfers` seule (la plateforme encaisse
via Checkout, puis `Transfer` au pilote) ; pas de `business_type` force
(ecole/societe choisissent « entreprise » a l'onboarding). Pilote hors du
pays de la plateforme (`STRIPE_PLATFORM_COUNTRY`, CA) : accord de service
`recipient` (cross-border payouts — a activer dans Dashboard → Connect).
Webhook LIVE : `checkout.session.completed`, `charge.refunded`,
`account.updated`.


- `GET /espace/pilote/stripe` → crée un compte Connect Express et
  redirige vers l'URL d'onboarding Stripe (KYC)
- `GET /stripe/return` → après onboarding, vérifie le statut Stripe et
  met à jour `pilot_profiles.stripe_charges_enabled / payouts_enabled`
- Webhook `account.updated` → idem en push depuis Stripe

### Anti-bypass

Avant `bookings.status = funded` :
- Email pilote non visible côté public
- Messages filtrés via `services.message_passes_filter()` (regex sur
  email, téléphone, WhatsApp/Telegram/IG, etc., défini dans
  `config.MESSAGE_BANNED_PATTERNS`)

### Dispute & refund

- `POST /reservations/<id>/dispute` → bookings.status = disputed,
  notification admin (TODO email)
- `GET /admin/disputes` (admin only) → liste des litiges
- `POST /admin/reservations/<id>/refund` → Stripe Refund total ou partiel

### Webhooks

`POST /stripe/webhook` traite :
- `checkout.session.completed` → marque booking funded
- `account.updated` → MAJ statut pilote
- `charge.refunded` → marque booking refunded

En prod : configurer dans le Stripe dashboard, copier le webhook secret
dans `STRIPE_WEBHOOK_SECRET`.

---

## Découverte : géocodage, filtres confiance, FAQ, contact

- `geocode.lookup(q, country, lang)` : cache `geocode_cache` (créée par
  `db.run_migrations()`), puis Nominatim (`_fetch`, throttle 1 req/s, timeout
  5 s, jamais d'exception). Les échecs sont aussi mis en cache (`found=0`).
  En test, `geocode._fetch` est monkeypatché : **aucun appel réseau**.
- `app._resolve_near()` lit `near` / `lat` / `lng` / `radius_km` / `near_only`
  et alimente `services.search_pilots` / `search_missions` (tri par distance,
  exclusion seulement si `near_only`). `_map_center()` passe le centre à
  `_map.html` (marqueur violet + cercle GeoJSON du rayon).
- `search_pilots` agrège les brevets en une requête (`certs_total`,
  `certs_verified`, `verified_authorities`) pour les filtres `only_verified`,
  `only_insured`, `authority` et les puces des cartes.
- `content.faq(lang, featured_only)` : source unique de la FAQ (page, accueil,
  `seo.home()`/`seo.faq_page()` → JSON-LD `FAQPage`).
- `/contact` : GET `contact_form`, POST `contact_submit` (rate limit 3/min,
  12/h, pot de miel `website`, validation) → `mailer.send_contact_message`
  (Reply-To = expéditeur) + `mailer.send_contact_ack` + `audit_log`.

## Confiance affichée : brevets et assurance

Deux promesses faites au client, deux circuits identiques : le badge ne suit
jamais une déclaration, seulement une pièce contrôlée.

| | Brevets | Assurance RC pro |
|---|---|---|
| Table | `pilot_certifications` (une ligne par brevet) | colonnes `insurance_*` de `pilot_profiles` |
| Dépôt | `/espace/pilote/certification` | `/espace/pilote/assurance` |
| Revue | `/admin/certifications` | `/admin/assurances` |
| Verdict | `review_status` + `is_verified` | `insurance_status` |
| Badge public | `users.is_verified` (recalculé par `refresh_user_verified`) | `services.INSURED_VERIFIED_SQL` |
| Échéance | `expires_at` fait tomber le badge | `insurance_expires_at` idem |

- `insurance` (la case cochée) reste une **déclaration** du pilote : elle
  n'allume aucun badge et ne fait pas passer le filtre `only_insured`, qui
  exige `insurance_status = 'verified'` et une couverture non échue.
- Tout nouveau dépôt remet le verdict à `pending` : un contrôle ne vaut que
  pour la pièce contrôlée (`services.submit_insurance`).
- L'attestation est cloisonnée comme un brevet : admin, le pilote lui-même,
  ou un client ayant une relation financée (`/pilotes/<id>/assurance/document`).
- La fiche publique dit l'état plutôt que de se taire : « Assurance vérifiée »
  ou « Assurance déclarée, non vérifiée ».

## Aider le pilote à être trouvé

- **Livrables** (`pilot_deliverables`, `config.DELIVERABLES`) : ce que le
  CLIENT reçoit (panorama 360°, orthophoto, rapport d'inspection…), par
  opposition aux capacités du matériel qui vivent sur `pilot_drones`
  (« caméra 8K », « LiDAR »). Un client cherche un résultat, pas un capteur.
  Libellés traduits sous `deliverable.<code>`, filtrables via
  `search_pilots(deliverable=…)`. Attention : `list_pilot_deliverables` est le
  pilote, `list_deliverables` les fichiers remis sur une réservation.
- **Présence professionnelle** (`pilot_links`) : site, avis Google, LinkedIn,
  Instagram… Les adresses suivent la même règle que `portfolio_url` : visibles
  pour une organisation, sinon après une mission payée. Avant paiement on
  affiche les **libellés** sans les adresses, pour que le signal de confiance
  passe sans ouvrir la porte au contournement. `services._clean_url` refuse
  tout schéma autre que http(s).

- `services.pilot_visibility(user_id)` : ce qui manque concrètement, pondéré,
  avec `blocking` pour les points qui retirent le pilote d'un canal entier
  (coordonnées → recherche par code postal et pages ville ; spécialité → pages
  d'atterrissage ; disponibilité → annuaire et alertes ; Stripe → il ne peut
  pas être payé). Affiché en haut de `/espace/pilote` via `_visibility.html`,
  chaque ligne disant ce que le point débloque plutôt qu'un score décoratif.
- Partage (`_share.html`, attend `share_url` + `share_text`) : LinkedIn,
  Facebook, X, WhatsApp, Telegram, courriel, copie du lien, et le menu natif
  du téléphone quand `navigator.share` existe. **Ce sont des liens, pas des
  widgets** : aucun SDK tiers n'est chargé, donc aucun mouchard n'entre sur le
  site et rien ne part vers ces plateformes avant un clic. Le corollaire
  assumé : pas de compteur de partages, il faudrait leur SDK.
- L'URL partagée est la canonique de la langue courante (`seo_alternates`),
  encodée par le filtre `urlquote` (le `urlencode` de Jinja laisse les « / »).
  Les métadonnées Open Graph de `base.html` fournissent titre, description et
  image de l'aperçu.

## Règlement en direct (Connect fermé)

Tant que `STRIPE_CONNECT_ENABLED` vaut 0, une réservation acceptée resterait
bloquée en `pending_payment` pour toujours : pas de séquestre possible, donc
pas de mission terminée, pas d'avis, pas de relation révélée. La sortie de
secours est `POST /reservations/<id>/regle-en-direct`, réservée au **client**
et fermée (404) dès que Connect s'ouvre, sinon elle deviendrait une porte
permanente pour éviter la commission.

`services.mark_booking_settled_offline` passe la réservation en `funded` avec
`settled_offline=1`, `platform_fee=0` et **aucun** `stripe_payment_intent_id`.
Les conséquences se déduisent de là :

- `confirm_completion` détecte `settled_offline` et termine la mission **sans
  transfert Stripe** (sinon l'absence de compte Connect la bloquerait, et le
  cron d'auto-libération tournerait dans le vide) ;
- les chemins d'annulation testent `stripe_payment_intent_id` : vide, ils
  n'engagent aucun mouvement d'argent, sans modification ;
- `has_funded_relation` accepte `funded`, donc l'identité du pilote est
  révélée, ce qu'il faut bien pour que le client puisse le payer ;
- `reviewable_booking_for` exige `completed`, l'avis reste donc possible.

Ce que ça coûte est écrit à l'écran, des deux côtés : pas de séquestre, pas de
remboursement par la plateforme, aucune commission perçue.

## Météo sur la carte

`meteo.py` relaie deux sources ouvertes, sans clé, les mêmes que le service
AubeMeteo de la suite : Open-Meteo pour les conditions en un point, RainViewer
pour l'index du radar. `/api/meteo?lat&lng` renvoie température, vent,
rafales, précipitations, visibilité, famille de condition (codes WMO) et un
**verdict de vol** (`favorable` / `caution` / `nogo`, avec ses raisons) ;
`/api/meteo/radar` donne l'hôte des tuiles et les dernières images.

- Le navigateur ne demande les conditions qu'à notre serveur ; coordonnées
  arrondies au centième de degré et cache de 10 min, donc une zone n'est
  interrogée qu'une fois quel que soit le trafic. Les tuiles radar, elles,
  sont chargées par MapLibre directement (d'où `tilecache.rainviewer.com`
  dans `connect-src`), comme le fond OpenFreeMap.
- Seuils du verdict dans `meteo.py` (vent 25/40 km/h, rafales 40/55, pluie,
  neige, orage, visibilité < 3 km, froid ≤ -10 °C) : ceux des drones grand
  public et pro légers. C'est une aide, pas une autorisation, et l'écran le
  dit.
- Côté carte (`_map.html`) : bouton « Météo » à côté de « Satellite », rien
  n'est chargé avant le clic ; panneau au centre de la carte, rafraîchi au
  `moveend` ; conditions ajoutées dans la fenêtre d'un marqueur à l'ouverture.
- Tests sans réseau : `meteo._get_json` se remplace, comme `geocode._fetch`.

## Trafic aérien ADS-B sur la carte

`adsb.py` relaie adsb.lol (réseau communautaire de récepteurs, données CC0,
usage commercial permis) : `/api/adsb?lat&lng&radius_nm` renvoie les
aéronefs autour du point, normalisés (altitude en m **et** en pieds, vitesse
en km/h et nœuds, cap, taux de montée, catégorie d'émetteur traduite,
urgences 7500/7600/7700), triés du plus bas au plus haut. Cache de 10 s par
zone (dixième de degré) et rayon ; rayon borné à 10–150 nm ; 400 aéronefs
maximum. Le navigateur ne parle qu'à notre serveur.

Côté carte : bouton « Aéronefs », rien avant le clic ; symboles orientés par
le cap, orange sous 1 500 m (la tranche qui concerne un drone), bleu
au-dessus, rouge en urgence ; libellé indicatif à partir du zoom 7 ; sondage
toutes les 15 s tant que le calque est actif et l'onglet visible, plus une
relance 400 ms après un déplacement. Le panneau rappelle que ce sont des
récepteurs bénévoles, que l'altitude est barométrique et que ce n'est pas un
radar de contrôle aérien.

## Collectes « Soutenez ce pilote »

Un pilote **vérifié** (brevet contrôlé) **et payable** (compte Connect avec
versements actifs) peut ouvrir une collecte : titre, **matériel financé**,
**pourquoi** (80 caractères minimum), objectif entre `CAMPAIGN_GOAL_MIN` et
`CAMPAIGN_GOAL_MAX`. Une seule collecte active par pilote. Tant que
`STRIPE_CONNECT_ENABLED` vaut 0, personne ne peut en ouvrir : les fonds ne
pourraient pas être versés.

Financement **souple** : chaque contribution payée est versée au pilote dès
confirmation (`transfer_contribution`, transfert Stripe idempotent
`contribution-<id>`), moins `CAMPAIGN_FEE_PCT` (1 % par défaut). Pas de
tout-ou-rien, donc pas de remboursement si l'objectif n'est pas atteint ; le
soutien le lit avant de payer, ainsi que « ce n'est ni un achat ni un don
déductible ». Un soutien peut être anonyme et n'a pas besoin de compte.

Chemin d'une contribution : `POST /pilotes/<id>/soutenir` → ligne `pending`
→ Checkout (métadonnée `contribution_id`) → webhook `checkout.session.completed`
avec les mêmes contrôles de cohérence qu'une réservation → `paid` (total et
compteur mis à jour) → `transferred`. Si le pilote n'a pas encore de compte
au moment du paiement, la contribution reste `paid` et
`transfer_pending_contributions()` la verse plus tard (à appeler du cron).

## Projets de drones partagés (`/projets`, 2026-12-29)

`projects.py` (métier et fichiers), `projects_web.py` (pages, branchées par
`register()` avant les routes par langue), `static/js/projets.js` (vue STL),
essais `tests/test_projets.py`. Tables `projects`, `project_versions`,
`project_files`, `project_stars`, `project_comments`.

- **Fichiers** dans `DATA_DIR/projects/<ab>/<sha256>`, une seule fois quel que
  soit le nombre de versions ou de copies ; `_sweep` efface celui dont plus
  aucune ligne ne se sert. Jamais servis par `/media` : `project_file` les
  envoie en téléchargement (`nosniff`), sauf les images, refaites par Pillow.
- **Limites** : 30 fichiers, 10 Mo chacun, 100 Mo par compte, 5 Go pour tout
  le site (`STORE_GB`). Types en liste blanche, programmes refusés jusque dans
  les ZIP (noms lus, archive jamais ouverte sur le serveur).
- **Brouillon** : 404 pour tout autre que l'auteur et l'administrateur, fichiers
  compris. `status='hidden'` : retiré par l'équipe (bouton au bas de la fiche).
- **Copie** : seulement si la licence le permet (`LICENCES`, troisième valeur),
  en brouillon, avec le lien vers l'original.
- **Logiciels de référence** : `refresh_references()` lit GitHub chaque nuit avec
  la collecte des offres ; seulement des liens, aucun fichier repris.

## Offres d'emploi déposées par les entreprises

Les entreprises et les écoles publient gratuitement leurs postes, avec leur
logo, à côté des offres reprises de flux officiels (`opportunities.py`). Code :
`job_posts.py` (métier), routes `/emplois/publier`, `/emplois/<id>`,
`/espace/offres` (+ `/modifier`, `/fermer`, `/supprimer`, `/logo/supprimer`),
`/admin/opportunites/<id>/valider|refuser`.

- **Même table** `opportunities` (`kind='job'`, `source='aubepilot'`) : liste
  /emplois, filtres, compteurs, courriel du lundi et expiration nocturne
  (`opportunities.expire`) sans code en double. Colonnes propres : `posted_by`,
  `body`, `apply_url`, `apply_email`, `employment_type`, `salary`,
  `review_note`. La collecte ne les touche pas (`LINK_CHECK_SKIP`, jamais
  « source secondaire » dans `dedupe_cross_sources`).
- **Vérifiées avant publication** : `pending` jusqu'à la validation d'un
  administrateur ; toute modification y revient (une offre validée ne peut
  pas devenir autre chose en silence). Refus = motif obligatoire, montré à
  l'auteur et envoyé par courriel (`emails/job_post_reviewed`). Un
  administrateur qui publie lui-même passe directement en ligne.
- **Logo** rattaché au compte (`users.org_logo_path`, fichier
  `orglogo_u<id>_*` servi par /media), type lu dans les premiers octets
  (PNG, JPEG, WebP ; 2 Mo) : un SVG renommé en .png est refusé.
- **Fiche** `/emplois/<id>` dans toutes les langues (`LANG_ENDPOINTS`), données
  structurées `JobPosting` au nom de l'employeur réel (`seo.job_posting`),
  au sitemap tant qu'elle est ouverte ; en vérification, refusée ou close :
  404 sauf pour son auteur et l'équipe. Signalable (`/signaler`,
  `target_type='job'`).
- Textes dans `translations/_jobs.json` (clés `job.*`, les 31 langues dans un
  seul fichier, chargé par `i18n.py`). Tests : `tests/test_opportunities_offres.py`.

## AubeBeacon : télémétrie des drones en direct

Une balise AubeBeacon (ESP32-S3 + SIM7080G LTE-M/NB-IoT + BMP390, dépôt
`AubeBeacon/`) posée sur un drone envoie sa position à `POST /api/v1/telemetry`.
Tout le code serveur vit dans le paquet `beacon/` :

| Module | Rôle |
|---|---|
| `beacon/schema.py` | DDL des tables `beacon_devices`, `beacon_flights`, `beacon_telemetry`, `beacon_device_events`, `beacon_retired_uids` (source unique, reprise par `db._ADD_TABLES`, recopiée dans `schema.sql`) |
| `beacon/devices.py` | identités `AUBE-BCN-000001`, jeton (32 octets, stocké en HMAC-SHA256), rotation, activation, association à un `pilot_drones`, journal ; toute requête filtre sur le propriétaire ; un numéro supprimé rejoint `beacon_retired_uids` et n'est jamais réattribué |
| `beacon/telemetry.py` | validation stricte du format v1 (bornes, types, `version`), plausibilité (saut impossible = `jump`, rejeu ancien = `late`), ingestion idempotente (`UNIQUE(device_id, packet_id)`), battements de cœur sans position |
| `beacon/flights.py` | sessions de vol PREPARING → ACTIVE → FINISHED / ABORTED déduites de l'état annoncé, statistiques point par point (distance, vitesse et hauteur max, points), trace simplifiée (Douglas-Peucker) |
| `beacon/status.py` | ONLINE / DEGRADED / OFFLINE calculé depuis `last_seen_at` (seuils `AUBEBEACON_ONLINE_S`, `AUBEBEACON_DEGRADED_S`), sans minuteur |
| `beacon/realtime.py` | file + fil d'arrière-plan qui publie chaque point au hub WebSocket (`AUBEBEACON_HUB_URL`, clé `AUBEBEACON_HUB_SECRET`) ; tickets signés (HMAC, 60 s) listant les salles `beacon:<id>` que le compte peut suivre |
| `beacon/aubelink.py` | client AubeLink (urllib, `_request` seule fonction réseau) : `beacon_status`, `link`, `unlink`, `unlink_beacon`, `panels` ; cache par délégué, pause après panne, liste blanche vers les pages |
| `beacon/api.py` | `POST /api/v1/telemetry` (Bearer, exempté CSRF, corps borné 16 Ko / lot 96 Ko, 180 paquets/min par balise), `GET /api/v1/beacon/live`, `/flights/<id>/track`, `/ws-ticket`, `/aubelink` (session) |
| `beacon/views.py` | `/espace/pilote/aubebeacon` : créer une balise (le jeton n'est affiché qu'une fois, via la session), associer, dissocier, désactiver, régénérer, supprimer ; associer à AubeLink ou l'en dissocier (`/<id>/aubelink`, `/<id>/aubelink/retirer`) ; `/vols/<id>` |

Côté navigateur, `static/js/beacon-live.js` se branche sur la carte de
`_map.html` (`window.AubeMap.map`, événement `aube:map-ready`, `map_markers=false`
pour une carte nue) : marqueurs DOM orientés par le cap, trace GeoJSON, état
recalculé chaque seconde, WebSocket avec repli sur un sondage de 5 s. Le hub
temps réel est un processus à part (`AubeBeacon/server/websocket/hub.py`) parce
que gunicorn ne tient pas de connexions longues ; sans `AUBEBEACON_HUB_SECRET`
tout fonctionne en sondage.

Règles : **fonction confidentielle** tant que le module physique n'existe pas
(`beacon/access.py` : administrateurs et `AUBEBEACON_USERS` seulement, 404 pour
les autres, liens masqués ; `AUBEBEACON_PUBLIC=1` l'ouvre à tous les pilotes) ;
aucune position n'est publique (propriétaire ou administrateur avec
`?all=1`), aucune route ne commande le drone, la CSP ouvre `connect-src` à
l'origine du hub seulement quand il est configuré. Simulateur pour développer
sans matériel : `scripts/beacon_sim_devices.py` + `AubeBeacon/simulator/`.
Tests : `tests/test_beacon.py`.

### AubeLink : le drone AubeLink qui porte la balise

AubeLink (dépôt `AubeLink/`, réseau de liaison de données drone-sol, serveur
OVH) sait quel drone AubeLink porte une balise : le `device_uid` AubeBeacon
(`AUBE-BCN-…`) est son `beaconId`, normalisé des deux côtés par la même règle
(`devices.normalize_uid`, vecteurs partagés dans `tests/test_aubelink.py`).
**AubeLink tient seul l'association** : AubePilot n'ajoute aucune colonne et ne
garde qu'un cache mémoire. Elle est indépendante de l'association d'une balise à
un drone du catalogue AubePilot (`pilot_drones`), et les libellés restent
distincts (« Associer » contre « Associer à AubeLink »).

- **Trois routes AubeLink**, de serveur à serveur, avec la clé d'intégration
  (`AUBELINK_KEY`, portées `fleet:read`, `beacon:write`, `act_as_user`) et
  `X-Acting-User` = adresse @aubemail.com du **propriétaire de la balise**
  (tirée de son identifiant, jamais de `users.email`), jamais celle de
  l'administrateur qui regarde : `GET /api/v1/beacon-status`, `PUT` et
  `DELETE /api/v1/drones/{droneId}/beacon`. AubeLink limite tout aux drones
  dont ce compte est propriétaire. Pour un compte supprimé (`users.deleted_at`),
  AubeLink n'est jamais appelé : panneau `owner_deleted`, actions refusées,
  suppression de la balise sans prévenir AubeLink (`aubelink.delete_orphan`).
  Documentation côté AubeLink : `AubeLink/docs/api.md` (section AubeBeacon).
- **Page des balises** : sous chaque balise, un panneau AubeLink (état de
  liaison, état de vol, batterie, âge de la dernière trame, alertes actives,
  3 derniers messages, liens « Ouvrir dans AubeLink » si `AUBELINK_PUBLIC_URL`)
  et, selon le cas, « Associer à AubeLink » (sélecteur des drones AubeLink du
  propriétaire ; un drone qui porte déjà une balise est grisé) ou « Dissocier
  d'AubeLink ». Le PUT d'AubeLink remplace sans erreur la balise d'un drone
  qui en porte déjà une : la route d'association lit donc d'abord
  beacon-status sans cache et refuse un drone qui porte une autre balise
  (`aubelink.err.drone_busy`), quel que soit l'état du sélecteur. Aucune coordonnée : la réponse AubeLink passe par une liste
  blanche (`aubelink.panels`) qui écarte `telemetry`, `ownerId`, l'UUID du drone,
  les `fields` des messages, les `data` des alertes, la clé et l'adresse
  déléguée ; le compte rendu de position (`POSITION_REPORT`, dont le texte
  porte la position du drone) n'est montré que par sa catégorie, et toute
  coordonnée écrite en clair dans un message ou une alerte est masquée
  (`[…]`). Les codes AubeLink (`CONNECTED`, `FLYING`, `LOW_BATTERY`,
  `STATUS REQUEST`…) restent en majuscules anglaises.
- **Rafraîchissement** : `GET /api/v1/beacon/aubelink` (session, `?all=1` pour
  un administrateur), sondée toutes les 15 s par `beacon-live.js`, qui garde
  cet état à part (`aubelinkState`) et ne rend que par `textContent`. Toujours
  200 une fois configurée ; une panne se lit dans `available` et dans le
  `reason` de chaque balise (`unreachable`, `rate_limited`, `misconfigured`,
  `refused`, `deferred`, `owner_deleted`). 503 `aubelink_not_configured`
  sinon. TODO : les boutons associer et dissocier restent ceux du rendu
  serveur ; quand l'état AubeLink change entre deux sondages, la note du
  panneau invite à recharger la page (`aubelink.reload`).
- **Limite de débit** : associer et dissocier (10 par minute, 120 par heure,
  par IP et par route), supprimer une balise (20 et 200). Ces actions
  ignorent cache et pause, et le budget de la clé d'intégration chez AubeLink
  est partagé : sans limite, un seul compte pourrait l'épuiser et mettre le
  panneau de tous les pilotes en pause après le 429.
- **Budget et concurrence** : la page n'attend pas AubeLink plus de 3 s (4 s
  pour la route). Un appel y part toujours avec son délai entier
  (`AUBELINK_TIMEOUT_MS`), et seulement si le budget restant le couvre ;
  sinon le propriétaire passe en `deferred` et il est servi au sondage
  suivant. Un délai raccourci au budget qui expirerait passerait pour une
  panne et suspendrait les lectures de tout le worker alors qu'AubeLink
  répond. Un budget couvre toujours au moins un appel, même si
  `AUBELINK_TIMEOUT_MS` le dépasse. Par worker, au plus 2 lectures des
  panneaux attendent AubeLink en même temps (`aubelink.MAX_CONCURRENT_READS`) ;
  au-delà, `deferred` sans attendre, pour qu'un AubeLink lent n'occupe
  jamais tous les fils de gunicorn.
- **Pannes** : une panne réseau ou un 5xx suspend les lectures `AUBELINK_FAIL_CACHE_S`
  secondes, un 429 selon `Retry-After` (60 s à défaut), une clé refusée (401)
  300 s avec un journal `aubelink.key_rejected`. Les dernières valeurs restent
  affichées avec la mention « AubeLink ne répond pas ». Journal
  `aubelink.request_failed` (méthode, chemin, statut, code, durée), jamais la clé.
  Cache et pause sont propres à chaque worker gunicorn.
- **Suppression d'une balise** : AubePilot la dissocie d'abord dans AubeLink.
  Si AubeLink ne répond pas, la balise est supprimée quand même (message
  `aubelink.delete_orphan`, journal `aubelink.unlink_failed`) ; son numéro,
  retiré (`beacon_retired_uids`), n'est jamais réattribué, et un
  administrateur AubeLink peut retirer l'association restée orpheline. La
  numérotation automatique (`devices.next_uid`) ne compte que sa propre série,
  `AUBE-BCN-` suivi d'exactement 6 chiffres : une saisie manuelle (numéro
  matériel de 12 chiffres tapé par erreur, `SIM001`) ne la décale pas, même
  retirée à jamais. Au-delà de 999999, la création automatique est refusée
  et la saisie manuelle reste possible.
- **Inerte sans configuration** : `AUBELINK_URL` vide ou `AUBELINK_KEY` sans le
  préfixe `alp_` = aucun appel, aucun panneau, aucun lien, actions en 404.
- **Contrôle après déploiement** : `scripts/aubelink_check.py --user <username>`
  (« joignable, N drones, M associés », code de sortie 0 ou 1, jamais la clé).
  Il lit `/etc/aubepilot.env` comme systemd pour le service (dernière
  occurrence d'une variable retenue, guillemets entourants retirés) et
  signale un fichier illisible (lancé sans `sudo -u aube`) au lieu de
  conclure « non configuré ».
- **Limites connues, acceptées pour la V1** :
  - Masque des coordonnées incomplet (`aubelink._COORD_RE`) : il reconnaît
    les degrés décimaux (3 décimales ou plus) et les degrés-minutes avec
    « ° ». D'autres écritures d'une position dans un texte libre (FREE_TEXT
    d'un opérateur ou d'un drone, message d'alerte) passent en clair : degrés,
    minutes et secondes séparés par des espaces (« 45 30 06 N »), forme NMEA
    ou ACARS (« N4530.1 W07333.6 », « N45301W073336 »), degrés à 2 décimales
    suivis d'une lettre d'hémisphère (« 45.50N »). Précision de 30 m à 1 km,
    visible du seul propriétaire et d'un administrateur. À faire : élargir le
    masque, ou ne montrer que la catégorie d'un FREE_TEXT où une lettre
    d'hémisphère touche un nombre.
  - Délégation sans preuve du lien AubeMail : `X-Acting-User` vient du seul
    `users.username`. Un ancien compte local (mot de passe de
    `.dev_passwords`, accepté après l'échec de PAM) homonyme d'une adresse
    @aubemail.com créée plus tard par une autre personne agirait chez
    AubeLink au nom de celle-ci (drones, alertes, messages, association).
    À faire : ne déléguer que pour un compte dont le lien AubeMail est prouvé
    (indicateur posé à la connexion par PAM ou par la base AubeMail), ou
    fermer `_dev_check` aux noms qui existent dans AubeMail.
  - Actions pendant une panne silencieuse : associer, retirer et supprimer
    ignorent la pause et le sémaphore des lectures. Quand les paquets vers
    AubeLink se perdent sans refus (WireGuard sans pair, OVH arrêté), chaque
    action occupe un fil gunicorn jusqu'au délai (2,5 s, deux fois pour une
    association : lecture fraîche puis PUT). La limite de débit se compte par
    IP, par route et par worker, et la création de balises n'en a pas :
    quelques adresses IP suffisent à occuper les 8 fils. À faire : refuser
    les actions pendant une pause active (la suppression saute alors
    l'appel), limite par compte, limite sur `/creer`.
  - Cache propre à chaque worker après une action : `_invalidate` ne vide
    que le cache du worker qui a traité le POST. La redirection peut arriver
    sur l'autre worker, qui montre jusqu'à `AUBELINK_CACHE_S` (15 s) l'état
    d'avant l'action et ses boutons ; un second clic reçoit alors « déjà
    associée » ou « associée à aucun drone ». À faire : marqueur de session
    qui force une lecture fraîche au rendu suivant, ou cache partagé
    (SQLite).
- **TODO (hors V1)** : temps réel AubeLink (une clé d'intégration n'obtient pas
  de ticket `/ws`), correspondance des vols AubeBeacon et AubeLink, portée
  `messages:write` (bouton STATUS REQUEST), connexion unique entre AubePilot et
  AubeLink (le lien « Ouvrir » mène à la connexion AubeMail d'AubeLink).
  Tests : `tests/test_aubelink.py` (faux AubeLink).

## Sécurité

`security.py` centralise toutes les protections. Activées automatiquement
sur l'app via `before_request` / `after_request` hooks.

### CSRF
- Token de 32 octets stocké en session (`session["_csrf"]`).
- Validé sur tous les `POST/PUT/DELETE/PATCH` sauf `/stripe/webhook`
  (signature Stripe distincte).
- Templates : `{{ csrf_input() }}` rend automatiquement le hidden input.
  Présent dans tous les `<form method="post">` (21 occurrences).
- Bypass automatique en mode `TESTING=True` (les tests pytest).

### Rate limiting
- Token bucket en mémoire, par IP + endpoint.
- Routes durcies :
  - `/connexion` : 8/min, 40/h
  - `/inscription` : 4/min, 15/h
  - `/missions/<id>/enchere` : 20/min, 100/h
  - `/missions/<id>/messages` : 30/min, 300/h
  - `/reservations/<id>/payer` : 10/min, 50/h
- Réponse 429 dépassé.
- Single-process : si on passe à plusieurs workers gunicorn, migrer
  vers Redis ou similar.

### En-têtes HTTP sortants
- `X-Frame-Options: DENY` (anti-clickjacking)
- `X-Content-Type-Options: nosniff`
- `Referrer-Policy: strict-origin-when-cross-origin`
- `Permissions-Policy: geolocation=(self), camera=(), microphone=()`
- `Content-Security-Policy` : autorise Google Fonts + Stripe (js, frames,
  api, checkout). `frame-ancestors 'none'` (anti-clickjacking renforcé).
- `Strict-Transport-Security: max-age=31536000` (uniquement si SITE_URL
  est en HTTPS).

### Cookies de session
- `httpOnly=True` (anti-XSS)
- `secure=True` automatique si SITE_URL commence par `https://`
- `SameSite=Lax` (anti-CSRF de niveau 2, surtout pour cross-site)
- Lifetime 30 jours

### Protection redirection ouverte
- `security.safe_next(url, fallback)` accepte uniquement les URL
  relatives ou de même host. Utilisé sur `/connexion` (`?next=`).

### Validation de configuration prod
- `security.assert_production_ready(app)` au boot :
  - Refuse `AUBEPILOT_SECRET=change-me-in-prod-...` en prod (raise)
  - Warn si SITE_URL n'est pas HTTPS
  - Bypassé si `FLASK_DEBUG=1` ou macOS

### Audit
- Table `audit_log` (user_id, action, target, payload JSON, timestamp).
- Helper `security.audit(...)`. Utilisé sur les opérations sensibles
  (accept_bid, dispute, refund).

### À surveiller / améliorations possibles
- Pas de 2FA (TOTP) — à ajouter si on prend de la valeur transactionnelle
- Pas de lockout après N échecs de login (rate limit suffit pour démarrer)
- Pas de CAPTCHA sur `/inscription` — à ajouter si spam
- Logs : pas de PII dans les logs (mots de passe non loggés ✓, tokens non loggés ✓)

---

## Variables d'environnement (toutes optionnelles en dev)

| Var | Défaut | Effet |
|---|---|---|
| `AUBEPILOT_PORT` | 5034 | port HTTP |
| `AUBEPILOT_HOST` | 0.0.0.0 | bind |
| `AUBEPILOT_DATA` | `./data` | DB + uploads + mail dump |
| `AUBEPILOT_SECRET` | dev | clé itsdangerous, **changer en prod** |
| `SITE_URL` | `http://localhost:5034` | utilisé dans les liens d'emails |
| `SMTP_HOST` | (vide) | si vide, dump local |
| `SMTP_PORT` | 587 | |
| `SMTP_USER` / `SMTP_PASSWORD` | (vide) | login SMTP |
| `SMTP_FROM` | `no-reply@aubeetoilee.com` | expéditeur |
| `SMTP_FROM_NAME` | `AubePilot` | nom expéditeur |
| `SMTP_TLS` | 1 | STARTTLS |
| `STRIPE_SECRET_KEY` | (vide=fake) | `sk_test_...` ou `sk_live_...` |
| `STRIPE_PUBLISHABLE_KEY` | (vide) | `pk_test_...` |
| `STRIPE_WEBHOOK_SECRET` | (vide) | `whsec_...` (depuis Stripe dashboard) |
| `AUBEPILOT_AUTO_RELEASE_DAYS` | 7 | délai auto-release escrow |
| `NOMINATIM_URL` | `https://nominatim.openstreetmap.org/search` | géocodeur (instance auto-hébergée possible) |
| `AUBEPILOT_GEOCODE_CONTACT` | `rprp@aubemail.com` | contact dans le User-Agent Nominatim (politique d'usage) |
| `AUBEPILOT_CONTACT_EMAIL` | `rprp@aubemail.com` | destinataire du formulaire `/contact` |
| `AUBEPILOT_CONTACT_REPLY_HOURS` | 24 | délai de réponse annoncé |
| `AUBEPILOT_SOCIAL_LINKEDIN` … `_YOUTUBE` | (vide) | liens réseaux du pied de page + `sameAs` |
| `AUBEBEACON_PUBLIC` | 0 | 1 = AubeBeacon visible par tous les pilotes ; 0 = administrateurs et `AUBEBEACON_USERS` seulement (404 ailleurs) |
| `AUBEBEACON_USERS` | (vide) | usernames autorisés en plus des administrateurs, séparés par des virgules |
| `AUBEBEACON_HUB_SECRET` | (vide) | secret partagé avec le hub temps réel AubeBeacon ; vide = pas de WebSocket, la carte sonde toutes les 5 s |
| `AUBEBEACON_HUB_URL` | `http://127.0.0.1:5137` | où AubePilot publie les événements |
| `AUBEBEACON_HUB_PUBLIC_URL` | (vide) | adresse WebSocket annoncée au navigateur ; vide = `wss://<hôte>/ws/beacon` |
| `AUBEBEACON_ONLINE_S` / `AUBEBEACON_DEGRADED_S` | 10 / 30 | seuils ONLINE / DEGRADED / OFFLINE d'une balise |
| `AUBEBEACON_INTERVAL_FLYING_MS` / `_READY_MS` / `_LANDED_MS` | 2000 / 10000 / 30000 | cadences renvoyées aux balises |
| `AUBELINK_URL` | (vide) | adresse d'AubeLink vue du serveur (`http://10.8.0.2:5125` par WireGuard en production, `http://127.0.0.1:5125` en local) ; vide = fonction AubeLink inerte |
| `AUBELINK_KEY` | (vide) | clé d'intégration AubeLink `alp_<id>_<secret>` (portées `fleet:read`, `beacon:write`, `act_as_user`), seulement dans `/etc/aubepilot.env`, jamais journalisée ; sans le préfixe `alp_` = inerte |
| `AUBELINK_PUBLIC_URL` | (vide) | adresse publique de l'interface AubeLink pour les liens « Ouvrir dans AubeLink » ; vide = aucun lien |
| `AUBELINK_TIMEOUT_MS` | 2500 | délai d'un appel à AubeLink |
| `AUBELINK_CACHE_S` / `AUBELINK_FAIL_CACHE_S` | 15 / 30 | durée de vie d'une lecture réussie ; pause après une panne et cache négatif d'un refus 403 / 404 |

---

## Tests

```bash
pip install pytest
pytest -q
```

Les tests utilisent `tests/conftest.py:isolated_data_dir` qui place
`AUBEPILOT_DATA` dans `/tmp` avant l'import de l'app — la DB de prod
n'est jamais touchée.

---

## Roadmap technique non livrée

- **Stripe Connect** (escrow + commission auto) — voir `services.accept_bid` pour le hook futur
- **AubePay intégration** alternative à Stripe
- **PostgreSQL migration** (script à écrire)
- **Vérification admin des brevets** (back-office, table déjà en place : `pilot_certifications.is_verified`)
- **Multilingue arabe** (`i18n._T['ar']` + `'ar'` dans `SUPPORTED` ; le RTL CSS est déjà en place)
- **PWA** (manifest + service worker offline)
- **Rate limiting** sur `/api/*` et `/connexion`
- **Webhooks sortants** (Zapier / Make pour les pros)

---

## Conventions de code

- Pas d'ORM : SQL à plat dans `services.py` pour la lisibilité
- Pas de framework JS côté client : Jinja + vanilla JS suffisent
- `config.py` ne contient que des **constantes** et chemins, jamais de logique
- Logs via `logging` standard (pas de print en prod)
- Toute fonction qui peut planter mais ne doit pas casser le flux user (mailer, audit) attrape `Exception` largement et log

---

## Crédits

Conçu pour l'écosystème [L'Aube Étoilée](https://aubeetoilee.com).
Auth partagée `@aubemail.com`. Marque souveraine francophone.
