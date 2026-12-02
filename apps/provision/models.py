"""Provisionsabrechnung des Marktplatzes (T-099): Kopf und Zeilen, ohne Kundendaten.

Die Abrechnung ist die Ist-Provision (inklusive Zahlungsgebühr) eines Kanals für einen Zeitraum.
Sie wird nur importiert und neben der Pauschale ausgewiesen; DB1 rechnet weiter mit der Pauschale.
Gespeichert werden Bestellnummer, Artikel (GTIN) und Beträge. Die Spalte „Kunde“ der Datei
(Personennamen) wird nicht gelesen und nicht gespeichert, die Originaldatei wird nicht abgelegt.
"""

from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.imports.models import (
    GELD_NACHKOMMA,
    GELD_STELLEN,
    SATZ_NACHKOMMA,
    SATZ_STELLEN,
    Kanal,
)


class Provisionsabrechnung(models.Model):
    class Status(models.TextChoices):
        VORSCHAU = "vorschau", "Vorschau"
        UEBERNOMMEN = "uebernommen", "Übernommen"
        ZURUECKGENOMMEN = "zurueckgenommen", "Zurückgenommen"

    nummer = models.CharField(
        max_length=60, help_text="Abrechnungsnummer des Marktplatzes"
    )
    kanal = models.ForeignKey(Kanal, on_delete=models.PROTECT, related_name="+")
    zeitraum_von = models.DateField()
    zeitraum_bis = models.DateField()
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.VORSCHAU
    )
    datei_name = models.CharField(max_length=255)
    datei_hash = models.CharField(max_length=64, db_index=True)
    gesamt_warenwert = models.DecimalField(
        null=True, blank=True, max_digits=GELD_STELLEN, decimal_places=GELD_NACHKOMMA
    )
    gesamt_provision = models.DecimalField(
        null=True,
        blank=True,
        max_digits=GELD_STELLEN,
        decimal_places=GELD_NACHKOMMA,
        help_text="Provision inklusive USt laut Datei",
    )
    rechnungsbetrag = models.DecimalField(
        null=True, blank=True, max_digits=GELD_STELLEN, decimal_places=GELD_NACHKOMMA
    )
    netto_gesamt = models.DecimalField(
        max_digits=GELD_STELLEN,
        decimal_places=GELD_NACHKOMMA,
        help_text="Nettogebühr (Kosten): Summe ungerundeter Zeilen, erst die Summe gerundet",
    )
    ust_gesamt = models.DecimalField(
        max_digits=GELD_STELLEN,
        decimal_places=GELD_NACHKOMMA,
        help_text="USt auf die Gebühr (Vorsteuer, keine Kosten)",
    )
    meldungen = models.JSONField(default=list, blank=True)
    nutzer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    nutzer_name = models.CharField(max_length=150, blank=True, default="")
    erstellt = models.DateTimeField(auto_now_add=True)
    uebernommen_am = models.DateTimeField(null=True, blank=True)
    zurueckgenommen_am = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-zeitraum_bis", "-id")
        verbose_name = "Provisionsabrechnung"
        verbose_name_plural = "Provisionsabrechnungen"
        constraints = (
            models.UniqueConstraint(
                fields=["kanal", "nummer"],
                condition=models.Q(status__in=["vorschau", "uebernommen"]),
                name="provisionsabrechnung_nummer_je_kanal_aktiv",
            ),
        )

    @property
    def hat_fehler(self) -> bool:
        return any(m.get("schwere") == "fehler" for m in self.meldungen)

    def __str__(self) -> str:
        return f"{self.nummer} ({self.kanal})"


class Provisionszeile(models.Model):
    abrechnung = models.ForeignKey(
        Provisionsabrechnung, on_delete=models.CASCADE, related_name="zeilen"
    )
    zeile_nr = models.PositiveIntegerField(help_text="Zeile in der Quelldatei")
    abschnitt = models.CharField(max_length=20)
    gebucht = models.DateField()
    abrechnungsdatum = models.DateField(null=True, blank=True)
    auszahlungsbeleg = models.CharField(max_length=60, blank=True, default="")
    auszahlungsdatum = models.DateField(null=True, blank=True)
    bestellnummer = models.CharField(max_length=64, db_index=True)
    lieferland = models.CharField(max_length=10, blank=True, default="")
    transaktionstyp = models.CharField(max_length=30)
    status = models.CharField(max_length=60)
    beschreibung = models.CharField(max_length=255, blank=True, default="")
    gtin = models.CharField(max_length=32, blank=True, default="")
    warenwert = models.DecimalField(
        max_digits=GELD_STELLEN, decimal_places=GELD_NACHKOMMA
    )
    provision_satz = models.DecimalField(
        max_digits=SATZ_STELLEN, decimal_places=SATZ_NACHKOMMA
    )
    ust_satz = models.DecimalField(
        max_digits=SATZ_STELLEN, decimal_places=SATZ_NACHKOMMA
    )
    provision_brutto = models.DecimalField(
        max_digits=GELD_STELLEN, decimal_places=GELD_NACHKOMMA
    )

    class Meta:
        ordering = ("abrechnung", "zeile_nr")
        constraints = (
            models.UniqueConstraint(
                fields=["abrechnung", "zeile_nr"],
                name="provisionszeile_nr_je_abrechnung",
            ),
        )

    @property
    def provision_netto(self) -> Decimal:
        """Nettogebühr der Zeile, ungerundet (negativ bei Erstattungen)."""
        return self.provision_brutto / (1 + self.ust_satz)

    def __str__(self) -> str:
        return f"{self.abrechnung.nummer}/{self.zeile_nr}"
