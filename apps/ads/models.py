"""Datenmodell Ads-Kosten (T-109).

Ein Kostensatz ist eine Zeile eines Werbeberichts (eine Plattform, ein Konto, eine
Kampagne, optional ein Item bzw. Produkt, ein Tag). Beträge sind DecimalField, nie
FloatField; Kosten stehen netto da. Jede Zeile verweist auf den Importlauf, aus dem
sie stammt (Rücknahme und Nachvollziehbarkeit wie bei Datenzeile).
"""

from django.db import models

from apps.imports.models import GELD_NACHKOMMA, GELD_STELLEN, Import


class AdsKostensatz(models.Model):
    datum = models.DateField()
    plattform = models.CharField(max_length=50)
    konto = models.CharField(max_length=100)
    kampagne = models.CharField(max_length=255)
    item_id = models.CharField(
        max_length=64,
        blank=True,
        default="",
        help_text="Item-/Produkt-ID der Plattform; leer, wenn der Bericht keine liefert",
    )
    klicks = models.PositiveIntegerField()
    impressionen = models.PositiveIntegerField()
    conversion_wert = models.DecimalField(
        null=True,
        blank=True,
        max_digits=GELD_STELLEN,
        decimal_places=GELD_NACHKOMMA,
        help_text="Von der Plattform gemeldeter Conversion-Wert (optional)",
    )
    kosten_netto = models.DecimalField(
        max_digits=GELD_STELLEN, decimal_places=GELD_NACHKOMMA
    )
    import_lauf = models.ForeignKey(
        Import, on_delete=models.PROTECT, related_name="ads_kosten"
    )
    zeile_nr = models.PositiveIntegerField(help_text="Zeilennummer in der Quelldatei")

    class Meta:
        ordering = ("datum", "plattform", "konto", "kampagne", "item_id")
        verbose_name = "Ads-Kostensatz"
        verbose_name_plural = "Ads-Kostensätze"
        constraints = (
            models.UniqueConstraint(
                fields=["import_lauf", "zeile_nr"], name="adskosten_nr_je_import"
            ),
        )
        indexes = (
            models.Index(
                fields=["plattform", "konto", "kampagne", "datum"],
                name="adskosten_kampagne_datum",
            ),
        )

    def __str__(self) -> str:
        return f"{self.datum} {self.plattform}/{self.kampagne}: {self.kosten_netto}"
