"""Formulare der Pflegeseiten: deutsche Meldungen, Datumsfelder als Datumsauswahl."""

from typing import Any

from django import forms
from django.core.exceptions import ValidationError

from apps.imports.models import Artikel

from .suche import ArtikelSuchfeld

DEUTSCH = {
    "required": "Bitte ausfüllen.",
    "invalid": "Ungültiger Wert.",
    "invalid_choice": "Bitte eine der angebotenen Möglichkeiten wählen.",
    "max_digits": "Zu viele Stellen.",
    "max_decimal_places": "Zu viele Nachkommastellen.",
    "max_whole_digits": "Zu viele Stellen vor dem Komma.",
    "max_length": "Zu lang.",
    "min_value": "Wert ist zu klein.",
    "max_value": "Wert ist zu groß.",
}
SCHON_VORHANDEN = "Diesen Eintrag gibt es schon (gleiche Angaben, gleiches „gültig ab“). Bitte den vorhandenen ändern."


class PflegeFormular(forms.ModelForm):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        for feld in self.fields.values():
            feld.error_messages = {**feld.error_messages, **DEUTSCH}
            if isinstance(feld, forms.ModelChoiceField):
                feld.empty_label = "– bitte wählen –"
                if feld.queryset is not None and feld.queryset.model is Artikel:
                    feld.widget = (
                        ArtikelSuchfeld()
                    )  # Suchfeld statt Liste aller Artikel
            if isinstance(feld, forms.DateField):
                feld.widget = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")

    def validate_constraints(self) -> None:
        # Erst die Eingabefehler beheben lassen; die DB-Regeln (eindeutig, genau ein Topf)
        # prüfen wir danach, damit keine englischen Doppelmeldungen entstehen.
        if self._errors:  # type: ignore[attr-defined]
            return
        super().validate_constraints()

    def _update_errors(self, errors: ValidationError) -> None:
        if hasattr(errors, "error_dict"):
            errors = ValidationError(
                {
                    feld: [
                        ValidationError(SCHON_VORHANDEN, code=e.code)
                        if e.code in ("unique", "unique_together")
                        else e
                        for e in liste
                    ]
                    for feld, liste in errors.error_dict.items()
                }
            )
        super()._update_errors(errors)  # type: ignore[misc]


class KampagnenzuordnungFormular(PflegeFormular):
    """Genau ein Kostentopf (Kanal, Produktgruppe oder Produkt), freundlicher als die DB-Regel."""

    def clean(self) -> dict[str, Any]:
        daten = super().clean() or {}
        gewaehlt = [
            n for n in ("kanal", "artikelgruppe", "artikel") if daten.get(n) is not None
        ]
        if len(gewaehlt) != 1:
            self.add_error(
                None,
                "Genau einen Kostentopf wählen: Kanal, Produktgruppe oder Produkt.",
            )
        return daten
