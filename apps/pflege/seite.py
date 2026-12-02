from dataclasses import dataclass, field

from django import forms
from django.db.models import Model


@dataclass(frozen=True)
class Pflegeseite:
    slug: str
    modell: type[Model]
    titel: str  # Mehrzahl, für Überschrift und Navigation
    einzahl: str  # für „Neu: …“ und „… ändern“
    felder: tuple[str, ...]
    spalten: tuple[tuple[str, str], ...]  # (Überschrift, Feldname)
    beschriftung: dict[str, str] = field(default_factory=dict)
    formular: type[forms.ModelForm] | None = None
    hinweis: str = ""
