"""Datenmodell (T-045, Entwurf): Perioden, Importe, Datenzeilen, Stammdaten.

Alle Beträge sind DecimalField (Postgres `numeric`), nie FloatField:
- Geld: 14 Stellen, 2 Nachkommastellen (GELD)
- Preise je Einheit (z. B. Einstandspreis): 4 Nachkommastellen (PREIS)
- Steuersatz als Anteil (0.1900): 5 Stellen, 4 Nachkommastellen (SATZ)
- Mengen: 12 Stellen, 3 Nachkommastellen (MENGE)
Zeitstempel sind zeitzonenbewusst (USE_TZ); die Zeitzonenregel folgt in T-106.
Stammdaten sind hier nur das Minimum; Gültigkeit und Pflegemasken folgen in T-046.
"""

from django.conf import settings
from django.db import models

GELD_STELLEN = 14
GELD_NACHKOMMA = 2
PREIS_STELLEN = 14
PREIS_NACHKOMMA = 4
SATZ_STELLEN = 5
SATZ_NACHKOMMA = 4
MENGE_STELLEN = 12
MENGE_NACHKOMMA = 3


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
    einstandspreis = models.DecimalField(
        null=True, blank=True, max_digits=PREIS_STELLEN, decimal_places=PREIS_NACHKOMMA
    )

    class Meta:
        ordering = ("artikelnummer",)
        verbose_name_plural = "Artikel"

    def __str__(self):
        return self.artikelnummer


class Kostenart(models.Model):
    """Kostenart mit genau einer DB-Stufe (T-048).

    `stufe` ist vorläufig der Stufenname; T-047 ersetzt ihn durch die
    konfigurierbare Stufe. `begruendung` hält die Antwort auf die Prüffrage
    (siehe calc/stufen.py).
    """

    name = models.CharField(max_length=100, unique=True)
    stufe = models.CharField(max_length=50, blank=True, default="")
    begruendung = models.TextField(blank=True, default="")

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class Import(models.Model):
    """Ein Importlauf; jede Datenzeile verweist darauf (Import-ID).

    Protokollfelder für T-061 bis T-068. `kontrollsummen` enthält Beträge als
    Strings (z. B. {"summe_netto": "1234.50"}), nie als JSON-Zahl (kein float).
    """

    class Status(models.TextChoices):
        VORSCHAU = "vorschau", "Vorschau"
        UEBERNOMMEN = "uebernommen", "Übernommen"
        ZURUECKGENOMMEN = "zurueckgenommen", "Zurückgenommen"

    periode = models.ForeignKey(
        Periode, on_delete=models.PROTECT, related_name="importe"
    )
    kanal = models.ForeignKey(Kanal, on_delete=models.PROTECT, related_name="importe")
    quelle = models.CharField(
        max_length=255, help_text="Dateiname oder Quellbezeichnung"
    )
    erstellt = models.DateTimeField(auto_now_add=True)
    nutzer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="importe",
    )
    datei_name = models.CharField(max_length=255, blank=True)
    datei_hash = models.CharField(max_length=64, blank=True, db_index=True)
    datei_pfad = models.CharField(max_length=500, blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.VORSCHAU
    )
    vorlage = models.CharField(max_length=100, blank=True)
    zeilen_ok = models.PositiveIntegerField(default=0)
    zeilen_warnung = models.PositiveIntegerField(default=0)
    zeilen_fehler = models.PositiveIntegerField(default=0)
    kontrollsummen = models.JSONField(default=dict, blank=True)
    zuordnung = models.JSONField(
        default=dict, blank=True, help_text="Gewählte Spaltenzuordnung"
    )
    uebernommen_am = models.DateTimeField(null=True, blank=True)
    zurueckgenommen_am = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-erstellt",)

    def __str__(self):
        return f"Import {self.pk} ({self.periode}, {self.kanal})"


class Importzeile(models.Model):
    """Staging-Zeile für die Importvorschau; Datenzeile hält nur Übernommenes.

    `rohwerte`: Beträge als Strings, nie als JSON-Zahl (kein float).
    """

    class Status(models.TextChoices):
        OK = "ok", "ok"
        WARNUNG = "warnung", "Warnung"
        FEHLER = "fehler", "Fehler"

    import_lauf = models.ForeignKey(
        Import, on_delete=models.CASCADE, related_name="vorschau_zeilen"
    )
    zeile_nr = models.PositiveIntegerField(help_text="Zeilennummer in der Quelldatei")
    rohwerte = models.JSONField(default=dict)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OK)
    meldungen = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ("import_lauf", "zeile_nr")
        constraints = (
            models.UniqueConstraint(
                fields=["import_lauf", "zeile_nr"], name="importzeile_nr_je_import"
            ),
        )

    def __str__(self):
        return f"Vorschau {self.import_lauf_id}/{self.zeile_nr}"


class Datenzeile(models.Model):
    class Basis(models.TextChoices):
        NETTO = "netto", "netto"
        BRUTTO = "brutto", "brutto"

    import_lauf = models.ForeignKey(
        Import, on_delete=models.PROTECT, related_name="zeilen"
    )
    zeile_nr = models.PositiveIntegerField(help_text="Zeilennummer in der Quelldatei")
    bestellnummer = models.CharField(max_length=64, blank=True)
    position = models.CharField(max_length=32, blank=True, default="")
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
    betrag = models.DecimalField(max_digits=GELD_STELLEN, decimal_places=GELD_NACHKOMMA)
    basis = models.CharField(max_length=6, choices=Basis.choices)
    steuersatz = models.DecimalField(
        null=True, blank=True, max_digits=SATZ_STELLEN, decimal_places=SATZ_NACHKOMMA
    )
    menge = models.DecimalField(
        null=True, blank=True, max_digits=MENGE_STELLEN, decimal_places=MENGE_NACHKOMMA
    )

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
        # Fachlicher Schlüssel (T-066) ist noch offen [E]; bis die Excel da ist
        # nur ein Suchindex, keine Eindeutigkeit.
        indexes = (
            models.Index(
                fields=["kanal", "bestellnummer", "position"],
                name="datenzeile_schluessel",
            ),
        )

    def __str__(self):
        return f"{self.import_lauf_id}/{self.zeile_nr}"


class Aenderung(models.Model):
    """Änderungsprotokoll für Stammdaten und Gebührenregeln (T-107).

    Eine Zeile je geändertem Feld: wer, wann, alter und neuer Wert (als Text,
    Decimal exakt). Das Protokoll wird nur über apps/imports/protokoll.py
    geschrieben und ist in der Oberfläche schreibgeschützt. Massenänderungen
    per QuerySet.update() umgehen die Signale und sind für Stammdaten zu
    vermeiden.
    """

    class Aktion(models.TextChoices):
        ANGELEGT = "angelegt", "angelegt"
        GEAENDERT = "geaendert", "geändert"
        GELOESCHT = "geloescht", "gelöscht"

    zeitpunkt = models.DateTimeField(auto_now_add=True, db_index=True)
    nutzer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    nutzer_name = models.CharField(max_length=150, blank=True, default="")
    modell = models.CharField(max_length=100)
    objekt_id = models.CharField(max_length=64)
    objekt_text = models.CharField(max_length=255, blank=True, default="")
    aktion = models.CharField(max_length=10, choices=Aktion.choices)
    feld = models.CharField(max_length=100)
    alt = models.TextField(blank=True, default="")
    neu = models.TextField(blank=True, default="")

    class Meta:
        ordering = ("-zeitpunkt", "-id")
        verbose_name = "Änderung"
        verbose_name_plural = "Änderungsprotokoll"
        indexes = (
            models.Index(fields=["modell", "objekt_id"], name="aenderung_objekt"),
        )

    def __str__(self):
        return f"{self.zeitpunkt:%Y-%m-%d %H:%M} {self.modell} {self.feld}"
