"""Pflegeseite Kampagnenzuordnung (T-112)."""

from apps.ads.models import Kampagnenzuordnung

from ..formulare import KampagnenzuordnungFormular
from ..seite import Pflegeseite

SEITE = Pflegeseite(
    slug="kampagnen",
    modell=Kampagnenzuordnung,
    titel="Kampagnenzuordnungen",
    einzahl="Kampagnenzuordnung",
    felder=(
        "plattform",
        "konto",
        "kampagne",
        "gueltig_ab",
        "kanal",
        "artikelgruppe",
        "artikel",
    ),
    spalten=(
        ("Plattform", "plattform"),
        ("Konto", "konto"),
        ("Kampagne", "kampagne"),
        ("Gültig ab", "gueltig_ab"),
        ("Kostentopf", "topf"),
    ),
    beschriftung={
        "plattform": "Plattform",
        "konto": "Konto",
        "kampagne": "Kampagne",
        "gueltig_ab": "Gültig ab",
        "kanal": "Kostentopf: Kanal",
        "artikelgruppe": "Kostentopf: Produktgruppe",
        "artikel": "Kostentopf: Produkt",
    },
    formular=KampagnenzuordnungFormular,
    hinweis="Jede Kampagne gehört ab dem Datum zu genau einem Kostentopf: einem Kanal, einer Produktgruppe oder einem Produkt. Eine Änderung gilt ab ihrem „gültig ab“; frühere Zeilen bleiben bestehen.",
)
