## Aufgabe
T-XXX: <Titel> (ein PR = eine Aufgabe)

## Prüfkriterien (aus TASKS.md zitieren)
- [ ] <Kriterium 1> – erfüllt, Nachweis: …
- [ ] <Kriterium 2> – erfüllt, Nachweis: …

## Checkliste
- [ ] Prüfkriterien der Aufgabe oben zitiert und erfüllt
- [ ] Rechenlogik: Test zuerst geschrieben (entfällt: ☐)
- [ ] CI grün (bis T-022: `manage.py test`, `ruff check`, `ruff format --check` lokal grün)
- [ ] Migration im selben Commit enthalten (entfällt: ☐)
- [ ] Kein `float` für Geld, nur `Decimal`
- [ ] Keine echten Daten und keine Secrets im Diff
- [ ] Oberfläche: Screenshot oder E2E-Test angehängt (entfällt: ☐)
- [ ] Doku aktualisiert (AGENTS.md, docs/)
