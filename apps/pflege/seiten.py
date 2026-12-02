"""Konfiguration der Pflegeseiten (Liste, Neu, Ändern). Eine neue Seite = ein Eintrag hier."""

from dataclasses import dataclass, field

from django import forms
from django.db.models import Model

from apps.ads.models import Kampagnenzuordnung

from .formulare import KampagnenzuordnungFormular


@dataclass(frozen=True)
class Pflegeseite:
    slug: str
    modell: type[Model]
    titel: str  # Mehrzahl, für Überschrift und Navigation
    einzahl: str  # für „Neu: …“ und „… ändern“
    felder: tuple[str, ...]
    spalten: tuple[tuple[str, str], ...]  # (Überschrift, Feldname)
    beschriftung: dict[str, str] = field(default_factory=dict)
    formular: type[forms.ModelForm] | None = None
    hinweis: str = ""


SEITEN: dict[str, Pflegeseite] = {
    s.slug: s
    for s in (
        Pflegeseite(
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
        ),
    )
}
