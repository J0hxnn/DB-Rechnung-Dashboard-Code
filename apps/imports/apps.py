from django.apps import AppConfig


class ImportsConfig(AppConfig):
    name = "apps.imports"

    def ready(self) -> None:
        from .abschluss import verbinde as verbinde_abschluss
        from .protokoll import verbinde

        verbinde()
        verbinde_abschluss()
