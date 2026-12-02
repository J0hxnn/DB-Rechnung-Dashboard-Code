"""Kanäle der Datenbank zu den Schreibweisen der Excel und der Ads-Berichte (T-130).

Die feste Zuordnung selbst steht in `calc/kanaele.py`; hier wird sie auf die Kanal-Objekte der
Datenbank angewendet.
"""

from apps.imports.models import Kanal
from calc.kanaele import kuerzel_fuer


def finde_kanal(bezeichnung: str) -> Kanal | None:
    """Kanal der Datenbank zu Kürzel, Kanalname oder Plattformname (z. B. „AY“ -> „About You“).

    None, wenn die Bezeichnung nicht bekannt ist oder es den Kanal (noch) nicht gibt.
    """
    kuerzel = kuerzel_fuer(bezeichnung)
    if kuerzel is None:
        return None
    for kanal in Kanal.objects.order_by("name"):
        if kuerzel_fuer(kanal.name) == kuerzel:
            return kanal
    return None
