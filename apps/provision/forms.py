from django import forms

from apps.imports.forms import UploadForm
from apps.imports.models import Kanal


class ProvisionsImportForm(UploadForm):
    datei = forms.FileField(label="Provisionsabrechnung (.xlsx)")
    kanal = forms.ModelChoiceField(Kanal.objects.all(), empty_label=None)

    def clean_datei(self):
        datei = super().clean_datei()
        if self.geprueft.art != "xlsx":
            raise forms.ValidationError(
                "Die Provisionsabrechnung wird als .xlsx-Datei erwartet."
            )
        return datei
