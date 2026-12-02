"""Merkt sich den angemeldeten Nutzer für das Änderungsprotokoll (T-107)."""

from collections.abc import Callable
from typing import Any

from django.http import HttpRequest, HttpResponse

from .protokoll import _nutzer


class AktuellerNutzerMiddleware:
    """Muss hinter der AuthenticationMiddleware stehen."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> Any:
        token = _nutzer.set(getattr(request, "user", None))
        try:
            return self.get_response(request)
        finally:
            _nutzer.reset(token)
