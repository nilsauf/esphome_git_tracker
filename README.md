# Git-Commit für ESPHome-Pakete

Der Textsensor meldet beim Start den vollständigen Git-Hash des Paket-Repositorys. Er funktioniert unabhängig vom Anbieter, sofern ESPHome das Repository unter `packages:` als Git-Checkout laden kann. Ein lokales `!include` und Git-Quellen unter `external_components:` zählen nicht als Git-Paket.

## Einrichtung in Home Assistant

1. Entpacke die ZIP-Datei. Kopiere den enthaltenen Ordner `components/package_commit` nach `/config/esphome/components/package_commit`. Ersetze bei einem Update die drei Dateien der bisherigen Komponente. Andere Komponenten bleiben unverändert.
2. Wähle einen der folgenden YAML-Ausschnitte. Passe die Beispieladressen und Dateinamen an. Füge die Einträge in deine Geräte-YAML ein und führe bereits vorhandene Abschnitte zusammen. Der relative Pfad `components` bezieht sich auf den Ordner der Geräte-YAML.
3. Kompiliere und installiere die Firmware. Im Build-Protokoll steht die ID neben `Package Commit`. Nach dem Neustart findest du den Sensor bei den Diagnose-Entitäten des Geräts in Home Assistant, sofern die ESPHome-API verbunden ist.

## Beispiele

- `beispiel.yaml` eignet sich für eine Git-Quelle, z. B. auf Gitea, Forgejo, einem eigenen GitLab-Server oder Bitbucket. Verwende die Git-Klon-URL. Die Komponente erkennt eine einzelne Quelle automatisch, wenn ESPHome die Liste geladener Git-Pakete bereitstellt, wie in Version 2026.12.1.
- `kurzform.yaml` zeigt die bisherige Syntax. ESPHome unterstützt die Kurzformen `github://`, `gitlab://` und `codeberg://` für die jeweiligen öffentlichen Plattformen. Für Untergruppen oder eigene Server verwende die vollständige URL.
- `mehrere.yaml` zeigt die explizite Zuordnung zweier Sensoren. Auch indirekt eingebundene Git-Pakete und verschiedene Branches desselben Repositorys zählen als eigene Quellen. Bei mehreren Quellen muss jeder Sensor seine Quelle über `source` angeben. Die Felder `url` und `ref` müssen genau zum Paket passen. Fehlt beim Paket `ref`, lasse es auch im Sensor weg. YAML-Anker und zugehörige Verweise gehören in dieselbe Datei.

Für private HTTPS-Repositorys kannst du im Paket neben `url` die Felder `username: !secret git_username` und `password: !secret git_token` ergänzen, sofern der Server diese Anmeldung unterstützt. Hinterlege die Werte in der lokalen `secrets.yaml`. Trage keine Zugangsdaten in die Sensor-Konfiguration oder URL ein. Die Erreichbarkeit und Anmeldung übernimmt ESPHome.

## Verhalten und Grenzen

Die Komponente liest während der Codegenerierung mit `git rev-parse --verify HEAD` den von ESPHome verwalteten Checkout. Sie kontaktiert selbst keinen Git-Server. Der Hash bezeichnet das gesamte Repository. Ein Push löst keinen Build aus. Für eine Prüfung auf Änderungen beim Laden der Konfiguration kannst du in der langen Paketdefinition auf derselben Ebene wie `ref` die Zeile `refresh: always` ergänzen. Vermeide gleichzeitige Aktualisierungen desselben Checkouts während der Codegenerierung.

Die Komponente verwendet interne ESPHome-Funktionen. Nach einem Versionswechsel kann eine Anpassung nötig sein. Wenn die automatische Erkennung fehlt, verwende die explizite Zuordnung wie in `mehrere.yaml`.

Mit ESPHome 2026.12.1 lokal geprüft. Der native Host-Build und die ESP32-Codegenerierung verwendeten lokale Testrepositorys. Die HTTPS-Adressen wurden für den Test per Git auf lokale Repositorys umgeleitet. Die Tests umfassen die Zuordnung mehrerer Quellen, die Kurzformen, eine eigene URL und file://. Externe Dienste, private Anmeldungen, das Home-Assistant-Add-on und physische Geräte wurden nicht getestet.
