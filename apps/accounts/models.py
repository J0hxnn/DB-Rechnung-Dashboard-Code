from django.conf import settings
from django.db import models


class Kontostatus(models.Model):
    """Zusatzangaben je Konto, ohne das User-Modell zu tauschen (T-028)."""

    benutzer = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="kontostatus"
    )
    muss_passwort_aendern = models.BooleanField(default=False)

    def __str__(self) -> str:
        return f"Kontostatus {self.benutzer}"
