"""Pflegeseite DB-Stufen."""

from apps.imports.models import Stufe

from ..seite import Pflegeseite

SEITE = Pflegeseite(
    slug="stufen",
    modell=Stufe,
    titel="DB-Stufen",
    einzahl="DB-Stufe",
    felder=(
        "name",
        "reihenfolge",
        "bezugsobjekt",
    ),
    spalten=(
        ("Name", "name"),
        ("Reihenfolge", "reihenfolge"),
        ("Bezugsobjekt", "bezugsobjekt"),
    ),
    beschriftung={
        "name": "Name",
        "reihenfolge": "Reihenfolge (eindeutig)",
        "bezugsobjekt": "Bezugsobjekt",
    },
    hinweis="Die Stufen der Deckungsbeitragsrechnung in ihrer Reihenfolge. Die abgezogenen Kostenarten ordnet man unter „Kostenarten“ zu.",
)
