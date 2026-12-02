"""Import der Provisionsabrechnung (T-099): prüfen, Vorschau, übernehmen, verwerfen, zurücknehmen.

Die Datei enthält Kundennamen. Sie wird deshalb nur im Speicher gelesen und nicht abgelegt;
gespeichert werden ausschließlich die Felder ohne Personenbezug (siehe models.py).
"""

from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.imports import services
from apps.imports.lesen import DateiNichtLesbar, lese_xlsx
from calc.provision import (
    AbrechnungsFehler,
    lese_provisionsabrechnung,
    pruefe_abrechnung,
)

from .models import Provisionsabrechnung, Provisionszeile

BLATT = "Provisionsabrechnung"
AKTIV = (Provisionsabrechnung.Status.VORSCHAU, Provisionsabrechnung.Status.UEBERNOMMEN)


class ProvisionsFehler(ValueError):
    """Meldung auf Deutsch für den Nutzer."""


def _dezimal_zellen(tabelle):
    """Excel liefert Zahlen als Gleitkomma; der Rechenkern (calc/) kennt nur Decimal.

    Umwandlung über den kürzesten Text (repr), damit 0.185 genau 0,185 bleibt.
    """
    return [
        [Decimal(repr(zelle)) if isinstance(zelle, float) else zelle for zelle in zeile]
        for zeile in tabelle
    ]


def _nutzer_felder(nutzer):
    ist = nutzer is not None and getattr(nutzer, "is_authenticated", False)
    return {
        "nutzer": nutzer if ist else None,
        "nutzer_name": nutzer.get_username() if ist else "",
    }


@transaction.atomic
def starte_import(datei, dateiname, kanal, nutzer) -> Provisionsabrechnung:
    """Liest die Datei, prüft die Kontrollsummen und legt eine Vorschau an (keine Übernahme)."""
    hash_ = services.datei_hash(datei)
    schon = Provisionsabrechnung.objects.filter(
        datei_hash=hash_, status__in=AKTIV
    ).first()
    if schon is not None:
        raise ProvisionsFehler(
            f"Diese Datei wurde schon importiert (Abrechnung {schon.nummer}, {schon.get_status_display()})."
        )
    try:
        tabelle = lese_xlsx(datei, BLATT)
    except KeyError:
        raise ProvisionsFehler(f"Das Blatt „{BLATT}“ fehlt in der Datei.") from None
    except DateiNichtLesbar as fehler:
        raise ProvisionsFehler(str(fehler)) from None
    try:
        abrechnung = lese_provisionsabrechnung(_dezimal_zellen(tabelle))
    except AbrechnungsFehler as fehler:
        raise ProvisionsFehler(str(fehler)) from None
    vorhanden = Provisionsabrechnung.objects.filter(
        kanal=kanal, nummer=abrechnung.nummer, status__in=AKTIV
    ).first()
    if vorhanden is not None:
        raise ProvisionsFehler(
            f"Die Abrechnung {abrechnung.nummer} gibt es für {kanal} schon "
            f"({vorhanden.get_status_display()}). Zum erneuten Import erst zurücknehmen."
        )
    meldungen = [
        {"schwere": m.schwere, "text": m.text, "zeile": m.zeile}
        for m in pruefe_abrechnung(abrechnung)
    ]
    kopf = Provisionsabrechnung.objects.create(
        nummer=abrechnung.nummer,
        kanal=kanal,
        zeitraum_von=abrechnung.zeitraum_von,
        zeitraum_bis=abrechnung.zeitraum_bis,
        datei_name=dateiname[:255],
        datei_hash=hash_,
        gesamt_warenwert=abrechnung.gesamt_warenwert,
        gesamt_provision=abrechnung.gesamt_provision,
        rechnungsbetrag=abrechnung.rechnungsbetrag,
        netto_gesamt=abrechnung.netto_gesamt,
        ust_gesamt=abrechnung.ust_gesamt,
        meldungen=meldungen,
        **_nutzer_felder(nutzer),
    )
    Provisionszeile.objects.bulk_create(
        Provisionszeile(
            abrechnung=kopf,
            zeile_nr=z.zeile,
            abschnitt=z.abschnitt,
            gebucht=z.gebucht,
            abrechnungsdatum=z.abrechnungsdatum,
            auszahlungsbeleg=z.auszahlungsbeleg,
            auszahlungsdatum=z.auszahlungsdatum,
            bestellnummer=z.bestellnummer,
            lieferland=z.lieferland,
            transaktionstyp=z.transaktionstyp,
            status=z.status,
            beschreibung=z.beschreibung[:255],
            gtin=z.gtin,
            warenwert=z.warenwert,
            provision_satz=z.provision_satz,
            ust_satz=z.ust_satz,
            provision_brutto=z.provision_brutto,
        )
        for z in abrechnung.zeilen
    )
    return kopf


@transaction.atomic
def uebernehme(abrechnung: Provisionsabrechnung) -> None:
    if abrechnung.status != Provisionsabrechnung.Status.VORSCHAU:
        raise ProvisionsFehler("Nur eine Vorschau kann übernommen werden.")
    if abrechnung.hat_fehler:
        raise ProvisionsFehler(
            "Die Kontrollsummen stimmen nicht mit der Datei überein; die Abrechnung kann "
            "nicht übernommen werden."
        )
    abrechnung.status = Provisionsabrechnung.Status.UEBERNOMMEN
    abrechnung.uebernommen_am = timezone.now()
    abrechnung.save(update_fields=["status", "uebernommen_am"])


@transaction.atomic
def verwirf(abrechnung: Provisionsabrechnung) -> None:
    if abrechnung.status != Provisionsabrechnung.Status.VORSCHAU:
        raise ProvisionsFehler(
            "Nur eine Vorschau kann verworfen werden; übernommene bitte zurücknehmen."
        )
    abrechnung.delete()


@transaction.atomic
def nimm_zurueck(abrechnung: Provisionsabrechnung) -> None:
    if abrechnung.status != Provisionsabrechnung.Status.UEBERNOMMEN:
        raise ProvisionsFehler(
            "Nur eine übernommene Abrechnung kann zurückgenommen werden."
        )
    abrechnung.status = Provisionsabrechnung.Status.ZURUECKGENOMMEN
    abrechnung.zurueckgenommen_am = timezone.now()
    abrechnung.save(update_fields=["status", "zurueckgenommen_am"])
