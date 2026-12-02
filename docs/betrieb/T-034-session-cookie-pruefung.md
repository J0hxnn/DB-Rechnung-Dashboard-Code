# T-034 Session-Cookie: Prüfung nach dem Deploy

Soll: `Set-Cookie: __Host-sessionid=…; HttpOnly; Path=/; SameSite=Lax; Secure`, **kein** `Domain`.

```
curl -sI -c - https://<domain>/login/ -d "..."   # nur Kopfzeilen prüfen, keine echten Zugangsdaten in Shell-Historie
```
Alternativ Browser-Entwicklertools > Application > Cookies: Name `__Host-sessionid`, Secure, HttpOnly, SameSite Lax, Path `/`, Domain leer.
Ergebnis mit Datum eintragen (OFFEN, erst nach Deploy): ________
