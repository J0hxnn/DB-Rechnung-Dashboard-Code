import calendar
import datetime as dt

from django import forms

from .models import Kanal, Periode
from .uploads import pruefe_upload


class UploadForm(forms.Form):
    datei = forms.FileField(label="Datei (.xlsx oder .csv)")

    def clean_datei(self):
        # DATA_UPLOAD_MAX_MEMORY_SIZE zählt Dateien nicht mit: eigene Prüfung hier.
        datei = self.cleaned_data["datei"]
        self.geprueft = pruefe_upload(datei, datei.name)
        return datei


class ImportForm(UploadForm):
    jahr = forms.IntegerField(min_value=2000, max_value=2100)
    monat = forms.IntegerField(min_value=1, max_value=12)
    kanal = forms.ModelChoiceField(Kanal.objects.all(), empty_label=None)

    def periode(self):
        jahr, monat = self.cleaned_data["jahr"], self.cleaned_data["monat"]
        letzter = calendar.monthrange(jahr, monat)[1]
        periode, _ = Periode.objects.get_or_create(
            jahr=jahr,
            monat=monat,
            defaults={
                "beginn": dt.date(jahr, monat, 1),
                "ende": dt.date(jahr, monat, letzter),
            },
        )
        return periode
