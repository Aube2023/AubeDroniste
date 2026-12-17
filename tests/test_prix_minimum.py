"""Un devis trop petit pour couvrir les frais Stripe est refuse (2026-12-17 :
un essai a 2 $ avait mis le solde de la plateforme a -2,55 $)."""
import pytest


@pytest.mark.parametrize("price,currency", [(2, "CAD"), (59.99, "CAD"), (39, "EUR"), (None, "USD"), (float("nan"), "CAD")])
def test_prix_trop_bas_refuse(price, currency):
    import services
    with pytest.raises(ValueError, match=currency):
        services.require_min_quote(price, currency, "en")


def test_prix_minimum_accepte():
    import services
    services.require_min_quote(60, "CAD")
    services.require_min_quote(40, "eur")


def test_devis_depose_sous_le_minimum(open_mission, pilot_user):
    import db
    import services
    with pytest.raises(ValueError, match="40 EUR"):
        services.place_bid(open_mission, pilot_user["id"], price=2, currency="EUR", description="y" * 40)
    assert not db.fetchone("SELECT 1 FROM bids WHERE mission_id=?", (open_mission,))


def test_commission_couvre_les_frais_a_chaque_palier():
    """Carte canadienne, commission taxes comprises, un seul versement du mois."""
    import config
    price = config.MIN_QUOTE_PRICE["CAD"]
    for _, pct in config.PLATFORM_FEE_TIERS:
        commission = price * pct / 100 / 1.14975
        card = price * 1.14975 * 0.029 + 0.30
        connect = 2.30 + 0.25 + price * 1.15 * 0.0025
        assert commission - card - connect > 0


def test_textes_dans_toutes_les_langues():
    import i18n
    for lang in i18n.SUPPORTED:
        assert "60 CAD" in i18n.t("pay.min_quote", lang, min="60 CAD")


def test_marge_suit_le_nombre_de_pilotes_payes(app_ctx, monkeypatch):
    import config
    import db
    import services
    monkeypatch.setattr(db, "fetchone", lambda *a, **k: {"n": 30})
    assert services.payout_buffer() == 30 * config.CONNECT_MONTHLY_COST
    monkeypatch.setattr(db, "fetchone", lambda *a, **k: {"n": 1})
    assert services.payout_buffer() == config.AUTO_PAYOUT_BUFFER
