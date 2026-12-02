"""Import-Vorlagen für Ads-Berichte (T-128, Schnittstelle für T-125/T-126).

Eine Vorlage übersetzt den Export einer Plattform in das generische Format des Ads-Imports
(Kopfzeile in Zeile 1, Spalten wie in apps/ads/spalten.py):
    datum;plattform;konto;kampagne;item_id;sku;sku_liste;klicks;impressionen;conversion_wert;kosten
(sku: eine SKU je Zeile, sku_liste: mehrere SKUs der Plattform-Artikelnummer, kommagetrennt.)
Feste Werte (z. B. die Plattform) setzt die Vorlage selbst; das Datum übergibt der Aufrufer
(erster Tag des angegebenen Kalendermonats), weil diese Exporte kein Tagesdatum haben.

Jedes Modul in diesem Paket mit einem Modul-Attribut `VORLAGE` (eine `Vorlage`) wird beim Import
automatisch in `VORLAGEN` aufgenommen; eine neue Vorlage braucht also nur eine neue Datei.

`erkenne(tabelle)` bekommt die ganze Tabelle (Kommentar- und Leerzeilen vor dem Kopf möglich).
`normalisiere(tabelle, datum)` liefert (Tabelle im generischen Format, info) mit
    info = {"zeilen_leer": int, "zeilen_ohne_kosten": int, "info": {...nur Anzeige...},
            "zeilennummern": [Zeile in der Datei je Zeile der normalisierten Tabelle, 1-basiert]}
Alle Schlüssel sind optional; `zeilennummern` sorgt dafür, dass Meldungen die Zeile der Datei nennen.
"""

import importlib
import pkgutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

Tabelle = list[list[object]]


@dataclass(frozen=True)
class Vorlage:
    schluessel: str
    name: str
    label: str
    erkenne: Callable[[Tabelle], bool]
    normalisiere: Callable[[Tabelle, date], tuple[Tabelle, dict]]


VORLAGEN: dict[str, Vorlage] = {}


def _lade() -> None:
    for modul in sorted(m.name for m in pkgutil.iter_modules(__path__)):
        vorlage = getattr(
            importlib.import_module(f"{__name__}.{modul}"), "VORLAGE", None
        )
        if isinstance(vorlage, Vorlage):
            VORLAGEN[vorlage.schluessel] = vorlage


def erkenne_vorlage(tabelle: Tabelle) -> Vorlage | None:
    """Erste Vorlage, die die Tabelle erkennt, sonst None (dann gilt das generische Format)."""
    for vorlage in VORLAGEN.values():
        if vorlage.erkenne(tabelle):
            return vorlage
    return None


_lade()
