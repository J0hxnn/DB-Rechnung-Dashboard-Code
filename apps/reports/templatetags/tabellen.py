from decimal import Decimal

from django import template

register = template.Library()


@register.filter
def menge(wert):
    """Menge mit deutschem Dezimalkomma, ohne überflüssige Nullen: 1234.500 -> '1.234,5'."""
    if not isinstance(wert, Decimal):
        return wert
    text = f"{wert.normalize():f}"
    ganz, _, rest = text.partition(".")
    ganz = f"{int(ganz):,}".replace(",", ".")
    return f"{ganz},{rest}" if rest else ganz
