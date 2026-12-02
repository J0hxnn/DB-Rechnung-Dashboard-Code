"""Artikelsuche: Suchfeld statt Auswahlliste mit allen Artikeln (HTMX, ohne Inline-Skript).

Das Widget zeigt ein Suchfeld, der Treffer-Endpunkt (`pflege:artikel_suche`) liefert höchstens
20 Artikel als Liste von Knöpfen, ein kleines externes Skript (static/artikelsuche.js) übernimmt
die Wahl in das versteckte Feld. Gespeichert wird weiterhin die Artikel-ID.
"""

from typing import Any

from django import forms
from django.db.models import Q
from django.urls import reverse

from apps.imports.models import Artikel

MAX_TREFFER = 20
MIN_ZEICHEN = 2


def suche(text: str) -> tuple[list[Artikel], bool]:
    """Artikel zu Nummer oder Name (Teiltext, ohne Groß-/Kleinschreibung); (Treffer, gibt_es_mehr)."""
    text = text.strip()
    if len(text) < MIN_ZEICHEN:
        return [], False
    treffer = list(
        Artikel.objects.filter(
            Q(artikelnummer__icontains=text) | Q(bezeichnung__icontains=text)
        ).order_by("artikelnummer")[: MAX_TREFFER + 1]
    )
    return treffer[:MAX_TREFFER], len(treffer) > MAX_TREFFER


class ArtikelSuchfeld(forms.Widget):
    template_name = "pflege/widgets/artikelsuche.html"

    class Media:
        css = {"all": ("artikelsuche.css",)}  # noqa: RUF012
        js = ("vendor/htmx/htmx.min.js", "artikelsuche.js")

    def get_context(
        self, name: str, value: Any, attrs: dict[str, Any] | None
    ) -> dict[str, Any]:
        kontext = super().get_context(name, value, attrs)
        artikel = Artikel.objects.filter(pk=value).first() if value else None
        kontext["widget"]["anzeige"] = (
            f"{artikel.artikelnummer} · {artikel.bezeichnung}" if artikel else ""
        )
        kontext["widget"]["suche_url"] = reverse("pflege:artikel_suche")
        return kontext
