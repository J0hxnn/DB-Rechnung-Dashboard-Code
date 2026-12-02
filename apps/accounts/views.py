from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.views import LoginView, PasswordChangeView
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.generic import TemplateView

from .forms import LoginForm, PasswortAendernForm
from .models import Kontostatus


@method_decorator(login_not_required, name="dispatch")
class SiteLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


@method_decorator(login_not_required, name="dispatch")
class DatenschutzView(TemplateView):
    """Datenschutzhinweis, ohne Login erreichbar (T-093)."""

    template_name = "accounts/datenschutz.html"

    def get_context_data(self, **kwargs):
        kontext = super().get_context_data(**kwargs)
        kontext.update(
            impressum_url=settings.IMPRESSUM_URL,
            verantwortlicher=settings.DATENSCHUTZ_VERANTWORTLICHER,
            standort=settings.DATENSCHUTZ_STANDORT_TEXT,
            log_tage=settings.LOG_AUFBEWAHRUNG_TAGE,
        )
        return kontext


class PasswortAendernView(PasswordChangeView):
    """Passwortänderung: verlangt das alte Passwort; andere Sitzungen werden ungültig,
    weil Django die Sitzung an den Passwort-Hash bindet; die aktuelle wird erneuert."""

    template_name = "accounts/passwort_aendern.html"
    form_class = PasswortAendernForm
    success_url = "/"

    def form_valid(self, form):
        antwort = super().form_valid(form)
        Kontostatus.objects.filter(benutzer=self.request.user).update(
            muss_passwort_aendern=False
        )
        return antwort


@method_decorator(login_not_required, name="dispatch")
class PasswortVergessenView(TemplateView):
    """Kein Mailversand: Wer das Passwort vergessen hat, wendet sich an den Admin (T-135)."""

    template_name = "accounts/passwort_vergessen.html"


@login_not_required
def admin_anmeldung(request):
    """/admin/login/ hat keine eigene Anmeldung: Anonyme gehen auf /login/, Angemeldete ohne
    Mitarbeiterstatus bekommen 403 (sonst gäbe es eine Weiterleitungsschleife)."""
    if request.user.is_authenticated:
        raise PermissionDenied
    ziel = reverse("login")
    if request.GET:
        ziel += "?" + request.GET.urlencode(safe="/")
    return redirect(ziel)
