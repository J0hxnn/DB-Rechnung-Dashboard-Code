from django.db import models

from apps.imports.models import Periode


class PlanWert(models.Model):
    """Planwert einer Kennzahl je Periode (T-075).

    `kennzahl` ist der Schlüssel aus reports.kennzahlen.KENNZAHLEN. Geldbeträge in Euro, Quoten als
    Anteil (0,6 = 60 %), deshalb vier Nachkommastellen. Die Pflege per Upload folgt über den
    Importweg aus T-061.
    """

    periode = models.ForeignKey(
        Periode, on_delete=models.CASCADE, related_name="planwerte"
    )
    kennzahl = models.CharField(max_length=40)
    betrag = models.DecimalField(max_digits=16, decimal_places=4)

    class Meta:
        ordering = ("periode", "kennzahl")
        constraints = (
            models.UniqueConstraint(
                fields=["periode", "kennzahl"], name="planwert_je_periode_und_kennzahl"
            ),
        )

    def __str__(self) -> str:
        return f"{self.periode} {self.kennzahl}: {self.betrag}"
