# AGENTS.md

Controlling-Plattform (Deckungsbeitragsrechnung) für Greenbomb. Stack: Django 6.1, Python 3.14, PostgreSQL 18, HTMX, uv.

## Befehle (alle im Repo-Root)
- Setup: `uv sync --locked`
- Prüfen: `uv run python manage.py check`
- Tests: `uv run pytest` (ohne `DATABASE_URL` läuft SQLite, kein Docker nötig; die CI testet gegen Postgres 18)
- Lint: `uv run ruff check .` und `uv run ruff format --check .`
- Migration anlegen: `uv run python manage.py makemigrations`
- Migrationen fehlen? `uv run python manage.py makemigrations --check --dry-run`
- Migration anwenden: `uv run python manage.py migrate`
- calc/ ohne Django: `scripts/check_calc_no_django.sh`

- Datenbank: `DATABASE_URL=postgres://user:pw@host:port/name` (Postgres); fehlt sie, SQLite.
- Lokal mit Postgres: `docker compose -f compose.dev.yml up` (nur auf Rechnern mit Docker, folgt mit T-020)

## Struktur
- `config/` Settings, URLs
- `apps/accounts`, `apps/imports`, `apps/reports` Django-Apps
- `calc/` reine Rechenlogik, **kein `import django`**
- `tests/fixtures/` einzige Stelle für `.xlsx`/`.csv` (nur synthetische Daten)

## Harte Regeln
- Geld nur als `Decimal`, nie `float`. Abnahme: centgenau wie die Excel.
- Keine echten Daten im Repo (auch nicht in Fixtures, Tests, Logs). `data/`, `Input/`, `.env` und alle `.xlsx/.xls/.xlsm/.csv` außerhalb von `tests/fixtures/` sind ignoriert und werden von Hook und CI abgelehnt.
- `pre-commit install` ist Pflicht (einmal je Klon). Commits nur mit expliziten Pfaden, nie `git add -A` oder `git add .`.
- Migration im selben Commit wie die Modelländerung. Die CI (`makemigrations --check`) macht PRs ohne Migration rot; der Deploy führt `migrate` vor dem Start der neuen Version aus (T-026).
- Rechenlogik: Test zuerst.
- Ein Branch und ein PR je Aufgabe (Aufgaben-ID im Branch- und PR-Titel, z. B. `t-019-...`).
- Keine Secrets im Code; Konfiguration über Umgebungsvariablen.

## Merge-Regel (Ersatz für Branch-Schutz)
GitHub Free schützt `main` in privaten Repos nicht technisch. Ersatzregel: Kein Direkt-Push auf `main`, Merge nur per PR und nur bei grüner CI (ab T-022). Bis die CI steht, gilt: Merge bei lokal grünen Tests, der Task Manager prüft nach dem Merge.

## Aufgaben
Texte und Prüfkriterien stehen im Aufgaben-Repo (TASKS.md); dort nichts committen.

## Was die CI erzwingt (T-024)
| Harte Regel | Prüfung |
|---|---|
| Geld nur `Decimal`, nie `float` | `scripts/check_no_float.sh`, `tests/test_datenmodell.py` (kein FloatField) |
| Migration im selben Commit | `makemigrations --check --dry-run` |
| Keine echten Daten, keine Secrets | `scripts/check_no_data_files.sh`, gitleaks über die Historie |
| Ein PR = eine Aufgabe, ID im Titel | Workflow `pr-regeln` (Titel enthält `T-123`) |
| Rechenlogik ohne Django | `scripts/check_calc_no_django.sh` |
| Keine internen Angaben (Domain, Pfade, IPs, Mails, Klarnamen) | `scripts/interne_angaben.sh` (pre-commit mit lokaler Sperrliste, CI `--ci` generisch); Platzhalter `<domain>`, `<projektordner>`, `<firma>` |
Nicht automatisch prüfbar (Review): „Test zuerst“, Screenshot bei Oberflächen, Doku aktualisiert (siehe PR-Vorlage).

## Abhängigkeiten und Sicherheitslücken (T-023)
- Dependabot prüft wöchentlich Python-Pakete (uv), Docker-Images und GitHub Actions (`.github/dependabot.yml`).
- Fristen für bekannte Sicherheitslücken: **kritisch innerhalb von 7 Tagen, hoch innerhalb von 30 Tagen** beheben (aktualisieren oder dokumentiert begründen).
- `pip-audit` läuft als CI-Schritt über `uv.lock`; ein Fund macht die CI rot.
