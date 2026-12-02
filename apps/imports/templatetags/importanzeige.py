from django import template

register = template.Library()


@register.filter
def schluessel(woerterbuch, key):
    """{{ z.rohwerte.werte|schluessel:s.key }}: Wert zu einem dynamischen Schlüssel."""
    if not isinstance(woerterbuch, dict):
        return ""
    return woerterbuch.get(key, "")
