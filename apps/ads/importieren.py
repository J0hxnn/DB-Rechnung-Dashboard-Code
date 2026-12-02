"""Ads-Import über die bestehende Import-Strecke (T-110).

Gleiche Stufen wie bei den Bestellimporten (apps/imports/services.py): Upload prüfen, Vorschau
mit Staging-Zeilen, Prüfung je Zeile, Vorlage/Zuordnung, Protokoll, Dubletten (Datei-Hash und
fachlicher Schlüssel), Übernahme alles oder nichts, Rücknahme. Unterschied: Die Zeilen werden
als AdsKostensatz gespeichert, die Importart steht in Import.zuordnung["art"] = "ads".
Kostendatum und Monat (T-116): Import.periode ist nur der Anker (Monat des letzten Tages der
Datei); zählen tun die Kosten im Monat ihres Datums.
"""

import calendar
import datetime as dt
from decimal import Decimal
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from apps.imports import services
from apps.imports.models import Artikel, Import, Periode
from apps.imports.services import ImportFehler
from apps.imports.uploads import pruefe_upload, speichere_upload

from .itemzuordnung import OffenesItem, zuordnungen_dict
from .models import AdsKostensatz, ItemSkus, ItemZuordnung
from .periodenregel import dateiwarnungen
from .periodisierung import (
    abgeschlossene_monate,
    pruefe_tage_offen,
    tage_des_imports,
)
from .pruefung import kontrollsummen_ads, pruefe_ads_tabelle
from .spalten import schlage_ads_zuordnung_vor
from .vorlagen import VORLAGEN, erkenne_vorlage

NULL = Decimal(0)
SUMMEN = ("summe_kosten", "summe_kosten_datei", "summe_klicks", "summe_impressionen")


def bekannte_skus() -> set[str]:
    return set(Artikel.objects.values_list("artikelnummer", flat=True))


def periode_fuer(tag: dt.date) -> Periode:
    letzter = calendar.monthrange(tag.year, tag.month)[1]
    periode, _ = Periode.objects.get_or_create(
        jahr=tag.year,
        monat=tag.month,
        defaults={
            "beginn": dt.date(tag.year, tag.month, 1),
            "ende": dt.date(tag.year, tag.month, letzter),
        },
    )
    return periode


def _gueltige_werte(erg):
    return [
        z["werte"]
        for z in erg.zeilen
        if z["status"] not in ("leer", "fehler") and "kosten" in z["werte"]
    ]


def _vorlage_waehlen(tabelle, schluessel):
    """„auto“: Vorlage erkennen; „generisch“ oder leer: keine; sonst der Schlüssel."""
    if schluessel in (None, "", "generisch"):
        return None
    if schluessel == "auto":
        return erkenne_vorlage(tabelle)
    if schluessel not in VORLAGEN:
        raise ImportFehler(f"Die Vorlage „{schluessel}“ gibt es nicht.")
    return VORLAGEN[schluessel]


def _vorbereiten(tabelle, vorlage, monat):
    """Wendet die Vorlage an: (Tabelle im generischen Format, info)."""
    if vorlage is None:
        return tabelle, {}
    if monat is None:
        raise ImportFehler(
            f"Für die Vorlage „{vorlage.name}“ wird der Kalendermonat gebraucht."
        )
    return vorlage.normalisiere(tabelle, monat)


def _warnungen(dateiname, monat, info):
    """Warnungen für die ganze Datei: Dateiname vs. Kalendermonat, von der Vorlage ignorierte Zeilen."""
    texte = dateiwarnungen(dateiname, monat) + list(info.get("warnungen", []))
    if info.get("zeilen_leer"):
        texte.append(f"{info['zeilen_leer']} Leerzeilen ignoriert.")
    if info.get("zeilen_ohne_kosten"):
        texte.append(f"{info['zeilen_ohne_kosten']} Zeilen ohne Kosten ignoriert.")
    return texte


def _pruefe_datei(tabelle, z, dateiname, zuordnungen=None, skus=None):
    """Gemeinsamer Weg für Vorschau, Neuprüfung und Abstimmung: Vorlage, Prüfung, Kontrollsummen.

    `z` ist Import.zuordnung; Rückgabe (tabelle im generischen Format, Prüfergebnis, info).
    """
    monat = dt.date.fromisoformat(z["monat"]) if z.get("monat") else None
    vorlage = VORLAGEN.get(z.get("vorlage") or "")
    tabelle, info = _vorbereiten(tabelle, vorlage, monat)
    kopf = [str(k).strip() for k in tabelle[0]] if tabelle else []
    felder = z.get("felder") or schlage_ads_zuordnung_vor(kopf)
    steuersatz = Decimal(z["steuersatz"]) if z.get("steuersatz") else None
    erg = pruefe_ads_tabelle(
        tabelle,
        felder,
        z.get("basis") or None,
        steuersatz,
        zuordnungen,
        skus,
        monat=monat,
        dateiwarnungen=_warnungen(dateiname, monat, info),
        zeilennummern=info.get("zeilennummern"),
    )
    return tabelle, felder, erg, info


@services._als_importfehler
@transaction.atomic
def starte_ads_import(
    datei,
    dateiname,
    kanal,
    nutzer,
    kosten_basis,
    steuersatz=None,
    zuordnung=None,
    quelle="",
    *,
    vorlage="auto",
    monat=None,
):
    """Stufe 1 für Ads-Berichte: speichern, prüfen, Vorschau. Keine Produktivdaten.

    `monat`: erster Tag des angegebenen Kalendermonats (T-128). `vorlage`: „auto“ erkennt die
    Vorlage an der Tabelle, „generisch“ liest das generische Format, sonst der Schlüssel aus
    `apps.ads.vorlagen.VORLAGEN`.
    """
    geprueft = pruefe_upload(datei, dateiname)
    hash_ = services.datei_hash(datei)
    pfad = speichere_upload(datei, geprueft.art)
    try:
        roh = services.lese_tabelle(pfad, geprueft.art)
        gewaehlt = _vorlage_waehlen(roh, vorlage)
        z = {
            "art": "ads",
            "vorlage": gewaehlt.schluessel if gewaehlt else "",
            "monat": monat.isoformat() if monat else "",
            "felder": zuordnung or {},
            "basis": kosten_basis or "",
            "steuersatz": str(steuersatz) if steuersatz is not None else "",
        }
        tabelle, felder, erg, info = _pruefe_datei(
            roh, z, dateiname, zuordnungen_dict(), bekannte_skus()
        )
        z["felder"] = felder
        gueltig = _gueltige_werte(erg)
        # T-116: Kosten in abgeschlossenen Monaten nimmt die Plattform nicht mehr an.
        pruefe_tage_offen(
            [
                zeile["werte"]["datum"]
                for zeile in erg.zeilen
                if "datum" in zeile["werte"]
            ]
        )
    except ImportFehler:
        Path(pfad).unlink(missing_ok=True)
        raise
    anker_tag = max(
        (w["datum"] for w in gueltig), default=monat or timezone.localdate()
    )
    imp = Import.objects.create(
        periode=periode_fuer(anker_tag),
        kanal=kanal,
        quelle=quelle or dateiname,
        nutzer=nutzer,
        datei_name=dateiname,
        datei_hash=hash_,
        datei_pfad=str(pfad),
        status=Import.Status.VORSCHAU,
        vorlage=gewaehlt.name if gewaehlt else "",
        zuordnung=z,
    )
    services.schreibe_vorschau(
        imp,
        tabelle,
        erg,
        kontrollsummen_ads(gueltig, info),
        zeilennummern=info.get("zeilennummern"),
    )
    return imp


def _zeilen_werte(imp):
    """Staging-Zeilen ohne Leerzeilen als Liste von Dicts (Strings aus der JSON-Spalte)."""
    return [
        (z.zeile_nr, z.rohwerte["werte"])
        for z in imp.vorschau_zeilen.all()
        if not z.rohwerte.get("leer")
    ]


def _schluessel(w):
    return (
        dt.date.fromisoformat(w["datum"])
        if isinstance(w["datum"], str)
        else w["datum"],
        w["plattform"],
        w["konto"],
        w["kampagne"],
        w["item_id"],
    )


def _bestehende_kollisionen(imp):
    """Vorhandene Kostensätze anderer (nicht zurückgenommener) Importe mit gleichem Schlüssel."""
    neu = {_schluessel(w) for _, w in _zeilen_werte(imp)}
    if not neu:
        return []
    tage = {k[0] for k in neu}
    plattformen = {k[1] for k in neu}
    kandidaten = AdsKostensatz.objects.filter(
        datum__in=tage, plattform__in=plattformen
    ).exclude(import_lauf=imp)
    return [
        satz
        for satz in kandidaten
        if (satz.datum, satz.plattform, satz.konto, satz.kampagne, satz.item_id) in neu
    ]


def kollidierende_importe(imp):
    """Importe, die Kostensätze mit gleichem Schlüssel enthalten (für „ersetzen“)."""
    ids = {satz.import_lauf_id for satz in _bestehende_kollisionen(imp)}
    return list(Import.objects.filter(pk__in=ids))


def _lege_zuordnungen_an(imp):
    """SKU-Angaben der Datei werden zur Item-Zuordnung (Plattform + Plattform-ID → Artikel)."""
    for _, w in _zeilen_werte(imp):
        if not w.get("zuordnung_anlegen"):
            continue
        artikel = Artikel.objects.get(artikelnummer=w["sku"])
        zuordnung, _neu = ItemZuordnung.objects.get_or_create(
            plattform=w["plattform"],
            item_id=w["item_id"],
            defaults={"artikel": artikel},
        )
        if zuordnung.artikel_id != artikel.pk:
            raise ImportFehler(
                f"{w['plattform']} {w['item_id']} ist inzwischen {zuordnung.artikel.artikelnummer} "
                f"zugeordnet, die Datei nennt {w['sku']}."
            )


def _speichere_sku_listen(imp):
    """SKU-Listen je Marktplatz-Artikelnummer (Otto, T-125) in ItemSkus; die letzte Nennung gilt."""
    for _, w in _zeilen_werte(imp):
        liste = [s.strip() for s in w.get("sku_liste", "").split(",") if s.strip()]
        if liste and w.get("item_id"):
            ItemSkus.objects.update_or_create(
                plattform=w["plattform"],
                marktplatz_id=w["item_id"],
                defaults={"skus": sorted(set(liste))},
            )


def uebernehme_ads(imp, modus=None):
    """Stufe 2 für Ads: alles oder nichts (läuft in der Transaktion von services.uebernehme)."""
    pruefe_tage_offen(dt.date.fromisoformat(w["datum"]) for _, w in _zeilen_werte(imp))
    kollisionen = _bestehende_kollisionen(imp)
    if kollisionen:
        if modus != services.ERSETZEN:
            beispiel = kollisionen[0]
            raise ImportFehler(
                f"{len(kollisionen)} Kostensätze gibt es schon (gleicher Tag, Plattform, Konto, "
                f"Kampagne und Item, z. B. {beispiel.datum} {beispiel.kampagne}); "
                "bitte „ersetzen“ wählen."
            )
        for alt in kollidierende_importe(imp):
            pruefe_tage_offen(tage_des_imports(alt))
            services._entferne_import(alt)
    _lege_zuordnungen_an(imp)
    neu = [
        AdsKostensatz(
            datum=dt.date.fromisoformat(w["datum"]),
            plattform=w["plattform"],
            konto=w["konto"],
            kampagne=w["kampagne"],
            item_id=w["item_id"],
            klicks=int(w["klicks"]),
            impressionen=int(w["impressionen"]),
            conversion_wert=Decimal(w["conversion_wert"])
            if w.get("conversion_wert")
            else None,
            plattform_umsatz=Decimal(w["plattform_umsatz"])
            if w.get("plattform_umsatz")
            else None,
            plattform_roas=Decimal(w["plattform_roas"])
            if w.get("plattform_roas")
            else None,
            kosten_netto=Decimal(w["kosten"]),
            import_lauf=imp,
            zeile_nr=nr,
        )
        for nr, w in _zeilen_werte(imp)
    ]
    AdsKostensatz.objects.bulk_create(neu)
    _speichere_sku_listen(imp)
    imp.status = Import.Status.UEBERNOMMEN
    imp.uebernommen_am = timezone.now()
    imp.save(update_fields=["status", "uebernommen_am"])
    return len(neu)


def stimme_ab_ads(imp):
    """Kontrollsummen abstimmen: gespeichert, neu aus der Quelldatei, aus den Kostensätzen."""
    art = "xlsx" if imp.datei_pfad.endswith(".xlsx") else "csv"
    tabelle = services.lese_tabelle(imp.datei_pfad, art)
    _, _, erg, info = _pruefe_datei(tabelle, imp.zuordnung or {}, imp.datei_name)
    aus_datei = kontrollsummen_ads(_gueltige_werte(erg), info)
    abweichungen = []
    for name in SUMMEN:
        gespeichert = Decimal(str(imp.kontrollsummen.get(name, "0")))
        if gespeichert != Decimal(str(aus_datei[name])):
            abweichungen.append(
                f"{name}: gespeichert {gespeichert}, Quelldatei {aus_datei[name]}"
            )
    if imp.status == Import.Status.UEBERNOMMEN:
        saetze = list(imp.ads_kosten.all())
        aus_db = {
            "summe_kosten": sum((s.kosten_netto for s in saetze), NULL),
            "summe_klicks": sum(s.klicks for s in saetze),
            "summe_impressionen": sum(s.impressionen for s in saetze),
        }
        for name, wert in aus_db.items():
            if Decimal(str(imp.kontrollsummen.get(name, "0"))) != Decimal(wert):
                abweichungen.append(
                    f"{name}: Kontrollsumme {imp.kontrollsummen.get(name)}, übernommene Daten {wert}"
                )
    return abweichungen


def pruefe_ruecknahme(imp):
    """Rücknahme eines Ads-Imports: alle Monate seiner Kostensätze müssen offen sein (T-116)."""
    pruefe_tage_offen(tage_des_imports(imp))


def abgeschlossene_monate_der_vorschau(imp):
    """Abgeschlossene Monate unter den Kostendaten der Vorschau (Hinweis vor der Übernahme)."""
    return abgeschlossene_monate(
        dt.date.fromisoformat(w["datum"]) for _, w in _zeilen_werte(imp)
    )


@services._als_importfehler
@transaction.atomic
def neu_pruefen_ads(imp):
    """Vorschau aus der gespeicherten Datei neu aufbauen (z. B. nach „jetzt zuordnen“)."""
    if imp.status != Import.Status.VORSCHAU:
        raise ImportFehler("Nur eine Vorschau kann neu geprüft werden.")
    art = "xlsx" if imp.datei_pfad.endswith(".xlsx") else "csv"
    tabelle = services.lese_tabelle(imp.datei_pfad, art)
    tabelle, _, erg, info = _pruefe_datei(
        tabelle,
        imp.zuordnung or {},
        imp.datei_name,
        zuordnungen_dict(),
        bekannte_skus(),
    )
    services.schreibe_vorschau(
        imp,
        tabelle,
        erg,
        kontrollsummen_ads(_gueltige_werte(erg), info),
        zeilennummern=info.get("zeilennummern"),
    )
    return erg


def offene_items(imp) -> list[OffenesItem]:
    """Item-IDs der Vorschau ohne Zuordnung (für „jetzt zuordnen“), nach Kosten absteigend."""
    bekannt = set(zuordnungen_dict())
    gruppen: dict[tuple[str, str], list] = {}
    for _, w in _zeilen_werte(imp):
        item, plattform = w.get("item_id", ""), w.get("plattform", "")
        if item and plattform and (plattform, item) not in bekannt:
            gruppen.setdefault((plattform, item), []).append(
                Decimal(w.get("kosten") or "0")
            )
    offen = [OffenesItem(p, i, len(k), sum(k, NULL)) for (p, i), k in gruppen.items()]
    return sorted(offen, key=lambda o: (-o.kosten, o.plattform, o.item_id))
