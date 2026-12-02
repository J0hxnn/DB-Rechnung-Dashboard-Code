"""Datenmodell Ads-Kosten (T-109).

Ein Kostensatz ist eine Zeile eines Werbeberichts (eine Plattform, ein Konto, eine
Kampagne, optional ein Item bzw. Produkt, ein Tag). Beträge sind DecimalField, nie
FloatField; Kosten stehen netto da. Jede Zeile verweist auf den Importlauf, aus dem
sie stammt (Rücknahme und Nachvollziehbarkeit wie bei Datenzeile).
"""

from django.db import models

from apps.imports.models import (
    GELD_NACHKOMMA,
    GELD_STELLEN,
    Artikel,
    Artikelgruppe,
    Import,
    Kanal,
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
