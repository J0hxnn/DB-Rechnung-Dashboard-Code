from django import forms

from apps.imports.forms import UploadForm
from apps.imports.models import Kanal


class SlsImportForm(UploadForm):
    kanal = forms.ModelChoiceField(
        Kanal.objects.all(),
        empty_label=None,
        help_text="Nur die Zuordnung im Import-Protokoll; die Versandkosten gelten für alle Kanäle und werden über die Belegnummer zugeordnet.",
    )
