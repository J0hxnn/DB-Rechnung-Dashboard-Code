"""Pflegeseite Einstandspreise."""

from apps.imports.models import Einstandspreis

from ..seite import Pflegeseite

SEITE = Pflegeseite(
    slug="einstandspreise",
    modell=Einstandspreis,
    titel="Einstandspreise",
    einzahl="Einstandspreis",
    felder=(
        "artikel",
        "gueltig_ab",
        "preis",
    ),
    spalten=(
        ("Artikel", "artikel"),
        ("Gültig ab", "gueltig_ab"),
        ("Preis", "preis"),
    ),
    beschriftung={
        "artikel": "Artikel",
        "gueltig_ab": "Gültig ab",
        "preis": "Einstandspreis (netto, mit Punkt, z. B. 12.5000)",
    },
    hinweis="Ein Preis gilt ab seinem „gültig ab“ bis zum nächsten Eintrag. Für einen neuen Preis eine neue Zeile anlegen; alte Zeilen bleiben bestehen.",
)
