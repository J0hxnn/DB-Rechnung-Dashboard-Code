from typing import TYPE_CHECKING

from django.contrib import admin
from django.http import HttpRequest

from .models import Aenderung, Artikel, Kanal, Kostenart

if TYPE_CHECKING:
    _AdminBasis = admin.ModelAdmin[Aenderung]
else:
    _AdminBasis = admin.ModelAdmin


@admin.register(Aenderung)
class AenderungAdmin(_AdminBasis):
    """Änderungsprotokoll (T-107): nur lesen, nie ändern."""

    list_display = (
        "zeitpunkt",
        "nutzer_name",
        "modell",
        "objekt_text",
        "aktion",
        "feld",
        "alt",
        "neu",
    )
    list_filter = ("modell", "aktion", "nutzer_name")
    search_fields = ("objekt_text", "feld", "alt", "neu", "nutzer_name")
    date_hierarchy = "zeitpunkt"

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(
        self, request: HttpRequest, obj: Aenderung | None = None
    ) -> bool:
        return False

    def has_delete_permission(
        self, request: HttpRequest, obj: Aenderung | None = None
    ) -> bool:
        return False


# Einfache Pflege der Stammdaten, bis die Pflegemasken (T-046) stehen.
admin.site.register([Kanal, Artikel, Kostenart])
