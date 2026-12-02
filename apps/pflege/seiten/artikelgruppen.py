"""Pflegeseite Artikelgruppen."""

from apps.imports.models import Artikelgruppe

from ..seite import Pflegeseite

SEITE = Pflegeseite(
    slug="artikelgruppen",
    modell=Artikelgruppe,
    titel="Artikelgruppen",
    einzahl="Artikelgruppe",
    felder=("name",),
    spalten=(("Name", "name"),),
    beschriftung={
        "name": "Name",
    },
    hinweis="Produktgruppen für die Zuordnung von Kosten und Auswertungen. Änderungen stehen im Änderungsprotokoll.",
)
