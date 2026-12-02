"""Seite „DB-Stufen“ (T-108): je Stufe die enthaltenen Kostenarten, schreibgeschützt."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.imports.models import Kostenart, Stufe


@login_required
@never_cache
@require_GET
def stufen(request):
    stufenliste = [
        {
            "name": s.name,
            "reihenfolge": s.reihenfolge,
            "bezug": s.get_bezugsobjekt_display(),
            "kostenarten": [
                {"name": k.name, "begruendung": k.begruendung}
                for k in s.kostenarten.order_by("name")
            ],
        }
        for s in Stufe.objects.order_by("reihenfolge")
    ]
    ohne_stufe = list(
        Kostenart.objects.filter(stufe__isnull=True)
        .order_by("name")
        .values_list("name", flat=True)
    )
    return render(
        request,
        "reports/stufen.html",
        {"stufen": stufenliste, "ohne_stufe": ohne_stufe},
    )
