"""Appels d'offres : sept portails publics de plus (2026-12-29, demande de
Nicolas : « ajoute plus »). Même règles qu'opportunities.py : données ouvertes
publiées par les organismes eux-mêmes, titre + organisme + date + court
résumé, lien vers l'avis d'origine, une collecte par nuit, agent déclaré.

  placsp       Espagne   flux Atom de toute la commande publique (volumineux :
                         lu à rebours jusqu'au dernier avis de la veille, borné)
  pncp         Brésil    recherche du portail national ; coupe souvent la
                         connexion : reprises espacées, jamais en rafale
  tenderned    Pays-Bas  recherche du portail national
  ezamowienia  Pologne   bulletin national (sous les seuils européens)
  simap        Suisse    Confédération, cantons et communes
  worldbank    monde     marchés des projets de la Banque mondiale
  undp         monde     marchés du PNUD (flux RSS)

Essayés et NON retenus le 2026-12-29 : Alberta Purchasing Connection (son
robots.txt interdit tout robot non listé), Find a Tender (348 avis en dix
semaines, aucun drone : Contracts Finder couvre déjà), Toronto (858 avis, aucun
drone), Kenya (980 avis ouverts, aucun drone), oeffentlichevergabe.de (surtout
des reprises du TED, sans date limite), Japon kkj.go.jp (son API renvoie le code
du script), Doffin (clé), CivicInfo BC (403).
"""
from __future__ import annotations

import html
import http.client
import json
import logging
import re
import time
import unicodedata
import urllib.request
from datetime import date, datetime, timedelta
from urllib.parse import quote

import opportunities as op

log = logging.getLogger("aubepilot.opportunities")

# Un nom propre + un pays : le libellé se traduit seul (op.localized_sources).
SOURCES = {
    "placsp": {"name": "Plataforma de Contratación del Sector Público", "country": "Espagne",
               "licence": "Datos abiertos, Ley 37/2007", "url": "https://contrataciondelestado.es/"},
    "pncp": {"name": "PNCP", "country": "Brésil",
             "licence": "Portal Nacional de Contratações Públicas, Lei 14.133/2021", "url": "https://pncp.gov.br/"},
    "tenderned": {"name": "TenderNed", "country": "Pays-Bas",
                  "licence": "Open data TenderNed", "url": "https://www.tenderned.nl/"},
    "ezamowienia": {"name": "e-Zamówienia", "country": "Pologne",
                    "licence": "Biuletyn Zamówień Publicznych", "url": "https://ezamowienia.gov.pl/"},
    "simap": {"name": "simap.ch", "country": "Suisse", "licence": "simap.ch, API", "url": "https://www.simap.ch/"},
    "worldbank": {"name": "World Bank, Procurement Notices", "licence": "World Bank Open Data",
                  "url": "https://projects.worldbank.org/en/projects-operations/procurement"},
    "undp": {"name": "UNDP, Procurement Notices", "licence": "RSS, procurement-notices.undp.org",
             "url": "https://procurement-notices.undp.org/"},
}

PLACSP_FEED = ("https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_643/"
               "licitacionesPerfilesContratanteCompleto3.atom")
# Une page = 500 avis, 15 à 20 Mo, 45 s ; une journée ouvrable = une dizaine de
# pages. Lue au fil de l'eau (rien en mémoire) et quittée au milieu d'une page
# dès qu'on retrouve la veille.
PLACSP_PAGES, PLACSP_SECONDS = 24, 900
PLACSP_FIRST_DAYS = 2                      # premier passage : pas d'état, deux jours en arrière

PNCP_API = ("https://pncp.gov.br/api/search/?q={q}&tipos_documento=edital&ordenacao=-data&pagina=1"
            "&tam_pagina=50&status=recebendo_proposta")
PNCP_TERMS = ("drone", "drones", "aeronave remotamente pilotada", "VANT", "ortofoto", "aerofotogrametria",
              "aerolevantamento", "lidar")
PNCP_TRIES, PNCP_BUDGET, PNCP_PAUSE = 9, 40, 5.0     # par mot, en tout, secondes entre deux essais

TENDERNED_API = "https://www.tenderned.nl/papi/tenderned-rs-tns/v2/publicaties?page=0&size=100&search={q}&publicatieType=AAO"
TENDERNED_TERMS = ("drone", "drones", "luchtfoto", "lidar", "fotogrammetrie")

EZAM_API = ("https://ezamowienia.gov.pl/mo-board/api/v1/notice?PageSize=100&NoticeType=ContractNotice"
            "&PublicationDateFrom={since}T00:00:00Z&PublicationDateTo={until}T00:00:00Z&OrderObject={q}")
EZAM_NOTICE = "https://ezamowienia.gov.pl/mo-client-board/bzp/notice-details/id/{id}"
EZAM_TERMS = ("dron", "bezzałogow", "ortofoto", "fotogrametr", "LiDAR")

SIMAP_API = "https://www.simap.ch/api/publications/v2/project/project-search?search={q}&lang=de&newestPubTypes=tender"
SIMAP_DETAIL = "https://www.simap.ch/api/publications/v1/project/{id}/publication-details/{pub}"
SIMAP_TERMS = ("drohne", "drone", "multikopter", "luftbild", "lidar", "photogrammetrie", "orthophoto")

WB_API = "https://search.worldbank.org/api/v2/procnotices?format=json&qterm={q}&rows=100&srt=noticedate&order=desc"
WB_NOTICE = "https://projects.worldbank.org/en/projects-operations/procurement-detail/{id}"
WB_TERMS = ("drone", "unmanned aerial", "lidar", "orthophoto", "aerial survey", "photogrammetry")
WB_LANGS = {"english": "en", "french": "fr", "spanish": "es", "portuguese": "pt"}

UNDP_RSS = "https://procurement-notices.undp.org/rss_feeds/rss.xml"

BR_STATES = {"AC": "Acre", "AL": "Alagoas", "AP": "Amapá", "AM": "Amazonas", "BA": "Bahia", "CE": "Ceará", "DF": "Distrito Federal",
             "ES": "Espírito Santo", "GO": "Goiás", "MA": "Maranhão", "MT": "Mato Grosso", "MS": "Mato Grosso do Sul",
             "MG": "Minas Gerais", "PA": "Pará", "PB": "Paraíba", "PR": "Paraná", "PE": "Pernambuco", "PI": "Piauí",
             "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte", "RS": "Rio Grande do Sul", "RO": "Rondônia", "RR": "Roraima",
             "SC": "Santa Catarina", "SP": "São Paulo", "SE": "Sergipe", "TO": "Tocantins"}
PL_REGIONS = {"PL02": "Dolnośląskie", "PL04": "Kujawsko-pomorskie", "PL06": "Lubelskie", "PL08": "Lubuskie", "PL10": "Łódzkie",
              "PL12": "Małopolskie", "PL14": "Mazowieckie", "PL16": "Opolskie", "PL18": "Podkarpackie", "PL20": "Podlaskie",
              "PL22": "Pomorskie", "PL24": "Śląskie", "PL26": "Świętokrzyskie", "PL28": "Warmińsko-mazurskie",
              "PL30": "Wielkopolskie", "PL32": "Zachodniopomorskie"}
_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


# ---------------------------------------------------------------------------
# Outils
# ---------------------------------------------------------------------------

def _text(raw) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(raw or "")))).strip()


def _short(title: str, limit: int = 150) -> str:
    """Certains portails n'ont pas d'intitulé, seulement l'objet entier du
    marché : on le coupe à un mot, sans virgule pendante."""
    t = _text(title).strip(" .;,-")
    return t if len(t) <= limit else t[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-(") + "…"


def _open_until(value) -> str | None:
    """Date limite ISO si elle n'est pas passée, sinon None."""
    d = op._iso_date(str(value or "")[:10])
    return d if d and d >= date.today().isoformat() else None


def _item(source: str, ref, title: str, *, country: str, url: str, closes: str, lang: str = "", **kw) -> dict:
    text = title + " " + kw.pop("body", "")
    it = {"source": source, "source_ref": str(ref), "kind": "tender", "title_fr": title, "title_en": title,
          "country": country, "region": country, "url_fr": url, "url_en": url, "closes_at": closes,
          "specialties": op.specialties_for(text)}
    if lang:
        it["titles"] = {lang: op.sentence_case(title)}
    it.update({k: v for k, v in kw.items() if v})
    return it


def _by_terms(name: str, terms, load) -> tuple:
    """Un appel par terme (`load(terme) -> fiches`), doublons retirés, les
    autres termes continuent si l'un échoue. (fiches, erreurs)"""
    out, errors = {}, 0
    for term in terms:
        try:
            for it in load(term):
                out.setdefault(it["source_ref"], it)
        except Exception as exc:
            log.warning("%s %s: %s", name, term, exc)
            errors += 1
    if errors == len(terms):
        raise RuntimeError(f"{name} : aucun terme n'a répondu")
    return list(out.values()), errors


def _json(url: str, timeout: int = 60):
    return json.loads(op._fetch(url, timeout=timeout).decode("utf-8"))


# ---------------------------------------------------------------------------
# Espagne : Plataforma de Contratación del Sector Público
# ---------------------------------------------------------------------------

def _tag(entry: str, name: str) -> str:
    m = re.search(rf"<(?:[\w-]+:)?{name}\b[^>]*>(.*?)</(?:[\w-]+:)?{name}>", entry, re.S)
    return m.group(1).strip() if m else ""


def _placsp_chunks(url: str):
    """Le flux par morceaux de 256 Ko (séparé pour les tests)."""
    req = urllib.request.Request(url, headers={"User-Agent": op.USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        while True:
            chunk = resp.read(262144)
            if not chunk:
                return
            yield chunk


def _placsp_entries(chunks):
    """L'en-tête du flux, puis chaque avis, sans jamais garder la page entière."""
    buf = b""
    for chunk in chunks:
        *done, buf = (buf + chunk).split(b"<entry>")
        for part in done:
            yield part.decode("utf-8", "replace")
    yield buf.decode("utf-8", "replace")


def _placsp_updated(entry: str) -> str:
    m = re.search(r"<updated>([^<]+)</updated>", entry)
    return m.group(1)[:19] if m else ""


def parse_placsp(entry: str) -> tuple:
    """(référence, fiche) si l'avis parle de drone : fiche None quand il est
    clos. ('', None) pour tous les autres."""
    title = _text(_tag(entry, "title"))
    if not op.matches(title):
        return "", None
    ref = _tag(entry, "id").rsplit("/", 1)[-1]
    # PUB = publié, offres acceptées ; EV, ADJ, RES, ANUL = terminé.
    closes = _open_until(_tag(_tag(entry, "TenderSubmissionDeadlinePeriod"), "EndDate"))
    link = re.search(r'<link[^>]*href="([^"]+)"', entry)
    if _tag(entry, "ContractFolderStatusCode") != "PUB" or not closes or not link:
        return ref, None
    party, place = _tag(entry, "Party"), _tag(entry, "RealizedLocation")
    region = _text(_tag(place, "CountrySubentity"))
    return ref, _item(
        "placsp", ref, title, country="Espagne", lang="es", closes=closes, url=html.unescape(link.group(1)),
        org=_text(_tag(_tag(party, "PartyName"), "Name")), region="" if region.lower() == "españa" else region,
        city=_text(_tag(place, "CityName") or _tag(party, "CityName")), published_at=op._iso_date(_placsp_updated(entry)[:10]),
        category={"1": "goods", "2": "services", "3": "construction"}.get(_tag(_tag(entry, "ProcurementProject"), "TypeCode"), ""))


def collect_placsp(conn, state: dict) -> dict:
    """Du plus récent au plus ancien, jusqu'au dernier avis lu la veille (moins
    un quart d'heure : l'ordre du flux n'est pas strict). Le premier état vu
    d'un avis est le bon. Coupure en route : on garde ce qui est lu, et la
    nuit suivante repart du même point."""
    last = state.get("placsp_updated")
    stop = (datetime.fromisoformat(last) - timedelta(minutes=15)) if last else datetime.now() - timedelta(days=PLACSP_FIRST_DAYS)
    stop = stop.isoformat(timespec="seconds")
    url, pages, count, start, newest, seen, caught_up, error = PLACSP_FEED, 0, 0, time.time(), "", {}, False, ""
    while url and not caught_up and pages < PLACSP_PAGES and time.time() - start < PLACSP_SECONDS:
        entries = _placsp_entries(_placsp_chunks(url))
        try:
            nxt = re.search(r'<link\b(?=[^>]*rel="next")[^>]*href="([^"]+)"', next(entries))
            url, pages = html.unescape(nxt.group(1)) if nxt else "", pages + 1
            for entry in entries:
                count += 1
                when = _placsp_updated(entry)
                newest = max(newest, when)
                if when and when < stop:
                    caught_up = True
                    entries.close()
                    break
                ref, it = parse_placsp(entry)
                if ref:
                    seen.setdefault(ref, it)
        except (OSError, http.client.HTTPException) as exc:       # délai dépassé, connexion coupée
            log.warning("placsp page %s: %s", pages, exc)
            error = str(exc)[:200] or type(exc).__name__
            break
    items = [it for it in seen.values() if it]
    closed = [ref for ref, it in seen.items() if not it]
    n = op._upsert_many(conn, items)
    for ref in closed:
        conn.execute("UPDATE opportunities SET status='closed' WHERE source='placsp' AND source_ref=? AND status='published'", (ref,))
    if newest and not error:
        state["placsp_updated"] = newest
    report = {"items": n, "closed": len(closed), "pages": pages, "read": count, "caught_up": caught_up}
    return {**report, "error": error} if error else report


# ---------------------------------------------------------------------------
# Brésil : Portal Nacional de Contratações Públicas
# ---------------------------------------------------------------------------

# Sigles portugais trop courts pour les mots-clés communs (« vant » est un mot danois).
_PT = re.compile(r"\bvants?\b|\bdrones? agr[íi]col|\brpas?\b(?=[^.]{0,40}(?:drone|aeronave))", re.I)
# Formules d'ouverture des marchés brésiliens, qui repoussent le sujet hors du
# titre : « Registro de preços para futura e eventual contratação de empresa
# especializada na prestação de serviços técnicos de aerolevantamento… ».
_PT_LEAD = re.compile(
    r"^[\s\"'“”.:;,–-]*(?:\[[^\]]*\]|(?:o|constitui)?\s*(?:o\s+)?objeto d[aeo] (?:presente |deste |desta )?[\wçãõé]+(?: é| e)?(?= )|"
    r"(?:sistema de )?registro de preços?|(?:para|visando|objetivando)(?: [ao])?(?= )|(?:futura|eventual)(?:(?: e|,| ou) (?:futura|eventual))?s?|"
    r"contrataç(?:ão|ões) de (?:empresas?|pessoas? jurídicas?|serviços?)(?: \(?s?\)?)?|(?:para )?contratação(?= de aero)|"
    r"(?:técnic[ao]s? )?especializad[ao]s?|(?:na|para|em|de|a)?\s*(?:a )?(?:prestação|execução|realização|fornecimento) (?:continuada )?(?:de|do|da|dos)|"
    r"serviços?(?: técnicos?)?(?: especializados?)?(?: continuados?)?(?: de engenharia)?(?= (?:de|em|para|na) )|"
    r"(?:de|em|na|no|para|a|o)(?= ))", re.I)


def _pt_subject(text: str) -> str:
    """Le sujet du marché, sans les formules d'ouverture ; le texte entier s'il
    n'en resterait presque rien."""
    t = text
    for _ in range(14):
        cut = _PT_LEAD.sub("", t, count=1).lstrip(" \"'“”.:;,–-")
        if cut == t or len(cut) < 25:
            break
        t = cut
    return t


def parse_pncp(data: dict) -> list:
    out = []
    for r in (data or {}).get("items") or []:
        text = _text(r.get("description"))
        head = text[:300]
        closes = _open_until(r.get("data_fim_vigencia"))
        path = re.fullmatch(r"/compras/(\d+)/(\d+)/(\d+)", r.get("item_url") or "")
        if r.get("cancelado") or not closes or not path or op.NOISE.search(head) or op.title_offtopic(head):
            continue
        if not (op.KEYWORDS.search(head) or _PT.search(head)):
            continue
        subject = _pt_subject(text)
        title = _short(subject[:1].upper() + subject[1:])
        out.append(_item(
            "pncp", r.get("numero_controle_pncp") or "/".join(path.groups()), title, country="Brésil", lang="pt", closes=closes,
            url="https://pncp.gov.br/app/editais/" + "/".join(path.groups()), body=text,
            summary_fr=op.summarize(text) if len(text) > len(title) else "", summary_en=op.summarize(text) if len(text) > len(title) else "",
            org=r.get("orgao_nome"), region=BR_STATES.get(r.get("uf") or ""), city=r.get("municipio_nome"),
            published_at=op._iso_date(str(r.get("data_publicacao_pncp") or "")[:10])))
    return out


def collect_pncp(conn) -> dict:
    budget = PNCP_BUDGET       # portail en panne : on renonce, on ne l'attend pas mot après mot

    def load(term):
        nonlocal budget
        for left in range(min(PNCP_TRIES, budget) - 1, -1, -1):
            budget -= 1
            try:
                return parse_pncp(_json(PNCP_API.format(q=quote(term)), timeout=30))
            except Exception:
                if not left:
                    raise
            finally:
                time.sleep(PNCP_PAUSE)
        raise RuntimeError("plus d'essais pour cette nuit")
    items, errors = _by_terms("pncp", PNCP_TERMS, load)
    # Un même marché déposé par deux canaux : même acheteur, même texte aux accents près.
    def key(it):
        t = unicodedata.normalize("NFD", it["title_fr"].lower())
        return it.get("org"), re.sub(r"[^a-z0-9]+", "", t)[:60]
    unique = list({key(it): it for it in items}.values())
    return {"items": op._upsert_many(conn, unique), "errors": errors}


# ---------------------------------------------------------------------------
# Pays-Bas, Pologne, Suisse
# ---------------------------------------------------------------------------

def parse_tenderned(data: dict) -> list:
    out = []
    for r in (data or {}).get("content") or []:
        title, body = _text(r.get("aanbestedingNaam")), _text(r.get("opdrachtBeschrijving"))
        closes = _open_until(r.get("sluitingsDatum"))
        if not closes or not op.matches(title, body):
            continue
        out.append(_item(
            "tenderned", r.get("publicatieId"), title, country="Pays-Bas", lang="nl", closes=closes, body=body,
            url=(r.get("link") or {}).get("href") or f"https://www.tenderned.nl/aankondigingen/overzicht/{r.get('publicatieId')}",
            summary_fr=op.summarize(body), summary_en=op.summarize(body), org=r.get("opdrachtgeverNaam"),
            published_at=op._iso_date(r.get("publicatieDatum") or ""),
            category={"D": "services", "L": "goods", "W": "construction"}.get((r.get("typeOpdracht") or {}).get("code"), "")))
    return out


def collect_tenderned(conn) -> dict:
    items, errors = _by_terms("tenderned", TENDERNED_TERMS, lambda t: parse_tenderned(_json(TENDERNED_API.format(q=quote(t)))))
    return {"items": op._upsert_many(conn, items), "errors": errors}


def parse_ezamowienia(rows: list) -> list:
    out = []
    for r in rows or []:
        title, closes = _text(r.get("orderObject")), _open_until(r.get("submittingOffersDate"))
        if not closes or not r.get("objectId") or not op.matches(title):
            continue
        out.append(_item(
            "ezamowienia", r.get("bzpNumber") or r["objectId"], _short(title.strip("„”\" ")), country="Pologne", lang="pl", closes=closes,
            url=EZAM_NOTICE.format(id=r["objectId"]), org=r.get("organizationName"), city=r.get("organizationCity"),
            region=PL_REGIONS.get(r.get("organizationProvince") or ""), published_at=op._iso_date(str(r.get("publicationDate") or "")[:10]),
            category={"Delivery": "goods", "Services": "services", "Works": "construction"}.get(r.get("orderType") or "", "")))
    return out


def collect_ezamowienia(conn) -> dict:
    since, until = date.today() - timedelta(days=45), date.today() + timedelta(days=1)
    items, errors = _by_terms("ezamowienia", EZAM_TERMS, lambda t: parse_ezamowienia(
        _json(EZAM_API.format(since=since, until=until, q=quote(t)))))
    return {"items": op._upsert_many(conn, items), "errors": errors}


def parse_simap(data: dict, detail) -> list:
    """`detail(projet, publication)` rend la fiche complète : la liste ne donne
    pas la date limite, on ne la demande que pour les avis de drone récents."""
    out, floor = [], (date.today() - timedelta(days=150)).isoformat()
    for p in (data or {}).get("projects") or []:
        titles = {k: _text(v) for k, v in (p.get("title") or {}).items() if v}
        if p.get("pubType") != "tender" or (p.get("publicationDate") or "") < floor or not op.matches(" ; ".join(titles.values())):
            continue
        closes = _open_until((detail(p["id"], p["publicationId"]).get("dates") or {}).get("offerDeadline"))
        if not closes:
            continue
        first = next(iter(titles.values()))
        base = "https://www.simap.ch/{}/project-detail/" + p["id"]
        office = p.get("procOfficeName") or {}
        city = (p.get("orderAddress") or {}).get("city") or {}
        it = _item("simap", p["id"], titles.get("fr") or first, country="Suisse", closes=closes, url=base.format("fr"),
                   org=next((v for v in office.values() if v), ""), city=next((v for v in city.values() if v), ""),
                   published_at=op._iso_date(p.get("publicationDate") or ""))
        it.update(title_en=titles.get("en") or first, url_en=base.format("en"), titles=titles,
                  urls={k: base.format(k) for k in ("de", "fr", "it", "en")})
        out.append(it)
    return out


def collect_simap(conn) -> dict:
    items, errors = _by_terms("simap", SIMAP_TERMS, lambda t: parse_simap(
        _json(SIMAP_API.format(q=quote(t))), lambda i, pub: _json(SIMAP_DETAIL.format(id=i, pub=pub))))
    return {"items": op._upsert_many(conn, items), "errors": errors}


# ---------------------------------------------------------------------------
# Organismes internationaux : Banque mondiale, PNUD
# ---------------------------------------------------------------------------

def parse_worldbank(data: dict) -> list:
    out = []
    for r in (data or {}).get("procnotices") or []:
        title, body = _text(r.get("bid_description")), _text(r.get("notice_text"))
        closes = _open_until(r.get("submission_deadline_date"))
        # « Contract Award » : marché déjà attribué.
        if not closes or "award" in (r.get("notice_type") or "").lower() or not op.matches(title, body):
            continue
        country = op._country_from_location(r.get("project_ctry_name") or "")[0] or "International"
        out.append(_item(
            "worldbank", r.get("id"), _short(title), country=country, closes=closes, url=WB_NOTICE.format(id=r.get("id")), body=body,
            lang=WB_LANGS.get((r.get("notice_lang_name") or "").lower(), ""), org=r.get("contact_organization") or r.get("project_name"),
            summary_fr=op.summarize(body), summary_en=op.summarize(body), published_at=op._iso_date(str(r.get("submission_date") or "")[:10])))
    return out


def collect_worldbank(conn) -> dict:
    items, errors = _by_terms("worldbank", WB_TERMS, lambda t: parse_worldbank(_json(WB_API.format(q=quote(t)))))
    return {"items": op._upsert_many(conn, items), "errors": errors}


def _undp_date(text: str) -> str:
    m = re.search(r"(\d{1,2})-([A-Za-z]{3})-(\d{2,4})", text or "")
    if not m or m.group(2).lower() not in _MONTHS:
        return ""
    y = int(m.group(3))
    return f"{y + 2000 if y < 100 else y:04d}-{_MONTHS[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"


def parse_undp(xml: str) -> list:
    out = []
    for entry in re.findall(r"<item\b.*?</item>", xml, re.S):
        title = _text(_tag(entry, "subject") or _tag(entry, "title"))
        title = re.sub(r"\s*-\s*UNDP\s*$", "", re.sub(r"^\S*\d\S*\s*:\s*", "", title))
        closes, link = _open_until(_undp_date(_tag(entry, "description"))), html.unescape(_tag(entry, "link"))
        ref = re.search(r"(notice|nego)_id=(\d+)", link)
        if not closes or not ref or not op.matches(title):
            continue
        place = _text(_tag(entry, "duty_station_cty"))
        out.append(_item("undp", "-".join(ref.groups()), _short(title), closes=closes, url=link, org="UNDP",
                         country=op._country_from_location(place)[0] or "International",
                         published_at=op._iso_date(_tag(entry, "date")[:10])))
    return out


def collect_undp(conn) -> dict:
    return {"items": op._upsert_many(conn, parse_undp(op._fetch(UNDP_RSS, timeout=60).decode("iso-8859-1")))}


COLLECTORS = (("placsp", collect_placsp), ("pncp", collect_pncp), ("tenderned", collect_tenderned),
              ("ezamowienia", collect_ezamowienia), ("simap", collect_simap), ("worldbank", collect_worldbank),
              ("undp", collect_undp))
