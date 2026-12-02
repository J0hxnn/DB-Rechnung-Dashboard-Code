from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from apps.imports import services

from .forms import AdsImportForm
from .importieren import starte_ads_import


@login_required
@require_http_methods(["GET", "POST"])
def hochladen(request):
    form = AdsImportForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            imp = starte_ads_import(
                form.cleaned_data["datei"],
                form.cleaned_data["datei"].name,
                form.cleaned_data["kanal"],
                request.user,
                form.cleaned_data["kosten_basis"],
                form.steuersatz(),
            )
        except services.ImportFehler as exc:
            form.add_error(None, str(exc))
        else:
            return redirect("imports:vorschau", pk=imp.pk)
    return render(request, "ads/hochladen.html", {"form": form})
