-- T-040 Vorschlag (nicht eingespielt): läuft einmal beim Anlegen der Datenbank
-- (Docker: /docker-entrypoint-initdb.d/). Das Passwort kommt aus der Umgebung, nicht aus dem Repo:
--   psql -v app_passwort="$APP_DB_PASSWORT" -f init-roles.sql
-- Der Docker-Standardnutzer POSTGRES_USER ist Superuser und wird NUR für die Einrichtung benutzt.
-- Die Anwendung verbindet sich ausschließlich als db_rechnung.
CREATE ROLE db_rechnung LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD :'app_passwort';
CREATE DATABASE db_rechnung OWNER db_rechnung;
REVOKE ALL ON DATABASE db_rechnung FROM PUBLIC;
