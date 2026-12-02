"""Zweistufiger Import (T-061): erst Vorschau, dann Übernahme.

Stufe 1 (`starte_import`) schreibt nur Import (Status „vorschau“) und
Importzeile (Staging). Datenzeile, also Produktivdaten, bleibt unberührt.
Stufe 2 (`uebernehme`) schreibt in einer Transaktion; bei jedem Fehler wird
nichts übernommen. Beträge laufen nur als Decimal; in JSON stehen sie als Strings.
"""

import datetime as dt
import functools
import hashlib
import os
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from calc.zeit import lokalisiere

from .abschluss import PeriodeAbgeschlossen, ist_offen
from .formate import lese_csv_text
from .kodierung import dekodiere
from .lesen import lese_xlsx
from .models import (
    Aenderung,
    Artikel,
    Datenzeile,
    Import,
    Importzeile,
    Kanal,
    Kostenart,
)
from .pruefung import FEHLER, WARNUNG, Meldung, Pruefergebnis, pruefe_tabelle
from .spalten import erkenne_vorlage, schlage_zuordnung_vor, uebertrage_zuordnung
from .uploads import pruefe_upload, speichere_upload
from .wawi import zu_standardtabelle


class ImportFehler(Exception):
    """Fachlicher Fehler beim Import (Meldung auf Deutsch)."""


HINZUFUEGEN, ERSETZEN = "hinzufuegen", "ersetzen"


def art_des_imports(imp):
    """Importart aus Import.zuordnung: "daten" (Bestellungen/Kosten), "ads" (T-110), "sls" (T-133) oder "artikelstamm" (T-132)."""
    return (imp.zuordnung or {}).get("art", "daten")


def _ads():
    """Ads-Import (apps/ads); lokal importiert, damit imports nicht von ads abhängt."""
    from apps.ads import importieren

    return importieren


def _artikelstamm():
    """Artikelstamm-Import (T-132); lokal importiert (Kreis services <-> artikelstamm)."""
    from . import artikelstamm

    return artikelstamm


def _sls():
    """SLS-Import (apps/sls); lokal importiert, damit imports nicht von sls abhängt."""
    from apps.sls import importieren

    return importieren


def _pruefe_offen(periode):
    """Abgeschlossene Perioden nehmen keine Importe an (T-069, apps/imports/abschluss.py)."""
    if not ist_offen(periode):
        raise ImportFehler(f"Die Periode {periode} ist abgeschlossen.")


def _als_importfehler(funktion):
    """Wandelt PeriodeAbgeschlossen (Sicherungs-Signale von T-069) in ImportFehler um.

    Steht außerhalb von transaction.atomic, damit zuerst zurückgerollt wird.
    """

    @functools.wraps(funktion)
    def innen(*args, **kwargs):
        try:
            return funktion(*args, **kwargs)
        except PeriodeAbgeschlossen as exc:
            raise ImportFehler(f"{exc}.") from exc

    return innen


# Fachlicher Schlüssel eines Datensatzes (T-066) [E]: Kanal + Bestellnummer +
# Position + Artikel + Kostenart. Vorläufig, bis die echten Musterexporte (T-004)
# zeigen, was einen Datensatz je Quelle eindeutig macht; W3 hält dafür nur einen
# Suchindex, keine Eindeutigkeit.
SCHLUESSEL_FELDER = ("kanal", "bestellnummer", "position", "artikel", "kostenart")


def _als_text(wert):
    if wert is None:
        return ""
    if isinstance(wert, Decimal | int | dt.date | dt.datetime):
        return str(wert if not isinstance(wert, dt.datetime) else wert.isoformat())
    if isinstance(wert, float):
        return str(Decimal(str(wert)))
    return str(wert)


def datei_hash(datei):
    h = hashlib.sha256()
    datei.seek(0)
    while block := datei.read(1024 * 1024):
        h.update(block)
    datei.seek(0)
    return h.hexdigest()


def lese_tabelle(pfad, art):
    """Datei -> Tabelle (Liste von Zeilen, erste Zeile = Spaltenköpfe).

    Ein WaWi-Export (T-100) wird dabei in die Standardtabelle umgeformt (apps/imports/wawi.py).
    """
    if art == "xlsx":
        tabelle = [list(z) for z in lese_xlsx(pfad)]
    else:
        with open(pfad, "rb") as f:
            text, _ = dekodiere(f.read())
        tabelle = lese_csv_text(text)
    wawi = zu_standardtabelle(tabelle)
    return wawi.tabelle if wawi is not None else tabelle


def stammdatenbestand():
    return {
        "artikel": set(Artikel.objects.values_list("artikelnummer", flat=True)),
        "kanal": set(Kanal.objects.values_list("name", flat=True)),
        "kostenart": set(Kostenart.objects.values_list("name", flat=True)),
    }


def _ermittle_zuordnung(kopf, zuordnung, vorlagen):
    """Liefert (Zuordnung, Vorlagenname, Basis der Vorlage)."""
    if zuordnung is not None:
        return zuordnung, "", ""
    vorlage = erkenne_vorlage(kopf, vorlagen)
    if vorlage is not None:
        return uebertrage_zuordnung(vorlage, kopf), vorlage.quelle, vorlage.basis
    return schlage_zuordnung_vor(kopf), "", ""


def _meldung_dict(m):
    return {
        "zeile": m.zeile,
        "spalte": m.spalte,
        "wert": m.wert,
        "ursache": m.ursache,
        "schwere": m.schwere,
        "kategorie": m.kategorie,
        "text": m.text,
    }


def kontrollsummen_aus_werten(werte_liste):
    """Kontrollsummen (als Strings) aus geprüften Zeilenwerten (Decimal).

    Umsatzzeilen sind Zeilen ohne Kostenart, Kostenzeilen solche mit Kostenart
    [E, bis die Excel die Abgrenzung bestätigt]. Die Summen lassen sich gegen die
    Quelldatei abstimmen (`stimme_ab`).
    """
    summen = {
        "summe_betrag": Decimal(0),
        "summe_umsatz_netto": Decimal(0),
        "summe_umsatz_brutto": Decimal(0),
        "summe_kosten": Decimal(0),
        "summe_menge": Decimal(0),
    }
    for w in werte_liste:
        betrag = w["betrag"]
        summen["summe_betrag"] += betrag
        if w.get("kostenart"):
            summen["summe_kosten"] += betrag
        elif w.get("basis") == "brutto":
            summen["summe_umsatz_brutto"] += betrag
        else:
            summen["summe_umsatz_netto"] += betrag
        if w.get("menge") is not None:
            summen["summe_menge"] += w["menge"]
    ergebnis = {k: str(v) for k, v in summen.items()}
    ergebnis["zeilen_gueltig"] = len(werte_liste)
    return ergebnis


def _fuelle_vorschau(imp, tabelle, zuordnung, standard_basis=None):
    """Prüft die Tabelle und ersetzt die Staging-Zeilen dieses Imports."""
    erg = pruefe_tabelle(
        tabelle, zuordnung, stammdatenbestand(), standard_basis=standard_basis
    )
    gueltig = [
        z["werte"]
        for z in erg.zeilen
        if z["status"] not in ("leer", FEHLER) and "betrag" in z["werte"]
    ]
    schreibe_vorschau(imp, tabelle, erg, kontrollsummen_aus_werten(gueltig))
    return erg


def schreibe_vorschau(imp, tabelle, erg, kontrollsummen, zeilennummern=None):
    """Schreibt Prüfergebnis und Kontrollsummen als Staging-Zeilen des Imports.

    Gemeinsam für alle Importarten (Bestellungen, Ads, ...): `erg` ist ein
    Pruefergebnis, `kontrollsummen` ein Dict mit Beträgen als Strings. `zeilennummern`
    (optional): Zeile in der Datei je Zeile von `tabelle`, wenn eine Vorlage Zeilen entfernt
    hat. Meldungen für die ganze Datei (zeile None) stehen als Zeile 0 oben in der Vorschau.
    """
    imp.vorschau_zeilen.all().delete()
    kopf = [str(k).strip() for k in tabelle[0]] if tabelle else []
    zeilen = []
    if erg.zeilen:
        for z in erg.zeilen:
            leer = z["status"] == "leer"
            status = {"leer": WARNUNG}.get(z["status"], z["status"])
            roh = tabelle[
                zeilennummern.index(z["zeile"]) if zeilennummern else z["zeile"] - 1
            ]
            zellen = {k: _als_text(v) for k, v in zip(kopf, roh, strict=False)}
            werte = {k: _als_text(v) for k, v in z["werte"].items()}
            meld = (
                [
                    {
                        "text": "Leerzeile übersprungen.",
                        "schwere": WARNUNG,
                        "kategorie": "leerzeile",
                        "zeile": z["zeile"],
                        "spalte": "",
                        "wert": "",
                        "ursache": "Leerzeile übersprungen.",
                    }
                ]
                if leer
                else [_meldung_dict(m) for m in z["meldungen"]]
            )
            zeilen.append(
                Importzeile(
                    import_lauf=imp,
                    zeile_nr=z["zeile"],
                    rohwerte={"zellen": zellen, "werte": werte, "leer": leer},
                    status=status,
                    meldungen=meld,
                )
            )
        dateimeldungen = [m for m in erg.meldungen if m.zeile is None]
        if dateimeldungen:
            zeilen.append(
                Importzeile(
                    import_lauf=imp,
                    zeile_nr=0,
                    rohwerte={"zellen": {}, "werte": {}, "leer": True, "datei": True},
                    status=(
                        Importzeile.Status.FEHLER
                        if any(m.schwere == FEHLER for m in dateimeldungen)
                        else Importzeile.Status.WARNUNG
                    ),
                    meldungen=[_meldung_dict(m) for m in dateimeldungen],
                )
            )
    else:
        # Strukturfehler (z. B. fehlende Pflichtspalte): eine Zeile pro Meldung
        for i, m in enumerate(erg.meldungen, start=1):
            zeilen.append(
                Importzeile(
                    import_lauf=imp,
                    zeile_nr=i,
                    rohwerte={
                        "zellen": {},
                        "werte": {},
                        "leer": False,
                        "struktur": True,
                    },
                    status=Importzeile.Status.FEHLER,
                    meldungen=[_meldung_dict(m)],
                )
            )
    Importzeile.objects.bulk_create(zeilen)
    imp.zeilen_ok = sum(1 for z in zeilen if z.status == "ok")
    imp.zeilen_warnung = sum(1 for z in zeilen if z.status == "warnung")
    imp.zeilen_fehler = sum(1 for z in zeilen if z.status == "fehler")
    imp.kontrollsummen = kontrollsummen | {"zeilen_gesamt": len(zeilen)}
    imp.save(
        update_fields=["zeilen_ok", "zeilen_warnung", "zeilen_fehler", "kontrollsummen"]
    )


@_als_importfehler
@transaction.atomic
def starte_import(
    datei,
    dateiname,
    periode,
    kanal,
    nutzer,
    quelle="",
    zuordnung=None,
    vorlagen=(),
    standard_basis=None,
):
    """Stufe 1: Datei prüfen, speichern, Vorschau erzeugen. Keine Produktivdaten.

    Die Basis (netto/brutto) kommt aus der Spalte, aus der Vorlage der Quelle oder
    aus `standard_basis`; fehlt sie überall, blockiert ein Fehler die Übernahme.
    """
    _pruefe_offen(periode)
    geprueft = pruefe_upload(datei, dateiname)
    hash_ = datei_hash(datei)
    pfad = speichere_upload(datei, geprueft.art)
    tabelle = lese_tabelle(pfad, geprueft.art)
    kopf = [str(k).strip() for k in tabelle[0]] if tabelle else []
    if _artikelstamm().erkenne_artikelstamm(kopf):  # T-132: EK, eigene Importart
        return _artikelstamm().starte(
            pfad, tabelle, hash_, dateiname, periode, kanal, nutzer, quelle
        )
    zuordnung, vorlage, vorlagen_basis = _ermittle_zuordnung(kopf, zuordnung, vorlagen)
    imp = Import.objects.create(
        periode=periode,
        kanal=kanal,
        quelle=quelle or dateiname,
        nutzer=nutzer,
        datei_name=dateiname,
        datei_hash=hash_,
        datei_pfad=str(pfad),
        status=Import.Status.VORSCHAU,
        vorlage=vorlage,
    )
    basis = vorlagen_basis or standard_basis or ""
    imp.zuordnung = {"felder": zuordnung, "basis": basis}
    imp.save(update_fields=["zuordnung"])
    _fuelle_vorschau(imp, tabelle, zuordnung, basis or None)
    return imp


@transaction.atomic
def neu_pruefen(imp, zuordnung=None, standard_basis=None):
    """Vorschau aus der gespeicherten Datei neu aufbauen (z. B. nach „jetzt anlegen“).

    Ohne Angabe gelten die gespeicherte Zuordnung und Basis des Imports
    (`Import.zuordnung`); eine übergebene Zuordnung ersetzt sie und wird gespeichert.
    """
    if imp.status != Import.Status.VORSCHAU:
        raise ImportFehler("Nur eine Vorschau kann neu geprüft werden.")
    if art_des_imports(imp) == "ads":
        return _ads().neu_pruefen_ads(imp)
    if art_des_imports(imp) == "artikelstamm":
        return _artikelstamm().neu_pruefen_artikelstamm(imp)
    if art_des_imports(imp) == "sls":
        return _sls().neu_pruefen_sls(imp)
    art = "xlsx" if imp.datei_pfad.endswith(".xlsx") else "csv"
    tabelle = lese_tabelle(imp.datei_pfad, art)
    kopf = [str(k).strip() for k in tabelle[0]] if tabelle else []
    gespeichert = imp.zuordnung or {}
    if zuordnung is None and gespeichert.get("felder"):
        zuordnung = gespeichert["felder"]
    if standard_basis is None:
        standard_basis = gespeichert.get("basis") or None
    zuordnung, _, _ = _ermittle_zuordnung(kopf, zuordnung, ())
    imp.zuordnung = {"felder": zuordnung, "basis": standard_basis or ""}
    imp.save(update_fields=["zuordnung"])
    return _fuelle_vorschau(imp, tabelle, zuordnung, standard_basis)


def lege_stammdaten_an(imp, standard_basis=None):
    """„Jetzt anlegen“: unbekannte Artikel/Kanäle/Kostenarten der Vorschau anlegen, dann neu prüfen."""
    with transaction.atomic():
        for z in imp.vorschau_zeilen.filter(status=Importzeile.Status.FEHLER):
            werte = z.rohwerte.get("werte", {})
            if (
                werte.get("artikel")
                and not Artikel.objects.filter(artikelnummer=werte["artikel"]).exists()
            ):
                Artikel.objects.create(
                    artikelnummer=werte["artikel"], bezeichnung=werte["artikel"]
                )
            if werte.get("kanal"):
                Kanal.objects.get_or_create(name=werte["kanal"])
            if werte.get("kostenart"):
                Kostenart.objects.get_or_create(name=werte["kostenart"])
        return neu_pruefen(imp, standard_basis=standard_basis)


@_als_importfehler
@transaction.atomic
def uebernehme(imp, modus=None):
    """Stufe 2: Vorschau übernehmen. Alles oder nichts, in einer Transaktion.

    Dubletten (T-066): Dieselbe Datei (Hash) wird nicht zweimal übernommen.
    Gibt es für Periode und Kanal schon übernommene Daten, muss `modus` gewählt
    werden: ERSETZEN nimmt die alten Importe zurück und ersetzt ihre Daten,
    HINZUFUEGEN ergänzt, verweigert aber Sätze mit schon vorhandenem fachlichen
    Schlüssel. So wird nie stillschweigend addiert.
    """
    imp = Import.objects.select_for_update().get(pk=imp.pk)
    if imp.status != Import.Status.VORSCHAU:
        raise ImportFehler(
            "Dieser Import wurde bereits übernommen oder zurückgenommen."
        )
    _pruefe_offen(imp.periode)
    if imp.zeilen_fehler:
        raise ImportFehler(
            f"Die Übernahme ist gesperrt: {imp.zeilen_fehler} Zeile(n) mit Fehlern."
        )
    if doppelte_datei(imp):
        raise ImportFehler(
            "Diese Datei wurde bereits übernommen "
            f"(Import {doppelte_datei(imp).pk}); sie wird nicht doppelt gezählt."
        )
    if art_des_imports(imp) == "ads":
        return _ads().uebernehme_ads(imp, modus)
    if art_des_imports(imp) == "artikelstamm":
        return _artikelstamm().uebernehme_artikelstamm(imp, modus)
    if art_des_imports(imp) == "sls":
        return _sls().uebernehme_sls(imp, modus)
    bisherige = list(bisherige_importe(imp))
    if bisherige and modus not in (HINZUFUEGEN, ERSETZEN):
        raise ImportFehler(
            "Für diese Periode und diesen Kanal gibt es bereits Daten: "
            "bitte „ersetzen“ oder „hinzufügen“ wählen."
        )
    artikel = {a.artikelnummer: a for a in Artikel.objects.all()}
    kanaele = {k.name: k for k in Kanal.objects.all()}
    kostenarten = {k.name: k for k in Kostenart.objects.all()}
    neu = []
    for z in imp.vorschau_zeilen.all():
        if z.rohwerte.get("leer"):
            continue
        w = z.rohwerte["werte"]
        tag = dt.date.fromisoformat(w["belegzeit"])
        if w.get("basis") not in ("netto", "brutto"):
            raise ImportFehler(f"Zeile {z.zeile_nr}: Die Basis (netto/brutto) fehlt.")
        neu.append(
            Datenzeile(
                import_lauf=imp,
                zeile_nr=z.zeile_nr,
                bestellnummer=w.get("bestellnummer", ""),
                position=w.get("position", "")[:32],
                belegzeit=lokalisiere(
                    dt.datetime.combine(tag, dt.time.min)
                ),  # 00:00 Berlin
                kanal=kanaele[w["kanal"]] if w.get("kanal") else imp.kanal,
                artikel=artikel[w["artikel"]] if w.get("artikel") else None,
                kostenart=kostenarten[w["kostenart"]] if w.get("kostenart") else None,
                betrag=Decimal(w["betrag"]),
                basis=w["basis"],
                steuersatz=Decimal(w["steuersatz"]) if w.get("steuersatz") else None,
                menge=Decimal(w["menge"]) if w.get("menge") else None,
            )
        )
    if modus == ERSETZEN:
        for alt in bisherige:
            _entferne_import(alt)
    elif bisherige:
        vorhanden = vorhandene_schluessel(imp, neu)
        doppelt = [z for z in neu if _schluessel(z) in vorhanden]
        if doppelt:
            raise ImportFehler(
                f"{len(doppelt)} Datensätze gibt es schon (gleicher fachlicher "
                "Schlüssel, z. B. Bestellnummer "
                f"„{doppelt[0].bestellnummer}“); bitte „ersetzen“ wählen."
            )
    Datenzeile.objects.bulk_create(neu)
    imp.status = Import.Status.UEBERNOMMEN
    imp.uebernommen_am = timezone.now()
    imp.save(update_fields=["status", "uebernommen_am"])
    return len(neu)


def ergebnis_aus_import(imp):
    """Gespeicherte Vorschau als Pruefergebnis (für die Excel-Fehlerliste)."""
    erg = Pruefergebnis()
    for z in imp.vorschau_zeilen.exclude(status=Importzeile.Status.OK):
        for m in z.meldungen:
            erg.meldungen.append(
                Meldung(
                    m["zeile"],
                    m["spalte"],
                    m["wert"],
                    m["ursache"],
                    m["schwere"],
                    m["kategorie"],
                )
            )
    return erg


def doppelte_datei(imp):
    """Früherer, noch gültiger (übernommener) Import mit derselben Datei, sonst None."""
    return (
        Import.objects.filter(
            datei_hash=imp.datei_hash, status=Import.Status.UEBERNOMMEN
        )
        .exclude(pk=imp.pk)
        .exclude(datei_hash="")
        .first()
    )


def bisherige_importe(imp):
    """Übernommene Importe derselben Art (Bestellungen, Artikelstamm, …), Periode und desselben Kanals.

    Der Artikelstamm (T-132) und ein Bestellimport im selben Monat und Kanal sind keine Konkurrenten:
    „ersetzen“ darf nie einen Import anderer Art zurücknehmen."""
    art = art_des_imports(imp)
    gleiche = [
        i.pk
        for i in Import.objects.filter(
            periode=imp.periode, kanal=imp.kanal, status=Import.Status.UEBERNOMMEN
        ).exclude(pk=imp.pk)
        if art_des_imports(i) == art
    ]
    return Import.objects.filter(pk__in=gleiche)


def konflikte(imp):
    """Was vor der Übernahme angezeigt werden muss: doppelte Datei, bestehende Daten."""
    ads = art_des_imports(imp) == "ads"
    sls = art_des_imports(imp) == "sls"
    return {
        "doppelte_datei": doppelte_datei(imp),
        "bisherige": _ads().kollidierende_importe(imp)
        if ads
        else _sls().kollidierende_importe(imp)
        if sls
        else []
        if art_des_imports(imp) == "artikelstamm"
        else list(bisherige_importe(imp)),
        "abgeschlossene_monate": _ads().abgeschlossene_monate_der_vorschau(imp)
        if ads
        else [],
    }


def _entferne_import(imp):
    """Löscht genau die Datensätze dieses Imports und markiert ihn als zurückgenommen."""
    if art_des_imports(imp) == "artikelstamm":
        return _artikelstamm().entferne_artikelstamm(imp)
    anzahl = imp.zeilen.count() + imp.ads_kosten.count() + imp.sls_rechnungen.count()
    imp.zeilen.all().delete()
    imp.ads_kosten.all().delete()
    imp.sls_rechnungen.all().delete()
    imp.status = Import.Status.ZURUECKGENOMMEN
    imp.zurueckgenommen_am = timezone.now()
    imp.save(update_fields=["status", "zurueckgenommen_am"])
    return anzahl


@_als_importfehler
@transaction.atomic
def nimm_zurueck(imp, nutzer=None, grund=""):
    """Import zurücknehmen (T-068).

    Entfernt genau die Datensätze dieses Imports (andere Importe derselben Periode
    bleiben unberührt) und setzt den Status. Nur bei offener Periode. Die Rücknahme
    wird im Änderungsprotokoll festgehalten (wer, wann, Anzahl, Grund). Ergebnisse
    werden aus den Datenzeilen abgeleitet; die Periode ist danach also ohne diese
    Zeilen neu gerechnet (gespeicherte Stände gehören zum Monatsabschluss, T-069).
    """
    imp = Import.objects.select_for_update().get(pk=imp.pk)
    if imp.status != Import.Status.UEBERNOMMEN:
        raise ImportFehler("Nur ein übernommener Import kann zurückgenommen werden.")
    if art_des_imports(imp) == "ads":
        _ads().pruefe_ruecknahme(
            imp
        )  # alle Monate der Kostendaten, nicht nur der Anker
    else:
        _pruefe_offen(imp.periode)
    anzahl = _entferne_import(imp)
    Aenderung.objects.create(
        nutzer=nutzer if nutzer is not None and nutzer.is_authenticated else None,
        nutzer_name=nutzer.get_username() if nutzer is not None else "",
        modell="imports.import",
        objekt_id=str(imp.pk),
        objekt_text=str(imp)[:255],
        aktion=Aenderung.Aktion.GEAENDERT,
        feld="status",
        alt=Import.Status.UEBERNOMMEN,
        neu=(
            f"{Import.Status.ZURUECKGENOMMEN}: {anzahl} Datensätze entfernt"
            + (f"; Grund: {grund}" if grund else "")
        ),
    )
    return anzahl


def _schluessel(z):
    return (
        z.kanal_id,
        z.bestellnummer,
        z.position,
        z.artikel_id,
        z.kostenart_id,
    )


def vorhandene_schluessel(imp, neue):
    """Schlüssel der neuen Zeilen, die in übernommenen Daten dieser Periode/dieses Kanals schon vorkommen."""
    nummern = {z.bestellnummer for z in neue if z.bestellnummer}
    if not nummern:
        return set()
    bestand = Datenzeile.objects.filter(
        import_lauf__in=bisherige_importe(imp), bestellnummer__in=nummern
    )
    return {_schluessel(z) for z in bestand}


def _lese_neu(imp):
    """Quelldatei erneut einlesen und prüfen (ohne Schreibzugriff)."""
    art = "xlsx" if imp.datei_pfad.endswith(".xlsx") else "csv"
    tabelle = lese_tabelle(imp.datei_pfad, art)
    felder = (imp.zuordnung or {}).get("felder") or {}
    basis = (imp.zuordnung or {}).get("basis") or None
    return pruefe_tabelle(tabelle, felder, stammdatenbestand(), standard_basis=basis)


def stimme_ab(imp):
    """Kontrollsummen abstimmen: gespeichert, neu aus der Quelldatei, aus den Datenzeilen.

    Gibt eine Liste von Abweichungen zurück (leer = alles stimmt).
    """
    if art_des_imports(imp) == "ads":
        return _ads().stimme_ab_ads(imp)
    if art_des_imports(imp) == "artikelstamm":
        return _artikelstamm().stimme_ab_artikelstamm(imp)
    if art_des_imports(imp) == "sls":
        return _sls().stimme_ab_sls(imp)
    abweichungen = []
    erg = _lese_neu(imp)
    aus_datei = kontrollsummen_aus_werten(
        [
            z["werte"]
            for z in erg.zeilen
            if z["status"] not in ("leer", FEHLER) and "betrag" in z["werte"]
        ]
    )
    for name in (
        "summe_betrag",
        "summe_umsatz_netto",
        "summe_umsatz_brutto",
        "summe_kosten",
        "summe_menge",
    ):
        gespeichert = Decimal(imp.kontrollsummen.get(name, "0"))
        if gespeichert != Decimal(aus_datei[name]):
            abweichungen.append(
                f"{name}: gespeichert {gespeichert}, Quelldatei {aus_datei[name]}"
            )
    if imp.status == Import.Status.UEBERNOMMEN:
        aus_db = kontrollsummen_aus_werten(
            [
                {
                    "betrag": z.betrag,
                    "kostenart": z.kostenart_id,
                    "basis": z.basis,
                    "menge": z.menge,
                }
                for z in imp.zeilen.all()
            ]
        )
        for name in (
            "summe_betrag",
            "summe_umsatz_netto",
            "summe_umsatz_brutto",
            "summe_kosten",
            "summe_menge",
        ):
            if Decimal(imp.kontrollsummen.get(name, "0")) != Decimal(aus_db[name]):
                abweichungen.append(
                    f"{name}: Kontrollsumme {imp.kontrollsummen.get(name)}, übernommene Daten {aus_db[name]}"
                )
    return abweichungen


@_als_importfehler
@transaction.atomic
def verwirf_vorschau(imp):
    """Verwirft eine Vorschau samt Staging-Zeilen und hochgeladener Datei.

    Eine offene Vorschau blockiert den Monatsabschluss (T-069); verwerfen räumt sie weg.
    Produktivdaten sind nie betroffen (eine Vorschau hat keine Datenzeilen).
    """
    imp = Import.objects.select_for_update().get(pk=imp.pk)
    if imp.status != Import.Status.VORSCHAU:
        raise ImportFehler("Nur eine Vorschau kann verworfen werden.")
    pfad = imp.datei_pfad
    imp.delete()
    if pfad:
        try:
            os.remove(pfad)
        except OSError:
            pass  # Datei schon weg: kein Grund, das Verwerfen scheitern zu lassen


def offene_zuordnungen(imp):
    """Was in der Vorschau noch „jetzt zugeordnet“ werden muss (Ads: Item-IDs ohne SKU)."""
    if art_des_imports(imp) == "ads" and imp.status == Import.Status.VORSCHAU:
        return _ads().offene_items(imp)
    return []
