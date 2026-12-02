import hashlib
import logging
import urllib.request

from django.core.exceptions import ValidationError

logger = logging.getLogger(__name__)

HIBP_URL = "https://api.pwnedpasswords.com/range/"


def hibp_antwort(praefix):
    """Holt die Range-Liste; nur die ersten 5 Zeichen des SHA-1 verlassen den Server."""
    anfrage = urllib.request.Request(
        HIBP_URL + praefix,
        headers={"Add-Padding": "true", "User-Agent": "controlling-plattform"},
    )
    with urllib.request.urlopen(anfrage, timeout=3) as antwort:
        return antwort.read().decode("ascii")


class GeleaktepasswoerterValidator:
    """Lehnt Passwoerter aus bekannten Datenlecks ab (Have I Been Pwned, k-Anonymitaet).

    Faellt die API aus, wird das Passwort angenommen und eine Warnung protokolliert;
    die Liste haeufiger Passwoerter (CommonPasswordValidator) greift weiterhin.
    """

    def validate(self, password, user=None):
        sha1 = (
            hashlib.sha1(password.encode("utf-8"), usedforsecurity=False)
            .hexdigest()
            .upper()
        )
        praefix, rest = sha1[:5], sha1[5:]
        try:
            text = hibp_antwort(praefix)
        except OSError, ValueError:  # Netzwerk-, Timeout- und Dekodierfehler
            logger.warning(
                "HIBP-Abgleich nicht erreichbar, Passwort ohne Leak-Pruefung akzeptiert"
            )
            return
        for zeile in text.splitlines():
            suffix, _, anzahl = zeile.partition(":")
            if suffix.strip() == rest and anzahl.strip() not in ("", "0"):
                raise ValidationError(
                    "Dieses Passwort stammt aus einem bekannten Datenleck. Bitte ein anderes wählen.",
                    code="password_pwned",
                )

    def get_help_text(self):
        return "Das Passwort darf nicht in bekannten Datenlecks vorkommen."
