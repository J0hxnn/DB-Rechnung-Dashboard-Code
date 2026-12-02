"""Produktions-Settings: alles Geheime aus der Umgebung, Härtung an."""

import os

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

# Kein Mailversand geplant; ein produktiver Backend-Eintrag erfüllt den Deploy-Check.
MAILERS["default"] = {  # django-stubs typisiert MAILERS (noch) zu eng
    "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
    "OPTIONS": {"host": os.environ.get("EMAIL_HOST", "localhost")},  # type: ignore[dict-item]
}

# Statische Dateien liefert die App selbst (WhiteNoise); der vorhandene Caddy leitet nur weiter.
MIDDLEWARE = [
    MIDDLEWARE[0],
    "whitenoise.middleware.WhiteNoiseMiddleware",
    *MIDDLEWARE[1:],
]
STATIC_ROOT = BASE_DIR / "staticfiles"
CSRF_TRUSTED_ORIGINS = [
    o for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o
]


# --- Fehlermails (T-084) ---
# ADMINS aus DJANGO_ADMINS (kommagetrennte Adressen); der Versand läuft über den SMTP-Eintrag
# oben (T-104). Version im Betreff: APP_VERSION (Git-SHA) setzt der Deploy.
ADMINS = [
    a.strip() for a in os.environ.get("DJANGO_ADMINS", "").split(",") if a.strip()
]
SERVER_EMAIL = os.environ.get("SERVER_EMAIL", "controlling@localhost")
EMAIL_SUBJECT_PREFIX = f"[Controlling {os.environ.get('APP_VERSION', 'ohne-Version')}] "
DEFAULT_EXCEPTION_REPORTER_FILTER = "config.fehlermail.OhneVariablenFilter"

_log = globals().get("LOGGING") or {"version": 1, "disable_existing_loggers": False}
LOGGING = {
    **_log,
    "filters": {
        **_log.get("filters", {}),
        "require_debug_false": {"()": "django.utils.log.RequireDebugFalse"},
    },
    "handlers": {
        **_log.get("handlers", {}),
        "mail_admins": {
            "level": "ERROR",
            "class": "config.fehlermail.OhneRequestAdminEmailHandler",
            "filters": ["require_debug_false"],
        },
        "fehler_konsole": {"level": "ERROR", "class": "logging.StreamHandler"},
    },
    "loggers": {
        **_log.get("loggers", {}),
        "django": {"handlers": ["fehler_konsole", "mail_admins"], "level": "INFO"},
    },
}
