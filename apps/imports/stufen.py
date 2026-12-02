"""Anbindung der Stufenprüfung (calc/stufen.py) an die Datenbank (T-048)."""

from calc.stufen import Zuordnung, pruefe_zuordnungen

from .models import Datenzeile, Import, Kostenart, Periode


def zuordnungen_der_periode(periode: Periode) -> list[Zuordnung]:
    """Zuordnungen aller Kostenarten, die in der Periode vorkommen (ohne zurückgenommene Importe)."""
    ids = (
        Datenzeile.objects.filter(import_lauf__periode=periode, kostenart__isnull=False)
        .exclude(import_lauf__status=Import.Status.ZURUECKGENOMMEN)
        .values_list("kostenart_id", flat=True)
    )
    return [
        Zuordnung(k.name, k.stufe, k.begruendung)
        for k in Kostenart.objects.filter(id__in=ids)
    ]


def pruefe_periode(periode: Periode) -> None:
    """Blockiert die Berechnung (StufenFehler), wenn eine Kostenart keine Stufe hat."""
    pruefe_zuordnungen(zuordnungen_der_periode(periode), kontext=str(periode))
