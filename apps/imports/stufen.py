"""Anbindung der Stufenprüfung (calc/stufen.py) an die Datenbank (T-048)."""

from calc.stufen import Zuordnung, kostenarten_je_stufe, pruefe_zuordnungen

from .models import Datenzeile, Import, Kostenart, Periode, Stufe


def zuordnungen_der_periode(periode: Periode) -> list[Zuordnung]:
    """Zuordnungen aller Kostenarten, die in der Periode vorkommen (ohne zurückgenommene Importe)."""
    ids = (
        Datenzeile.objects.filter(import_lauf__periode=periode, kostenart__isnull=False)
        .exclude(import_lauf__status=Import.Status.ZURUECKGENOMMEN)
        .values_list("kostenart_id", flat=True)
    )
    return [
        Zuordnung(k.name, k.stufe.name if k.stufe else None, k.begruendung)
        for k in Kostenart.objects.filter(id__in=ids).select_related("stufe")
    ]


def pruefe_periode(periode: Periode) -> None:
    """Blockiert die Berechnung (StufenFehler), wenn eine Kostenart keine Stufe hat."""
    pruefe_zuordnungen(zuordnungen_der_periode(periode), kontext=str(periode))


def stufenuebersicht() -> dict[str, list[str]]:
    """Jede konfigurierte Stufe mit ihren Kostenarten, in der Reihenfolge der Konfiguration."""
    stufen = list(Stufe.objects.values_list("name", flat=True))
    zuordnungen = [
        Zuordnung(k.name, k.stufe.name, k.begruendung)
        for k in Kostenart.objects.filter(stufe__isnull=False).select_related("stufe")
        if k.stufe is not None
    ]
    return kostenarten_je_stufe(zuordnungen, stufen)
