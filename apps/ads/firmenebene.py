"""Kampagnen bewusst auf Firmenebene buchen (T-115, Oberfläche).

Ads ohne Produkt-ID und ohne Kostentopf zählen als „nicht zugeordnet“ und verhindern den
Monatsabschluss. Mit einer Begründung lässt sich eine Kampagne je Periode bewusst auf
Firmenebene buchen; wer und wann stehen an der Buchung, jede Änderung im Änderungsprotokoll.
Nur bei offener Periode.
"""

from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction

from apps.imports.abschluss import ist_offen
from apps.imports.models import Periode

from .abstimmung import buchungen_der_periode
from .models import AdsKostensatz, FirmenebenenBuchung

MAX_BEGRUENDUNG = 2000


class FirmenebeneFehler(ValueError):
    """Buchung nicht möglich (Meldung auf Deutsch)."""


@dataclass(frozen=True)
class OffeneKampagne:
    plattform: str
    konto: str
    kampagne: str
    saetze: int
    kosten: Decimal


def offene_kampagnen(periode: Periode) -> list[OffeneKampagne]:
    """Kampagnen mit „nicht zugeordneten“ Kosten in der Periode, nach Kosten absteigend."""
    _, buchungen = buchungen_der_periode(periode)
    ids = [int(b.satz_id) for b in buchungen if b.art == "nicht_zugeordnet"]
    gruppen: dict[tuple[str, str, str], list[Decimal]] = {}
    for s in AdsKostensatz.objects.filter(pk__in=ids):
        gruppen.setdefault((s.plattform, s.konto, s.kampagne), []).append(
            s.kosten_netto
        )
    offen = [
        OffeneKampagne(p, k, c, len(w), sum(w, Decimal(0)))
        for (p, k, c), w in gruppen.items()
    ]
    return sorted(offen, key=lambda o: (-o.kosten, o.plattform, o.konto, o.kampagne))


@transaction.atomic
def buche_auf_firmenebene(
    periode: Periode,
    plattform: str,
    konto: str,
    kampagne: str,
    begruendung: str,
    nutzer,
) -> FirmenebenenBuchung:
    """Bucht die Kampagne in der Periode bewusst auf Firmenebene (Begründung ist Pflicht)."""
    begruendung = (begruendung or "").strip()
    if not begruendung:
        raise FirmenebeneFehler("Die Buchung auf Firmenebene braucht eine Begründung.")
    if len(begruendung) > MAX_BEGRUENDUNG:
        raise FirmenebeneFehler(
            f"Die Begründung ist länger als {MAX_BEGRUENDUNG} Zeichen."
        )
    if not ist_offen(periode):
        raise FirmenebeneFehler(f"Die Periode {periode} ist abgeschlossen.")
    if not any(
        (o.plattform, o.konto, o.kampagne) == (plattform, konto, kampagne)
        for o in offene_kampagnen(periode)
    ):
        raise FirmenebeneFehler(
            f"Die Kampagne „{kampagne}“ hat in {periode} keine nicht zugeordneten Kosten."
        )
    ok = nutzer is not None and getattr(nutzer, "is_authenticated", False)
    return FirmenebenenBuchung.objects.create(
        periode=periode,
        plattform=plattform,
        konto=konto,
        kampagne=kampagne,
        begruendung=begruendung,
        nutzer=nutzer if ok else None,
        nutzer_name=nutzer.get_username() if ok else "",
    )


@transaction.atomic
def hebe_auf(buchung: FirmenebenenBuchung) -> None:
    """Nimmt die Firmenebenen-Buchung zurück (nur bei offener Periode)."""
    if not ist_offen(buchung.periode):
        raise FirmenebeneFehler(f"Die Periode {buchung.periode} ist abgeschlossen.")
    buchung.delete()
