from django import forms

from .uploads import pruefe_upload


class UploadForm(forms.Form):
    datei = forms.FileField(label="Datei (.xlsx oder .csv)")

    def clean_datei(self):
        # DATA_UPLOAD_MAX_MEMORY_SIZE zählt Dateien nicht mit: eigene Prüfung hier.
        datei = self.cleaned_data["datei"]
        self.geprueft = pruefe_upload(datei, datei.name)
        return datei
