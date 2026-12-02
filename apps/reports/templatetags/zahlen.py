from decimal import Decimal

from django import template

register = template.Library()


@register.filter
def euro(wert):
    """1234.5 -> '1.234,50 €' (Minus als echtes Minuszeichen)."""
    if not isinstance(wert, Decimal):
        return wert
    text = f"{abs(wert):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{'−' if wert < 0 else ''}{text} €"
