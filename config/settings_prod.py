"""Produktions-Settings: alles Geheime aus der Umgebung, Härtung an."""

import os

from django.core.exceptions import ImproperlyConfigured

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
