"""Datenmodell Ads-Kosten (T-109).

Ein Kostensatz ist eine Zeile eines Werbeberichts (eine Plattform, ein Konto, eine
Kampagne, optional ein Item bzw. Produkt, ein Tag). Beträge sind DecimalField, nie
FloatField; Kosten stehen netto da. Jede Zeile verweist auf den Importlauf, aus dem
sie stammt (Rücknahme und Nachvollziehbarkeit wie bei Datenzeile).
"""

from django.conf import settings
from django.db import models

from apps.imports.models import (
    GELD_NACHKOMMA,
    GELD_STELLEN,
    Artikel,
    Artikelgruppe,
    Import,
    Kanal,
    Periode,
)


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
    plattform_umsatz = models.DecimalField(
        null=True,
        blank=True,
        max_digits=GELD_STELLEN,
        decimal_places=GELD_NACHKOMMA,
        help_text="Umsatz laut Plattform (Otto „Umsatz“, AY „Ad GMV“); nur Information, wird nie verrechnet",
    )
    plattform_roas = models.DecimalField(
        null=True,
        blank=True,
        max_digits=12,
        decimal_places=4,
        help_text="ROAS laut Plattform (Otto „ROAS“, AY „ROAS (€)“); nur Information, wird nie verrechnet",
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


class Kampagnenzuordnung(models.Model):
    """Ordnet eine Kampagne einem Kostentopf zu (T-112), gültig ab einem Datum.

    Kosten ohne Produkt-ID landen im Topf der Kampagne: ein Kanal, eine Produktgruppe
    oder ein einzelnes Produkt. Genau einer der drei Verweise ist gesetzt
    (CheckConstraint), und je Kampagne und Gültig-ab-Datum gibt es genau eine Zeile;
    für ein Datum gilt die Zeile mit dem jüngsten `gueltig_ab` bis einschließlich
    diesem Datum (siehe `apps.ads.zuordnung.topf_fuer`). Änderungen stehen im
    Änderungsprotokoll (Eintrag in PROTOKOLLIERTE_MODELLE).
    """

    plattform = models.CharField(max_length=50)
    konto = models.CharField(max_length=100)
    kampagne = models.CharField(max_length=255)
    gueltig_ab = models.DateField()
    kanal = models.ForeignKey(
        Kanal, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    artikelgruppe = models.ForeignKey(
        Artikelgruppe,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    artikel = models.ForeignKey(
        Artikel, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ("plattform", "konto", "kampagne", "gueltig_ab")
        verbose_name = "Kampagnenzuordnung"
        verbose_name_plural = "Kampagnenzuordnungen"
        constraints = (
            models.UniqueConstraint(
                fields=["plattform", "konto", "kampagne", "gueltig_ab"],
                name="kampagnenzuordnung_eindeutig",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        kanal__isnull=False,
                        artikelgruppe__isnull=True,
                        artikel__isnull=True,
                    )
                    | models.Q(
                        kanal__isnull=True,
                        artikelgruppe__isnull=False,
                        artikel__isnull=True,
                    )
                    | models.Q(
                        kanal__isnull=True,
                        artikelgruppe__isnull=True,
                        artikel__isnull=False,
                    )
                ),
                name="kampagnenzuordnung_genau_ein_topf",
            ),
        )

    @property
    def topf(self) -> Kanal | Artikelgruppe | Artikel:
        topf = self.kanal or self.artikelgruppe or self.artikel
        assert topf is not None  # durch die CheckConstraint gesichert
        return topf

    def __str__(self) -> str:
        return f"{self.plattform}/{self.kampagne} ab {self.gueltig_ab} → {self.topf}"


class ItemZuordnung(models.Model):
    """Ordnet die Item-/Produkt-ID einer Plattform der SKU der Warenwirtschaft zu (T-111).

    Die SKU ist die Artikelnummer. Pro Plattform und Item-ID gibt es genau eine Zuordnung.
    Kostensätze mit Item-ID werden darüber direkt dem Artikel zugerechnet (T-117); Item-IDs
    ohne Zuordnung bleiben in der Fehlerliste, bis sie zugeordnet sind. Änderungen stehen im
    Änderungsprotokoll (PROTOKOLLIERTE_MODELLE).
    """

    plattform = models.CharField(max_length=50)
    item_id = models.CharField(max_length=64)
    artikel = models.ForeignKey(Artikel, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ("plattform", "item_id")
        verbose_name = "Item-Zuordnung"
        verbose_name_plural = "Item-Zuordnungen"
        constraints = (
            models.UniqueConstraint(
                fields=["plattform", "item_id"], name="itemzuordnung_eindeutig"
            ),
        )

    def __str__(self) -> str:
        return f"{self.plattform} {self.item_id} → {self.artikel.artikelnummer}"


class Verteilschluessel(models.Model):
    """Verteilschlüssel eines Kostentopfs (T-113), gültig ab einem Datum.

    Nach diesem Schlüssel werden Ads, die nicht direkt einem Produkt gehören, auf die Produkte
    eines Kanals oder einer Produktgruppe verteilt (calc/ads_verteilung.py). Ohne Eintrag gilt
    der Standard Nettoumsatz. Für ein Datum gilt die Zeile mit dem jüngsten `gueltig_ab` bis
    einschließlich diesem Datum, frühere Zeilen bleiben bestehen (alte Monate ändern sich nicht).
    DB1 als Schlüssel gibt mehr Ads auf Produkte mit hohem DB1 und verschleiert Verluste; er ist
    nur mit ausdrücklicher Bestätigung wählbar.
    """

    class Art(models.TextChoices):
        NETTOUMSATZ = "nettoumsatz", "Nettoumsatz (Standard)"
        STUECKZAHL = "stueckzahl", "Stückzahl"
        KLICKS = "klicks", "Klicks"
        DB1 = "db1", "DB1 (Achtung: verschleiert Verluste)"

    kanal = models.ForeignKey(
        Kanal, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    artikelgruppe = models.ForeignKey(
        Artikelgruppe,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    schluessel = models.CharField(
        max_length=20, choices=Art.choices, default=Art.NETTOUMSATZ
    )
    gueltig_ab = models.DateField()

    class Meta:
        ordering = ("gueltig_ab",)
        verbose_name = "Verteilschlüssel"
        verbose_name_plural = "Verteilschlüssel"
        constraints = (
            models.CheckConstraint(
                condition=(
                    models.Q(kanal__isnull=False, artikelgruppe__isnull=True)
                    | models.Q(kanal__isnull=True, artikelgruppe__isnull=False)
                ),
                name="verteilschluessel_genau_ein_topf",
            ),
            models.UniqueConstraint(
                fields=["kanal", "gueltig_ab"],
                condition=models.Q(kanal__isnull=False),
                name="verteilschluessel_kanal_gueltig_ab",
            ),
            models.UniqueConstraint(
                fields=["artikelgruppe", "gueltig_ab"],
                condition=models.Q(artikelgruppe__isnull=False),
                name="verteilschluessel_gruppe_gueltig_ab",
            ),
        )

    @property
    def topf(self) -> Kanal | Artikelgruppe:
        topf = self.kanal or self.artikelgruppe
        assert topf is not None  # durch die CheckConstraint gesichert
        return topf

    @property
    def schluessel_anzeige(self) -> str:
        return self.Art(self.schluessel).label

    def __str__(self) -> str:
        return f"{self.topf} ab {self.gueltig_ab}: {self.schluessel_anzeige}"


class FirmenebenenBuchung(models.Model):
    """Eine Kampagne ist in einer Periode bewusst auf Firmenebene gebucht (T-115).

    Ads ohne Produkt-ID und ohne Kostentopf zählen sonst als „nicht zugeordnet“ und verhindern den
    Monatsabschluss. Diese Entscheidung (mit Begründung, wer, wann) nimmt sie davon aus.
    """

    periode = models.ForeignKey(
        Periode, on_delete=models.PROTECT, related_name="ads_firmenebene"
    )
    plattform = models.CharField(max_length=50)
    konto = models.CharField(max_length=100)
    kampagne = models.CharField(max_length=255)
    begruendung = models.TextField()
    nutzer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    nutzer_name = models.CharField(max_length=150, blank=True, default="")
    zeitpunkt = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Firmenebenen-Buchung"
        verbose_name_plural = "Firmenebenen-Buchungen"
        constraints = (
            models.UniqueConstraint(
                fields=["periode", "plattform", "konto", "kampagne"],
                name="firmenebene_je_periode_kampagne",
            ),
        )

    def __str__(self) -> str:
        return f"{self.periode} {self.plattform}/{self.kampagne} → Firmenebene"


class ItemSkus(models.Model):
    """SKU-Liste einer Marktplatz-Artikelnummer (T-125, Otto-Import; Leser: itemzuordnung.sku_liste).

    Otto liefert je Artikelnummer mehrere Varianten-SKUs in einer Zelle. Die Liste kommt aus dem
    letzten Import, der sie nannte; die Ads einer Artikelnummer werden darauf verteilt (T-127).
    Bewusst schlank: keine eigene Oberfläche, nicht an einen Import gebunden (bleibt bei Rücknahme).
    """

    plattform = models.CharField(max_length=50)
    marktplatz_id = models.CharField(max_length=64)
    skus = models.JSONField(default=list, help_text="Liste der Varianten-SKUs")
    aktualisiert = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("plattform", "marktplatz_id")
        verbose_name = "SKU-Liste"
        verbose_name_plural = "SKU-Listen"
        constraints = (
            models.UniqueConstraint(
                fields=["plattform", "marktplatz_id"], name="itemskus_eindeutig"
            ),
        )

    def __str__(self) -> str:
        return f"{self.plattform} {self.marktplatz_id}: {', '.join(self.skus)}"
