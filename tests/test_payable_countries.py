"""Pays payables : la regle doit reconnaitre un pays sous le nom que le site
ENREGISTRE (liste du formulaire d'inscription, config.COUNTRIES).

Cas reel du 2026-12-11 : un pilote de Republique tcheque, donc en Europe, se
voyait repondre « les paiements sont desactives dans votre pays ». La table
des alias connaissait « tchequie » et « czechia », pas « République tchèque »,
ni « Suède », « Grèce », « Lettonie »... : 15 pays payables refuses a tort.
"""
import json
import os

import pytest

import config
import payments

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _noms_du_site():
    with open(os.path.join(RACINE, "geodata", "country_iso2.json"), encoding="utf-8") as f:
        return json.load(f)


def test_chaque_pays_payable_est_reconnu_sous_son_nom_du_site():
    noms = _noms_du_site()
    for code in sorted(payments._STRIPE_CONNECT_COUNTRIES):
        assert code in noms, code
        assert payments._country_for_stripe(noms[code]) == code, noms[code]


def test_la_liste_du_formulaire_couvre_les_pays_payables():
    payables = {payments._country_for_stripe(n) for n in config.COUNTRIES} - {None}
    # Gibraltar n'est pas dans la liste du formulaire (territoire, pas un pays).
    assert payables == set(payments._STRIPE_CONNECT_COUNTRIES) - {"GI"}


@pytest.mark.parametrize("nom,code", [
    ("République tchèque", "CZ"), ("republique tcheque", "CZ"),
    ("Czech Republic", "CZ"), ("Tchéquie", "CZ"), ("  Suède ", "SE"),
    ("Norvège", "NO"), ("Grèce", "GR"), ("Lettonie", "LV"), ("Slovaquie", "SK"),
    ("Royaume-Uni", "GB"), ("États-Unis", "US"), ("Canada", "CA"), ("cz", "CZ"),
])
def test_ecritures_acceptees(nom, code):
    assert payments._country_for_stripe(nom) == code
    assert payments.country_is_payable(nom)


@pytest.mark.parametrize("nom", [
    "Inde", "Serbie", "Brésil", "Australie", "Mexique", "Cameroun", "Nigeria",
    "Niger", "Tchad", "Islande", "Émirats arabes unis", "", "Pays imaginaire",
])
def test_pays_non_payables_restent_refuses(nom):
    assert payments._country_for_stripe(nom) is None
    assert not payments.country_is_payable(nom)
