"""Abstimmung der Ads-Verteilung je Periode (T-115) und Haken am Monatsabschluss.

Ordnet jeden Kostensatz der Periode (nach Kostendatum, nur übernommene Importe) einer Art zu:
- direkt: Item-ID ist einem Artikel zugeordnet (T-111) oder die Kampagne gehört zu einem Produkt,
- geschluesselt: Kampagne gehört zu einem Kanal oder einer Produktgruppe (T-112); die Verteilung auf
  die Produkte rechnet calc/ads_verteilung.py centgenau (T-113, T-114),
- firma: Kampagne ist in dieser Periode bewusst auf Firmenebene gebucht (`FirmenebenenBuchung`),
- nicht_zugeordnet: nichts davon.
Die Abstimmung selbst (Summen, jeder Satz genau einmal, nichts nicht zugeordnet) steht in
calc/ads_abstimmung.py. Der Monatsabschluss meldet sich über `abschlusspruefung` an (apps.py).
"""

from decimal import Decimal

from apps.imports.models import Periode
from calc.ads_abstimmung import AdsAbstimmung, AdsBuchung, stimme_ab

from .rechnung import einordne_saetze


def buchungen_der_periode(
    periode: Periode,
) -> tuple[dict[str, Decimal], list[AdsBuchung]]:
    """Kostensätze (id -> netto) und ihre Zuordnung als Buchungen.

    Die Einordnung selbst steht an einer Stelle: `apps.ads.rechnung.einordne_saetze`.
    """
    saetze: dict[str, Decimal] = {}
    buchungen: list[AdsBuchung] = []
    for e in einordne_saetze(periode):
        sid = str(e.satz.pk)
        saetze[sid] = e.satz.kosten_netto
        buchungen.append(AdsBuchung(sid, e.art, e.ziel, e.satz.kosten_netto))
    return saetze, buchungen


def ads_abstimmung(periode: Periode) -> AdsAbstimmung:
    saetze, buchungen = buchungen_der_periode(periode)
    return stimme_ab(saetze, buchungen)


def abschlusspruefung(periode: Periode) -> list[str]:
    """Meldungen für den Monatsabschluss: leer, wenn die Ads abgestimmt und zugeordnet sind."""
    ergebnis = ads_abstimmung(periode)
    return [] if ergebnis.abschlussfaehig else ["Ads: " + m for m in ergebnis.meldungen]
