"""Planwerte pflegen (T-075). Die Upload-Maske hängt am Importweg aus T-061."""

from decimal import Decimal

from apps.imports.models import Periode

from .kennzahlen import KENNZAHLEN
from .models import PlanWert


def plan_setzen(periode: Periode, kennzahl: str, betrag: Decimal) -> PlanWert:
    """Legt den Planwert an oder überschreibt ihn; unbekannte Kennzahlen und float werden abgelehnt."""
    if kennzahl not in {k.schluessel for k in KENNZAHLEN}:
        raise ValueError(f"Unbekannte Kennzahl: {kennzahl}")
    if isinstance(betrag, bool) or not isinstance(betrag, Decimal):
        raise TypeError("Planwert muss Decimal sein")
    wert, _ = PlanWert.objects.update_or_create(
        periode=periode, kennzahl=kennzahl, defaults={"betrag": betrag}
    )
    return wert
