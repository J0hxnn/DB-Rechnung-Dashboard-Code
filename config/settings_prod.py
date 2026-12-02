"""Produktions-Settings: alles Geheime aus der Umgebung, Härtung an."""

import os

from django.core.exceptions import ImproperlyConfigured
from django.utils.csp import CSP

from .secrets import lese_geheimnis
from .settings import *

DEBUG = False
SECRET_KEY = lese_geheimnis("DJANGO_SECRET_KEY")  # kein Dummy, Start bricht sonst ab
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Hosts: Pflicht in Produktion, kein Standardwert (T-039).
ALLOWED_HOSTS = [h for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",") if h]
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS fehlt.")

# Echte Client-IP aus X-Forwarded-For von Caddy (für Sperre T-032 und Sicherheitslog T-042).
# TRUSTED_PROXIES: Adresse(n), von denen Caddy im Docker-Netz ankommt (kommagetrennt).
TRUSTED_PROXIES = tuple(
    p for p in os.environ.get("TRUSTED_PROXIES", "").split(",") if p
)
MIDDLEWARE = ["config.middleware.ClientIpMiddleware", *MIDDLEWARE]

# Kein Mailversand geplant; ein produktiver Backend-Eintrag erfüllt den Deploy-Check.
MAILERS["default"] = {  # django-stubs typisiert MAILERS (noch) zu eng
    "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
    "OPTIONS": {"host": os.environ.get("EMAIL_HOST", "localhost")},  # type: ignore[dict-item]
}


# --- Security-Header (T-038) ---
# CSP mit Djangos eingebauter Middleware. Skripte und Styles nur von der eigenen Herkunft
# oder mit Nonce (kein unsafe-inline, kein unsafe-eval). Inline-Skripte brauchen im Template
# das Attribut nonce="{{ csp_nonce }}".
SECURE_CSP = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF, CSP.NONCE],
    "style-src": [CSP.SELF, CSP.NONCE],
    "img-src": [CSP.SELF, "data:"],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.NONE],
    "frame-ancestors": [CSP.NONE],
    "form-action": [CSP.SELF],
}
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
SECURE_CONTENT_TYPE_NOSNIFF = True
MIDDLEWARE = [
    *MIDDLEWARE,
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "config.middleware.NoStoreMiddleware",
]


# --- Session-Cookie (T-034) ---
# __Host- verlangt Secure, Path=/ und kein Domain-Attribut; sonst lehnt der Browser das Cookie ab.
SESSION_COOKIE_NAME = "__Host-sessionid"
SESSION_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_PATH = "/"
SESSION_COOKIE_DOMAIN = None

# --- Session-Lebenszyklus (T-035) ---
# Cookie und serverseitige Session laufen nach 30 Minuten ohne Anfrage ab (gleitend);
# die 10-Stunden-Obergrenze erzwingt SessionLifetimeMiddleware.
SESSION_COOKIE_AGE = 30 * 60
SESSION_SAVE_EVERY_REQUEST = True
SESSION_ENGINE = "django.contrib.sessions.backends.db"
_i = MIDDLEWARE.index("django.contrib.auth.middleware.AuthenticationMiddleware")
MIDDLEWARE.insert(_i + 1, "config.middleware.SessionLifetimeMiddleware")

# --- CSRF (T-036) ---
# POST ohne gültiges Token oder mit fremdem Origin/Referer liefert 403 (CsrfViewMiddleware).
CSRF_COOKIE_NAME = "__Host-csrftoken"
CSRF_COOKIE_SECURE = True
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_PATH = "/"
CSRF_COOKIE_DOMAIN = None
CSRF_TRUSTED_ORIGINS = [f"https://{h}" for h in ALLOWED_HOSTS if not h.startswith(".")]
