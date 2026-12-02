from django.apps import AppConfig


class AdsConfig(AppConfig):
    name = "apps.ads"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        # Monatsabschluss nur bei abgestimmten Ads (T-115)
        from apps.imports.abschluss import registriere_pruefung

        from .abstimmung import abschlusspruefung

        registriere_pruefung(abschlusspruefung)
