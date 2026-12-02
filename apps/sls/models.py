"""SLS-Versandrechnungen (T-133): Abrechnung des Versanddienstleisters je Paket.

Format wie das Excel-Blatt „tbl_SLS Rechnungen“. Die Verknüpfung zu den Vorgängen läuft über die
Belegnummer (apps/sls/verknuepfung.py); die Versandkosten je Artikel sind Gesamt / Anzahl Artikel.
Beträge sind DecimalField, nie FloatField.
"""

from decimal import Decimal

from django.db import models

from apps.imports.models import Import

BETRAG_STELLEN = 14
BETRAG_NACHKOMMA = 4  # Preise der Abrechnung: nicht auf Cent gerundet speichern


class SlsRechnung(models.Model):
    import_lauf = models.ForeignKey(
        Import, on_delete=models.PROTECT, related_name="sls_rechnungen"
    )
    zeile_nr = models.PositiveIntegerField(help_text="Zeilennummer in der Quelldatei")
    historydatum = models.DateField()
    belegnummer = models.CharField(max_length=64, db_index=True)
    auftragsnummer = models.CharField(max_length=64)
    auftrag_schluessel = models.CharField(
        max_length=64,
        blank=True,
        db_index=True,
        help_text="Auftragsnummer als Zahl normalisiert (wie die Excel mit *1); leer, wenn keine Zahl",
    )
    land = models.CharField(max_length=100, help_text="Länderbezeichnung")
    versandart = models.CharField(max_length=100, blank=True)
    gewicht = models.DecimalField(
        null=True, blank=True, max_digits=10, decimal_places=3
    )
    paketnummer = models.CharField(max_length=100, blank=True)
    anzahl_artikel = models.PositiveIntegerField()
    pick = models.DecimalField(
        max_digits=BETRAG_STELLEN, decimal_places=BETRAG_NACHKOMMA, default=0
    )
    pack = models.DecimalField(
        max_digits=BETRAG_STELLEN, decimal_places=BETRAG_NACHKOMMA, default=0
    )
    pack_weitere = models.DecimalField(
        max_digits=BETRAG_STELLEN,
        decimal_places=BETRAG_NACHKOMMA,
        default=0,
        help_text="Pack weitere Artikel",
    )
    versandpreis = models.DecimalField(
        max_digits=BETRAG_STELLEN, decimal_places=BETRAG_NACHKOMMA, default=0
    )
    gesamt = models.DecimalField(
        max_digits=BETRAG_STELLEN,
        decimal_places=BETRAG_NACHKOMMA,
        help_text="Gesamtkosten des Pakets laut Rechnung",
    )

    class Meta:
        ordering = ("historydatum", "belegnummer", "paketnummer")
        verbose_name = "SLS-Rechnungszeile"
        verbose_name_plural = "SLS-Rechnungszeilen"
        constraints = (
            models.UniqueConstraint(
                fields=["import_lauf", "zeile_nr"], name="slsrechnung_nr_je_import"
            ),
        )

    def __str__(self) -> str:
        return f"{self.belegnummer} {self.land}: {self.gesamt}"

    @property
    def je_artikel(self) -> Decimal:
        """Versandkosten je Artikel des Pakets (ungerundet)."""
        return self.gesamt / self.anzahl_artikel
