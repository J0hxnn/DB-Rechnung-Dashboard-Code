"""Schreibt das Änderungsprotokoll (T-107) über Signale.

Neue Stammdaten- oder Gebührenregel-Modelle (T-046) werden hier in
PROTOKOLLIERTE_MODELLE eingetragen; ein Test hält die Liste vollständig.
"""

from contextvars import ContextVar
from typing import Any

from django.db.models import Model
from django.db.models.signals import post_delete, post_save, pre_save

from apps.ads.models import (
    FirmenebenenBuchung,
    ItemZuordnung,
    Kampagnenzuordnung,
    Verteilschluessel,
)
from apps.provision.models import Provisionsabrechnung

from .models import (
    Aenderung,
    Artikel,
    Artikelgruppe,
    Einstandspreis,
    Gebuehrenregel,
    Kanal,
    Kostenart,
    StilEinstandspreis,
    Stufe,
)

PROTOKOLLIERTE_MODELLE: tuple[type[Model], ...] = (
    Kanal,
    Artikel,
    Artikelgruppe,
    Einstandspreis,
    StilEinstandspreis,
    Gebuehrenregel,
    Kostenart,
    Stufe,
    ItemZuordnung,
    Kampagnenzuordnung,
    Verteilschluessel,
    Provisionsabrechnung,
    FirmenebenenBuchung,
)

_nutzer: ContextVar[Any] = ContextVar("aenderung_nutzer", default=None)


def aktueller_nutzer() -> Any:
    """Der angemeldete Nutzer der laufenden Anfrage, sonst None."""
    nutzer = _nutzer.get()
    if nutzer is not None and nutzer.is_authenticated:
        return nutzer
    return None


def _text(wert: object) -> str:
    return "" if wert is None else str(wert)


def _werte(objekt: Model) -> dict[str, str]:
    """Feldwerte als Text; Verweise als lesbarer Name statt als Id."""
    return {
        f.name: _text(
            getattr(objekt, f.name) if f.is_relation else f.value_from_object(objekt)
        )
        for f in objekt._meta.concrete_fields
        if not f.primary_key
    }


def _schreibe(
    objekt: Model, aktion: str, alt: dict[str, str], neu: dict[str, str]
) -> None:
    nutzer = aktueller_nutzer()
    zeilen = [
        Aenderung(
            nutzer=nutzer,
            nutzer_name=nutzer.get_username() if nutzer else "",
            modell=objekt._meta.label_lower,
            objekt_id=_text(objekt.pk),
            objekt_text=str(objekt)[:255],
            aktion=aktion,
            feld=feld,
            alt=alt.get(feld, ""),
            neu=neu.get(feld, ""),
        )
        for feld in neu.keys() | alt.keys()
        if alt.get(feld, "") != neu.get(feld, "")
        or aktion == Aenderung.Aktion.GELOESCHT
    ]
    Aenderung.objects.bulk_create(zeilen)


def _vor_dem_speichern(
    sender: type[Model], instance: Model, raw: bool, **kwargs: Any
) -> None:
    if raw:
        return
    alt = None
    if instance.pk is not None:
        alt = sender._default_manager.filter(pk=instance.pk).first()
    instance._protokoll_alt = _werte(alt) if alt is not None else None  # type: ignore[attr-defined]


def _nach_dem_speichern(
    sender: type[Model], instance: Model, created: bool, raw: bool, **kwargs: Any
) -> None:
    if raw:
        return
    alt: dict[str, str] | None = getattr(instance, "_protokoll_alt", None)
    neu = _werte(instance)
    if alt is None:
        _schreibe(instance, Aenderung.Aktion.ANGELEGT, {}, neu)
    else:
        _schreibe(instance, Aenderung.Aktion.GEAENDERT, alt, neu)
    instance._protokoll_alt = None  # type: ignore[attr-defined]


def _nach_dem_loeschen(sender: type[Model], instance: Model, **kwargs: Any) -> None:
    _schreibe(instance, Aenderung.Aktion.GELOESCHT, _werte(instance), {})


def verbinde() -> None:
    for modell in PROTOKOLLIERTE_MODELLE:
        kennung = f"protokoll_{modell._meta.label_lower}"
        pre_save.connect(
            _vor_dem_speichern, sender=modell, dispatch_uid=f"{kennung}_pre"
        )
        post_save.connect(
            _nach_dem_speichern, sender=modell, dispatch_uid=f"{kennung}_post"
        )
        post_delete.connect(
            _nach_dem_loeschen, sender=modell, dispatch_uid=f"{kennung}_del"
        )
