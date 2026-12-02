# T-015 Log-Größen begrenzen (Entwurf W5)

Dateien: `deploy/journald/90-controlling.conf`, `deploy/compose-logging.yml`. **Nichts auf dem Server eingespielt.**

| Ort | Vorschlag | Wirkung |
|---|---|---|
| journald | `SystemMaxUse=500M`, `SystemKeepFree=2G`, `MaxRetentionSec=14day` | Systemlog bleibt unter 500 MB und 14 Tagen |
| Docker (unsere Container) | `json-file`, 10 MB × 5 Dateien | je Container höchstens ca. 50 MB |
| Caddy-Zugriffslog | nicht eingeschaltet lassen oder mit `roll_size`/`roll_keep` begrenzen | IP-Adressen nur kurz |

Frist 14 Tage passt zum Entwurf Löschkonzept (T-091); bei anderer Frist beide anpassen.
OFFEN (Johann): journald gilt für den **ganzen geteilten Server**, Abstimmung mit Betreiber vor dem Einspielen. Außerdem Docker-Standard (`/etc/daemon.json`) bleibt unverändert, weil das Betreibers Container betrifft.

Prüfung nach dem Einspielen: `journalctl --disk-usage`, `docker inspect -f '{{.HostConfig.LogConfig}}' <container>`.
