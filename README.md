# DB-Rechnung-Dashboard (Code)

Controlling-Plattform für Greenbomb. Regeln und alle Befehle: [AGENTS.md](AGENTS.md).

## Lokales Setup (5 Befehle, ohne Docker)
```
uv sync --locked
uv run python manage.py migrate
uv run python manage.py seed_demo
uv run python manage.py createsuperuser
uv run python manage.py runserver
```
Ohne `DATABASE_URL` läuft SQLite. Mit Docker stattdessen Postgres 18: `docker compose -f compose.dev.yml up`.
`seed_demo` erzeugt synthetische Daten (fester Seed 42): Umsatz netto 46397.61, Kosten 9011.56.
Für Vorjahresvergleich, Diagramme und Monats-Review: `seed_demo --realistisch --monate 24` (2025-01 bis 2026-12 mit Saison, 8 % Wachstum je Jahr, drei Kanälen mit unterschiedlichem Gewicht, Retouren, Wareneinsatz, Provision und Fixkosten; feste Summen im Test `apps/imports/test_seed_demo.py`). Der Standardlauf bleibt unverändert.
