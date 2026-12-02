from django.shortcuts import redirect
from django.urls import reverse


class PasswortWechselErzwingenMiddleware:
    """Konten mit Startpasswort kommen nur noch zur Passwortänderung und zum Logout."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            status = getattr(user, "kontostatus", None)
            if status is not None and status.muss_passwort_aendern:
                erlaubt = {reverse("passwort_aendern"), reverse("logout")}
                if request.path not in erlaubt and not request.path.startswith(
                    "/static/"
                ):
                    return redirect("passwort_aendern")
        return self.get_response(request)
