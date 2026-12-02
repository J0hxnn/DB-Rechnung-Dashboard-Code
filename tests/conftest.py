"""Zeigt am Ende des Testlaufs, wie viele Zellen der Excel-Abgleich verglichen hat (T-058)."""

from typing import Any


def pytest_terminal_summary(terminalreporter: Any) -> None:
    from tests import test_golden

    ergebnisse = test_golden.ERGEBNISSE
    if not ergebnisse:
        return
    zellen = sum(e.verglichen for e in ergebnisse)
    abweichungen = sum(len(e.abweichungen) for e in ergebnisse)
    terminalreporter.section("Excel-Abgleich (Golden File)")
    terminalreporter.write_line(
        f"Verglichene Zellen: {zellen} in {len(ergebnisse)} Referenzmonat(en), "
        f"{abweichungen} Abweichung(en). Ziel laut T-058: mindestens "
        f"{test_golden.ZIEL_MONATE} Monate."
    )
