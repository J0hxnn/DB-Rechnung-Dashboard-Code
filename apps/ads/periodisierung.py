"""Periodisierung der Ads-Kosten nach Ausspielung (T-116).

Ein Kostensatz zählt im Kalendermonat seines Kostendatums, nicht im Monat des Imports
(`Import.periode` ist bei Ads nur der Anker). Nachimport in einen abgeschlossenen Monat ist
nicht möglich: Der Monat muss zuerst im Monatsabschluss (mit Begründung) wieder geöffnet
werden. Dasselbe gilt für das Zurücknehmen oder Ersetzen von Kostensätzen aus so einem Monat.
"""

from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from django.db.models import QuerySet, Sum

from apps.imports.abschluss import ist_offen
from apps.imports.models import Import, Periode
from apps.imports.services import ImportFehler

from .models import AdsKostensatz

NULL = Decimal(0)


def monat_von(tag: date) -> tuple[int, int]:
    """(Jahr, Monat) des Kostendatums."""
    return tag.year, tag.month


def kosten_der_periode(periode: Periode) -> QuerySet[AdsKostensatz]:
    """Kostensätze, deren Kostendatum in der Periode liegt (nur übernommene Importe)."""
    return AdsKostensatz.objects.filter(
        datum__gte=periode.beginn,
        datum__lte=periode.ende,
        import_lauf__status=Import.Status.UEBERNOMMEN,
    )


def summe_kosten(periode: Periode) -> Decimal:
    """Σ Kosten netto der Periode nach Kostendatum (exakt)."""
    summe = kosten_der_periode(periode).aggregate(s=Sum("kosten_netto"))["s"]
    return Decimal(summe) if summe is not None else NULL


def abgeschlossene_monate(tage: Iterable[date]) -> list[Periode]:
    """Abgeschlossene Perioden unter den Monaten der Tage, sortiert."""
    monate = {monat_von(t) for t in tage}
    perioden = [
        p
        for p in Periode.objects.all()
        if (p.jahr, p.monat) in monate and not ist_offen(p)
    ]
    return sorted(perioden, key=lambda p: (p.jahr, p.monat))


def hinweis_abgeschlossen(perioden: list[Periode]) -> str:
    monate = ", ".join(str(p) for p in perioden)
    return (
        f"Kosten für abgeschlossene Monate ({monate}): Nachimport, Ersetzen und Rücknahme "
        "gehen erst, nachdem der Monat im Monatsabschluss (mit Begründung) wieder geöffnet wurde."
    )


def pruefe_tage_offen(tage: Iterable[date]) -> None:
    """Wirft ImportFehler mit Hinweis, wenn ein Tag in einem abgeschlossenen Monat liegt."""
    geschlossen = abgeschlossene_monate(tage)
    if geschlossen:
        raise ImportFehler(hinweis_abgeschlossen(geschlossen))


def tage_des_imports(imp: Import) -> list[date]:
    """Kostendaten der übernommenen Kostensätze dieses Imports."""
    return list(imp.ads_kosten.values_list("datum", flat=True).distinct())
