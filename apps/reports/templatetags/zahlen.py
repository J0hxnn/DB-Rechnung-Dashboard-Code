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


@register.filter
def prozent(wert):
    """0.4567 -> '45,67 %'; NV und None -> 'n. v.' bzw. '–'."""
    if wert is None:
        return "–"
    if not isinstance(wert, Decimal):
        return "n. v."
    text = (
        f"{abs(wert * 100):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    )
    return f"{'−' if wert < 0 else ''}{text} %"


@register.filter
def faktor(wert):
    """4 -> '4,00' (Verhältniszahl wie POAS oder ROAS); NV -> 'n. v.', None -> '–'."""
    if wert is None:
        return "–"
    if not isinstance(wert, Decimal):
        return "n. v."
    text = f"{abs(wert):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{'−' if wert < 0 else ''}{text}"


@register.filter
def ganzzahl(wert):
    """1234 -> '1.234' (Zählwerte wie Belege oder Artikelzeilen); NV -> 'n. v.', None -> '–'."""
    if wert is None:
        return "–"
    if not isinstance(wert, Decimal):
        return "n. v."
    return f"{'−' if wert < 0 else ''}{abs(wert):,.0f}".replace(",", ".")


@register.simple_tag
def zeige(wert, art):
    """Wert je nach Art als Geld oder Prozent; None = keine Daten, NV = nicht verfügbar."""
    if wert is None:
        return "–"
    if not isinstance(wert, Decimal):
        return "n. v."
    if art == "anzahl":
        return ganzzahl(wert)
    return prozent(wert) if art == "prozent" else euro(wert)


@register.simple_tag
def abweichung(abw, art):
    """Absolute Abweichung, bei Geld dazu relativ in Klammern (nur wenn Bezug ungleich 0)."""
    if abw is None:
        return "–"
    if not isinstance(abw.absolut, Decimal):
        return "n. v."
    plus = "+" if abw.absolut > 0 else ""
    if art == "prozent":  # Differenz von Quoten in Prozentpunkten
        return plus + prozent(abw.absolut).replace(" %", " Pkt.")
    text = plus + (ganzzahl(abw.absolut) if art == "anzahl" else euro(abw.absolut))
    if isinstance(abw.relativ, Decimal):
        text += f" ({'+' if abw.relativ > 0 else ''}{prozent(abw.relativ)})"
    return text


@register.filter
def euro_text(wert):
    """Betrag als Text aus dem gespeicherten Review ('1234.50') -> '1.234,50 €'; None -> '–'."""
    if wert is None or wert == "":
        return "–"
    try:
        return euro(Decimal(str(wert)))
    except ArithmeticError:
        return wert
