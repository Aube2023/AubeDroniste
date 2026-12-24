"""Une page compte comme vue par un visiteur quand le navigateur l'a affichee
et a renvoye son jeton (visit-beacon.js) ; sinon elle reste « non confirmee »."""
import re

import bots
from tests.conftest import BEACON_HEADERS, visit_page, view_profile


def _token(html):
    return re.search(r'data-visit-beacon data-url="[^"]+" data-token="([^"]+)"', html).group(1)


def test_page_demandee_puis_confirmee(client, app_ctx):
    import services
    a = services.visits_totals(1)
    ref = lambda: {r["host"]: r["views"] for r in services.visits_by_referrer(1)["rows"]}.get("bing.com", 0)
    r0, n0 = ref(), services.get_visits()
    client.get("/", headers={"Referer": "https://www.bing.com/"})      # en-tetes parfaits, page jamais affichee
    b = services.visits_totals(1)
    assert (b["human"], b["unsure"]) == (a["human"], a["unsure"] + 1)
    assert ref() == r0 and services.get_visits() == n0
    assert visit_page(client, "/", {"Referer": "https://www.bing.com/"})
    c = services.visits_totals(1)
    assert (c["human"], c["unsure"]) == (a["human"] + 1, a["unsure"] + 1)
    assert ref() == r0 + 1 and services.get_visits() == n0 + 1


def test_jeton_rejoue_ou_faux(client, app_ctx):
    import app as appmod, services
    appmod._VISIT_MIN_SECONDS = 0
    a = services.visits_totals(1)
    tok = _token(client.get("/contact").get_data(as_text=True))
    for _ in range(3):
        assert client.post("/visite", data={"t": tok}, headers=BEACON_HEADERS).status_code == 204
    assert client.post("/visite", data={"t": tok + "x"}, headers=BEACON_HEADERS).status_code == 204
    assert client.post("/visite", headers=BEACON_HEADERS).status_code == 204
    b = services.visits_totals(1)
    assert b["human"] + b["unsure"] == a["human"] + a["unsure"] + 1     # jamais plus que les pages servies


def test_signal_trop_rapide(client, app_ctx, monkeypatch):
    import app as appmod, services
    monkeypatch.setattr(appmod, "_VISIT_MIN_SECONDS", 5)
    a = services.visits_totals(1)["human"]
    tok = _token(client.get("/").get_data(as_text=True))
    client.post("/visite", data={"t": tok}, headers=BEACON_HEADERS)
    assert services.visits_totals(1)["human"] == a


def test_le_signal_n_est_pas_juge_comme_une_page(browser_headers):
    h = dict(browser_headers, **BEACON_HEADERS)
    assert bots.reason(h) is not None and bots.signal_reason(h) is None
    assert bots.signal_reason(dict(h, **{"User-Agent": "Mozilla/5.0 (compatible; Googlebot/2.1)"})) == "ua"
    assert bots.signal_reason(dict(h, **{"Sec-Fetch-Site": "cross-site"})) == "not-same-origin"
    assert bots.signal_reason(dict(h, **{"Sec-CH-UA": '"Chromium";v="120"'})) == "client-hints-mismatch"


def test_vue_de_fiche_avec_un_vrai_signal(client, make_user, app_ctx):
    import services
    p = make_user("fiche_signal", role="pilot")
    assert view_profile(client, f"/pilotes/{p['id']}")
    assert services.profile_view_counts(p["id"])["total"] == 1


def test_robot_sans_jeton_et_pages_privees(client, auth_client, make_user):
    bot = {"User-Agent": "Mozilla/5.0 (compatible; Googlebot/2.1)"}
    assert "data-visit-beacon" not in client.get("/", headers=bot).get_data(as_text=True)
    u = make_user("vis_prive", role="client")
    assert "data-visit-beacon" not in auth_client(u["id"]).get("/espace").get_data(as_text=True)


def test_anciens_visiteurs_reclasses_une_seule_fois():
    import sqlite3
    import db
    c = sqlite3.connect(":memory:")
    c.executescript("""CREATE TABLE app_settings(key TEXT PRIMARY KEY, value TEXT, updated_at TEXT);
    CREATE TABLE visit_pages(day, path, kind, views, PRIMARY KEY(day, path, kind));
    CREATE TABLE visit_countries(day, country, kind, views, PRIMARY KEY(day, country, kind));
    CREATE TABLE visit_referrers(day, host, views, PRIMARY KEY(day, host));
    INSERT INTO visit_pages VALUES('2026-12-01','/','human',9),('2026-12-01','/','bot',4);
    INSERT INTO visit_countries VALUES('2026-12-01','CA','human',9);
    INSERT INTO visit_referrers VALUES('2026-12-01','direct',8),('2026-12-01','google.com',1);""")
    db._reclass_unconfirmed_visits(c)
    assert sorted(c.execute("SELECT kind, views FROM visit_pages")) == [("bot", 4), ("unsure", 9)]
    assert sorted(c.execute("SELECT host, views FROM visit_referrers")) == [("google.com", 1), ("~direct", 8)]
    c.execute("INSERT INTO visit_pages VALUES('2026-12-25','/','human',2)")
    db._reclass_unconfirmed_visits(c)
    assert c.execute("SELECT views FROM visit_pages WHERE kind='human'").fetchall() == [(2,)]
