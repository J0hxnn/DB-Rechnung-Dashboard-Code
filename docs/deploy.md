# Deploy-Layout (T-025)

Auf dem VPS belegt ein vorhandener Caddy die Ports 80/443. Deshalb enthält `compose.prod.yml` nur `db` und `web`.

**Gewählt (einfachste Variante):** `web` veröffentlicht `127.0.0.1:8000`, sonst kein Port. Der vorhandene Caddy (auf dem Host) bekommt den Site-Block `reverse_proxy 127.0.0.1:8000`. Caddy setzt `X-Forwarded-Proto`, das die App für den HTTPS-Redirect braucht.

**Falls der Caddy selbst in Docker läuft:** `127.0.0.1` ist dann der Caddy-Container, nicht der Host. Dann `web` zusätzlich in das Docker-Netz des Caddy hängen (`networks:` mit `external: true`) und `reverse_proxy web:8000` nutzen. Nur nötig, wenn der Server-Befund (T-014) einen Docker-Caddy zeigt.

Geheimnisse: `.env` auf dem Server aus `.env.prod.example`, nie im Repo.
