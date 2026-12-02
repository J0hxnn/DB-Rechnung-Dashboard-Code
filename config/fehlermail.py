"""Fehlermails an ADMINS ohne personenbezogene Daten (T-084, Kann-Form statt GlitchTip).

- ``OhneRequestAdminEmailHandler``: Django schickt die Mail wie üblich, aber ohne die Anfrage
  (kein Benutzer, keine IP, keine Cookies, keine POST-Daten, keine Header). Übrig bleiben
  Betreff mit Pfad, Fehlertyp, Traceback und Quelltextzeilen.
- ``OhneVariablenFilter``: blendet die lokalen Variablen der Traceback-Frames aus, denn dort
  stehen schnell Kunden- oder Artikeldaten.
Nicht ausschließbar: Der Text der Ausnahme selbst. Deshalb in Fehlermeldungen keine
Nutzerdaten schreiben.
"""

import logging

from django.utils.log import AdminEmailHandler
from django.views.debug import SafeExceptionReporterFilter


class OhneRequestAdminEmailHandler(AdminEmailHandler):
    def emit(self, record: logging.LogRecord) -> None:
        record.request = None
        super().emit(record)


class OhneVariablenFilter(SafeExceptionReporterFilter):
    def get_traceback_frame_variables(self, request, tb_frame):
        return []
