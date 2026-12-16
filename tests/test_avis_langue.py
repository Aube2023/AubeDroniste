"""Avis de nouveau message dans la langue du destinataire."""
import pytest

import db
import i18n
import mailer
from config import COUNTRIES


@pytest.fixture
def avis(monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "_smtp_config", lambda: {
        "host": "x", "port": 25, "user": "", "password": "", "tls": False,
        "from_email": "a@b.co", "from_name": "AubePilot"})
    monkeypatch.setattr(mailer, "_send_via_smtp", lambda msg, cfg: sent.append(msg) or True)
    real = mailer.send
    monkeypatch.setattr(mailer, "send", lambda **kw: real(**{**kw, "async_": False}))
    return sent


def _send(user, country, lang=None):
    db.execute("UPDATE users SET country=?, lang=? WHERE id=?", (country, lang, user["id"]))
    who = {"id": user["id"], "email": user["email"]}
    assert mailer.send_new_message(who, {"id": 77, "full_name": "Ana Soto"},
                                   {"id": 8, "title": "Calama"}, "Hola <b>x</b>")
    assert mailer.send_new_contact_message(who, {"id": 77, "full_name": "Ana Soto"}, "Hola <b>x</b>", "/messages")


def _bodies(msg):
    return [p.get_content() for p in msg.walk() if p.get_content_maintype() == "text"]


def test_chili_sans_langue_choisie_recoit_l_espagnol(make_user, app_ctx, avis):
    _send(make_user("avisclient"), "Chili")
    assert avis[0]["Subject"] == "Nuevo mensaje, Calama"
    for msg in avis:
        for body in _bodies(msg):
            assert "Ana Soto le escribió en AubePilot" in body and "Abrir la conversación" in body
            assert "vous a écrit" not in body and "sent you" not in body
        assert "<b>x</b>" not in _bodies(msg)[1]
    assert "/messages/8/77" in _bodies(avis[0])[1]


def test_langue_du_compte_passe_avant_le_pays(make_user, app_ctx, avis):
    _send(make_user("avisclient"), "Chili", "ar")
    assert 'dir="rtl"' in _bodies(avis[0])[1]
    assert i18n.t("messages.open", lang="ar") in _bodies(avis[0])[0]


def test_pays_a_plusieurs_langues_reste_bilingue(make_user, app_ctx, avis):
    _send(make_user("avisclient"), "Canada")
    for msg in avis:
        for body in _bodies(msg):
            assert "vous a écrit" in body and ("sent you" in body or "wrote you" in body)


def test_table_des_pays():
    assert set(mailer._COUNTRY_LANG.values()) <= set(i18n.SUPPORTED)
    assert {c for c in mailer._COUNTRY_LANG if c not in COUNTRIES} <= {"Viêt Nam", "Vietnam"}
