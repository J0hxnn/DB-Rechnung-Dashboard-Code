"""Kürzel der Excel ↔ Kanalnamen: die eine feste Zuordnung (T-130)."""

import pytest

from calc.kanaele import KANAL_NAME, gleicher_kanal, kanalname_fuer, kuerzel_fuer

SCHREIBWEISEN = {
    "OTT": ["OTT", "ott", "Otto", "OTTO", "otto.de", " Otto "],
    "AY": ["AY", "ay", "About You", "about-you", "AboutYou", "ABOUT_YOU"],
    "AVO": ["AVO", "Avocado Store", "avocado", "AvocadoStore", "avocado-store"],
    "LIM": ["LIM", "Limango", "limango"],
    "GAL": ["GAL", "Galeria", "galeria", "GALERIA"],
    "BOL": ["BOL", "Bol", "bol.com", "BOL.COM"],
    "Shopify": ["Shopify", "shopify", "SHOPIFY"],
}


def test_alle_kuerzel_der_excel_sind_abgedeckt() -> None:
    assert set(KANAL_NAME) == {"OTT", "AY", "AVO", "LIM", "GAL", "BOL", "Shopify"}
    assert set(SCHREIBWEISEN) == set(KANAL_NAME)


@pytest.mark.parametrize(
    ("kuerzel", "text"),
    [(k, t) for k, liste in SCHREIBWEISEN.items() for t in liste],
)
def test_jede_schreibweise_fuehrt_auf_ihr_kuerzel(kuerzel: str, text: str) -> None:
    assert kuerzel_fuer(text) == kuerzel
    assert kanalname_fuer(text) == KANAL_NAME[kuerzel]


@pytest.mark.parametrize(
    "text", ["", "Google", "Meta", "Amazon", "Ottoman", "AYE", "AV", "   ", "Galaxus"]
)
def test_unbekanntes_wird_nie_geraten(text: str) -> None:
    assert kuerzel_fuer(text) is None
    assert kanalname_fuer(text) is None


def test_kanonische_namen_sind_eindeutig() -> None:
    assert len(set(KANAL_NAME.values())) == len(KANAL_NAME)


def test_gleicher_kanal() -> None:
    assert gleicher_kanal("AY", "About You")
    assert gleicher_kanal("Otto", "OTT")
    assert not gleicher_kanal("AY", "Otto")
    assert not gleicher_kanal("Google", "Google")  # unbekannt ist nie gleich
    assert not gleicher_kanal("", "")
