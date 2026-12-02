"""Gesperrte Konten bekommen dieselbe Antwort wie bei falschem Passwort (T-033)."""

from django.shortcuts import render

from .forms import LoginForm


def gesperrt_wie_falsches_passwort(request, credentials, *args, **kwargs):
    # Die Formularpruefung scheitert wegen der Sperre und erzeugt dieselbe Fehlermeldung
    # und dieselbe Seite (Status 200) wie bei falschem Nutzer oder Passwort.
    form = LoginForm(request, data=request.POST)
    return render(request, "accounts/login.html", {"form": form}, status=200)
