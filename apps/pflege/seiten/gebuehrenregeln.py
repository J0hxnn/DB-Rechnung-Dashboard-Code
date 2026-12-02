"""Pflegeseite Gebührenregeln."""

from apps.imports.models import Gebuehrenregel

from ..seite import Pflegeseite

SEITE = Pflegeseite(
    slug="gebuehrenregeln",
    modell=Gebuehrenregel,
    titel="Gebührenregeln",
    einzahl="Gebührenregel",
    felder=(
        "kanal",
        "art",
        "satz",
        "pauschale",
        "gueltig_ab",
    ),
    spalten=(
        ("Kanal", "kanal"),
        ("Art", "art"),
        ("Satz", "satz"),
        ("Pauschale", "pauschale"),
        ("Gültig ab", "gueltig_ab"),
    ),
    beschriftung={
        "kanal": "Kanal",
        "art": "Art",
        "satz": "Satz als Anteil (mit Punkt, z. B. 0.1500 für 15 %)",
        "pauschale": "Pauschale je Vorgang (netto, z. B. 0.35)",
        "gueltig_ab": "Gültig ab",
    },
    hinweis="Gebühr = Satz × Erlös + Pauschale je Vorgang. Gilt ab dem „gültig ab“; für eine neue Regel eine neue Zeile anlegen. Ist-Werte aus der Abrechnung haben Vorrang.",
)
