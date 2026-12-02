"""Datenmodell (T-045, Entwurf): Perioden, Importe, Datenzeilen, Stammdaten.

Alle Beträge sind DecimalField (Postgres `numeric`), nie FloatField:
- Geld: 14 Stellen, 2 Nachkommastellen (GELD)
- Preise je Einheit (z. B. Einstandspreis): 4 Nachkommastellen (PREIS)
- Steuersatz als Anteil (0.1900): 5 Stellen, 4 Nachkommastellen (SATZ)
- Mengen: 12 Stellen, 3 Nachkommastellen (MENGE)
Zeitstempel sind zeitzonenbewusst (USE_TZ); die Zeitzonenregel folgt in T-106.
Stammdaten sind hier nur das Minimum; Gültigkeit und Pflegemasken folgen in T-046.
"""

from django.db import models

GELD = {"max_digits": 14, "decimal_places": 2}
PREIS = {"max_digits": 14, "decimal_places": 4}
SATZ = {"max_digits": 5, "decimal_places": 4}
MENGE = {"max_digits": 12, "decimal_places": 3}


class Periode(models.Model):
    jahr = models.PositiveSmallIntegerField()
    monat = models.PositiveSmallIntegerField()
    beginn = models.DateField()
    ende = models.DateField()

    class Meta:
        ordering = (
            "jahr",
            "monat",
        )
        constraints = (
            models.UniqueConstraint(fields=["jahr", "monat"], name="periode_eindeutig"),
            models.CheckConstraint(
                condition=models.Q(monat__gte=1, monat__lte=12),
                name="periode_monat_1_12",
            ),
            models.CheckConstraint(
                condition=models.Q(ende__gte=models.F("beginn")),
                name="periode_ende_nach_beginn",
            ),
        )

    def __str__(self):
        return f"{self.jahr}-{self.monat:02d}"


class Kanal(models.Model):
    """Verkaufskanal bzw. Datenquelle (Warenwirtschaft, TB.One, Avocado Store)."""

    name = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class Artikel(models.Model):
    artikelnummer = models.CharField(max_length=64, unique=True)
    bezeichnung = models.CharField(max_length=255)
    einstandspreis = models.DecimalField(null=True, blank=True, **PREIS)

    class Meta:
        ordering = ("artikelnummer",)
        verbose_name_plural = "Artikel"

    def __str__(self):
        return self.artikelnummer


class Kostenart(models.Model):
    """Kostenart. Die DB-Stufe wird in T-047/T-048 als Konfiguration ergänzt."""

    name = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class Import(models.Model):
    """Ein Importlauf; jede Datenzeile verweist darauf (Import-ID)."""

    periode = models.ForeignKey(
        Periode, on_delete=models.PROTECT, related_name="importe"
    )
    kanal = models.ForeignKey(Kanal, on_delete=models.PROTECT, related_name="importe")
    quelle = models.CharField(
        max_length=255, help_text="Dateiname oder Quellbezeichnung"
    )
    erstellt = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-erstellt",)

    def __str__(self):
        return f"Import {self.pk} ({self.periode}, {self.kanal})"


class Datenzeile(models.Model):
    class Basis(models.TextChoices):
        NETTO = "netto", "netto"
        BRUTTO = "brutto", "brutto"

    import_lauf = models.ForeignKey(
        Import, on_delete=models.PROTECT, related_name="zeilen"
    )
    zeile_nr = models.PositiveIntegerField(help_text="Zeilennummer in der Quelldatei")
    bestellnummer = models.CharField(max_length=64, blank=True)
    belegzeit = models.DateTimeField()
    kanal = models.ForeignKey(Kanal, on_delete=models.PROTECT, related_name="zeilen")
    artikel = models.ForeignKey(
        Artikel, null=True, blank=True, on_delete=models.PROTECT, related_name="zeilen"
    )
    kostenart = models.ForeignKey(
        Kostenart,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="zeilen",
    )
    betrag = models.DecimalField(**GELD)
    basis = models.CharField(max_length=6, choices=Basis.choices)
    steuersatz = models.DecimalField(null=True, blank=True, **SATZ)
    menge = models.DecimalField(null=True, blank=True, **MENGE)

    class Meta:
        ordering = (
            "import_lauf",
            "zeile_nr",
        )
        constraints = (
            models.UniqueConstraint(
                fields=["import_lauf", "zeile_nr"], name="datenzeile_nr_je_import"
            ),
        )

    def __str__(self):
        return f"{self.import_lauf_id}/{self.zeile_nr}"
