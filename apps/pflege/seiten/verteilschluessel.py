"""Pflegeseite Verteilschlüssel je Kostentopf (T-113)."""

from typing import Any

from django import forms

from apps.ads.models import Verteilschluessel

from ..formulare import PflegeFormular
from ..seite import Pflegeseite

DB1_WARNUNG = "DB1 als Schlüssel verschleiert Verluste: Produkte mit hohem DB1 bekommen mehr Ads, Verlustbringer weniger."


class VerteilschluesselFormular(PflegeFormular):
    """Genau ein Kostentopf; DB1 nur mit ausdrücklicher Bestätigung."""

    db1_bestaetigt = forms.BooleanField(
        required=False,
        label="Ich habe verstanden: DB1 als Schlüssel verschleiert Verluste",
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["schluessel"].help_text = DB1_WARNUNG

    def clean(self) -> dict[str, Any]:
        daten = super().clean() or {}
        gewaehlt = [n for n in ("kanal", "artikelgruppe") if daten.get(n) is not None]
        if len(gewaehlt) != 1:
            self.add_error(
                None, "Genau einen Kostentopf wählen: Kanal oder Produktgruppe."
            )
        if daten.get("schluessel") == Verteilschluessel.Art.DB1 and not daten.get(
            "db1_bestaetigt"
        ):
            self.add_error("db1_bestaetigt", f"{DB1_WARNUNG} Bitte bestätigen.")
        return daten


SEITE = Pflegeseite(
    slug="verteilschluessel",
    modell=Verteilschluessel,
    titel="Verteilschlüssel",
    einzahl="Verteilschlüssel",
    felder=("kanal", "artikelgruppe", "schluessel", "gueltig_ab"),
    spalten=(
        ("Kostentopf", "topf"),
        ("Schlüssel", "schluessel_anzeige"),
        ("Gültig ab", "gueltig_ab"),
    ),
    beschriftung={
        "kanal": "Kostentopf: Kanal",
        "artikelgruppe": "Kostentopf: Produktgruppe",
        "schluessel": "Verteilschlüssel",
        "gueltig_ab": "Gültig ab",
    },
    formular=VerteilschluesselFormular,
    hinweis="Nach diesem Schlüssel werden Ads, die keinem Produkt direkt gehören, auf die Produkte eines Kanals oder einer Produktgruppe verteilt. Ohne Eintrag gilt der Nettoumsatz. Eine Änderung gilt ab ihrem „gültig ab“; frühere Zeilen bleiben bestehen.",
)
