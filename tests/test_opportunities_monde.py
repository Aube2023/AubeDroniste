"""Sept portails publics de plus et nouveaux employeurs (opportunities_monde.py,
2026-12-29). Les réponses imitent celles relevées ce jour-là, au format près."""
import json

import opportunities as opp
import opportunities_monde as monde

# IMPORTANT : pas d'import db/services/config/app au niveau module (cf conftest).


def _es(ref, title, status="PUB", end="2099-01-13", updated="2026-12-29T14:21:45.909+01:00"):
    return f"""<entry>
  <id>https://contrataciondelestado.es/sindicacion/licitacionesPerfilContratante/{ref}</id>
  <link href="https://contrataciondelestado.es/wps/poc?uri=deeplink:detalle_licitacion&amp;idEvl={ref}%3D"/>
  <title>{title}</title><updated>{updated}</updated>
  <cac-place-ext:ContractFolderStatus>
   <cbc-place-ext:ContractFolderStatusCode languageID="es">{status}</cbc-place-ext:ContractFolderStatusCode>
   <cac:Party><cac:PartyName><cbc:Name>Junta de Extremadura</cbc:Name></cac:PartyName>
    <cac:PostalAddress><cbc:CityName>Mérida</cbc:CityName></cac:PostalAddress></cac:Party>
   <cac:ProcurementProject><cbc:Name>{title}</cbc:Name><cbc:TypeCode listURI="x">1</cbc:TypeCode>
    <cac:RealizedLocation><cbc:CountrySubentity>Badajoz</cbc:CountrySubentity></cac:RealizedLocation></cac:ProcurementProject>
   <cac:TenderSubmissionDeadlinePeriod><cbc:EndDate>{end}</cbc:EndDate></cac:TenderSubmissionDeadlinePeriod>
  </cac-place-ext:ContractFolderStatus></entry>"""


def test_espagne_avis_ouverts_clos_et_page_suivante(app_ctx, monkeypatch):
    import db
    ref, it = monde.parse_placsp(_es("1", "Suministro DRON detección sustancias químicas"))
    assert ref == "1" and (it["country"], it["region"], it["city"], it["org"], it["category"]) == \
        ("Espagne", "Badajoz", "Mérida", "Junta de Extremadura", "goods")
    assert it["url_fr"].endswith("detalle_licitacion&idEvl=1%3D") and it["closes_at"] == "2099-01-13"
    assert monde.parse_placsp(_es("2", "Obras de asfaltado")) == ("", None)
    assert monde.parse_placsp(_es("3", "Vuelo fotogramétrico de la costa", status="ADJ")) == ("3", None)
    assert monde.parse_placsp(_es("4", "Curso de drones", end="2020-01-01")) == ("4", None)

    # Deux pages, reçues en petits morceaux qui coupent les balises et les accents.
    # L'avis attribué depuis (page récente) ferme la fiche et n'est pas rouvert par
    # son ancien état ; tout ce qui suit le dernier avis de la veille n'est pas lu.
    p1 = '<feed><link href="http://x/2" rel="next"/>' + _es("7", "Servicio de drones", status="ADJ", updated="2026-12-29T10:00:00+01:00") + "</feed>"
    p2 = '<feed><link href="http://x/3" rel="next"/>' + _es("7", "Servicio de drones", updated="2026-12-28T10:00:00+01:00") \
        + _es("8", "Ortofoto municipal", updated="2026-12-28T09:50:00+01:00") + _es("9", "Drones antiguos", updated="2026-12-28T08:00:00+01:00") \
        + _es("10", "Drones muy antiguos", updated="2026-12-28T07:00:00+01:00") + "</feed>"
    pages = {monde.PLACSP_FEED: p1, "http://x/2": p2}
    monkeypatch.setattr(monde, "_placsp_chunks", lambda url: (pages[url].encode()[i:i + 37] for i in range(0, len(pages[url].encode()), 37)))
    state = {"placsp_updated": "2026-12-28T09:55:00"}
    with db.standalone() as conn:
        opp._upsert_many(conn, [monde._item("placsp", "7", "Servicio de drones", country="Espagne", url="u", closes="2099-01-01")])
        rep = monde.collect_placsp(conn, state)
    assert rep == {"items": 1, "closed": 1, "pages": 2, "read": 4, "caught_up": True}
    assert state["placsp_updated"] == "2026-12-29T10:00:00"
    rows = {r["source_ref"]: r["status"] for r in db.fetchall("SELECT source_ref, status FROM opportunities WHERE source='placsp'")}
    assert rows == {"7": "closed", "8": "published"}
    db.execute("DELETE FROM opportunities WHERE source='placsp'")

    # Coupure au milieu de la deuxième page : la première est gardée, le repère ne bouge pas.
    def coupe(url):
        yield pages[url].encode()[:900] if url != monde.PLACSP_FEED else p1.replace("ADJ", "PUB").encode()
        if url != monde.PLACSP_FEED:
            raise ConnectionResetError("coupé")
    monkeypatch.setattr(monde, "_placsp_chunks", coupe)
    state = {"placsp_updated": "2026-12-28T09:55:00"}
    with db.standalone() as conn:
        rep = monde.collect_placsp(conn, state)
    assert rep["error"] == "coupé" and rep["items"] == 1 and state == {"placsp_updated": "2026-12-28T09:55:00"}
    assert monde.parse_placsp(_es("5", "Curso de drones").replace("Badajoz", "España"))[1]["region"] == "Espagne"
    db.execute("DELETE FROM opportunities WHERE source='placsp'")


def _br(desc, **kw):
    return {"description": desc, "item_url": "/compras/88254875000160/2026/623", "numero_controle_pncp": "8825-1-623/2026",
            "orgao_nome": "MUNICIPIO DE JOINVILLE", "uf": "SC", "municipio_nome": "Joinville", "cancelado": False,
            "data_publicacao_pncp": "2026-12-29T14:27:28.92", "data_fim_vigencia": "2099-01-25T08:59", **kw}


def test_bresil_sujet_du_marche_et_bruit():
    good = _br("REGISTRO DE PREÇOS PARA FUTURA E EVENTUAL CONTRATAÇÃO DE EMPRESA ESPECIALIZADA NA PRESTAÇÃO DE SERVIÇOS "
               "TÉCNICOS DE AEROLEVANTAMENTO AEROFOTOGRÁFICO DO PERÍMETRO URBANO DO MUNICÍPIO")
    it, = monde.parse_pncp({"items": [good]})
    assert opp.sentence_case(it["title_fr"]).startswith("Aerolevantamento aerofotográfico do perímetro")
    assert it["url_fr"] == "https://pncp.gov.br/app/editais/88254875000160/2026/623"
    assert (it["region"], it["city"], it["closes_at"]) == ("Santa Catarina", "Joinville", "2099-01-25")
    assert "mapping" in it["specialties"] and it["titles"]["pt"]
    for bad in (_br("CONTRATAÇÃO DE SERVIÇO DE SEGURO AERONÁUTICO, DESTINADO A DRONES"),
                _br("LOCAÇÃO DE SOLUÇÃO DE BLOQUEADOR DE SINAIS DE CELULAR E DRONE"),
                _br("Aquisição de drones", cancelado=True), _br("Aquisição de drones", data_fim_vigencia="2020-01-01T00:00"),
                _br("Aquisição de cadeiras escolares")):
        assert monde.parse_pncp({"items": [bad]}) == []
    # Un titre déjà court n'est jamais vidé de son sens.
    assert monde._pt_subject("Aquisição de drones para a defesa civil") == "Aquisição de drones para a defesa civil"


def test_bresil_reprises_espacees_et_doublons(app_ctx, monkeypatch):
    import db
    calls, waits = [], []

    def flaky(url, timeout=120):
        calls.append(url)
        if len(calls) % 3:
            raise ConnectionResetError("Connection reset by peer")
        a, b = _br("AQUISICAO DE DRONES PARA A SECRETARIA DE OBRAS"), _br("[Portal de Compras Públicas] - AQUISIÇÃO DE DRONES PARA A SECRETARIA DE OBRAS")
        return json.dumps({"items": [a, {**b, "numero_controle_pncp": "autre", "item_url": "/compras/1/2026/2"}]}).encode()
    monkeypatch.setattr(opp, "_fetch", flaky)
    monkeypatch.setattr(monde.time, "sleep", waits.append)
    with db.standalone() as conn:
        rep = monde.collect_pncp(conn)
    assert rep == {"items": 1, "errors": 0}                      # le même marché déposé par deux canaux
    assert len(calls) == 3 * len(monde.PNCP_TERMS) == len(waits) and set(waits) == {monde.PNCP_PAUSE}
    db.execute("DELETE FROM opportunities WHERE source='pncp'")
    assert "pncp" in opp.LINK_CHECK_SKIP                         # une connexion coupée ne retire pas l'avis


def test_bresil_en_panne_n_attend_pas_toute_la_nuit(app_ctx, monkeypatch):
    import db
    import pytest
    calls = []
    monkeypatch.setattr(opp, "_fetch", lambda url, timeout=120: calls.append(url) or (_ for _ in ()).throw(ConnectionResetError()))
    monkeypatch.setattr(monde.time, "sleep", lambda s: None)
    with db.standalone() as conn, pytest.raises(RuntimeError):
        monde.collect_pncp(conn)
    assert len(calls) == monde.PNCP_BUDGET


def test_pays_bas_pologne_suisse():
    nl, = monde.parse_tenderned({"content": [
        {"publicatieId": "450676", "aanbestedingNaam": "Unmanned Aircraft Systems (UAS)", "opdrachtgeverNaam": "Belastingdienst",
         "sluitingsDatum": "2099-01-19T12:00:00", "publicatieDatum": "2026-12-01", "typeOpdracht": {"code": "L"},
         "opdrachtBeschrijving": "Levering van drones", "link": {"href": "https://www.tenderned.nl/aankondigingen/overzicht/450676"}},
        {"publicatieId": "1", "aanbestedingNaam": "Counter Drone NET", "sluitingsDatum": "2099-01-19T12:00:00"},
        {"publicatieId": "2", "aanbestedingNaam": "Drone Dienstverlening", "sluitingsDatum": None}]})
    assert nl["country"] == "Pays-Bas" and nl["category"] == "goods" and nl["titles"] == {"nl": "Unmanned Aircraft Systems (UAS)"}
    base = {"submittingOffersDate": "2099-02-01T09:00:00Z", "publicationDate": "2026-12-04T10:57:53Z", "orderType": "Delivery",
            "organizationName": "POLITECHNIKA CZĘSTOCHOWSKA", "organizationCity": "Częstochowa", "organizationProvince": "PL24", "objectId": "08df"}
    pl = monde.parse_ezamowienia([
        {**base, "bzpNumber": "2026/BZP 1", "orderObject": "Zakup drona, stacji dokującej oraz czujnika"},
        {**base, "bzpNumber": "2026/BZP 2", "orderObject": "Ubezpieczenie pilotów Bezzałogowych Statków Powietrznych"},
        {**base, "bzpNumber": "2026/BZP 3", "orderObject": "Urządzenie do detekcji i neutralizacji bezzałogowych statków powietrznych"},
        {**base, "bzpNumber": "2026/BZP 4", "orderObject": "Budowa oświetlenia w parku"}])
    assert [p["source_ref"] for p in pl] == ["2026/BZP 1"] and pl[0]["region"] == "Śląskie"
    asked = []

    def detail(pid, pub):
        asked.append(pid)
        return {"dates": {"offerDeadline": "2099-12-18T14:00:00+01:00"}}
    from datetime import date
    today = date.today().isoformat()
    proj = {"id": "p1", "publicationId": "x", "pubType": "tender", "publicationDate": today, "procOfficeName": {"de": "Kantonspolizei Zürich"},
            "title": {"de": "Drohnen", "fr": None, "en": "Drones"}, "orderAddress": {"city": {"de": "Zürich"}}}
    ch = monde.parse_simap({"projects": [proj, {**proj, "id": "p2", "pubType": "award"}, {**proj, "id": "p3", "publicationDate": "2020-01-01"},
                                         {**proj, "id": "p4", "title": {"de": "Wartung Dachflächen"}}]}, detail)
    assert asked == ["p1"] and ch[0]["title_en"] == "Drones" and ch[0]["title_fr"] == "Drohnen"
    assert ch[0]["urls"]["it"].endswith("/it/project-detail/p1") and ch[0]["city"] == "Zürich"


def test_banque_mondiale_et_pnud():
    base = {"id": "OP1", "notice_type": "Invitation for Bids", "submission_deadline_date": "2099-01-06T00:00:00Z", "notice_lang_name": "French",
            "project_ctry_name": "Cameroon", "contact_organization": "Ministère de l'Habitat", "contact_email": "prive@exemple.cm",
            "bid_description": "Prise de vue aérienne et production des Orthophotos de Douala", "notice_text": "<p>Avis</p>"}
    wb = monde.parse_worldbank({"procnotices": [base, {**base, "id": "OP2", "notice_type": "Contract Award"},
                                                {**base, "id": "OP3", "submission_deadline_date": "2020-01-01T00:00:00Z"},
                                                {**base, "id": "OP4", "bid_description": "Classroom furnishings"}]})
    assert [w["source_ref"] for w in wb] == ["OP1"] and wb[0]["country"] == "Cameroun" and wb[0]["url_fr"].endswith("/OP1")
    assert "prive@exemple.cm" not in json.dumps(wb)              # les coordonnées restent sur l'avis d'origine
    rss = """<rdf><item rdf:about="x"><title>t</title><description>Application Deadline: 12-Jan-99</description>
      <link>https://procurement-notices.undp.org/view_negotiation.cfm?nego_id=52645</link><dc:date>2026-12-16T00:00:00-05:00</dc:date>
      <dc:subject>PRC0201321 : ACQUISITION D&apos;UN DRONE METEOROLOGIQUE A VOILURE FIXE - UNDP</dc:subject>
      <undpprocnot:duty_station_cty>MADAGASCAR           </undpprocnot:duty_station_cty></item></rdf>"""
    un, = monde.parse_undp(rss)
    assert un["title_fr"] == "ACQUISITION D'UN DRONE METEOROLOGIQUE A VOILURE FIXE" and un["country"] == "Madagascar"
    assert un["closes_at"] == "2099-01-12" and un["source_ref"] == "nego-52645"


def test_une_source_muette_ne_ferme_rien_et_le_dit(app_ctx, monkeypatch):
    import db
    import pytest
    monkeypatch.setattr(opp, "_fetch", lambda url, timeout=120: (_ for _ in ()).throw(OSError("panne")))
    with db.standalone() as conn, pytest.raises(RuntimeError):
        monde.collect_tenderned(conn)


def test_mots_reconnus_dans_plus_de_langues():
    for t in ("Uncrewed aircraft systems for wildlife surveys", "Dostawa dronów dla straży", "Fornitura di droni per rilievi",
              "Servicio con vehículos aéreos no tripulados", "Aeronave não tripulada", "Aerofotogrametria do município",
              "Vuelo fotogramétrico", "Usługa bezzałogowym statkiem powietrznym", "Pořízení dronů"):
        assert opp.matches(t), t
    for t in ("Dronten gemeentehuis", "Uncrewed surface vessel", "Zakup systemu antydronowego", "Synchrony de réseau"):
        assert not opp.matches(t), t


def test_libelles_des_sources_dans_la_langue_de_la_page(client):
    fr, ja = opp.localized_sources("tender", "fr"), opp.localized_sources("tender", "ja")
    assert set(monde.SOURCES) <= set(fr) and set(monde.SOURCES) == {n for n, _ in monde.COLLECTORS}
    assert fr["pncp"]["label"] == "PNCP (Brésil)" and "ブラジル" in ja["pncp"]["label"]
    assert "TenderNed (Pays-Bas)" in client.get("/opportunites").get_data(as_text=True)


def test_nouveaux_employeurs_sans_fabricant_d_armes():
    boards = {b[0]: b for b in opp.EMPLOYER_BOARDS}
    assert {"skyspecs", "windracers", "avilus", "seesai", "heven"} <= set(boards)
    assert not {"stark", "helsing", "destinus", "neros", "machindustries"} & set(boards)
    assert all(b[1] in opp.ATS_URLS for b in boards.values())
    assert [b[3] for b in boards.values() if b[3].removesuffix(" Industries") not in opp._EMPLOYER_NAMES] == []   # tous cités comme source
    raw = json.dumps({"data": [{"id": 1, "Posting_Title": "UAS\u200b Field Operations Officer ", "City": ".", "Country": "United Kingdom",
                                "$url": "https://sees.zohorecruit.eu/jobs/Careers/1"}]}).encode()
    job, = opp.parse_employer_board("zoho_eu", raw, "seesai", "sees.ai", False, "Royaume-Uni")
    assert job["title_fr"] == "UAS Field Operations Officer" and job["city"] == "" and job["country"] == "Royaume-Uni"


def test_carte_nomme_la_source(client, app_ctx):
    import db
    with db.standalone() as conn:
        opp._upsert_many(conn, monde.parse_pncp({"items": [_br("Aquisição de drones para a defesa civil")]}))
    html = client.get("/opportunites").get_data(as_text=True)
    assert "Aquisição de drones para a defesa civil" in html
    assert "PNCP" in html.split("Aquisição de drones para a defesa civil", 1)[1].split("</article>")[0]      # pas le code « pncp »
    db.execute("DELETE FROM opportunities WHERE source='pncp'")
