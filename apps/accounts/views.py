from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.views import LoginView, PasswordChangeView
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
    template_name = "accounts/datenschutz.html"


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
