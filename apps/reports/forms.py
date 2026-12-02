from django import forms

from apps.imports.uploads import pruefe_upload


class PlanUploadForm(forms.Form):
    datei = forms.FileField(label="Plandatei (.xlsx oder .csv)")

    def clean_datei(self):
        datei = self.cleaned_data["datei"]
        pruefe_upload(datei, datei.name)  # gleiche Annahmeprüfung wie beim Import
        return datei
