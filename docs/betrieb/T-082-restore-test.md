# T-082 Wiederherstellung testen

**Automatisch (CI):** Workflow `restore-probe` (manuell und montags): Demodaten → `scripts/backup.sh` (restic, verschlüsselt, lokales Testziel) → Restore in frische DB → Zeilenzahlen je Tabelle und Summe der Beträge verglichen. Das Protokoll (Datum, Dauer, Ergebnis) liegt als Artefakt `restore-protokoll` und in der Job-Zusammenfassung.

**Noch manuell/offen (OFFEN Johann):**
- Erster Test mit der echten Produktionssicherung vor dem Go-live, danach quartalsweise: Dump in leere Instanz, Zeilenzahlen und eine DB-Summe gegen das Live-System. Protokoll mit Datum, Dauer, Ergebnis hier eintragen.
- Der CI-Test belegt Skript und Verfahren, nicht das externe Backup-Ziel (T-081).

**Warnung:** Ein Hostinger-Restore überschreibt den **ganzen Server** (auch Betreibers Dienste). Nicht im Betrieb testen.
