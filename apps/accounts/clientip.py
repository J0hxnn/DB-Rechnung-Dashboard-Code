"""Client-IP hinter genau einem Reverse-Proxy (Caddy) fuer den Brute-Force-Schutz (T-032).

Caddy ueberschreibt X-Forwarded-For von Clients und haengt die echte Adresse an; massgeblich
ist daher der LETZTE Eintrag. Der erste Eintrag ist vom Client frei waehlbar und darf nie
verwendet werden (sonst liesse sich die IP-Sperre mit gefaelschten Adressen umgehen).
Voraussetzung: Die App ist nur ueber Caddy erreichbar (Bindung an localhost/Socket).
"""

import ipaddress


def client_ip(request):
    xff = request.META.get("HTTP_X_FORWARDED_FOR", "")
    letzter = xff.split(",")[-1].strip() if xff else ""
    try:
        return str(ipaddress.ip_address(letzter))
    except ValueError:
        return request.META.get("REMOTE_ADDR")
