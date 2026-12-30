"""Opportunités : appels d'offres publics repris de données ouvertes.

Les dates de clôture des fixtures sont en 2099 : la collecte ferme les avis
échus (expire) et les pages ne montrent que ceux encore ouverts, en les
comparant au jour réel. Une clôture proche faisait échouer le test de
collecte à partir de ce jour-là (avis SEAO clos le 2026-09-24).
"""
import json

import opportunities as opp

CSV = '﻿"title-titre-eng","title-titre-fra","referenceNumber-numeroReference","publicationDate-datePublication","tenderClosingDate-appelOffresDateCloture","regionsOfDelivery-regionsLivraison-fra","contractingEntityName-nomEntitContractante-fra","contractingEntityAddressCity-entiteContractanteAdresseVille-fra","noticeType-avisType-fra","tenderDescription-descriptionAppelOffres-eng","tenderDescription-descriptionAppelOffres-fra","gsinDescription-nibsDescription-fra","unspscDescription-eng"\n' \
      '"Aerial LiDAR survey","Levé LiDAR aéroporté","cb-26-1","2026-09-10","2099-10-15T14:00:00","*Canada\n*Québec (sauf RCN)","Ressources naturelles Canada","Sherbrooke","Demande de propositions","Acquisition of airborne lidar data over the region. ' + "x" * 600 + '","Acquisition de données lidar aéroportées sur la région.","",""\n' \
      '"Office chairs","Chaises de bureau","cb-26-2","2026-09-10","2099-10-15T14:00:00","*Ontario","SPAC","Ottawa","Demande de propositions","Chairs","Chaises","",""\n'


def test_parse_canadabuys_filtre_et_resume():
    items = opp.parse_canadabuys(CSV)
    assert [i["source_ref"] for i in items] == ["cb-26-1"]
    it = items[0]
    assert it["region"] == "Québec" and it["regions_raw"] == "Canada, Québec (sauf RCN)"
    assert it["closes_at"] == "2099-10-15" and it["published_at"] == "2026-09-10"
    assert it["url_fr"].endswith("/appels-d-offres/cb-26-1") and "/en/" in it["url_en"]
    assert it["specialties"] == "topographie"
    assert len(it["summary_en"]) <= opp.SUMMARY_CHARS + 1 and it["summary_en"].endswith("…")


def test_normalize_region():
    assert opp.normalize_region("*Canada\n*Ontario (sauf RCN)")[0] == "Ontario"
    assert opp.normalize_region("*Agassiz\n*Colombie-Britannique")[0] == "Colombie-Britannique"
    assert opp.normalize_region("*Wainwright")[0] == "Alberta"
    assert opp.normalize_region("*Canada")[0] == "Canada"
    assert opp.normalize_region("QC")[0] == "Québec"


def _seao_payload():
    return {"releases": [
        {"ocid": "ocds-1", "tag": ["tender"], "date": "2026-09-08T14:00:00-04:00",
         "buyer": {"name": "Ministère des Ressources naturelles"},
         "parties": [{"name": "MRNF", "roles": ["buyer"], "address": {"locality": "Québec", "region": "QC"}}],
         "tender": {"title": "Levés laser aéroporté (Lidar) et photogrammétrie", "status": "active",
                    "tenderPeriod": {"startDate": "2026-09-08", "endDate": "2099-09-24T12:00:00-04:00"},
                    "documents": [{"url": "https://seao.gouv.qc.ca/avis/1"}], "items": [{"description": "Services de levés"}]}},
        {"ocid": "ocds-2", "tag": ["tenderUpdate"], "tender": {"title": "Location drones", "status": "complete", "items": []}},
        {"ocid": "ocds-3", "tag": ["tender"], "tender": {"title": "Implants orthopédiques", "status": "active", "items": []}},
    ]}


def test_parse_seao():
    items, closed = opp.parse_seao(_seao_payload())
    assert [i["source_ref"] for i in items] == ["ocds-1"] and closed == ["ocds-2"]
    it = items[0]
    assert it["region"] == "Québec" and it["city"] == "Québec" and it["closes_at"] == "2099-09-24"
    assert it["url_fr"] == "https://seao.gouv.qc.ca/avis/1" and "3d" in it["specialties"]


AU_XML = b"""<rss><channel><item><title>DAF-2026-44: Aerial LiDAR survey of floodplains</title><link>https://www.tenders.gov.au/Atm/Show/ae88</link><description>&lt;p&gt;Agency: Department of Agriculture. Capture airborne LiDAR and orthophoto imagery by drone over New South Wales floodplains. Close Date: 15-Oct-2099 2:00 pm&lt;/p&gt;</description><pubDate>Tue, 25 Aug 2026 00:00:00 GMT</pubDate></item>
<item><title>DFAT-1111: Mid-Term Review</title><link>https://www.tenders.gov.au/Atm/Show/x</link><description>evaluation team</description></item></channel></rss>"""
NZ_XML = b"""<rss xmlns:dc="http://purl.org/dc/elements/1.1/"><channel><item><title>RFP 2026-77 Drone inspection of bridges</title><link>https://www.gets.govt.nz//NZTA/ExternalTenderDetails.htm?id=34580891</link><description>&lt;table&gt;&lt;tr&gt;&lt;td&gt;Organisation: &lt;/td&gt;&lt;td&gt;Waka Kotahi&lt;/td&gt;&lt;/tr&gt;&lt;tr&gt;&lt;td&gt;Close date: &lt;/td&gt;&lt;td&gt;Thursday, 15 October 2099 4:00 PM&lt;/td&gt;&lt;/tr&gt;&lt;tr&gt;&lt;td&gt;Region: &lt;/td&gt;&lt;td&gt;Canterbury&lt;/td&gt;&lt;/tr&gt;&lt;tr&gt;&lt;td&gt;Overview: &lt;/td&gt;&lt;td&gt;UAV-based inspection of 40 bridges with photogrammetry deliverables.&lt;/td&gt;&lt;/tr&gt;&lt;/table&gt;</description><dc:date>2026-08-03T20:00:00Z</dc:date></item></channel></rss>"""


JB_EN = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xml:lang="en"><title><![CDATA[drone - Job Bank]]></title>
<entry><title type="html"><![CDATA[drone technician]]></title><link rel="alternate" type="text/html" href="https://www.jobbank.gc.ca/jobsearch/jobposting/50315643"/><id>https://www.jobbank.gc.ca/jobsearch/jobSearchRSSfeed?id=3670001</id><updated>2026-09-18T20:19:00Z</updated>
<summary type="html"><![CDATA[<strong>Job number:</strong> 3670001<br /><strong>Location:</strong> Saint-Hubert (QC)  <br /><strong>Employer:</strong> Drones Aube Inc.<br /><strong>Salary:</strong> $32.00 hourly]]></summary></entry>
<entry><title type="html"><![CDATA[land survey technician]]></title><link rel="alternate" type="text/html" href="https://www.jobbank.gc.ca/jobsearch/jobposting/50329244"/><updated>2026-09-20T20:06:00Z</updated>
<summary type="html"><![CDATA[<strong>Job number:</strong> 3677210<br /><strong>Location:</strong> Alma (QC)  <br /><strong>Employer:</strong> Arpentage GTG Inc<br /><strong>Salary:</strong> $1,851.60 weekly]]></summary></entry>
<entry><title type="html"><![CDATA[unmanned aerial vehicle (UAV) technician]]></title><link rel="alternate" type="text/html" href="https://www.jobbank.gc.ca/jobsearch/jobposting/50301957"/><updated>2026-09-17T10:00:00Z</updated>
<summary type="html"><![CDATA[<strong>Job number:</strong> 3660002<br /><strong>Location:</strong> Various locations<br /><strong>Employer:</strong> SkyOps Ltd.<br /><strong>Salary:</strong> $70,000.00 annually]]></summary></entry>
</feed>"""
JB_FR = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xml:lang="fr">
<entry><title type="html"><![CDATA[technicien/technicienne de drones]]></title><link rel="alternate" type="text/html" href="https://www.guichetemplois.gc.ca/jobsearch/jobposting/50315643"/><updated>2026-09-18T20:19:00Z</updated>
<summary type="html"><![CDATA[<strong>Numéro de l’offre :</strong> 3670001<br /><strong>Emplacement :</strong> Saint-Hubert (QC)  <br /><strong>Employeur :</strong> Drones Aube Inc.<br /><strong>Salaire :</strong> 32,00 $ de l'heure]]></summary></entry>
</feed>""".encode("utf-8")


def _adzuna_payload():
    return {"count": 3, "results": [
        {"id": "5001", "title": "Drone Pilot / Surveyor", "description": "Fly RPAS for LiDAR and photogrammetry surveys across Alberta. " * 3,
         "created": "2026-09-19T08:00:00Z", "redirect_url": "https://www.adzuna.ca/land/ad/5001?se=x",
         "company": {"display_name": "Prairie Geomatics"}, "location": {"display_name": "Calgary, Alberta", "area": ["Canada", "Alberta", "Calgary"]},
         "contract_type": "permanent", "contract_time": "full_time", "salary_min": 65000, "salary_max": 80000, "salary_is_predicted": "0"},
        {"id": "5002", "title": "Counter-drone systems engineer", "description": "C-UAS radar", "created": "2026-09-19T08:00:00Z",
         "redirect_url": "https://www.adzuna.ca/land/ad/5002", "company": {"display_name": "X"}, "location": {"area": ["Canada"]}},
        {"id": "5003", "title": "Warehouse associate", "description": "Pack drones for shipping. Drones drones.", "created": "2026-09-19T08:00:00Z",
         "redirect_url": "https://www.adzuna.ca/land/ad/5003", "company": {"display_name": "Y"}, "location": {"area": ["Canada", "Ontario"]}},
        {"id": "5004", "title": "Oracle Retail SIOCS/MFCS/RPAS – Technical Lead", "description": "", "created": "2026-09-19T08:00:00Z",
         "redirect_url": "https://www.adzuna.ca/land/ad/5004", "company": {"display_name": "Z"}, "location": {"area": ["Canada"]}},
        {"id": "5005", "title": "Electronics Design Engineer Interceptor C‑UAS", "description": "", "created": "2026-09-19T08:00:00Z",
         "redirect_url": "https://www.adzuna.ca/land/ad/5005", "company": {"display_name": "Z"}, "location": {"area": ["Canada"]}},
    ]}


def test_parse_emplois_jobbank_et_adzuna():
    items = opp.parse_jobbank(opp._atom_entries(JB_EN), opp._atom_entries(JB_FR))
    assert [i["source_ref"] for i in items] == ["50301957", "50315643"]   # l'arpenteur sans drone est écarté
    it = items[1]
    assert it["kind"] == "job" and it["title_fr"] == "Technicien/technicienne de drones" and it["title_en"] == "Drone technician"
    assert it["region"] == "Québec" and it["city"] == "Saint-Hubert" and it["org"] == "Drones Aube Inc."
    assert it["summary_fr"] == "Salaire : 32,00 $ de l'heure" and it["summary_en"] == "Salary: $32.00 hourly"
    assert it["url_fr"].startswith("https://www.guichetemplois.gc.ca/") and it["url_en"].startswith("https://www.jobbank.gc.ca/")
    assert it["published_at"] == "2026-09-18" and it["closes_at"] == "2026-10-18"
    # sans entrée française : titre anglais des deux côtés, lien FR déduit du numéro
    assert items[0]["title_fr"] == items[0]["title_en"] and items[0]["region"] == "Canada" and "guichetemplois" in items[0]["url_fr"]

    jobs = opp.parse_adzuna(_adzuna_payload(), "Canada")
    assert [j["source_ref"] for j in jobs] == ["5001"]   # anti-drone (C-UAS, trait insécable), corps seul, RPAS d'Oracle : écartés
    j = jobs[0]
    assert j["region"] == "Alberta" and j["city"] == "Calgary" and j["org"] == "Prairie Geomatics"
    assert j["notice_type"] == "permanent, full time" and j["summary_fr"].endswith("(65,000–80,000)")
    assert "topographie" in j["specialties"] and j["closes_at"] == "2026-10-19"


GH_ZIPLINE = json.dumps({"jobs": [
    {"id": 1, "title": "Drone Maintenance Technician", "location": {"name": "Pea Ridge, Arkansas, USA"}, "absolute_url": "https://www.zipline.com/open-roles/1", "first_published": "2026-09-14T10:00:00-04:00"},
    {"id": 2, "title": "Flight Test Operator, Amarillo", "location": {"name": "Amarillo, Texas, USA"}, "absolute_url": "https://www.zipline.com/open-roles/2", "first_published": "2026-09-03T10:00:00-04:00"},
    {"id": 3, "title": "Account Executive", "location": {"name": "Houston, Texas, USA"}, "absolute_url": "https://www.zipline.com/open-roles/3", "first_published": "2026-08-18T10:00:00-04:00"},
    {"id": 4, "title": "Business Operations Lead", "location": {"name": "South San Francisco, California, USA"}, "absolute_url": "https://www.zipline.com/open-roles/4", "first_published": "2026-08-18T10:00:00-04:00"},
    {"id": 5, "title": "Flight Operations Specialist", "location": {"name": "Kigali, Rwanda"}, "absolute_url": "https://www.zipline.com/open-roles/5", "first_published": "2026-09-01T10:00:00-04:00"},
]}).encode("utf-8")
TT_DELAIR = b"""<?xml version="1.0" encoding="UTF-8"?><rss version="2.0" xmlns:tt="https://teamtailor.com/locations"><channel><title>Delair</title>
<item><title>T\xc3\xa9l\xc3\xa9pilote Drone \xe2\x80\x93 Responsable Formation H/F</title><pubDate>Fri, 11 Sep 2026 16:31:59 +0200</pubDate><link>https://delair.teamtailor.com/jobs/8367931-telepilote</link><remoteStatus>onsite</remoteStatus><guid>2ef3ef1f</guid><tt:locations><tt:location><tt:name>Toulouse</tt:name><tt:city>Lab\xc3\xa8ge</tt:city><tt:country>France</tt:country></tt:location></tt:locations></item>
<item><title>Key Account Manager for Security and Defense H/F</title><pubDate>Wed, 16 Sep 2026 17:14:40 +0200</pubDate><link>https://delair.teamtailor.com/jobs/8390613-kam</link><remoteStatus>onsite</remoteStatus><guid>194609e7</guid></item>
</channel></rss>"""
LV_SHIELD = json.dumps([
    {"id": "a1", "text": "Drone Operator (R5145)", "categories": {"location": "Kyiv", "commitment": "International EOR"}, "country": "UA", "hostedUrl": "https://jobs.lever.co/shieldai/a1", "createdAt": 1781000000000},
    {"id": "a2", "text": "Flight Test Engineer", "categories": {"location": "Dallas, Texas"}, "country": "US", "hostedUrl": "https://jobs.lever.co/shieldai/a2", "createdAt": 1781000000000},
]).encode("utf-8")


def _usajobs_payload():
    return {"SearchResult": {"SearchResultItems": [
        {"MatchedObjectId": "830001", "MatchedObjectDescriptor": {
            "PositionID": "USDA-1", "PositionTitle": "Unmanned Aircraft Systems (UAS) Pilot", "PositionURI": "https://www.usajobs.gov:443/job/830001",
            "PositionLocationDisplay": "Boise, Idaho", "PositionLocation": [{"CityName": "Boise, Idaho", "CountrySubDivisionCode": "Idaho"}],
            "OrganizationName": "Forest Service", "DepartmentName": "Department of Agriculture",
            "PublicationStartDate": "2026-09-15", "ApplicationCloseDate": "2026-10-06",
            "PositionSchedule": [{"Name": "Full-time"}], "PositionOfferingType": [{"Name": "Permanent"}],
            "PositionRemuneration": [{"MinimumRange": "59966.0", "MaximumRange": "77955.0", "RateIntervalCode": "PA"}],
            "UserArea": {"Details": {"JobSummary": "This position serves as a UAS pilot supporting wildfire operations and aerial mapping missions."}}}},
        {"MatchedObjectId": "830002", "MatchedObjectDescriptor": {"PositionID": "X-2", "PositionTitle": "Budget Analyst", "PositionURI": "https://www.usajobs.gov/job/830002",
            "PositionLocation": [], "OrganizationName": "X", "PublicationStartDate": "2026-09-15", "UserArea": {"Details": {"JobSummary": "drone drone"}}}},
    ]}}


def test_parse_emplois_usajobs_et_pages_carrieres():
    jobs = opp.parse_usajobs(_usajobs_payload())
    assert [j["source_ref"] for j in jobs] == ["830001"]   # « drone » dans le résumé seul : écarté
    j = jobs[0]
    assert j["country"] == "États-Unis" and j["region"] == "Idaho" and j["org"] == "Forest Service"
    assert j["closes_at"] == "2026-10-06" and "feux_foret" in j["specialties"]
    assert j["summary_en"].endswith("(59,966–77,955 USD a year)") and j["summary_fr"].endswith("(59,966–77,955 USD par an)")
    assert j["notice_type"] == "Full-time, Permanent"
    assert j["url_fr"] == "https://www.usajobs.gov/job/830001"   # le :443 de l'API est retiré
    assert j["city"] == "Boise"   # « Boise, Idaho » : la province est déjà dans l'étiquette

    z = opp.parse_employer_board("greenhouse", GH_ZIPLINE, "zipline", "Zipline", False, "États-Unis")
    assert [i["title_en"] for i in z] == ["Drone Maintenance Technician", "Flight Test Operator, Amarillo", "Flight Operations Specialist"]
    assert z[0]["region"] == "Arkansas" and z[0]["city"] == "Pea Ridge" and z[0]["source_ref"] == "zipline:1" and z[0]["closes_at"] is None
    assert z[2]["country"] == "Rwanda" and z[2]["org"] == "Zipline"
    d = opp.parse_employer_board("teamtailor", TT_DELAIR, "delair", "Delair", False, "France")
    assert len(d) == 1 and d[0]["title_fr"].startswith("Télépilote Drone") and d[0]["country"] == "France" and d[0]["city"] == "Labège"
    assert d[0]["published_at"] == "2026-09-11" and d[0]["notice_type"] == "onsite"
    sh = opp.parse_employer_board("lever", LV_SHIELD, "shieldai", "Shield AI", True, "États-Unis")
    assert [(i["title_en"], i["country"], i["city"]) for i in sh] == [("Drone Operator (R5145)", "Ukraine", "Kyiv")]   # strict : « Flight Test Engineer » ne parle pas de drone


def _secop_rows():
    return [{"nombre_del_procedimiento": "LEVANTAMIENTO TOPOGRAFICO CON DRON Y FOTOGRAMETRIA", "descripci_n_del_procedimiento": "Levantamiento aereo con dron RTK",
             "id_del_proceso": "CO1.REQ.1", "entidad": "ALCALDIA DE MEDELLIN", "departamento_entidad": "Antioquia", "ciudad_entidad": "Medellín",
             "urlproceso": {"url": "https://community.secop.gov.co/Public/Tendering/OpportunityDetail/Index?noticeUID=CO1.NTC.1"},
             "modalidad_de_contratacion": "Mínima cuantía", "fecha_de_publicacion_del": "2026-09-10T00:00:00.000", "fecha_de_recepcion_de": "2099-09-25T00:00:00.000"},
            {"nombre_del_procedimiento": "COMPRA DE SILLAS", "descripci_n_del_procedimiento": "sillas", "id_del_proceso": "CO1.REQ.2", "urlproceso": {"url": "x"}}]


def test_parse_sources_monde():
    au = opp.parse_austender(opp._rss_items(AU_XML))
    assert len(au) == 1 and au[0]["closes_at"] == "2099-10-15" and au[0]["region"] == "New South Wales" and au[0]["org"] == "Department of Agriculture"
    nz = opp.parse_gets(opp._rss_items(NZ_XML))
    assert len(nz) == 1 and nz[0]["closes_at"] == "2099-10-15" and nz[0]["region"] == "Canterbury" and nz[0]["url_fr"].startswith("https://www.gets.govt.nz/NZTA/")
    co = opp.parse_secop(_secop_rows())
    assert len(co) == 1 and co[0]["region"] == "Antioquia" and co[0]["closes_at"] == "2099-09-25" and "topographie" in co[0]["specialties"]
    us = opp.parse_samgov({"opportunitiesData": [{"noticeId": "abc", "title": "UAS LiDAR mapping services", "active": "Yes", "responseDeadLine": "2026-10-01",
                                                 "uiLink": "https://sam.gov/opp/abc/view", "fullParentPathName": "DEPT OF THE INTERIOR.BLM", "placeOfPerformance": {"state": {"code": "CO"}}}]})
    assert len(us) == 1 and us[0]["region"] == "Colorado" and us[0]["country"] == "États-Unis"


def _ted_notices():
    html = {k: f"https://ted.europa.eu/{v}/notice/-/detail/604138-2026" for k, v in
            (("ENG", "en"), ("FRA", "fr"), ("DEU", "de"))}
    return [
        {"publication-number": "604138-2026", "buyer-country": ["DEU"], "publication-date": "2026-09-02+02:00",
         "deadline-receipt-tender-date-lot": ["2099-10-07+02:00"], "notice-type": "cn-standard",
         "notice-title": {"eng": "Germany – Surveying instruments – LiDAR-Sensorpaket", "fra": "Allemagne – Instruments de géodésie – LiDAR-Sensorpaket", "deu": "Deutschland – Vermessungsinstrumente – LiDAR-Sensorpaket"},
         "buyer-name": {"deu": ["Christian-Albrechts-Universität zu Kiel"]}, "description-lot": {"deu": ["LiDAR-Sensorpaket für Drohnenbefliegung"]},
         "links": {"html": html}},
        {"publication-number": "600001-2026", "buyer-country": ["ESP"], "notice-title": {"eng": "Spain – Office chairs – Sillas"}, "buyer-name": {"spa": ["X"]}, "links": {"html": {}}},
    ]


def _boamp_records():
    return [
        {"idweb": "26-90001", "objet": "Relevé photogrammétrique du littoral par drone", "nomacheteur": "Métropole de Lyon",
         "dateparution": "2026-09-10", "datelimitereponse": "2099-10-20T12:00:00+00:00", "code_departement": ["69"],
         "nature_libelle": "Avis de marché", "type_marche": ["SERVICES"], "url_avis": "https://www.boamp.fr/pages/avis/?q=idweb:26-90001",
         "descripteur_libelle": ["Topographie"], "resume": "Acquisition d'orthophotos par drone sur le littoral."},
        {"idweb": "26-90002", "objet": "Spectacle pyrotechnique", "nomacheteur": "Mairie", "code_departement": ["06"], "resume": "Feu d'artifice"},
    ]


def _uk_releases():
    return [
        {"ocid": "ocds-b5fd17-uk1", "date": "2026-09-05T10:00:00Z", "buyer": {"name": "Environment Agency"},
         "tender": {"title": "Drone survey of coastal defences", "description": "Aerial survey by UAV with LiDAR and photogrammetry outputs.",
                    "status": "active", "tenderPeriod": {"endDate": "2099-10-15T12:00:00Z"}, "mainProcurementCategory": "services",
                    "items": [{"deliveryAddresses": [{"region": "UKK South West", "locality": "Exeter"}]}],
                    "documents": [{"url": "https://www.contractsfinder.service.gov.uk/Notice/uk1"}]}},
        {"ocid": "ocds-b5fd17-uk2", "buyer": {"name": "Council"}, "tender": {"title": "Taxi services", "description": "Cars", "status": "active"}},
    ]


def test_parse_sources_europe():
    ted = opp.parse_ted(_ted_notices())
    assert len(ted) == 1 and ted[0]["country"] == "Allemagne" and ted[0]["title_fr"] == "LiDAR-Sensorpaket"
    assert ted[0]["titles"]["de"] == "LiDAR-Sensorpaket" and ted[0]["urls"]["de"].endswith("/de/notice/-/detail/604138-2026")
    assert ted[0]["closes_at"] == "2099-10-07" and "topographie" in ted[0]["specialties"]
    bo = opp.parse_boamp(_boamp_records())
    assert len(bo) == 1 and bo[0]["region"] == "Auvergne-Rhône-Alpes" and bo[0]["closes_at"] == "2099-10-20" and bo[0]["category"] == "services"
    uk = opp.parse_contractsfinder(_uk_releases())
    assert len(uk) == 1 and uk[0]["region"] == "South West" and uk[0]["city"] == "Exeter" and uk[0]["country"] == "Royaume-Uni"


def _monde_vide(url):
    """Réponse vide des portails d'opportunities_monde (essayés dans test_opportunities_monde.py)."""
    if url.startswith("https://procurement-notices.undp.org/"):
        return b"<rdf></rdf>"
    if "ezamowienia.gov.pl" in url:
        return b"[]"
    if any(h in url for h in ("pncp.gov.br", "tenderned.nl", "simap.ch", "search.worldbank.org")):
        return b"{}"
    return None


def test_collecte_page_dashboard_admin_et_digest(client, auth_client, make_user, monkeypatch):
    import db, services, mailer
    from config import DATA_DIR
    monkeypatch.setattr(opp, "STATE_FILE", DATA_DIR + "/opp_state_test.json")
    resources = {"result": {"resources": [{"name": "hebdo_20260907_20260913.json", "url": "seao://hebdo"}]}}
    def fake_fetch(url, timeout=120):
        if url == opp.CANADABUYS_CSV:
            return CSV.encode("utf-8")
        if url == opp.SEAO_PACKAGE:
            return json.dumps(resources).encode("utf-8")
        if url == "seao://hebdo":
            return json.dumps(_seao_payload()).encode("utf-8")
        if url.startswith("https://boamp-datadila.opendatasoft.com/"):
            return json.dumps({"results": _boamp_records()}).encode("utf-8")
        if url.startswith("https://www.contractsfinder.service.gov.uk/"):
            return json.dumps({"releases": _uk_releases(), "links": {}}).encode("utf-8")
        if url == opp.AUSTENDER_RSS:
            return AU_XML
        if url == opp.GETS_RSS:
            return NZ_XML
        if url.startswith("https://www.datos.gov.co/"):
            return json.dumps(_secop_rows()).encode("utf-8")
        if url.startswith("https://www.jobbank.gc.ca/jobsearch/feed/"):
            return JB_EN if "searchstring=drone&" in url else b'<feed xmlns="http://www.w3.org/2005/Atom"></feed>'
        if url.startswith("https://www.guichetemplois.gc.ca/jobsearch/feed/"):
            return JB_FR if "searchstring=drone&" in url else b'<feed xmlns="http://www.w3.org/2005/Atom"></feed>'
        if url.startswith("https://api.adzuna.com/"):
            return json.dumps(_adzuna_payload() if "/jobs/ca/" in url and "what_or" in url else {"results": []}).encode("utf-8")
        if url.startswith("https://boards-api.greenhouse.io/v1/boards/flyzipline/"):
            return GH_ZIPLINE
        if url.startswith("https://delair.teamtailor.com/"):
            return TT_DELAIR
        if url.startswith("https://api.lever.co/v0/postings/shieldai"):
            return LV_SHIELD
        if url.startswith("https://volatus.bamboohr.com/"):
            return BH_VOLATUS
        if url.startswith(("https://boards-api.greenhouse.io/", "https://api.ashbyhq.com/", "https://apply.workable.com/")):
            return b'{"jobs": []}'
        if url.startswith("https://api.lever.co/"):
            return b"[]"
        if ".pinpointhq.com/" in url:
            return b'{"data": []}'
        if ".breezy.hr/" in url:
            return b"[]"
        if url.startswith("https://aviant.teamtailor.com/") or url.startswith("https://inspiredflight.bamboohr.com/"):
            return b'<rss><channel></channel></rss>' if "teamtailor" in url else b'{"result": []}'
        if ".teamtailor.com/" in url:
            return b"<rss><channel></channel></rss>"
        if ".bamboohr.com/" in url:
            return b'{"result": []}'
        if ".zohorecruit." in url:
            return b'{"data": []}'
        monde = _monde_vide(url)
        if monde is not None:
            return monde
        if url.startswith("https://jobsearch.api.jobtechdev.se/"):
            return json.dumps(_jobtech_payload() if "q=UAS" in url else {"hits": []}).encode("utf-8")
        if ".jobs.personio.de/" in url:
            return b"<workzag-jobs></workzag-jobs>"
        raise AssertionError(url)
    monkeypatch.setattr(opp, "_fetch", fake_fetch)
    monkeypatch.setattr(opp, "_fetch_headers", lambda url, headers, timeout=60: json.dumps(
        _ba_payload() if "was=Drohnenpilot&" in url and headers.get("X-API-Key") == "jobboerse-jobsuche" else {"ergebnisliste": []}).encode("utf-8"))
    monkeypatch.setattr(opp, "ADZUNA_APP_ID", "id"); monkeypatch.setattr(opp, "ADZUNA_APP_KEY", "key")
    monkeypatch.setattr(opp, "ADZUNA_PAUSE", 0); monkeypatch.setattr(opp, "JOBBANK_PAUSE", 0)
    monkeypatch.setattr(opp._world(), "PNCP_PAUSE", 0)
    monkeypatch.setattr(opp._world(), "_placsp_chunks", lambda url: iter([b"<feed></feed>"]))
    # Offres sans date de fin : fermées JOB_DAYS après leur publication (septembre
    # 2026 dans les fixtures) ; ici, jamais, quel que soit le jour du test.
    monkeypatch.setattr(opp, "JOB_DAYS", 36500)
    monkeypatch.setattr(opp, "_post_json", lambda url, payload, timeout=120: {"notices": _ted_notices(), "totalNoticeCount": 2})
    # Liens : tout répond sauf l'avis SEAO (mort) -> retiré du site.
    monkeypatch.setattr(opp, "link_status", lambda url: 404 if "seao.gouv.qc.ca/avis/1" in url else 200)
    report = opp.collect()
    assert report["canadabuys"]["items"] == 1 and report["seao"]["items"] == 1
    assert report["ted"]["items"] == 1 and report["boamp"]["items"] == 1 and report["contractsfinder"]["items"] == 1
    assert report["austender"]["items"] == 1 and report["gets"]["items"] == 1 and report["secop"]["items"] == 1
    assert "skipped" in report["samgov"]   # pas de clé SAM.gov en test
    assert report["jobbank"] == {"items": 2, "seen": 4, "errors": 0} and report["adzuna"]["items"] == 1
    assert "skipped" in report["usajobs"]   # pas de clé USAJOBS en test
    assert report["employers"]["items"] == 8 and report["employers"]["errors"] == 0 and report["employers"]["closed"] == 0
    assert report["arbeitsagentur"] == {"items": 1, "errors": 0} and report["jobtech"] == {"items": 1, "errors": 0}
    assert report["published"] == 20   # 8 avis + 13 emplois, moins l'avis au lien mort
    # Emplois : page à part, onglet vers les appels d'offres, jamais mélangés
    jobs_html = client.get("/emplois").get_data(as_text=True)
    assert "Technicien/technicienne de drones" in jobs_html and "Drone Pilot / Surveyor" in jobs_html
    assert "Drone Maintenance Technician" in jobs_html and "zipline.com/open-roles/1" in jobs_html and "Télépilote Drone" in jobs_html
    assert "Volatus Aerospace" in jobs_html and "volatus.bamboohr.com/careers/134" in jobs_html
    assert "Levé LiDAR" not in jobs_html and "guichetemplois.gc.ca/jobsearch/jobposting/50315643" in jobs_html
    assert "32,00 $ de l&#39;heure" in jobs_html and 'datetime="2026-09-18"' in jobs_html
    assert 'href="/opportunites"' in jobs_html and 'href="/emplois" class="on"' in jobs_html
    assert "Technicien/technicienne de drones" not in client.get("/opportunites").get_data(as_text=True)
    en_jobs = client.get("/en/emplois?region=Québec").get_data(as_text=True)
    assert "Drone technician" in en_jobs and "jobbank.gc.ca/jobsearch/jobposting/50315643" in en_jobs and "Surveyor" not in en_jobs
    client.set_cookie("aube_lang", "fr", domain="localhost.localdomain")
    assert "/emplois" in client.get("/sitemap-fr.xml").get_data(as_text=True)
    # Pays : filtre et titre dans la langue du visiteur (TED)
    fr_page = client.get("/opportunites?country=Allemagne").get_data(as_text=True)
    assert "LiDAR-Sensorpaket" in fr_page and "Levé LiDAR" not in fr_page and "ted.europa.eu/fr/" in fr_page
    de_page = client.get("/de/opportunites?country=Allemagne").get_data(as_text=True)
    assert "ted.europa.eu/de/" in de_page and "Deutschland" in de_page
    client.set_cookie("aube_lang", "fr", domain="localhost.localdomain")
    assert "Relevé photogrammétrique du littoral" in client.get("/opportunites?country=France").get_data(as_text=True)
    assert "Drone survey of coastal defences" in client.get("/en/opportunites?country=Royaume-Uni").get_data(as_text=True)
    client.set_cookie("aube_lang", "fr", domain="localhost.localdomain")
    # deuxième passe : rien ne casse, le fichier SEAO déjà lu n'est pas relu ;
    # un poste retiré de la page carrières de Zipline est clos
    monkeypatch.setitem(globals(), "GH_ZIPLINE", json.dumps({"jobs": json.loads(GH_ZIPLINE)["jobs"][1:]}).encode("utf-8"))
    report2 = opp.collect()
    assert report2["seao"]["files"] == 0 and report2["employers"]["closed"] == 1 and report2["published"] == report["published"] - 1
    with client.application.app_context():
        assert db.fetchone("SELECT status FROM opportunities WHERE source_ref='zipline:1'")["status"] == "closed"

    assert report["links"]["broken"] == 1 and report["links"]["ok"] >= 4
    html = client.get("/opportunites").get_data(as_text=True)
    assert "Levé LiDAR aéroporté" in html and "Levés laser aéroporté" not in html   # lien SEAO mort : fiche retirée
    with client.application.app_context():
        assert db.fetchone("SELECT status, link_status FROM opportunities WHERE source='seao'")["status"] == "broken"
    assert "canadabuys.canada.ca/fr/occasions-de-marche/appels-d-offres/cb-26-1" in html
    assert "Chaises de bureau" not in html
    assert "Aerial LiDAR survey" in client.get("/en/opportunites?region=Québec").get_data(as_text=True)
    client.set_cookie("aube_lang", "fr", domain="localhost.localdomain")   # la visite de /en/ a pose le cookie
    assert "Levé LiDAR" not in client.get("/opportunites?region=Ontario").get_data(as_text=True)
    assert "Levé LiDAR" in client.get("/opportunites?mission_type=topographie").get_data(as_text=True)
    assert "/opportunites" in client.get("/sitemap-fr.xml").get_data(as_text=True)

    # Tableau de bord : un pilote canadien voit le bloc, un pilote français non.
    with client.application.app_context():
        ca = make_user("opp_ca", role="pilot", country="Canada"); services.upsert_pilot_profile(ca["id"], is_available=1)
        fr = make_user("opp_fr", role="pilot", country="France"); services.upsert_pilot_profile(fr["id"], is_available=1)
    assert "Levé LiDAR" in auth_client(ca["id"]).get("/espace").get_data(as_text=True)
    assert "Levé LiDAR" not in auth_client(fr["id"]).get("/espace").get_data(as_text=True)

    # Admin : masquer retire la fiche du site, et la collecte suivante ne la republie pas.
    with client.application.app_context():
        admin = make_user("opp_admin", role="client"); db.execute("UPDATE users SET is_admin=1 WHERE id=?", (admin["id"],))
        opp_id = db.fetchone("SELECT id FROM opportunities WHERE source_ref='cb-26-1'")["id"]
    a = auth_client(admin["id"])
    assert "Levé LiDAR" in a.get("/admin/opportunites").get_data(as_text=True)
    a.post(f"/admin/opportunites/{opp_id}/statut", data={"status": "hidden"})
    assert "Levé LiDAR aéroporté" not in client.get("/opportunites").get_data(as_text=True)
    opp.collect()
    with client.application.app_context():
        assert db.fetchone("SELECT status FROM opportunities WHERE id=?", (opp_id,))["status"] == "hidden"
        # Digest : destinataires = pilotes du pays avec alertes ; le courriel se rend.
        pilots = services.pilots_for_opportunity_digest("Canada")
        assert any(p["id"] == ca["id"] for p in pilots) and not any(p["id"] == fr["id"] for p in pilots)
        items = opp.recent_for_digest(7)
        assert items and all(i["status"] == "published" for i in items)
        assert mailer.send_opportunity_digest([{"email": "opp_ca@aubemail.com", "full_name": "Test Pilote"}], items) == 1


def test_expiration_des_avis_clos(app_ctx):
    import db
    db.execute("INSERT OR REPLACE INTO opportunities (source, source_ref, kind, title_fr, title_en, url_fr, closes_at, status, first_seen_at, last_seen_at) "
               "VALUES ('seao','old','tender','Vieil avis','Old notice','https://x/','2020-01-01','published','2020-01-01 00:00:00','2020-01-01 00:00:00')")
    with db.standalone() as conn:
        assert opp.expire(conn) >= 1
    assert db.fetchone("SELECT status FROM opportunities WHERE source_ref='old'")["status"] == "closed"


def test_la_collecte_ne_bloque_pas_le_site(client, monkeypatch):
    """Les téléchargements se font hors transaction : pendant une collecte
    lente, une écriture du site (compteur de visite) passe sans attendre."""
    import threading, time, db
    from config import DATA_DIR
    monkeypatch.setattr(opp, "STATE_FILE", DATA_DIR + "/opp_state_slow.json")
    started, waited = threading.Event(), {"t": None}
    def slow_fetch(url, timeout=120):
        started.set(); time.sleep(1.5)
        if url == opp.CANADABUYS_CSV:
            return CSV.encode("utf-8")
        return json.dumps({"result": {"resources": []}, "results": [], "releases": [], "links": {}}).encode("utf-8")
    monkeypatch.setattr(opp, "_fetch", slow_fetch)
    monkeypatch.setattr(opp._world(), "COLLECTORS", ())
    monkeypatch.setattr(opp, "_post_json", lambda *a, **k: {"notices": []})
    monkeypatch.setattr(opp, "link_status", lambda url: 200)
    # Sources coupées : le fil doit se terminer DANS le test, sinon il survit
    # au monkeypatch et part sur le vrai réseau (vu le 2026-09-22).
    monkeypatch.setattr(opp, "EMPLOYER_BOARDS", ())
    monkeypatch.setattr(opp, "JOBBANK_TERMS", ("drone",))
    monkeypatch.setattr(opp, "JOBBANK_PAUSE", 0)
    monkeypatch.setattr(opp, "ADZUNA_APP_ID", ""); monkeypatch.setattr(opp, "USAJOBS_KEY", "")
    monkeypatch.setattr(opp, "ARBEITSAGENTUR_TERMS", ()); monkeypatch.setattr(opp, "JOBTECH_TERMS", ())
    th = threading.Thread(target=lambda: opp.collect(verify=False)); th.start()
    started.wait(5); time.sleep(0.2)
    t0 = time.time()
    with client.application.app_context():
        db.execute("INSERT INTO visit_countries(day, country, kind, views) VALUES(date('now'), 'ZZ', 'human', 1) "
                   "ON CONFLICT(day, country, kind) DO UPDATE SET views = views + 1")
    waited["t"] = time.time() - t0
    th.join(90)
    assert not th.is_alive(), "la collecte de test n'est pas terminée : elle continuerait sur le vrai réseau"
    assert waited["t"] < 1.0, f"écriture bloquée {waited['t']:.1f}s pendant la collecte"


BH_VOLATUS = json.dumps({"result": [
    {"id": "134", "jobOpeningName": "Aircraft Maintenance Engineer/Technician", "employmentStatusLabel": "Full-Time",
     "location": {"city": "Vaughan", "state": "Ontario"}, "atsLocation": {"country": None}},
    {"id": "135", "jobOpeningName": "Technicien(ne) en assemblage aérospatial", "employmentStatusLabel": "Full-Time",
     "location": {"city": "Mirabel", "state": "Quebec"}, "atsLocation": {"country": None}},
    {"id": "139", "jobOpeningName": "Contract Visual Observer – Transmission Inspections", "employmentStatusLabel": "Full-Time",
     "location": {"city": "State College", "state": "Pennsylvania"}, "atsLocation": {"country": None}},
    {"id": "132", "jobOpeningName": "Revenue Accountant", "employmentStatusLabel": "Full-Time",
     "location": {"city": "Edmonton", "state": "Alberta"}, "atsLocation": {"country": None}},
]}).encode("utf-8")


def test_parse_page_carrieres_bamboohr_provinces_canadiennes():
    """Volatus Aerospace (le plus gros employeur drone au Canada) publie sur
    BambooHR : pas de date de parution, la province vient du lieu."""
    items = opp.parse_employer_board("bamboohr", BH_VOLATUS, "volatus", "Volatus Aerospace", False, "Canada")
    assert [(i["title_en"][:28], i["country"], i["region"], i["city"]) for i in items] == [
        ("Aircraft Maintenance Enginee", "Canada", "Ontario", "Vaughan"),
        ("Technicien(ne) en assemblage", "Canada", "Québec", "Mirabel"),
        ("Contract Visual Observer – T", "États-Unis", "Pennsylvania", "State College"),
    ]   # le poste de comptable est écarté
    assert items[0]["url_fr"] == "https://volatus.bamboohr.com/careers/134"
    assert items[0]["published_at"] is None and items[0]["closes_at"] is None
    assert items[0]["notice_type"] == "full-time" and items[0]["org"] == "Volatus Aerospace"


def _ba_payload():
    return {"maxErgebnisse": 3, "ergebnisliste": [
        {"stellenangebotsTitel": "Drohnen-Pilot/in (m/w/d) Teilzeit/Vollzeit", "referenznummer": "10000-1200-S", "firma": "ASDRO GmbH",
         "arbeitszeitVollzeit": True, "vertragsdauer": "UNBEFRISTET", "datumErsteVeroeffentlichung": "2026-09-15",
         "stellenlokationen": [{"adresse": {"plz": "45127", "ort": "Essen, Ruhr", "region": "NORDRHEIN_WESTFALEN", "land": "DEUTSCHLAND"}}]},
        {"stellenangebotsTitel": "Vermessungstechniker (m/w/d)", "referenznummer": "10000-1201-S", "firma": "X",
         "stellenlokationen": [{"adresse": {"ort": "Köln", "region": "NORDRHEIN_WESTFALEN"}}]},
        {"stellenangebotsTitel": "Operator Drohnenabwehr zgl. Polizist (m/w/d)", "referenznummer": "10000-1202-S", "firma": "Polizei",
         "stellenlokationen": [{"adresse": {"ort": "Berlin", "region": "BERLIN"}}]},
    ]}


def _jobtech_payload():
    return {"total": {"value": 2}, "hits": [
        {"id": "30001", "headline": "UAS Flight Manager to UMS Skeldar in Linköping", "webpage_url": "https://arbetsformedlingen.se/platsbanken/annonser/30001",
         "employer": {"name": "UMS Skeldar Sweden AB"}, "workplace_address": {"municipality": "Linköping", "region": "Östergötlands län"},
         "description": {"text": "Leda flygoperationer med obemannade system."}, "employment_type": {"label": "Vanlig anställning"},
         "publication_date": "2026-09-20T10:00:00", "application_deadline": "2099-02-21T23:59:59"},
        {"id": "30002", "headline": "Business Strategist – Drönare, Drönarskydd & AI", "webpage_url": "https://arbetsformedlingen.se/platsbanken/annonser/30002",
         "employer": {"name": "Securitas"}, "workplace_address": {"region": "Stockholms län"}},
    ]}


ZOHO_TECHEAGLE = json.dumps({"data": [
    {"id": "9434801", "Posting_Title": "Field Operations Trainee", "City": "India", "Country": "India", "Job_Type": "Full time", "Publish": True,
     "$url": "https://techeagle.zohorecruit.in/jobs/Careers/9434801/Field-Operations-Trainee?source=CareerSite"},
    {"id": "9434802", "Posting_Title": "Drone Pilot", "City": "Gurugram", "Country": "India", "Job_Type": "Permanent", "Publish": True,
     "$url": "https://techeagle.zohorecruit.in/jobs/Careers/9434802/Drone-Pilot?source=CareerSite"},
    {"id": "9434803", "Posting_Title": "HR Recruiter Intern", "City": "Gurugram", "Country": "India", "Publish": True, "$url": "https://x"},
]}).encode("utf-8")


def test_parse_emplois_allemagne_suede_et_zoho_inde():
    de = opp.parse_arbeitsagentur(_ba_payload())
    assert [(j["title_fr"][:15], j["region"], j["city"], j["org"]) for j in de] == [
        ("Drohnen-Pilot/i", "Nordrhein-Westfalen", "Essen", "ASDRO GmbH")]   # géomètre (recherche floue) et anti-drone écartés
    assert de[0]["url_fr"] == "https://www.arbeitsagentur.de/jobsuche/jobdetail/10000-1200-S"
    assert de[0]["country"] == "Allemagne" and de[0]["closes_at"] == "2026-10-15" and de[0]["notice_type"] == "Vollzeit, unbefristet"
    se = opp.parse_jobtech(_jobtech_payload())
    assert [(j["title_fr"][:17], j["country"], j["region"], j["closes_at"]) for j in se] == [
        ("UAS Flight Manage", "Suède", "Östergötlands län", "2099-02-21")]   # « Drönarskydd » = anti-drone
    assert opp.job_matches("Drönarpilot sökes") and opp.job_matches("Mechatroniker Drohnenproduktion")
    assert not opp.job_matches("Fachkraft Metall / Bootsbauer (m/w/d) Drohnenboote")
    ind = opp.parse_employer_board("zoho", ZOHO_TECHEAGLE, "techeagle", "TechEagle", False, "Inde")
    assert [(j["title_en"], j["country"], j["city"]) for j in ind] == [("Field Operations Trainee", "Inde", ""), ("Drone Pilot", "Inde", "Gurugram")]
    assert ind[1]["url_fr"] == "https://techeagle.zohorecruit.in/jobs/Careers/9434802/Drone-Pilot" and ind[1]["closes_at"] is None


def test_parse_pages_carrieres_pinpoint_breezy_et_mots_nordiques():
    pp = json.dumps({"data": [
        {"id": "31", "title": "Drone Pilot (Contractor)", "url": "https://zeitview.pinpointhq.com/en/postings/abc", "employment_type_text": "Contract",
         "location": {"name": "London"}},
        {"id": "32", "title": "Director of Human Resources", "url": "https://zeitview.pinpointhq.com/en/postings/def", "location": {"name": "Sydney"}},
    ]}).encode("utf-8")
    z = opp.parse_employer_board("pinpoint", pp, "zeitview", "Zeitview", False, "")
    assert [(i["title_en"], i["country"], i["city"], i["notice_type"]) for i in z] == [("Drone Pilot (Contractor)", "International", "London", "contract")]
    bz = json.dumps([
        {"id": "274f", "name": "Electronics Engineering Technician", "url": "https://ondas.breezy.hr/p/274f-electronics", "published_date": "2026-04-23T17:53:44.830Z",
         "type": {"name": "Full-Time"}, "location": {"country": {"id": "US"}, "state": {"name": "California"}, "city": "Sunnyvale", "name": "Sunnyvale, CA"}},
        {"id": "1483", "name": "Tax Manager", "url": "https://ondas.breezy.hr/p/1483", "location": {"country": {"id": "US"}, "city": "West Palm Beach"}},
    ]).encode("utf-8")
    o = opp.parse_employer_board("breezy", bz, "ondas", "Ondas", False, "États-Unis")
    assert [(i["title_en"], i["country"], i["region"], i["city"], i["published_at"]) for i in o] == [
        ("Electronics Engineering Technician", "États-Unis", "California", "Sunnyvale", "2026-04-23")]
    assert opp.job_matches("Dronepilot til inspeksjon") and opp.job_matches("Droneoperatør")
    assert not opp.job_matches("Er du den nye selgeren ved Narvesen Dronningens gt. 7")


def test_uas_hors_drone_ecarte():
    # « UAS » = évaluation des soins à domicile (New York) ou haute école (Suisse)
    for t in ("RN Registered Nurse UAS Assessor *No Bedside Hybrid", "UAS Assessment Nurse (RN)",
              "Enrollment / UAS Nurse", "LTSS Service Coordinator - Community RN (UAS)",
              "Professor UAS in Food Chemistry", "Assistant UAS – Nutritional and Sensory Analysis"):
        assert not opp.job_matches(t), t
    for t in ("UAS Pilot I", "UAS Technician", "Junior UAS Surveyor", "UAS Operator, Energy, Utilities and Industrial Inspection"):
        assert opp.job_matches(t), t


def test_contre_drone_et_interception_ecartes():
    for t in ("C/UAS Electrical Engineer (All Genders)", "CUAS/UAS Technical Project Manager",
              "Onderofficier (C-)UAS Groep", "Field Engineer - Drone Interceptors",
              "Ingénieur(e) Navigation, Guidage et Trajectographie Drone d'Interception",
              "Instructor Operator Group III Offensive Strike UAS"):
        assert not opp.job_matches(t), t


def test_intitule_nettoye_et_noyau():
    assert opp.clean_job_title("Lead UAS Systems & Edge AI Architect - In 3 Minuten erfolgreich bewerben") \
        == "Lead UAS Systems & Edge AI Architect"
    assert opp.clean_job_title("Wir suchen: Solution Architekt UAS (w/m/d)") == "Solution Architekt UAS (w/m/d)"
    core = opp.job_core("Solution Architekt UAS (w/m/d)")
    for t in ("Solution Architekt UAS (w/m/d) - Hensoldt - Fürstenfeldbruck", "Gesucht: Solution Architekt UAS (w/m/d)",
              "Solution Architekt UAS (w/m/d) gesucht - Fürstenfeldbruck"):
        assert opp.job_core(t) == core, t
    assert opp.job_core("Chef de Projet Futures Capabilités Uas H/F") == opp.job_core("Chef de Projet futures capabilités UAS (F/H)")
    # un segment final qui porte le terme drone reste : ce n'est pas une ville
    assert "uas" in opp.job_core("Design Compliance Engineer (m/w/d) - UAS*")


def _job(conn, ref, title, org, country="Allemagne", published="2026-12-01", source="adzuna"):
    conn.execute("INSERT INTO opportunities (source, source_ref, kind, title_fr, title_en, org, country, region, "
                 "url_fr, status, published_at, first_seen_at, last_seen_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 (source, ref, "job", title, title, org, country, country, "https://example.org/" + ref,
                  "published", published, published, published))


def test_reprises_adzuna_fermees_garde_la_plus_recente():
    import db
    with db.standalone() as conn:
        conn.execute("DELETE FROM opportunities")
        _job(conn, "a1", "Solution Architekt UAS (w/m/d) - Fürstenfeldbruck", "Hensoldt", published="2026-11-20")
        _job(conn, "a2", "Wir suchen: Solution Architekt UAS (w/m/d)", "The BIG Jobsite", published="2026-12-05")
        _job(conn, "a3", "UAS Pilot", "Alpha Drones")
        _job(conn, "a4", "UAS Pilot", "Beta Aero")    # intitulé court : deux employeurs distincts restent
        closed = opp.dedupe_cross_sources(conn)
        live = {r[0] for r in conn.execute("SELECT source_ref FROM opportunities WHERE status='published'")}
    assert closed == 1 and live == {"a2", "a3", "a4"}


def test_purge_du_bruit_deja_publie():
    import db
    with db.standalone() as conn:
        conn.execute("DELETE FROM opportunities")
        _job(conn, "n1", "UAS Assessment Nurse (RN)", "Clinic", country="États-Unis")
        _job(conn, "n2", "UAS Pilot", "Firma", country="États-Unis")
        _job(conn, "n3", "Operations Manager", "Zipline", country="États-Unis", source="employers")
        assert opp.purge_noise(conn) == 1
        live = {r[0] for r in conn.execute("SELECT source_ref FROM opportunities WHERE status='published'")}
    assert live == {"n2", "n3"}


def test_reprise_sans_accents_et_habillage():
    a = "Stage Ingénieur·e - Évaluation et Qualification Environnementale d'Équipements pour Drones H/F"
    assert opp.job_core("Stage Ingnieur-e - valuation et qualification environnementale d'quipements pour drones F/H") == opp.job_core(a)
    assert opp.job_core("Stage : " + a) == opp.job_core(a)
    assert opp.job_core("Cdi - intégrateur logiciel drone steeris (h/f) (CDI)") == opp.job_core("CDI - Intégrateur logiciel Drone STEERIS (H/F)")


def test_emplois_pagines(client):
    import db
    with db.standalone() as conn:
        conn.execute("DELETE FROM opportunities")
        for i in range(130):
            _job(conn, f"p{i}", f"Drone pilot number {i}", f"Org{i}", country="Canada", published=f"2026-12-{1 + i % 9:02d}")
    page1 = client.get("/emplois").get_data(as_text=True)
    assert "130" in page1 and "1 / 7" in page1 and "page=2#resultats" in page1 and page1.count('class="opp-row') == 20
    last = client.get("/emplois?page=7").get_data(as_text=True)
    assert "7 / 7" in last and last.count('class="opp-row') == 10
    assert client.get("/emplois?page=abc").status_code == 200


def test_appels_d_offres_hors_sujet_au_titre():
    body = "drone drone UAS"
    for t in ("Satellite Orthoimages in Finland 2027",
              "E60PI-22SATL - Invitation supplémentaire à l’imagerie satellitaire commerciale",
              "ASSURANCES POUR DES GARANTIES DE DOMMAGES-OUVRAGE - ASSURANCE DRONE POUR LE CHU",
              "services de courtage visant l’obtention d’un aéronefs Cessna 208B EX Grand Caravan (usagés)"):
        assert not opp.matches(t, body), t
    for t in ("Coastal Monitoring Aerial Imagery and LiDAR Survey Spring 2027",
              "Prise de photos aériennes et images satellite, production d'une orthophoto",
              "Office Of Public Works - Drone Surveying Service", "UAS Quality Assurance Specialist"):
        assert opp.matches(t, body), t


def test_avis_republie_meme_portail_ferme():
    import db
    with db.standalone() as conn:
        conn.execute("DELETE FROM opportunities")
        for ref, pub, org in (("b1", "2026-11-21", "Grand port du Havre"), ("b2", "2026-12-03", "Grand port du Havre"),
                              ("b3", "2026-12-01", "Ville de Lyon")):
            conn.execute("INSERT INTO opportunities (source, source_ref, kind, title_fr, title_en, org, country, region, url_fr, "
                         "status, published_at, first_seen_at, last_seen_at) VALUES ('boamp',?,'tender',?,?,?,'France','France',?,"
                         "'published',?,?,?)", (ref, "Survols par drones", "Survols par drones", org, "https://example.org/" + ref, pub, pub, pub))
        assert opp.dedupe_cross_sources(conn) == 1
        live = {r[0] for r in conn.execute("SELECT source_ref FROM opportunities WHERE status='published'")}
    assert live == {"b2", "b3"}    # la plus récente du même acheteur reste ; un autre acheteur aussi


def test_drapeau_du_pays_sur_les_offres(client):
    import db, geoip
    with db.standalone() as conn:
        conn.execute("DELETE FROM opportunities")
        _job(conn, "f1", "Drohnenpilot (m/w/d)", "Firma", country="Allemagne")
        _job(conn, "f2", "Piloto de drone agrícola", "Agro", country="Brésil")
    page = client.get("/emplois").get_data(as_text=True)
    assert geoip.flag_for_name("Allemagne") == "🇩🇪" and "🇩🇪" in page and "🇧🇷" in page
    assert page.count('class="cflag"') == 4   # deux offres, et leurs deux pays en raccourci
    assert geoip.flag_for_name("Tchéquie") == "🇨🇿" and geoip.flag_for_name("Pays inconnu") == ""
