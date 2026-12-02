"""Nutzer und Passwörter über die Django-Admin verwalten, ohne Mail (T-135).

Nur Konten mit „Mitarbeiterstatus“ kommen in die Admin; den ersten legt `createsuperuser` an
(docs/deploy.md). Die Admin hat keine eigene Anmeldung: /admin/login/ führt auf /login/.
Wer ein Konto anlegt oder ein Passwort setzt, kennt das Passwort; deshalb muss der Nutzer es bei
der nächsten Anmeldung ändern (Kontostatus.muss_passwort_aendern, T-028).
"""

from axes.models import AccessAttempt
from axes.utils import reset
from django.conf import settings
from django.contrib import admin, messages
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin

from .models import Kontostatus

Nutzer = get_user_model()
admin.site.unregister(Nutzer)


def _erzwinge_passwortwechsel(benutzer_id: int) -> None:
    Kontostatus.objects.update_or_create(
        benutzer_id=benutzer_id, defaults={"muss_passwort_aendern": True}
    )


@admin.register(Nutzer)
class NutzerAdmin(UserAdmin):
    list_display = (
        "username",
        "is_active",
        "is_staff",
        "last_login",
        "muss_passwort_aendern",
        "gesperrt_nach_fehlversuchen",
    )
    list_filter = ("is_active", "is_staff", "is_superuser")
    actions = (
        "sperren",
        "entsperren",
        "sperre_aufheben",
        "passwortwechsel_erzwingen",
    )

    @admin.display(boolean=True, description="Passwort ändern nötig")
    def muss_passwort_aendern(self, obj):
        status = getattr(obj, "kontostatus", None)
        return bool(status and status.muss_passwort_aendern)

    @admin.display(boolean=True, description="Gesperrt (Fehlversuche)")
    def gesperrt_nach_fehlversuchen(self, obj):
        return AccessAttempt.objects.filter(
            username=obj.username,
            failures_since_start__gte=settings.AXES_FAILURE_LIMIT,
        ).exists()

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change:  # neues Konto: das gesetzte Passwort kennt der Admin
            _erzwinge_passwortwechsel(obj.pk)

    def user_change_password(self, request, id, form_url=""):
        antwort = super().user_change_password(request, id, form_url)
        if (
            request.method == "POST"
            and antwort.status_code == 302
            and str(request.user.pk)
            != str(id)  # das eigene Passwort kennt nur man selbst
        ):
            _erzwinge_passwortwechsel(int(id))
        return antwort

    @admin.action(description="Konten sperren (Anmeldung nicht mehr möglich)")
    def sperren(self, request, queryset):
        ohne_selbst = queryset.exclude(pk=request.user.pk)
        if ohne_selbst.count() != queryset.count():
            self.message_user(
                request, "Das eigene Konto wird nicht gesperrt.", messages.WARNING
            )
        anzahl = ohne_selbst.update(is_active=False)
        self.message_user(request, f"{anzahl} Konto/Konten gesperrt.")

    @admin.action(description="Konten entsperren")
    def entsperren(self, request, queryset):
        anzahl = queryset.update(is_active=True)
        self.message_user(request, f"{anzahl} Konto/Konten entsperrt.")

    @admin.action(description="Sperre nach Fehlversuchen aufheben")
    def sperre_aufheben(self, request, queryset):
        entfernt = sum(
            reset(username=n) for n in queryset.values_list("username", flat=True)
        )
        self.message_user(
            request, f"Sperre aufgehoben ({entfernt} Fehlversuchs-Einträge entfernt)."
        )

    @admin.action(description="Passwortwechsel bei der nächsten Anmeldung erzwingen")
    def passwortwechsel_erzwingen(self, request, queryset):
        for pk in queryset.values_list("pk", flat=True):
            _erzwinge_passwortwechsel(pk)
        self.message_user(
            request, f"{queryset.count()} Konto/Konten müssen das Passwort ändern."
        )
