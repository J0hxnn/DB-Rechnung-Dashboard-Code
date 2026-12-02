"""Auflösen von Kampagne und Datum zum Kostentopf (T-112)."""

from datetime import date

from .models import Kampagnenzuordnung


def zuordnung_fuer(
    plattform: str, konto: str, kampagne: str, datum: date
) -> Kampagnenzuordnung | None:
    """Gültige Zuordnung: jüngstes `gueltig_ab` bis einschließlich `datum`, sonst None."""
    return (
        Kampagnenzuordnung.objects.filter(
            plattform=plattform, konto=konto, kampagne=kampagne, gueltig_ab__lte=datum
        )
        .order_by("-gueltig_ab")
        .first()
    )
