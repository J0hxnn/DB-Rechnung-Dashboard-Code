"""Monatsabschluss (T-069).

Eine abgeschlossene Periode nimmt keine Importe, keine Rücknahmen und keine Stammdaten-
Änderungen mit Wirkung auf diese Periode mehr an. Wiederöffnen geht nur mit Begründung und
wird protokolliert (Tabelle Periodenabschluss, nur anhängen).

Schnittstelle für andere Module: ``ist_offen(periode)`` und ``pruefe_offen(periode)``.
Als Sicherung gegen Umgehung blockieren Signale (``verbinde``) das Speichern/Löschen von
Import, Importzeile, Datenzeile sowie Stammdaten mit Wirkung auf eine abgeschlossene Periode.

Wirkung von Stammdaten (festgelegt):
- Einstandspreis, Gebührenregel: wirkt, wenn „gültig ab“ nicht nach dem Ende einer
  abgeschlossenen Periode liegt (der Preis würde in dieser Periode angewendet).
- Kostenart (Stufe, Begründung) und Stufe: wirkt, wenn eine abgeschlossene Periode
  Datenzeilen mit dieser Kostenart (bzw. Kostenarten dieser Stufe) hat.
- Artikel.einstandspreis (Altfeld): wirkt, wenn eine abgeschlossene Periode Datenzeilen mit
  diesem Artikel hat.
"""

import importlib
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import Model, QuerySet, Sum
from django.db.models.signals import pre_delete, pre_save

from calc.rundung import runde

from .models import (
    Artikel,
    Datenzeile,
    Einstandspreis,
    Gebuehrenregel,
    Import,
    Importzeile,
    Kostenart,
    Periode,
    Periodenabschluss,
    StilEinstandspreis,
    Stufe,
)

STAND_VERSION = 1


class PeriodeAbgeschlossen(ValueError):
    """Die Periode ist abgeschlossen; die Änderung wird nicht angenommen."""


class AbschlussFehler(ValueError):
    """Abschluss oder Wiederöffnen nicht möglich (mit Grund)."""


def _pk(periode: Periode | int) -> int:
    return periode if isinstance(periode, int) else periode.pk


def _letzte(periode: Periode | int) -> Periodenabschluss | None:
    return Periodenabschluss.objects.filter(periode_id=_pk(periode)).first()


def ist_offen(periode: Periode | int) -> bool:
    """True, wenn die Periode nicht abgeschlossen ist (Periode oder ID)."""
    letzte = _letzte(periode)
    return letzte is None or letzte.aktion == Periodenabschluss.Aktion.WIEDERGEOEFFNET


def abgeschlossene_perioden() -> QuerySet[Periode]:
    ids = [
        pid
        for pid in Periodenabschluss.objects.values_list(
            "periode_id", flat=True
        ).distinct()
        if not ist_offen(pid)
    ]
    return Periode.objects.filter(pk__in=ids)


def pruefe_offen(periode: Periode | int) -> None:
    if not ist_offen(periode):
        raise PeriodeAbgeschlossen("Periode ist abgeschlossen")


def _nutzer_felder(nutzer: Any) -> dict[str, Any]:
    ok = nutzer is not None and getattr(nutzer, "is_authenticated", False)
    return {
        "nutzer": nutzer if ok else None,
        "nutzer_name": nutzer.get_username() if ok else "",
    }


def _ergebnisse(periode: Periode) -> dict[str, Any]:
    """Ranglisten-Ergebnisse (Kanal, Artikel) aus apps.reports, falls vorhanden.

    Lokaler Import über importlib: reports hängt von imports ab, nicht umgekehrt; fehlt das
    Modul (noch nicht gemergt), enthält der Stand nur die Kontrollsummen.
    """
    try:
        auswertung = importlib.import_module("apps.reports.auswertung")
    except ModuleNotFoundError:
        return {}

    def zeilen(liste: Any) -> list[dict[str, str]]:
        return [
            {
                "name": z.name,
                "erloese": str(z.erloese),
                "variable_kosten": str(z.variable_kosten),
                "db": str(z.db),
            }
            for z in liste
        ]

    return {
        "kanaele": zeilen(auswertung.db_je_kanal(periode)),
        "artikel": zeilen(auswertung.db_je_artikel(periode)),
    }


def berechne_stand(periode: Periode) -> dict[str, Any]:
    """Ergebnisse und Kontrollsummen der Periode (Beträge als Strings)."""
    daten = Datenzeile.objects.filter(
        import_lauf__periode=periode, import_lauf__status=Import.Status.UEBERNOMMEN
    )
    summe = runde(
        daten.aggregate(s=Sum("betrag"))["s"] or Decimal(0)
    )  # SQLite liefert "10"
    return {
        "version": STAND_VERSION,
        **_ergebnisse(periode),
        "importe": sorted(
            Import.objects.filter(
                periode=periode, status=Import.Status.UEBERNOMMEN
            ).values_list("pk", flat=True)
        ),
        "datenzeilen": daten.count(),
        "summe_betrag": str(summe),
    }


# Zusätzliche Bedingungen für den Abschluss (z. B. Ads-Abstimmung, T-115). Jede Prüfung bekommt
# die Periode und gibt Fehlermeldungen zurück; eine leere Liste heißt „in Ordnung“. Andere Apps
# melden ihre Prüfung in `AppConfig.ready()` an, damit imports sie nicht kennen muss.
Abschlusspruefung = Callable[[Periode], list[str]]
_PRUEFUNGEN: list[Abschlusspruefung] = []


def registriere_pruefung(pruefung: Abschlusspruefung) -> None:
    """Meldet eine Abschlussprüfung an (mehrfaches Anmelden derselben Funktion zählt einmal)."""
    if pruefung not in _PRUEFUNGEN:
        _PRUEFUNGEN.append(pruefung)


def abschlusshindernisse(periode: Periode) -> list[str]:
    """Alle Meldungen der angemeldeten Prüfungen (leer = Abschluss erlaubt)."""
    return [meldung for pruefung in _PRUEFUNGEN for meldung in pruefung(periode)]


@transaction.atomic
def abschliessen(periode: Periode, nutzer: Any = None) -> Periodenabschluss:
    """Schließt die Periode ab und speichert den Stand."""
    if not ist_offen(periode):
        raise AbschlussFehler("Periode ist schon abgeschlossen")
    if Import.objects.filter(periode=periode, status=Import.Status.VORSCHAU).exists():
        raise AbschlussFehler(
            "Es gibt noch Importe in der Vorschau; übernehmen oder verwerfen"
        )
    hindernisse = abschlusshindernisse(periode)
    if hindernisse:
        raise AbschlussFehler("Abschluss nicht möglich: " + " ".join(hindernisse))
    stand = berechne_stand(
        periode
    )  # StufenFehler, wenn die Stufenzuordnung unvollständig ist
    return Periodenabschluss.objects.create(
        periode=periode,
        aktion=Periodenabschluss.Aktion.ABGESCHLOSSEN,
        stand=stand,
        **_nutzer_felder(nutzer),
    )


@transaction.atomic
def wiederoeffnen(periode: Periode, nutzer: Any, begruendung: str) -> Periodenabschluss:
    """Öffnet die Periode wieder; Begründung ist Pflicht, der Vorgang wird protokolliert."""
    if ist_offen(periode):
        raise AbschlussFehler("Periode ist nicht abgeschlossen")
    if not (begruendung or "").strip():
        raise AbschlussFehler("Wiederöffnen braucht eine Begründung")
    return Periodenabschluss.objects.create(
        periode=periode,
        aktion=Periodenabschluss.Aktion.WIEDERGEOEFFNET,
        begruendung=begruendung.strip(),
        **_nutzer_felder(nutzer),
    )


def gespeicherter_stand(periode: Periode) -> dict[str, Any] | None:
    """Stand des letzten Abschlusses (auch nach Wiederöffnen; None, wenn nie abgeschlossen)."""
    z = Periodenabschluss.objects.filter(
        periode=periode, aktion=Periodenabschluss.Aktion.ABGESCHLOSSEN
    ).first()
    return z.stand if z else None


def abweichungen(periode: Periode) -> list[str]:
    """Vergleicht den gespeicherten Stand mit einer Neuberechnung (leer = reproduzierbar)."""
    alt = gespeicherter_stand(periode)
    if alt is None:
        return ["Nie abgeschlossen"]
    neu = berechne_stand(periode)
    return [
        f"{k}: gespeichert {alt.get(k)!r}, jetzt {neu[k]!r}"
        for k in neu
        if alt.get(k) != neu[k]
    ]


# --- Sicherung per Signal -------------------------------------------------------------


def _periode_von(instance: Model) -> Periode | None:
    if isinstance(instance, Import):
        return instance.periode
    return instance.import_lauf.periode  # type: ignore[attr-defined]


def _import_oder_zeile(sender: type[Model], instance: Model, **kwargs: Any) -> None:
    if kwargs.get("raw"):
        return
    periode = _periode_von(instance)
    if periode is not None:
        pruefe_offen(periode)


def _abgeschlossene_endes() -> list[date]:
    return list(abgeschlossene_perioden().values_list("ende", flat=True))


def _gueltig_ab_wirkt(gueltig_ab: date | None) -> bool:
    return gueltig_ab is not None and any(
        ende >= gueltig_ab for ende in _abgeschlossene_endes()
    )


def _alt(instance: Model) -> Any:
    return (
        instance.__class__._default_manager.filter(pk=instance.pk).first()
        if instance.pk
        else None
    )


def _stammdaten_gueltig_ab(sender: type[Model], instance: Model, **kwargs: Any) -> None:
    if kwargs.get("raw"):
        return
    alt = _alt(instance)
    for objekt in (instance, alt):
        if objekt is not None and _gueltig_ab_wirkt(
            getattr(objekt, "gueltig_ab", None)
        ):
            raise PeriodeAbgeschlossen("Wirkt auf eine abgeschlossene Periode")


def _kostenart_in_abgeschlossenen(**filter_: Any) -> bool:
    ids = list(abgeschlossene_perioden().values_list("pk", flat=True))
    return (
        bool(ids)
        and Datenzeile.objects.filter(
            import_lauf__periode_id__in=ids, **filter_
        ).exists()
    )


def _kostenart(sender: type[Model], instance: Model, **kwargs: Any) -> None:
    if kwargs.get("raw") or instance.pk is None:
        return
    alt = _alt(instance)
    geaendert = alt is not None and (
        alt.stufe_id != instance.stufe_id or alt.begruendung != instance.begruendung  # type: ignore[attr-defined]
    )
    if geaendert and _kostenart_in_abgeschlossenen(kostenart_id=instance.pk):
        raise PeriodeAbgeschlossen("Wirkt auf eine abgeschlossene Periode")


def _stufe(sender: type[Model], instance: Model, **kwargs: Any) -> None:
    if kwargs.get("raw") or instance.pk is None:
        return
    if _kostenart_in_abgeschlossenen(kostenart__stufe_id=instance.pk):
        raise PeriodeAbgeschlossen("Wirkt auf eine abgeschlossene Periode")


def _artikel(sender: type[Model], instance: Model, **kwargs: Any) -> None:
    if kwargs.get("raw") or instance.pk is None:
        return
    alt = _alt(instance)
    geaendert = alt is not None and alt.einstandspreis != instance.einstandspreis  # type: ignore[attr-defined]
    if geaendert and _kostenart_in_abgeschlossenen(artikel_id=instance.pk):
        raise PeriodeAbgeschlossen("Wirkt auf eine abgeschlossene Periode")


def verbinde() -> None:
    modelle_import: tuple[type[Model], ...] = (Import, Importzeile, Datenzeile)
    for modell in modelle_import:
        for signal in (pre_save, pre_delete):
            signal.connect(
                _import_oder_zeile,
                sender=modell,
                dispatch_uid=f"abschluss_{modell._meta.label_lower}_{signal.__class__.__name__}_{id(signal)}",
            )
    modelle_stamm: tuple[type[Model], ...] = (
        Einstandspreis,
        StilEinstandspreis,
        Gebuehrenregel,
    )
    for modell in modelle_stamm:
        for signal in (pre_save, pre_delete):
            signal.connect(
                _stammdaten_gueltig_ab,
                sender=modell,
                dispatch_uid=f"abschluss_{modell._meta.label_lower}_{id(signal)}",
            )
    pre_save.connect(_kostenart, sender=Kostenart, dispatch_uid="abschluss_kostenart")
    pre_save.connect(_stufe, sender=Stufe, dispatch_uid="abschluss_stufe")
    pre_save.connect(_artikel, sender=Artikel, dispatch_uid="abschluss_artikel")
