from django.conf import settings
from django.shortcuts import render


def datenschutz(request):
    """Datenschutzhinweis, ohne Login erreichbar (T-093)."""
    return render(
        request,
        "accounts/datenschutz.html",
        {
            "impressum_url": settings.IMPRESSUM_URL,
            "verantwortlicher": settings.DATENSCHUTZ_VERANTWORTLICHER,
            "standort": settings.DATENSCHUTZ_STANDORT_TEXT,
            "log_tage": settings.LOG_AUFBEWAHRUNG_TAGE,
        },
    )
