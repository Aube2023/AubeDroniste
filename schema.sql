-- AubePilot - schema SQLite
-- Marketplace pilotes <-> clients

PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

-- Comptes (un compte peut etre client, pilote ou les deux)
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,           -- compte PAM
    email         TEXT NOT NULL UNIQUE,           -- @aubemail.com
    full_name     TEXT NOT NULL,
    phone         TEXT,
    country       TEXT,
    city          TEXT,
    lat           REAL,
    lng           REAL,
    role          TEXT NOT NULL DEFAULT 'client', -- 'client' | 'pilot' | 'both'
    avatar_path   TEXT,
    cover_path    TEXT,                             -- image de couverture (bandeau paysage de la fiche)
    org_logo_path TEXT,                             -- logo d'entreprise des offres d'emploi deposees (job_posts.py)
    signup_source TEXT,                             -- code ?src= du lien d'inscription (campagne), NULL = direct
    bio           TEXT,
    is_verified   INTEGER NOT NULL DEFAULT 0,
    is_admin      INTEGER NOT NULL DEFAULT 0,
    -- Parametres du compte (/espace/parametres)
    lang          TEXT,                             -- langue preferee (i18n.SUPPORTED)
    accent        TEXT,                             -- palette d'accent (i18n.ACCENTS), NULL = aube
    notify_bids     INTEGER NOT NULL DEFAULT 1,     -- client : nouveau devis / devis revise
    notify_messages INTEGER NOT NULL DEFAULT 1,     -- messagerie
    notify_alerts   INTEGER NOT NULL DEFAULT 1,     -- pilote : missions publiees dans le rayon
    notify_news     INTEGER NOT NULL DEFAULT 0,     -- nouveautes plateforme
    deleted_at    TEXT,                             -- compte supprime (anonymise), connexion refusee
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    last_seen_at  TEXT,
    notify_email         TEXT,                      -- adresse des avis, confirmee (mission_suivi.py)
    notify_email_pending TEXT,
    notify_email_token   TEXT
);
CREATE INDEX IF NOT EXISTS idx_users_country ON users(country);

CREATE INDEX IF NOT EXISTS idx_users_role    ON users(role);

-- Profil pilote etendu
CREATE TABLE IF NOT EXISTS pilot_profiles (
    user_id           INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    headline          TEXT,                       -- accroche courte
    business_name     TEXT,                       -- marque / raison sociale (mise en avant sur le devis)
    kind              TEXT NOT NULL DEFAULT 'pro', -- pro | recreational | school (onglets annuaire)
    school_programs   TEXT,                       -- ecoles : formations proposees (texte, une par ligne)
    years_experience  INTEGER NOT NULL DEFAULT 0,
    hourly_rate       REAL,                       -- tarif horaire
    daily_rate        REAL,                       -- tarif journee
    currency          TEXT NOT NULL DEFAULT 'EUR',
    travel_radius_km  INTEGER NOT NULL DEFAULT 50,
    accepts_remote    INTEGER NOT NULL DEFAULT 0, -- accepte missions hors zone
    insurance         INTEGER NOT NULL DEFAULT 0, -- DECLARE par le pilote
    insurance_company TEXT,
    insurance_policy  TEXT,
    -- Controle de l'attestation par l'admin, comme pour les brevets. Le badge
    -- public « RC pro » ne s'allume que sur 'verified' et hors echeance.
    insurance_expires_at    TEXT,
    insurance_document_path TEXT,
    insurance_status        TEXT NOT NULL DEFAULT 'none',  -- none|pending|verified|rejected
    insurance_note          TEXT,                          -- motif, montre au pilote
    insurance_reviewed_at   TEXT,
    insurance_reviewed_by   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    is_available      INTEGER NOT NULL DEFAULT 1,
    languages         TEXT,                       -- "fr,ar,en"
    portfolio_url     TEXT,
    accepts_urgent    INTEGER NOT NULL DEFAULT 0,
    -- Stripe Connect Express (rempli a l'onboarding)
    stripe_account_id      TEXT,                  -- "acct_..." ou "acct_fake_..."
    stripe_charges_enabled INTEGER NOT NULL DEFAULT 0,
    stripe_payouts_enabled INTEGER NOT NULL DEFAULT 0,
    -- Taxes de vente (taxes.py) : pilote inscrit aux fichiers. Vides = petit
    -- fournisseur, aucune taxe ajoutee a ses devis.
    gst_number        TEXT,                        -- TPS/TVH « 123456789 RT0001 »
    vat_number        TEXT,                        -- TVA hors Canada « FR12345678901 » (taxes.py, 4.)
    vat_rate          REAL,
    vat_country       TEXT,                        -- ISO2 du pays du numero
    qst_number        TEXT,                        -- TVQ « 1234567890 TQ0001 »
    pilot_no          INTEGER UNIQUE,              -- numero public du profil : 1, 2, 3... dans l'ordre de creation
    updated_at        TEXT NOT NULL DEFAULT (datetime('now'))
);
-- Numero de profil attribue a la creation du profil pilote (pas du compte :
-- un simple client n'a pas de numero), quel que soit le chemin d'insertion.
CREATE TRIGGER IF NOT EXISTS trg_pilot_profiles_no AFTER INSERT ON pilot_profiles
WHEN NEW.pilot_no IS NULL
BEGIN
    UPDATE pilot_profiles SET pilot_no = (SELECT COALESCE(MAX(pilot_no), 0) + 1 FROM pilot_profiles)
    WHERE user_id = NEW.user_id;
END;

-- Formations / certifications du pilote
CREATE TABLE IF NOT EXISTS pilot_certifications (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    pilot_user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    authority      TEXT NOT NULL,                 -- DGAC / EASA / TC / FAA ...
    title          TEXT NOT NULL,                 -- "STS-01", "Part 107", "Avance"
    reference      TEXT,                          -- numero
    issued_at      TEXT,
    expires_at     TEXT,
    document_path  TEXT,                          -- copie scan
    is_verified    INTEGER NOT NULL DEFAULT 0,    -- valide par l'admin
    -- Revue admin document par document : pending | verified | rejected
    review_status  TEXT NOT NULL DEFAULT 'pending',
    review_note    TEXT,                          -- motif (refus, revocation), montre au pilote
    reviewed_at    TEXT,
    reviewed_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_cert_pilot ON pilot_certifications(pilot_user_id);
CREATE INDEX IF NOT EXISTS idx_cert_review ON pilot_certifications(review_status);

-- Drones du pilote
CREATE TABLE IF NOT EXISTS pilot_drones (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    pilot_user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category       TEXT NOT NULL,                 -- micro/loisir/pro_camera/...
    brand          TEXT,
    model          TEXT,
    serial_number  TEXT,
    weight_g       INTEGER,
    max_payload_g  INTEGER,
    flight_time_min INTEGER,
    capabilities   TEXT,                          -- CSV: "camera_4k,thermique,..."
    photo_path     TEXT,
    notes          TEXT,
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_drone_pilot ON pilot_drones(pilot_user_id);

-- Specialites du pilote (repete les codes MISSION_TYPES)
CREATE TABLE IF NOT EXISTS pilot_specialties (
    pilot_user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    mission_type   TEXT NOT NULL,
    PRIMARY KEY (pilot_user_id, mission_type)
);

-- Pays autorises a operer (un pilote peut etre licencie dans plusieurs pays)
CREATE TABLE IF NOT EXISTS pilot_territories (
    pilot_user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    country        TEXT NOT NULL,
    region         TEXT,
    PRIMARY KEY (pilot_user_id, country, region)
);

-- Missions publiees par les clients
CREATE TABLE IF NOT EXISTS missions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    client_user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title           TEXT NOT NULL,
    description     TEXT NOT NULL,
    mission_type    TEXT NOT NULL,
    country         TEXT NOT NULL,
    region          TEXT,
    city            TEXT,
    lat             REAL,
    lng             REAL,
    address         TEXT,
    budget_min      REAL,
    budget_max      REAL,
    currency        TEXT NOT NULL DEFAULT 'EUR',
    duration_hours  REAL,
    start_date      TEXT,
    end_date        TEXT,
    is_urgent       INTEGER NOT NULL DEFAULT 0,
    requires_insurance INTEGER NOT NULL DEFAULT 0,
    requires_certifications TEXT,                 -- CSV codes
    requires_capabilities   TEXT,                 -- CSV (thermique, RTK, ...)
    status          TEXT NOT NULL DEFAULT 'open',
    from_package_id   INTEGER REFERENCES pilot_packages(id) ON DELETE SET NULL,
    targeted_pilot_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    is_private      INTEGER NOT NULL DEFAULT 0,   -- demande reservee au pilote vise : invisible des autres
    from_contact    INTEGER NOT NULL DEFAULT 0,   -- creee par le pilote depuis un premier contact (direct_messages)
    -- Suivi (mission_suivi.py, 2026-12-21)
    closed_reason   TEXT,                         -- 'found' | 'cancelled' (fermee par le client)
    closed_at       TEXT,
    chosen_pilot_id INTEGER,                      -- pilote retenu a la fermeture (facultatif)
    flight_requirements TEXT,                     -- exigences de vol (texte libre)
    drone_provider  TEXT,                         -- 'pilot' | 'client' | NULL
    travel_paid_by  TEXT,                         -- 'client' | 'pilot' | 'included' | NULL
    pilots_needed   INTEGER NOT NULL DEFAULT 1,   -- nombre de pilotes recherches
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_mission_country ON missions(country);
CREATE INDEX IF NOT EXISTS idx_mission_type    ON missions(mission_type);
CREATE INDEX IF NOT EXISTS idx_mission_status  ON missions(status);
CREATE INDEX IF NOT EXISTS idx_mission_geo     ON missions(lat, lng);

-- Devis d'un pilote sur une mission (anciennement "enchere")
-- Cycle : pending -> accepted (client valide) | rejected (client refuse,
-- le pilote peut alors reviser et resoumettre, revision_no++) | withdrawn
CREATE TABLE IF NOT EXISTS bids (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    mission_id      INTEGER NOT NULL REFERENCES missions(id) ON DELETE CASCADE,
    pilot_user_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    price           REAL NOT NULL,
    currency        TEXT NOT NULL DEFAULT 'EUR',
    eta_hours       REAL,
    message         TEXT,                          -- mot d'accompagnement
    description     TEXT,                          -- description detaillee du devis
    deliverables    TEXT,                          -- livrables (photos RAW, plan PDF...)
    terms           TEXT,                          -- conditions / details techniques
    revision_no     INTEGER NOT NULL DEFAULT 1,    -- numero de revision
    client_response TEXT,                          -- raison de refus client
    taxes           TEXT,                          -- taxes du pilote inscrit (JSON, taxes.py)
    tax_amount      REAL NOT NULL DEFAULT 0,       -- leur total, en sus du prix
    status          TEXT NOT NULL DEFAULT 'pending',
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (mission_id, pilot_user_id)
);
CREATE INDEX IF NOT EXISTS idx_bid_mission ON bids(mission_id);
CREATE INDEX IF NOT EXISTS idx_bid_pilot   ON bids(pilot_user_id);

-- Historique des revisions de devis : on snapshote l'ancienne version
-- au moment ou le pilote en soumet une nouvelle (apres refus client).
CREATE TABLE IF NOT EXISTS bid_revisions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    bid_id          INTEGER NOT NULL REFERENCES bids(id) ON DELETE CASCADE,
    revision_no     INTEGER NOT NULL,
    price           REAL NOT NULL,
    currency        TEXT NOT NULL,
    eta_hours       REAL,
    message         TEXT,
    description     TEXT,
    deliverables    TEXT,
    terms           TEXT,
    status          TEXT NOT NULL,
    client_response TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_bid_rev_bid ON bid_revisions(bid_id);

-- Reservation issue d'une enchere acceptee
CREATE TABLE IF NOT EXISTS bookings (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    mission_id      INTEGER NOT NULL REFERENCES missions(id) ON DELETE CASCADE,
    bid_id          INTEGER NOT NULL REFERENCES bids(id) ON DELETE CASCADE,
    client_user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    pilot_user_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    agreed_price    REAL NOT NULL,
    currency        TEXT NOT NULL DEFAULT 'EUR',
    platform_fee    REAL NOT NULL DEFAULT 0,
    platform_fee_pct REAL,                       -- taux applique (commission degressive)
    -- Taxes (taxes.py) : celles du pilote, payees par le client en sus du prix
    -- et reversees au pilote ; celles comprises dans la commission.
    taxes           TEXT,
    tax_amount      REAL NOT NULL DEFAULT 0,
    fee_taxes       TEXT,
    scheduled_at    TEXT,
    status          TEXT NOT NULL DEFAULT 'pending_payment',
    completed_at    TEXT,
    delivered_at     TEXT,    -- début du délai de validation, NULL si correction demandée
    delivery_file_id INTEGER, -- dernier fichier de la version soumise
    revision_note    TEXT,
    stripe_pilot_account TEXT, -- destination figée à la création du paiement
    -- Stripe escrow trace
    stripe_payment_intent_id TEXT,
    stripe_session_id        TEXT,
    stripe_transfer_id       TEXT,
    -- Verrou logique inter-workers autour d'un appel Stripe irreversible.
    -- NULL au repos ; 'cancel_client', 'cancel_pilot', 'complete' ou 'refund'
    -- pendant l'operation. Un crash laisse volontairement le booking bloque
    -- pour reconciliation manuelle plutot que de risquer un double mouvement.
    payment_action           TEXT,
    payment_action_started_at TEXT,
    paid_at                  TEXT,    -- date de capture du paiement
    released_at              TEXT,    -- date de transfer au pilote
    refunded_at              TEXT,
    dispute_reason           TEXT,
    -- Annulation tardive : si le client annule a moins de
    -- LATE_CANCELLATION_HOURS de la mission, une fraction du devis
    -- (LATE_CANCELLATION_FEE_PCT) est versee au pilote a titre de
    -- dedommagement et le client est rembourse du reste.
    cancelled_at             TEXT,
    cancellation_fee         REAL NOT NULL DEFAULT 0,   -- dedommagement verse au pilote
    cancellation_service_fee REAL NOT NULL DEFAULT 0,   -- frais de service retenus par la plateforme
    cancelled_by             TEXT,                       -- 'client' | 'pilot' | 'admin'
    -- Reglement convenu hors plateforme : le client confirme avoir paye le
    -- pilote en direct. Ni sequestre, ni commission, aucun mouvement Stripe.
    settled_offline          INTEGER NOT NULL DEFAULT 0,
    settled_offline_at       TEXT,
    payment_reminded_at      TEXT,    -- relance du client qui n'a pas paye
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_booking_pilot  ON bookings(pilot_user_id);
CREATE INDEX IF NOT EXISTS idx_booking_client ON bookings(client_user_id);

-- Avis bidirectionnels
CREATE TABLE IF NOT EXISTS reviews (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id      INTEGER NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
    author_user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    target_user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    rating          INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment         TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (booking_id, author_user_id)
);
CREATE INDEX IF NOT EXISTS idx_review_target ON reviews(target_user_id);

-- Messagerie simple par mission (client <-> pilote)
CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    mission_id      INTEGER NOT NULL REFERENCES missions(id) ON DELETE CASCADE,
    sender_user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    recipient_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    body            TEXT NOT NULL,
    attachment_path TEXT,            -- piece jointe privee (photo, plan, PDF)
    attachment_name TEXT,
    attachment_mime TEXT,
    attachment_size INTEGER,
    read_at         TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_msg_mission ON messages(mission_id);
CREATE INDEX IF NOT EXISTS idx_msg_recipient ON messages(recipient_user_id);

-- Premier contact : messages directs client -> pilote depuis la fiche, AVANT
-- toute mission (comme la messagerie de Fiverr : on s'ecrit, puis le pilote
-- propose un devis). Quand le pilote propose ce devis, une demande privee est
-- creee au nom du client (missions.from_contact=1) et les messages echanges
-- basculent dans `messages` sous cette mission.
CREATE TABLE IF NOT EXISTS direct_messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    client_user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    pilot_user_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    sender_user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    body            TEXT NOT NULL,
    attachment_path TEXT,            -- piece jointe privee (photo, plan, PDF)
    attachment_name TEXT,
    attachment_mime TEXT,
    attachment_size INTEGER,
    read_at         TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_dm_pair   ON direct_messages(client_user_id, pilot_user_id, id);
CREATE INDEX IF NOT EXISTS idx_dm_pilot  ON direct_messages(pilot_user_id, read_at);
CREATE INDEX IF NOT EXISTS idx_dm_client ON direct_messages(client_user_id, read_at);

-- Forfaits proposes par le pilote (catalogue de packages)
CREATE TABLE IF NOT EXISTS pilot_packages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    pilot_user_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title           TEXT NOT NULL,
    description     TEXT NOT NULL,
    mission_type    TEXT,
    price           REAL NOT NULL,
    currency        TEXT NOT NULL DEFAULT 'EUR',
    duration_hours  REAL,
    deliverables    TEXT,
    capabilities    TEXT,
    is_active       INTEGER NOT NULL DEFAULT 1,
    sort_order      INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_pkg_pilot ON pilot_packages(pilot_user_id);
CREATE INDEX IF NOT EXISTS idx_pkg_type  ON pilot_packages(mission_type);

-- Portfolio pilote : galerie photos + videos d'operations passees
-- (showreel commercial sur la page publique).
CREATE TABLE IF NOT EXISTS pilot_portfolio_items (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    pilot_user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title               TEXT,
    description         TEXT,
    kind                TEXT NOT NULL DEFAULT 'image',
    original_filename   TEXT NOT NULL,
    stored_filename     TEXT NOT NULL,
    mime_type           TEXT,
    size_bytes          INTEGER NOT NULL DEFAULT 0,
    thumb_filename      TEXT,
    sort_order          INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    album_id            INTEGER                      -- portfolio_albums.id ; NULL = a ranger, 0 = seule (albums.py)
);
CREATE INDEX IF NOT EXISTS idx_portfolio_pilot ON pilot_portfolio_items(pilot_user_id);

-- Albums de realisations : photos et videos d'un meme chantier (albums.py).
CREATE TABLE IF NOT EXISTS portfolio_albums (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    pilot_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title         TEXT NOT NULL,
    description   TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at    TEXT NOT NULL DEFAULT (datetime('now')),
    auto          INTEGER NOT NULL DEFAULT 0   -- 1 = range tout seul (albums.arrange)
);

-- Livrables d'une booking (photos / videos / ortho / PDFs / ZIPs uploades
-- par le pilote, telechargeables par le client, pushables vers AubeDrive
-- ou AubePhotos)
CREATE TABLE IF NOT EXISTS booking_deliverables (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id            INTEGER NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
    uploaded_by_user_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE SET NULL,
    label                 TEXT,
    original_filename     TEXT NOT NULL,
    stored_filename       TEXT NOT NULL,
    mime_type             TEXT,
    size_bytes            INTEGER NOT NULL DEFAULT 0,
    kind                  TEXT NOT NULL DEFAULT 'file',
    aubedrive_url         TEXT,
    aubedrive_sent_at     TEXT,
    aubephotos_url        TEXT,
    aubephotos_sent_at    TEXT,
    created_at            TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_deliv_booking ON booking_deliverables(booking_id);

-- Cache de geocodage (code postal / adresse -> coordonnees), cf. geocode.py.
-- found=0 : requete deja tentee sans resultat (evite de re-solliciter Nominatim).
CREATE TABLE IF NOT EXISTS geocode_cache (
    q          TEXT PRIMARY KEY,
    lat        REAL,
    lng        REAL,
    label      TEXT,
    country    TEXT,
    found      INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Titres des realisations traduits par MyMemory, cf. autotranslate.py.
-- text = l'original quand MyMemory n'a rien (evite de redemander).
CREATE TABLE IF NOT EXISTS text_translations (
    src_lang   TEXT NOT NULL,              -- langue du pilote (users.lang, sinon fr)
    src_text   TEXT NOT NULL,              -- le titre tel qu'il l'a ecrit
    lang       TEXT NOT NULL,              -- langue de la page
    text       TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (src_lang, src_text, lang)
);

-- Messages du formulaire public /contact : stockes AVANT tout envoi de
-- courriel, pour ne jamais perdre une demande si le SMTP est en panne.
-- Traites depuis le back-office (/admin/messages) : reponse + archivage.
CREATE TABLE IF NOT EXISTS contact_messages (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL,
    topic         TEXT NOT NULL,
    body          TEXT NOT NULL,
    user_id       INTEGER REFERENCES users(id) ON DELETE SET NULL,
    ip            TEXT,
    status        TEXT NOT NULL DEFAULT 'new',     -- new | replied | archived
    notified_at   TEXT,                            -- courriel a l'equipe effectivement parti
    replied_at    TEXT,
    replied_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    reply_body    TEXT,
    reply_sent    INTEGER NOT NULL DEFAULT 0,      -- 1 si le courriel de reponse est parti
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_contact_status ON contact_messages(status);

-- Sessions
CREATE TABLE IF NOT EXISTS sessions (
    sid          TEXT PRIMARY KEY,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    expires_at   TEXT NOT NULL,
    user_agent   TEXT,
    ip           TEXT,
    persistent   INTEGER NOT NULL DEFAULT 1        -- 1 = connexion automatique (30 j glissants), 0 = le temps du navigateur
);
CREATE INDEX IF NOT EXISTS idx_sess_user ON sessions(user_id);

-- Audit minimal
CREATE TABLE IF NOT EXISTS audit_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    action      TEXT NOT NULL,
    target      TEXT,
    payload     TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Demandes de changement de nom (verrouillage apres upload brevet)
CREATE TABLE IF NOT EXISTS name_change_requests (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    current_name    TEXT NOT NULL,
    requested_name  TEXT NOT NULL,
    reason          TEXT,
    justif_path     TEXT,
    status          TEXT NOT NULL DEFAULT 'pending', -- pending | approved | rejected
    reviewed_by     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at     TEXT,
    admin_note      TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_name_change_user ON name_change_requests(user_id);
CREATE INDEX IF NOT EXISTS idx_name_change_status ON name_change_requests(status);

-- Index de performance additionnels (requetes chaudes). Idempotents : aussi
-- (re)crees par db.run_migrations() a chaque boot, seul chemin qui touche une
-- base de PROD deja existante.
CREATE INDEX IF NOT EXISTS idx_bid_mission_price     ON bids(mission_id, price);
CREATE INDEX IF NOT EXISTS idx_booking_bid           ON bookings(bid_id);
CREATE INDEX IF NOT EXISTS idx_review_target_rating  ON reviews(target_user_id, rating);
CREATE INDEX IF NOT EXISTS idx_msg_sender            ON messages(sender_user_id);
CREATE INDEX IF NOT EXISTS idx_msg_recip_read        ON messages(mission_id, recipient_user_id, read_at);
CREATE INDEX IF NOT EXISTS idx_users_last_seen       ON users(last_seen_at);


-- Provenance des visiteurs : agregat par jour et par pays. Aucune IP n'est
-- conservee (le pays est resolu a la volee par geoip.py puis jete), donc rien
-- ici ne se rapporte a une personne identifiable.
CREATE TABLE IF NOT EXISTS visit_countries (
    day     TEXT NOT NULL,                  -- 'AAAA-MM-JJ' (UTC)
    country TEXT NOT NULL,                  -- code ISO2, '??' si non localise
    kind    TEXT NOT NULL DEFAULT 'human',  -- human | bot
    views   INTEGER NOT NULL DEFAULT 0,     -- pages vues (pas de visiteurs uniques :
                                            -- rien ne permet de les distinguer)
    PRIMARY KEY (day, country, kind)
);
CREATE INDEX IF NOT EXISTS idx_visit_countries_day ON visit_countries(day);

-- Pages les plus vues et sites d'origine (domaine seulement, jamais le chemin
-- du referent), memes garanties : ni IP, ni cookie, ni visiteur unique.
CREATE TABLE IF NOT EXISTS visit_pages (
    day     TEXT NOT NULL,
    path    TEXT NOT NULL,
    kind    TEXT NOT NULL DEFAULT 'human',
    views   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, path, kind)
);
CREATE INDEX IF NOT EXISTS idx_visit_pages_day ON visit_pages(day);
CREATE TABLE IF NOT EXISTS visit_referrers (
    day     TEXT NOT NULL,
    host    TEXT NOT NULL,                  -- 'direct' sans referent
    views   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, host)
);
CREATE INDEX IF NOT EXISTS idx_visit_referrers_day ON visit_referrers(day);

-- Vues d'une fiche pilote par jour (hors robots et hors le pilote lui-meme).
CREATE TABLE IF NOT EXISTS profile_views (
    day           TEXT NOT NULL,
    pilot_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    views         INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, pilot_user_id)
);
CREATE INDEX IF NOT EXISTS idx_profile_views_pilot ON profile_views(pilot_user_id, day);

-- Pays des visites d'une fiche pilote, par jour (depuis 2026-10-11) : meme
-- filtre que profile_views ; pays resolu a la volee, IP jamais conservee.
CREATE TABLE IF NOT EXISTS profile_view_countries (
    day           TEXT NOT NULL,
    pilot_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    country       TEXT NOT NULL,                -- code ISO2, '??' si non localise
    views         INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, pilot_user_id, country)
);
CREATE INDEX IF NOT EXISTS idx_profile_view_countries_pilot ON profile_view_countries(pilot_user_id, day);

-- Provenance des visites d'une fiche pilote, par jour (depuis 2026-10-11) :
-- nom de domaine d'origine seulement, ou rubrique d'AubePilot, jamais le chemin.
CREATE TABLE IF NOT EXISTS profile_view_sources (
    day           TEXT NOT NULL,
    pilot_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    source        TEXT NOT NULL,                -- domaine d'origine, 'direct', 'aubepilot:search|site'
    views         INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, pilot_user_id, source)
);
CREATE INDEX IF NOT EXISTS idx_profile_view_sources_pilot ON profile_view_sources(pilot_user_id, day);


-- Livrables proposes par un pilote : ce que le CLIENT recoit (panorama 360,
-- orthophoto, rapport d'inspection...), par opposition aux capacites du
-- materiel qui vivent sur pilot_drones.
CREATE TABLE IF NOT EXISTS pilot_deliverables (
    pilot_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    deliverable   TEXT NOT NULL,          -- code de config.DELIVERABLES
    PRIMARY KEY (pilot_user_id, deliverable)
);

-- Liens professionnels : site, avis Google, reseaux. Ce sont des preuves qui
-- existent hors de la plateforme ; pour un pilote individuel elles revelent
-- son identite, donc meme regle d'affichage que portfolio_url.
CREATE TABLE IF NOT EXISTS pilot_links (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    pilot_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind          TEXT NOT NULL,          -- website | google | linkedin | ...
    url           TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_pilot_links_user ON pilot_links(pilot_user_id);


-- Collectes « Soutenez ce pilote » : un pilote verifie dit quel materiel il
-- veut financer et pourquoi ; chaque contribution payee lui est versee
-- (moins CAMPAIGN_FEE_PCT). Financement souple : pas de tout-ou-rien.
CREATE TABLE IF NOT EXISTS pilot_campaigns (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    pilot_user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title          TEXT NOT NULL,                    -- « Un drone thermique pour l'inspection »
    equipment      TEXT NOT NULL,                    -- ce que finance la collecte (modele, materiel)
    reason         TEXT NOT NULL,                    -- pourquoi, pour quelles missions, pour qui
    goal_amount    REAL NOT NULL,
    currency       TEXT NOT NULL DEFAULT 'CAD',
    raised_amount  REAL NOT NULL DEFAULT 0,          -- brut des contributions PAYEES
    contributors   INTEGER NOT NULL DEFAULT 0,
    status         TEXT NOT NULL DEFAULT 'active',   -- active | closed
    created_at     TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at     TEXT,
    closed_at      TEXT
);
CREATE TABLE IF NOT EXISTS campaign_contributions (
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id              INTEGER NOT NULL REFERENCES pilot_campaigns(id) ON DELETE CASCADE,
    supporter_user_id        INTEGER REFERENCES users(id) ON DELETE SET NULL,
    supporter_name           TEXT,                   -- affiche si is_public
    supporter_email          TEXT,
    amount                   REAL NOT NULL,          -- brut paye par le soutien
    platform_fee             REAL NOT NULL DEFAULT 0,-- part plateforme (CAMPAIGN_FEE_PCT)
    currency                 TEXT NOT NULL,
    message                  TEXT,
    is_public                INTEGER NOT NULL DEFAULT 1,
    status                   TEXT NOT NULL DEFAULT 'pending', -- pending | paid | transferred | refunded
    stripe_session_id        TEXT,
    stripe_payment_intent_id TEXT,
    stripe_transfer_id       TEXT,
    created_at               TEXT NOT NULL DEFAULT (datetime('now')),
    paid_at                  TEXT,
    transferred_at           TEXT
);
CREATE INDEX IF NOT EXISTS idx_campaign_pilot ON pilot_campaigns(pilot_user_id, status);
CREATE INDEX IF NOT EXISTS idx_contrib_campaign ON campaign_contributions(campaign_id, status);
CREATE INDEX IF NOT EXISTS idx_contrib_session ON campaign_contributions(stripe_session_id);

-- Blocages entre utilisateurs : la personne bloquee ne peut plus ecrire au
-- bloqueur ni deposer de devis sur ses missions (exigence Google Play UGC).
CREATE TABLE IF NOT EXISTS user_blocks (
    blocker_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    blocked_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (blocker_user_id, blocked_user_id)
);
CREATE INDEX IF NOT EXISTS idx_blocks_blocked ON user_blocks(blocked_user_id);

-- Partenaires (ecoles, assureurs, boutiques, associations, medias...) geres
-- par l'admin. La section publique /partenaires n'apparait qu'a partir du
-- premier partenaire actif.
CREATE TABLE IF NOT EXISTS partners (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'other',   -- insurance | training | shop | association | media | technology | institution | other
    url         TEXT,
    logo_path   TEXT,                             -- uploads/partner_<id>_<ts>.<ext> (servi par /media)
    blurb       TEXT,                             -- une phrase, en francais
    blurb_en    TEXT,
    blurb_es    TEXT,
    country     TEXT,
    city        TEXT,
    is_active   INTEGER NOT NULL DEFAULT 0,       -- 0 = prepare en coulisses, invisible du public
    sort_order  INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT
);

-- Signalements (profil, mission, conversation) examines par l'admin.
CREATE TABLE IF NOT EXISTS reports (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    reporter_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    target_type      TEXT NOT NULL,           -- user | mission | thread
    target_id        INTEGER NOT NULL,        -- id du profil, de la mission, ou de la mission du fil
    target_user_id   INTEGER REFERENCES users(id) ON DELETE SET NULL,  -- personne visee
    reason           TEXT NOT NULL,           -- spam | scam | harassment | inappropriate | fake | other
    details          TEXT,
    status           TEXT NOT NULL DEFAULT 'open',   -- open | handled | dismissed
    handled_at       TEXT,
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_reports_status ON reports(status, created_at);

-- Opportunites (appels d'offres publics repris de donnees ouvertes, cf. opportunities.py)
CREATE TABLE IF NOT EXISTS opportunities (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    source        TEXT NOT NULL,                  -- canadabuys | seao
    source_ref    TEXT NOT NULL,                  -- identifiant chez la source
    kind          TEXT NOT NULL DEFAULT 'tender', -- tender | job
    title_fr      TEXT NOT NULL,
    title_en      TEXT NOT NULL,
    summary_fr    TEXT NOT NULL DEFAULT '',       -- 400 caracteres max, jamais l'avis complet
    summary_en    TEXT NOT NULL DEFAULT '',
    org           TEXT NOT NULL DEFAULT '',       -- organisme / donneur d'ouvrage
    country       TEXT NOT NULL DEFAULT 'Canada',
    region        TEXT NOT NULL DEFAULT 'Canada', -- province de reference ou 'Canada'
    regions_raw   TEXT NOT NULL DEFAULT '',
    city          TEXT NOT NULL DEFAULT '',
    url_fr        TEXT NOT NULL,                  -- lien vers l'avis d'origine
    url_en        TEXT,
    notice_type   TEXT NOT NULL DEFAULT '',
    category      TEXT NOT NULL DEFAULT '',       -- services | goods | construction
    i18n          TEXT NOT NULL DEFAULT '',       -- JSON {titles: {lang: titre}, urls: {lang: url}} (TED)
    link_checked_at TEXT,                          -- derniere verification du lien (verify_links)
    link_status   INTEGER,                        -- code HTTP obtenu
    specialties   TEXT NOT NULL DEFAULT '',       -- CSV codes MISSION_TYPES
    published_at  TEXT,
    closes_at     TEXT,
    status        TEXT NOT NULL DEFAULT 'published', -- published | closed | hidden (admin)
    first_seen_at TEXT NOT NULL,
    last_seen_at  TEXT NOT NULL,
    UNIQUE(source, source_ref)
);
CREATE INDEX IF NOT EXISTS idx_opp_status_close ON opportunities(status, closes_at);

-- ---------------------------------------------------------------------------
-- AubeBeacon : balises de telemetrie posees sur les drones.
-- Source unique du DDL : beacon/schema.py (repris par db.run_migrations pour
-- la prod existante) ; cette copie sert aux bases neuves et a la lecture.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS beacon_devices (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    device_uid        TEXT NOT NULL UNIQUE,            -- AUBE-BCN-000001 (imprimé sur la balise)
    owner_user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    drone_id          INTEGER REFERENCES pilot_drones(id) ON DELETE SET NULL,
    label             TEXT,                            -- nom donné par le pilote
    token_hash        TEXT NOT NULL,                   -- HMAC-SHA256 du jeton, jamais le jeton
    token_rotated_at  TEXT,
    enabled           INTEGER NOT NULL DEFAULT 1,      -- 0 = désactivée : toute télémétrie refusée
    firmware_version  TEXT,
    last_seen_at      TEXT,                            -- dernier paquet accepté (ISO 8601 UTC)
    last_ip           TEXT,
    last_state        TEXT,                            -- dernier état de vol annoncé
    last_telemetry_id INTEGER,                         -- dernier point positionné (position connue)
    last_battery      INTEGER,
    last_signal_dbm   INTEGER,
    last_network_type TEXT,
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at        TEXT
);
CREATE INDEX IF NOT EXISTS idx_beacon_devices_owner ON beacon_devices(owner_user_id);
CREATE INDEX IF NOT EXISTS idx_beacon_devices_drone ON beacon_devices(drone_id);
CREATE TABLE IF NOT EXISTS beacon_flights (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id               INTEGER NOT NULL REFERENCES beacon_devices(id) ON DELETE CASCADE,
    drone_id                INTEGER REFERENCES pilot_drones(id) ON DELETE SET NULL,
    owner_user_id           INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status                  TEXT NOT NULL DEFAULT 'PREPARING', -- PREPARING | ACTIVE | FINISHED | ABORTED
    takeoff_at              TEXT,
    landing_at              TEXT,
    duration_s              INTEGER,
    distance_m              REAL,
    max_speed_mps           REAL,
    max_relative_altitude_m REAL,
    points                  INTEGER NOT NULL DEFAULT 0,
    last_lat                REAL,
    last_lng                REAL,
    last_point_at           TEXT,
    created_at              TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at              TEXT
);
CREATE INDEX IF NOT EXISTS idx_beacon_flights_device ON beacon_flights(device_id, status);
CREATE INDEX IF NOT EXISTS idx_beacon_flights_owner ON beacon_flights(owner_user_id, takeoff_at);
CREATE TABLE IF NOT EXISTS beacon_telemetry (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id            INTEGER NOT NULL REFERENCES beacon_devices(id) ON DELETE CASCADE,
    flight_id            INTEGER REFERENCES beacon_flights(id) ON DELETE SET NULL,
    packet_id            TEXT NOT NULL,                -- identifiant posé par la balise (idempotence)
    device_timestamp     TEXT,                         -- horloge de la balise, NULL avant le premier fix
    server_timestamp     TEXT NOT NULL,                -- réception serveur (ISO 8601 UTC)
    latitude             REAL NOT NULL,
    longitude            REAL NOT NULL,
    gnss_altitude_m      REAL,                         -- ellipsoïde/MSL du récepteur : PAS une hauteur sol
    barometric_altitude_m REAL,
    relative_altitude_m  REAL,                         -- par rapport au point de décollage (baro calibré au sol)
    speed_mps            REAL,
    heading_deg          REAL,
    satellites           INTEGER,
    gnss_fix             INTEGER NOT NULL DEFAULT 0,
    network_type         TEXT,                         -- LTE-M | NB-IoT | ...
    network_signal_dbm   INTEGER,
    battery_percent      INTEGER,
    flight_state         TEXT NOT NULL,
    flags                TEXT,                         -- anomalies : jump (saut impossible), late (rejeu)
    UNIQUE(device_id, packet_id)
);
CREATE INDEX IF NOT EXISTS idx_beacon_telemetry_device_time ON beacon_telemetry(device_id, server_timestamp);
CREATE INDEX IF NOT EXISTS idx_beacon_telemetry_flight ON beacon_telemetry(flight_id, id);
CREATE TABLE IF NOT EXISTS beacon_device_events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id  INTEGER REFERENCES beacon_devices(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,      -- created | token_rotated | enabled | disabled | attached | detached | auth_failed | first_seen | deleted
    detail     TEXT,
    ip         TEXT,
    user_id    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_beacon_events_device ON beacon_device_events(device_id, id);
CREATE TABLE IF NOT EXISTS beacon_retired_uids (
    device_uid TEXT PRIMARY KEY,   -- AUBE-BCN-000001
    retired_at TEXT NOT NULL       -- suppression (ISO 8601 UTC)
);

CREATE TABLE IF NOT EXISTS beacon_read_tokens (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_user_id INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    token_hash    TEXT NOT NULL UNIQUE,   -- HMAC-SHA256 du jeton, jamais le jeton
    created_at    TEXT NOT NULL,
    last_used_at  TEXT                    -- dernière lecture (mis à jour au plus une fois par minute)
);

-- Crédits par transfert et débits par retrait.
CREATE TABLE IF NOT EXISTS stripe_commissions (
    reference TEXT PRIMARY KEY,
    currency TEXT NOT NULL,
    cents INTEGER NOT NULL,
    payout_id TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Aperçu du site web d'un membre sur sa fiche (site_preview.py).
CREATE TABLE IF NOT EXISTS site_previews (
    pilot_user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    url           TEXT NOT NULL,                    -- adresse donnee par le membre
    final_url     TEXT,                             -- apres redirections
    title         TEXT,
    description   TEXT,
    image_name    TEXT,                             -- site_u<id>_<hasard>.webp dans UPLOAD_DIR
    can_embed     INTEGER NOT NULL DEFAULT 0,       -- le site accepte d'etre affiche dans la fiche
    status        TEXT NOT NULL DEFAULT 'pending',  -- pending | ok | error
    error         TEXT,
    captured_at   TEXT,
    updated_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Le Hangar (hangar.py) : décor 3D choisi par le pilote, et ses projets.
CREATE TABLE IF NOT EXISTS hangars (
    user_id    INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    name       TEXT NOT NULL DEFAULT '',
    style      TEXT NOT NULL DEFAULT 'arche',
    wall       TEXT NOT NULL DEFAULT 'blanc',
    floor      TEXT NOT NULL DEFAULT 'beton',
    light      TEXT NOT NULL DEFAULT 'aube',
    is_public  INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS hangar_items (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,                    -- drone | app | site | course | other
    title      TEXT NOT NULL,
    note       TEXT NOT NULL DEFAULT '',         -- privée : jamais sur la page publique
    url        TEXT NOT NULL DEFAULT '',
    status     TEXT NOT NULL DEFAULT 'idea',     -- idea | building | done
    is_public  INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_hangar_items_user ON hangar_items(user_id);

-- Recrutement gratuit (job_posts.py) : candidatures aux offres déposées, et invitations.
CREATE TABLE IF NOT EXISTS job_applications (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    opp_id     INTEGER NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    message    TEXT NOT NULL DEFAULT '',
    status     TEXT NOT NULL DEFAULT 'new',      -- new | shortlisted | declined | hired
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(opp_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_job_applications_user ON job_applications(user_id);
CREATE TABLE IF NOT EXISTS job_invitations (
    opp_id     INTEGER NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    pilot_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (opp_id, pilot_id)
);

-- Projets de drones partagés (projects.py).
CREATE TABLE IF NOT EXISTS projects (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    summary     TEXT NOT NULL DEFAULT '',
    category    TEXT NOT NULL DEFAULT 'other',
    readme      TEXT NOT NULL DEFAULT '',         -- Markdown, sans HTML
    licence     TEXT NOT NULL DEFAULT 'cc-by-4.0',
    cover       TEXT NOT NULL DEFAULT '',
    is_public   INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT 'ok',       -- ok | hidden (retiré par l'équipe)
    copied_from INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS project_versions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    number     INTEGER NOT NULL,
    name       TEXT NOT NULL,
    notes      TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(project_id, number)
);
CREATE TABLE IF NOT EXISTS project_files (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id INTEGER NOT NULL REFERENCES project_versions(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    sha256     TEXT NOT NULL,                     -- DATA_DIR/projects/<ab>/<sha256>
    size       INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS project_stars (
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (project_id, user_id)
);
CREATE TABLE IF NOT EXISTS project_comments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    body       TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_projects_owner ON projects(owner_id);
CREATE INDEX IF NOT EXISTS idx_project_files_version ON project_files(version_id);
CREATE INDEX IF NOT EXISTS idx_project_files_sha ON project_files(sha256);
CREATE INDEX IF NOT EXISTS idx_project_comments_project ON project_comments(project_id);
