from decimal import Decimal

from django import forms

from apps.imports.forms import UploadForm
from apps.imports.models import Kanal

from .periodenregel import erster_tag
from .vorlagen import VORLAGEN


class AdsImportForm(UploadForm):
    kanal = forms.ModelChoiceField(Kanal.objects.all(), empty_label=None)
    monat = forms.CharField(
        label="Kalendermonat der Kosten (JJJJ-MM)",
        max_length=7,
        widget=forms.TextInput(
            attrs={"placeholder": "2026-11", "pattern": r"\d{4}-\d{2}"}
        ),
        help_text="Die Kosten zählen komplett in diesem Monat. Standard: ein Export je Kalendermonat.",
    )
    vorlage = forms.ChoiceField(label="Vorlage", initial="auto", choices=())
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

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["vorlage"].choices = (
            ("auto", "Automatisch erkennen"),
            ("generisch", "Generisch (Datum, Plattform, Kampagne, Kosten)"),
            *((v.schluessel, v.label) for v in VORLAGEN.values()),
        )

    def clean_monat(self):
        try:
            self.erster_tag = erster_tag(self.cleaned_data["monat"].strip())
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from exc
        return self.cleaned_data["monat"].strip()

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

    def monat_tag(self):
        """Erster Tag des angegebenen Kalendermonats."""
        return self.erster_tag

    def steuersatz(self) -> Decimal | None:
        """USt-Satz als Anteil (19 -> 0.19), nur bei brutto."""
        if self.cleaned_data["kosten_basis"] != "brutto":
            return None
        return self.cleaned_data["steuersatz_prozent"] / 100
