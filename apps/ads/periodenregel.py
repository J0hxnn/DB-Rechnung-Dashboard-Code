"""Periodenregel für Ads-Exporte (T-128).

Viele Exporte haben kein Tagesdatum, sondern gelten für einen Zeitraum. Deshalb wird bei jedem
Ads-Upload der Kalendermonat angegeben; die Kosten zählen in diesem Monat (T-116). Steht im
Dateinamen ein Zeitraum (z. B. 2026-10-27_2026-11-26), der nicht genau dieser Kalendermonat ist,
gibt es eine Warnung. Standard ist ein Export je Kalendermonat.
"""

import calendar
import re
from datetime import date

_ZEITRAUM = re.compile(
    r"(\d{4})-(\d{2})-(\d{2})(?:[_\s-]+(?:bis[_\s-]+)?)(\d{4})-(\d{2})-(\d{2})"
)


def erster_tag(jahr_monat: str) -> date:
    """„2026-11“ -> 1.11.2026; wirft ValueError bei ungültigem Format oder Monat."""
    if not re.fullmatch(r"\d{4}-\d{2}", jahr_monat or ""):
        raise ValueError("Der Kalendermonat muss als JJJJ-MM angegeben werden.")
    jahr, monat = int(jahr_monat[:4]), int(jahr_monat[5:])
    if not 2000 <= jahr <= 2100 or not 1 <= monat <= 12:
        raise ValueError("Der Kalendermonat ist ungültig.")
    return date(jahr, monat, 1)


def letzter_tag(monat: date) -> date:
    return date(
        monat.year, monat.month, calendar.monthrange(monat.year, monat.month)[1]
    )


def zeitraum_im_dateinamen(dateiname: str) -> tuple[date, date] | None:
    """Zeitraum „JJJJ-MM-TT_JJJJ-MM-TT“ im Dateinamen, sonst None (auch bei ungültigem Datum)."""
    treffer = _ZEITRAUM.search(dateiname or "")
    if not treffer:
        return None
    try:
        von = date(*(int(t) for t in treffer.groups()[:3]))
        bis = date(*(int(t) for t in treffer.groups()[3:]))
    except ValueError:
        return None
    return (von, bis) if von <= bis else None


def dateiwarnungen(dateiname: str, monat: date | None) -> list[str]:
    """Warnungen, wenn der Zeitraum im Dateinamen nicht genau der angegebene Kalendermonat ist."""
    zeitraum = zeitraum_im_dateinamen(dateiname)
    if monat is None or zeitraum is None:
        return []
    von, bis = zeitraum
    if (von, bis) == (monat.replace(day=1), letzter_tag(monat)):
        return []
    text = (
        f"Der Zeitraum im Dateinamen ({von:%d.%m.%Y} bis {bis:%d.%m.%Y}) weicht vom angegebenen "
        f"Kalendermonat {monat:%Y-%m} ab. Die Kosten werden komplett in {monat:%Y-%m} gebucht; "
        "bitte je Kalendermonat einen eigenen Export hochladen."
    )
    return [text]
