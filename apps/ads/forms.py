from decimal import Decimal

from django import forms

from apps.imports.forms import UploadForm
from apps.imports.models import Kanal


class AdsImportForm(UploadForm):
    kanal = forms.ModelChoiceField(Kanal.objects.all(), empty_label=None)
    kosten_basis = forms.ChoiceField(
        label="Die Kosten in der Datei sind",
        choices=(("netto", "netto (ohne USt)"), ("brutto", "brutto (mit USt)")),
    )
    steuersatz_prozent = forms.DecimalField(
        label="USt-Satz in Prozent (nur bei brutto)",
        required=False,
        min_value=Decimal(0),
        max_value=Decimal(99),
        decimal_places=2,
        localize=False,
    )

    def clean(self):
        daten = super().clean()
        if (
            daten.get("kosten_basis") == "brutto"
            and daten.get("steuersatz_prozent") is None
        ):
            self.add_error(
                "steuersatz_prozent", "Bei Brutto-Kosten wird der USt-Satz gebraucht."
            )
        return daten

    def steuersatz(self) -> Decimal | None:
        """USt-Satz als Anteil (19 -> 0.19), nur bei brutto."""
        if self.cleaned_data["kosten_basis"] != "brutto":
            return None
        return self.cleaned_data["steuersatz_prozent"] / 100
