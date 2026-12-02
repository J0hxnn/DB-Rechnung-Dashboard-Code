from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.views import LoginView
from django.utils.decorators import method_decorator
from django.views.generic import TemplateView

from .forms import LoginForm


@method_decorator(login_not_required, name="dispatch")
class SiteLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


@method_decorator(login_not_required, name="dispatch")
class DatenschutzView(TemplateView):
    template_name = "accounts/datenschutz.html"
