"""Zeitzone und Periodenzuordnung (T-106, gehört zu T-055).

Regeln
- Die Plattform rechnet in Ortszeit **Europe/Berlin** (Django: TIME_ZONE,
  USE_TZ=True); gespeichert wird zeitzonenbewusst.
- Ein Zeitstempel **ohne** Zeitzone (z. B. aus einem CSV-Import) gilt als
  Ortszeit Berlin, nicht als UTC.
- Doppelte Stunde beim Wechsel auf Winterzeit (02:00 bis 03:00 kommt
  zweimal vor): das erste Vorkommen zählt (Sommerzeit, `fold=0`).
- Nicht existierende Stunde beim Wechsel auf Sommerzeit (02:00 bis 03:00
  gibt es nicht): der Zeitstempel wird abgelehnt (ValueError), nicht geraten.
- Der Monat einer Buchung ist der Monat in Ortszeit Berlin. Ein Zeitstempel
  mit Zeitzone wird zuerst nach Berlin umgerechnet: 31.01. 23:30 UTC ist der
  01.02. 00:30 und gehört in den Februar.
"""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

ZEITZONE = ZoneInfo("Europe/Berlin")


def lokalisiere(zeitpunkt: datetime) -> datetime:
    """Gibt den Zeitpunkt zeitzonenbewusst in Europe/Berlin zurück."""
    if zeitpunkt.tzinfo is not None:
        return zeitpunkt.astimezone(ZEITZONE)
    lokal = zeitpunkt.replace(tzinfo=ZEITZONE, fold=0)
    if lokal.astimezone(UTC).astimezone(ZEITZONE).replace(tzinfo=None) != zeitpunkt:
        raise ValueError(
            f"{zeitpunkt} existiert in Europe/Berlin nicht (Zeitumstellung)"
        )
    return lokal


def periode_von(zeitpunkt: datetime) -> tuple[int, int]:
    """Liefert (Jahr, Monat) des Zeitpunkts in Ortszeit Berlin."""
    lokal = lokalisiere(zeitpunkt)
    return lokal.year, lokal.month
